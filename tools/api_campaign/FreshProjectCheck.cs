using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Windows.Forms;
using System.Windows.Automation;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

internal static class FreshProjectCheck
{
    const BindingFlags Members=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
    delegate bool WindowVisitor(IntPtr window,IntPtr parameter);
    [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")] static extern bool EnumThreadWindows(uint thread,WindowVisitor visitor,IntPtr parameter);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr window,StringBuilder name,int count);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr window,StringBuilder text,int count);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window,uint msg,IntPtr w,IntPtr l);

    static IEnumerable<Control> Descendants(Control root)
    {
        foreach(Control child in root.Controls) {
            yield return child;
            foreach(var inner in Descendants(child)) yield return inner;
        }
    }

    internal static void EnterFilename(IntPtr window,string path,string trace)
    {
        var dialog=AutomationElement.FromHandle(window);
        var field = new AndCondition(new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Edit),
            new OrCondition(new PropertyCondition(AutomationElement.AutomationIdProperty,"1001"),
                            new PropertyCondition(AutomationElement.NameProperty,"File name:")));
        AutomationElement filename=null;
        var deadline=DateTime.UtcNow.AddSeconds(12);
        while(filename==null && DateTime.UtcNow<deadline) {
            filename=dialog.FindFirst(TreeScope.Descendants,field);
            if(filename==null)System.Threading.Thread.Sleep(100);
        }
        if(filename!=null)File.AppendAllText(trace,filename.Current.AutomationId+" "+filename.Current.Name+System.Environment.NewLine);
        if(filename==null)throw new Exception("Save dialog has no accessible filename field.");
        object fieldPattern;
        if(!filename.TryGetCurrentPattern(ValuePattern.Pattern,out fieldPattern))
            throw new Exception("Save dialog filename field has no value pattern.");
        var value=(ValuePattern)fieldPattern;
        value.SetValue(path);
        if(value.Current.Value!=path)throw new Exception("Save dialog filename field rejected the requested destination.");
        var save=dialog.FindFirst(TreeScope.Descendants,new AndCondition(
            new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button),
            new PropertyCondition(AutomationElement.AutomationIdProperty,"1")));
        if(save==null)throw new Exception("Save dialog has no confirmation button.");
        if(!save.Current.IsEnabled || !PostMessage(window,0x111,new IntPtr(1),IntPtr.Zero))
            throw new Exception("Save dialog could not receive its confirmation command.");
    }

    static void Choose(Button start,string mode,string destination)
    {
        bool choseMode=mode=="layout",handled=false;
        string failure=null;
        var trace=Path.Combine(Path.GetDirectoryName(destination),"picker-"+mode+".log");
        Task submit=null;
        using(var timer=new Timer {Interval=100}) {
            var deadline=DateTime.UtcNow.AddSeconds(35);
            timer.Tick+=(s,e)=>{
                var modal=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Text.StartsWith("New CAD project"));
                if(!choseMode && modal!=null) {
                    var radio=Descendants(modal).OfType<RadioButton>().Single(b=>b.Text.StartsWith(mode=="authored"?"Native CAD":"Reviewed template"));
                    radio.Checked=true;choseMode=true;
                    Descendants(modal).OfType<Button>().Single(b=>b.Text.StartsWith("Choose project location")).PerformClick();
                    return;
                }
                EnumThreadWindows(GetCurrentThreadId(),(w,p)=>{
                    var name=new StringBuilder(80);GetClassName(w,name,80);
                    if(name.ToString()!="#32770")return true;
                    var title=new StringBuilder(180);GetWindowText(w,title,180);
                    if(title.ToString()=="beamng.cad"){
                        var message=new StringBuilder("beamng.cad");
                        failure="Unexpected workspace dialog: "+message;PostMessage(w,0x111,new IntPtr(1),IntPtr.Zero);return false;
                    }
                    if(!handled && choseMode && (title.ToString()=="Save As" || title.ToString().StartsWith("Save a new CAD project"))) {
                        var ownedWindow=w;
                        submit=Task.Run(()=>EnterFilename(ownedWindow,destination,trace));
                        handled=true;
                    }
                    if(submit!=null && submit.IsFaulted) {
                        failure=submit.Exception.GetBaseException().Message;
                        PostMessage(w,0x111,new IntPtr(2),IntPtr.Zero);return false;
                    }
                    if(DateTime.UtcNow>deadline){failure="File picker timeout: "+title;PostMessage(w,0x111,new IntPtr(2),IntPtr.Zero);}
                    return true;
                },IntPtr.Zero);
            };
            timer.Start(); start.PerformClick(); timer.Stop();
        }
        if(submit!=null && submit.IsFaulted) throw submit.Exception.GetBaseException();
        if(failure!=null || !handled || !File.Exists(destination))
            throw new Exception(failure??"Project location was not accepted: "+destination);
    }

    static void SaveReceipt(Control editor,string controlName,string root,string mode)
    {
        var log=editor.Controls.Find(controlName,true).Single();
        var wire=log.Text.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries)
            .Single(s=>s.StartsWith("{") && s.Contains("project.createFresh"));
        File.WriteAllText(Path.Combine(root,"button-"+mode+"-receipt.json"),wire);
    }

    public static void Run(ISldWorks app,string root,string configuration)
    {
        var library=typeof(FreshProjectCreation).Assembly;
        var document=File.ReadAllText(Path.Combine(root,"document.txt")).Trim();
        int error=0, warning=0;
        var model=(ModelDoc2)app.OpenDoc6(document,2,3,configuration,ref error,ref warning);
        if(model==null || error!=0) throw new Exception("Could not open project creation fixture.");
        try {
            var prefs=Activator.CreateInstance(library.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{Path.Combine(root,"settings.xml")});
            foreach(var mode in new[]{"authored","legacy"}) {
                using(var host=new Form {Width=800,Height=760}) {
                    var editor=(Control)Activator.CreateInstance(library.GetType("BeamNG.Cad.UI.ProjectWorkspace"),Members,null,new object[]{app,prefs},null);
                    host.Controls.Add(editor);host.Show();Application.DoEvents();
                    var button=Descendants(editor).OfType<Button>().Single(b=>b.Visible && b.Text.StartsWith("New from CAD"));
                    Choose(button,mode,Path.Combine(root,"button-"+mode+".beamng-project.json"));
                    editor.GetType().GetMethod("UpdateTask",Members).Invoke(editor,null);
                    SaveReceipt(editor,"WorkspaceLog",root,mode);
                }
            }
            var seed=Path.Combine(root,"native-project.json");
            var vehicle=library.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{seed});
            prefs.GetType().GetMethod("SelectProject").Invoke(prefs,new[]{vehicle});prefs.GetType().GetMethod("Save").Invoke(prefs,null);
            using(var form=(Form)Activator.CreateInstance(library.GetType("BeamNG.Cad.UI.ComponentWorkflow"),Members,null,new object[]{app,model,prefs,true},null)) {
                form.Show();form.GetType().GetMethod("ShowStage",Members).Invoke(form,new object[]{"Project"});Application.DoEvents();
                var choices=(Dictionary<string,ComboBox>)form.GetType().GetField("templateChoices",Members).GetValue(form);
                if(!choices.Keys.OrderBy(id=>id).SequenceEqual(new[]{"front_suspension","rear_suspension"}))
                    throw new Exception("Fresh layout must expose only the two suspension selectors.");
                var nonDefault=choices.Values.First(c=>c.Items.Count>1);
                nonDefault.SelectedIndex=(nonDefault.SelectedIndex+1)%nonDefault.Items.Count;
                var selected=choices.ToDictionary(p=>p.Key,p=>(string)p.Value.SelectedItem.GetType().GetProperty("Id").GetValue(p.Value.SelectedItem,null));
                File.WriteAllText(Path.Combine(root,"layout-choices.json"),new JavaScriptSerializer().Serialize(selected));
                var button=Descendants(form).OfType<Button>().Single(b=>b.Visible && b.Text=="Start fresh from CAD");
                Choose(button,"layout",Path.Combine(root,"button-layout.beamng-project.json"));
                Application.DoEvents();
                SaveReceipt(form,"ComponentLog",root,"layout");
            }
            File.WriteAllText(Path.Combine(root,"fresh-runtime.txt"),app.RevisionNumber());
        } finally {app.CloseDoc(model.GetTitle());}
    }
}
