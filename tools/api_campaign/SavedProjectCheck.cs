using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Text;
using System.Threading.Tasks;
using System.Threading;
using System.Windows.Forms;
using System.Web.Script.Serialization;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

internal static class SavedProjectCheck
{
    const BindingFlags Members=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
    delegate bool WindowVisitor(IntPtr window,IntPtr parameter);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool EnumThreadWindows(uint thread,WindowVisitor visitor,IntPtr parameter);
    [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr w,WindowVisitor visitor,IntPtr parameter);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr w,StringBuilder name,int count);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr w,StringBuilder text,int count);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr w,uint msg,IntPtr id,IntPtr unused);

    static IEnumerable<Control> Children(Control parent)
    {
        foreach(Control c in parent.Controls) { yield return c; foreach(var item in Children(c))yield return item; }
    }
    static Button Button(Control panel,string text)
    {
        return Children(panel).OfType<Button>().Single(b=>b.Visible && b.Text.StartsWith(text,StringComparison.Ordinal));
    }
    static object Field(object obj,string name) {return obj.GetType().GetField(name,Members).GetValue(obj);}
    static object Property(object obj,string name) {return obj.GetType().GetProperty(name,Members).GetValue(obj,null);}
    static string SessionId(Control panel)
    {
        var project=Property(Field(panel,"session"),"Project");
        return (string)Field(Field(project,"Identity"),"Id");
    }
    static string Hash(string path)
    {
        if(!File.Exists(path))return "missing";
        using(var file=File.OpenRead(path))using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","").ToLowerInvariant();
    }

    // Only operate on dialogs owned by this test's SolidWorks STA.
    static string ClickDialog(Button button,string file,bool expectError,string root)
    {
        var handled=false;string problem=null;
        var thread=GetCurrentThreadId();
        using(var done=new ManualResetEvent(false)) {
            var monitor=Task.Run(()=>{
                var until=DateTime.UtcNow.AddSeconds(35);
                while(!done.WaitOne(75)) {
                    EnumThreadWindows(thread,(w,p)=>{
                        var name=new StringBuilder(80);GetClassName(w,name,80);
                        if(name.ToString()!="#32770")return true;
                        var title=new StringBuilder(160);GetWindowText(w,title,160);
                        if(title.ToString()=="beamng.cad") {
                            var text=new StringBuilder();
                            EnumChildWindows(w,(child,ignored)=>{
                                var part=new StringBuilder(600);GetWindowText(child,part,600);
                                text.Append(part).Append(" ");return true;
                            },IntPtr.Zero);
                            problem=text.ToString();handled=true;
                            PostMessage(w,0x10,IntPtr.Zero,IntPtr.Zero);return false;
                        }
                        if(DateTime.UtcNow>until){problem="Dialog timeout";PostMessage(w,0x111,new IntPtr(2),IntPtr.Zero);return false;}
                        if(handled)return true;
                        handled=true;
                        if(file==null)PostMessage(w,0x111,new IntPtr(2),IntPtr.Zero);
                        else try{FreshProjectCheck.EnterFilename(w,file,Path.Combine(root,"open-picker.log"));}
                        catch(Exception error){problem=error.Message;PostMessage(w,0x111,new IntPtr(2),IntPtr.Zero);}
                        return false;
                    },IntPtr.Zero);
                }
            });
            try { button.PerformClick(); } finally {done.Set();monitor.GetAwaiter().GetResult();}
        }
        if(!handled || (expectError!=(problem!=null)))throw new Exception("Unexpected dialog result: "+problem);
        return problem;
    }

    static string Receipt(Control editor,string control)
    {
        return Children(editor).Single(c=>c.Name==control).Text.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries)
            .Last(x=>x.StartsWith("{") && x.Contains("project.openSaved"));
    }
    static void Activate(ISldWorks app,ModelDoc2 doc)
    {
        int error=0;app.ActivateDoc3(doc.GetTitle(),false,0,ref error);
        if(error!=0 || ((ModelDoc2)app.ActiveDoc).GetPathName()!=doc.GetPathName())throw new Exception("Failed to switch active assembly");
    }
    public static void Run(ISldWorks app,string root,string configuration)
    {
        var json=new JavaScriptSerializer();
        var library=typeof(SavedProjectOpening).Assembly;
        var prefs=Activator.CreateInstance(library.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{Path.Combine(root,"settings.xml")});
        var first=Path.Combine(root,"A.json");var second=Path.Combine(root,"B.json");
        var a=SavedProjectOpening.Open(first);var b=SavedProjectOpening.Open(second);
        if(a.ProjectId==b.ProjectId || a.SourceDocument==b.SourceDocument)throw new Exception("Fixtures must be distinct");
        var saved=new[]{first,a.ProfilePath,second,b.ProfilePath,a.SourceDocument,b.SourceDocument};
        var original=saved.Select(Hash).ToArray();
        int error=0,warning=0;
        var modelA=(ModelDoc2)app.OpenDoc6(a.SourceDocument,2,3,configuration,ref error,ref warning);
        var modelB=(ModelDoc2)app.OpenDoc6(b.SourceDocument,2,3,configuration,ref error,ref warning);
        if(modelA==null||modelB==null)throw new Exception("Could not open both fixture assemblies.");
        var checks=new List<string>();
        var observations=new Dictionary<string,object>();
        try {
            Activate(app,modelA);
            using(var host=new Form {Width=850,Height=760}) {
                var panel=(Control)Activator.CreateInstance(library.GetType("BeamNG.Cad.UI.ProjectWorkspace"),Members,null,new object[]{app,prefs},null);
                host.Controls.Add(panel);host.Show();Application.DoEvents();
                Action projectPage=()=>panel.GetType().GetMethod("Navigate",Members).Invoke(panel,new object[]{"Project"});
                Action<string,string,ModelDoc2> observe=(key,id,model)=>{
                    panel.GetType().GetMethod("UpdateTask",Members).Invoke(panel,null);
                    var bound=(ModelDoc2)Property(Field(panel,"session"),"Model");
                    if(SessionId(panel)!=id || (bound==null?null:bound.GetPathName())!=(model==null?null:model.GetPathName()))
                        throw new Exception("Incorrect workspace binding: "+key);
                    observations.Add(key,json.DeserializeObject(Receipt(panel,"WorkspaceLog")));
                };
                ClickDialog(Button(panel,"Open saved project"),first,false,root);observe("explicitA",a.ProjectId,modelA);
                projectPage();ClickDialog(Button(panel,"Open saved project"),second,false,root);observe("detachedB",b.ProjectId,null);
                Activate(app,modelB);projectPage();Button(panel,"Resume current assembly").PerformClick();observe("resumeB",b.ProjectId,modelB);
                Activate(app,modelA);projectPage();Button(panel,"Resume current assembly").PerformClick();observe("resumeA",a.ProjectId,modelA);
                projectPage();
                var persisted=saved.Concat(new[]{Path.Combine(root,"settings.xml"),Path.Combine(root,"settings.xml.projects.xml")}).ToArray();
                Action<string,Action> reject=(label,action)=>{
                    var before=persisted.Select(Hash).ToArray();action();
                    if(SessionId(panel)!=a.ProjectId || !before.SequenceEqual(persisted.Select(Hash)))
                        throw new Exception("Rejected action changed state: "+label);
                    checks.Add(label);
                };
                reject("picker_cancel",()=>ClickDialog(Button(panel,"Open saved project"),null,false,root));
                Activate(app,modelB);
                File.Move(second,second+".held");
                try {
                    reject("missing_project",()=>{
                        var reason=ClickDialog(Button(panel,"Resume current assembly"),null,true,root);
                        if(!reason.Contains("missing_project"))throw new Exception(reason);
                    });
                    File.Copy(first,second);
                    reject("wrong_identity",()=>{
                        var reason=ClickDialog(Button(panel,"Resume current assembly"),null,true,root);
                        if(!reason.Contains("wrong_identity"))throw new Exception(reason);
                    });
                } finally {
                    if(File.Exists(second))File.Delete(second);
                    File.Move(second+".held",second);
                }
            }
            Activate(app,modelA);
            using(var form=(Form)Activator.CreateInstance(library.GetType("BeamNG.Cad.UI.ComponentWorkflow"),Members,null,new object[]{app,modelA,prefs,true},null)) {
                form.Show();form.GetType().GetMethod("ShowStage",Members).Invoke(form,new object[]{"Project"});Application.DoEvents();
                ClickDialog(Button(form,"Open saved project"),first,false,root);
                observations.Add("standaloneA",json.DeserializeObject(Receipt(form,"ComponentLog")));
                var before=saved.Concat(new[]{Path.Combine(root,"settings.xml"),Path.Combine(root,"settings.xml.projects.xml")}).Select(Hash).ToArray();
                ClickDialog(Button(form,"Open saved project"),second,false,root);
                if(!((Control)Field(form,"status")).Text.Contains("wrong_document") ||
                    (string)Field(Field(Field(form,"project"),"Identity"),"Id")!=a.ProjectId ||
                    !before.SequenceEqual(saved.Concat(new[]{Path.Combine(root,"settings.xml"),Path.Combine(root,"settings.xml.projects.xml")}).Select(Hash)))
                    throw new Exception("Standalone wrong-document check failed.");
                checks.Add("wrong_document");
            }
            if(!original.SequenceEqual(saved.Select(Hash)))throw new Exception("Fixture changed");
            File.WriteAllText(Path.Combine(root,"open-native.json"),json.Serialize(new {observations,checks,runtime=app.RevisionNumber()}));
        } finally {app.CloseDoc(modelB.GetTitle());app.CloseDoc(modelA.GetTitle());}
    }
}
