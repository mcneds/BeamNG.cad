using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

public static class PhysicalAssignmentCheck
{
    private static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    private const BindingFlags Members=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Public;
    private static string[] OwningBodyIds(ModelDoc2 doc,string reference)
    {
        AssignmentFixture.Pick(doc,reference);
        var manager=(SelectionMgr)doc.SelectionManager;
        var owner=(Component2)manager.GetSelectedObjectsComponent4(1,-1);
        var occurrence=Convert.ToBase64String((byte[])doc.Extension.GetPersistReference3(owner));
        object info;
        var bodies=(object[])owner.GetBodies3(-1,out info);
        using(var sha=SHA256.Create())
            return bodies.Cast<Body2>().Select(body=>{
                var key=occurrence+"|"+Convert.ToBase64String((byte[])doc.Extension.GetPersistReference3(body));
                var hash=sha.ComputeHash(System.Text.Encoding.UTF8.GetBytes(key));
                return "body_"+BitConverter.ToString(hash,0,12).Replace("-","").ToLowerInvariant();
            }).OrderBy(id=>id,StringComparer.Ordinal).ToArray();
    }

    private static void Expect(string project, string text,Action call)
    {
        var before=AssignmentFixture.Hash(project);
        try { call(); }
        catch(InvalidOperationException e)
        {
            if(!e.Message.Contains(text) || AssignmentFixture.Hash(project)!=before) throw;
            return;
        }
        throw new Exception("Expected rejection: "+text);
    }

    public static void Run(ISldWorks app,string root,string configuration)
    {
        var original=Path.Combine(root,"native-project.json");
        var projectSource=Path.Combine(root,"pick-fixture.json");
        var target=File.ReadAllText(Path.Combine(root,"edit-assignment.txt")).Trim();
        var document=File.ReadAllText(Path.Combine(root,"document.txt")).Trim();
        var refs=((IList)AssignmentFixture.Group(projectSource,"6267b7cfea8d45a4b628e3fb1365b9f0")["Selections"])
            .Cast<Dictionary<string,object>>().Select(s=>(string)s["Reference"]).ToArray();
        var foreign=(string)((Dictionary<string,object>)((IList)AssignmentFixture.Group(projectSource,"aeec4069f65c46499a9c181ee557d6fe")["Selections"])[0])["Reference"];
        var modes=new[]{"replace","append","remove","clear","wholeComponents","replace"};
        var buttons=new[]{"AssignCurrentSelection","AddToGroup","RemoveSelectedBodies","ClearBodies","AssignWholeComponents","AssignCurrentSelection"};
        var picks=new[]{refs[0],refs[1],refs[0],null,refs[0],refs[2]};
        var token=CancellationToken.None;
        int error=0,warning=0;
        var doc=(ModelDoc2)app.OpenDoc6(document,2,3,configuration,ref error,ref warning);
        if(error!=0 || doc==null) throw new Exception("Could not open source assembly");
        try
        {
            File.WriteAllText(Path.Combine(root,"owning-body-ids.json"),Json.Serialize(OwningBodyIds(doc,refs[0])));
            foreach(var client in new[]{"api","button"})
            {
                var project=Path.Combine(root,"edit-"+client+".json");
                File.Copy(original,project);
                Form form=null;
                try
                {
                    if(client=="button")
                    {
                        form=AssignmentFixture.OpenGroup(app,doc,root,project,target,"CAD assignment");
                    }
                    for(int i=0;i<modes.Length;i++)
                    {
                        AssignmentFixture.Pick(doc,picks[i]);
                        var pin=AssignmentFixture.Hash(project);
                        string receipt;
                        if(form==null) receipt=Json.Serialize(PhysicalAssignmentEdit.Begin(app,project,pin,document,configuration,target,modes[i],token).Commit());
                        else
                        {
                            var button=(Button)form.Controls.Find(buttons[i],true).Single();
                            if(!button.CanSelect) throw new Exception("Unavailable button "+buttons[i]);
                            var log=(Control)form.GetType().GetField("log",Members).GetValue(form);
                            int start=log.Text.Length;
                            button.PerformClick();Application.DoEvents();
                            var added=log.Text.Substring(start);
                            receipt=added.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries).SingleOrDefault(l=>l.StartsWith("{"));
                            if(receipt==null) throw new Exception("Missing "+buttons[i]+" receipt: "+added);
                        }
                        var fields=Json.Deserialize<Dictionary<string,object>>(receipt);
                        if((string)fields["InputProjectSha256"]!=pin || (string)fields["SavedProjectSha256"]!=AssignmentFixture.Hash(project))
                            throw new Exception("Assignment receipt identifies the wrong save.");
                        File.WriteAllText(Path.Combine(root,client+"-"+i+"-receipt.json"),receipt);
                        File.Copy(project,Path.Combine(root,client+"-"+i+"-project.json"));
                    }
                }
                finally { if(form!=null) form.Dispose(); }
            }
            var current=Path.Combine(root,"edit-api.json");
            var currentPin=AssignmentFixture.Hash(current);
            AssignmentFixture.Pick(doc,refs[0]);
            var stale=PhysicalAssignmentEdit.Begin(app,current,currentPin,document,configuration,target,"replace",token);
            AssignmentFixture.Pick(doc,refs[1]);
            Expect(current,"stale_selection:",()=>stale.Commit());
            AssignmentFixture.Pick(doc,foreign);
            Expect(current,"already belong",()=>PhysicalAssignmentEdit.Begin(app,current,currentPin,document,configuration,target,"replace",token).Commit());
            Expect(current,"wrong_configuration:",()=>PhysicalAssignmentEdit.Begin(app,current,currentPin,document,configuration+"-missing",target,"clear",token));
            Expect(current,"stale_project:",()=>PhysicalAssignmentEdit.Begin(app,current,new string('0',64),document,configuration,target,"clear",token));
            Expect(current,"missing_component:",()=>PhysicalAssignmentEdit.Begin(app,current,currentPin,document,configuration,null,"replace",token));
            using(var cancel=new CancellationTokenSource())
            {
                var edit=PhysicalAssignmentEdit.Begin(app,current,currentPin,document,configuration,target,"clear",cancel.Token);
                cancel.Cancel();
                try { edit.Commit(); throw new Exception("Cancelled edit was committed."); }
                catch(OperationCanceledException) { if(AssignmentFixture.Hash(current)!=currentPin) throw; }
            }
            var concurrent=Path.Combine(root,"edit-concurrent.json");
            File.Copy(current,concurrent);
            var pending=PhysicalAssignmentEdit.Begin(app,concurrent,currentPin,document,configuration,target,"clear",token);
            File.AppendAllText(concurrent," ");
            Expect(concurrent,"stale_project:",()=>pending.Commit());
            File.WriteAllText(Path.Combine(root,"edit-blockers.json"),Json.Serialize(new[]{"stale_selection","conflicting_owner","wrong_configuration","stale_project","missing_component","cancelled","concurrent_edit"}));
        }
        finally { app.CloseDoc(doc.GetTitle()); }
    }
}
