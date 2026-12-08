using System;
using System.IO;
using System.Linq;
using System.Collections.Generic;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

public static class ComponentGroupCheck
{
    private static readonly string[] Names = { "  Door panel  ", "Door panel", "Unassigned trim", "Frame candidate" };
    private static readonly string[] Roles = { "panel", "panel", "", "frame" };
    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    private const BindingFlags Members=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Public;

    private static string Pin(string path)
    {
        using (var stream=File.OpenRead(path)) using (var hash=SHA256.Create())
            return BitConverter.ToString(hash.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
    }

    private static string CopyProject(string root,string client)
    {
        var path=Path.Combine(root,"groups-"+client+".json");
        File.Copy(Path.Combine(root,"native-project.json"),path);
        return path;
    }

    private static void Save(string root,string path,string client,int i,string receipt)
    {
        var row=Json.Deserialize<Dictionary<string,object>>(receipt);
        if ((string)row["SavedProjectSha256"]!=Pin(path)) throw new Exception("Receipt does not pin the saved file");
        var stem=Path.Combine(root,client+"-group-"+i);
        File.Copy(path,stem+"-project.json");
        File.WriteAllText(stem+"-receipt.json",receipt);
    }

    public static void Offline(string root)
    {
        var path=CopyProject(root,"api");
        for (int i=0;i<Names.Length;i++) {
            var creation=ComponentGroupCreation.Begin(path,Pin(path),CancellationToken.None);
            Save(root,path,"api",i,Json.Serialize(creation.Create(Names[i],Roles[i])));
        }
        var original=Pin(path);
        var review=ComponentGroupCreation.Begin(path,original,CancellationToken.None);
        try { review.Create("Wrong","unknown-role"); throw new Exception("Unknown role accepted"); }
        catch (ArgumentException e) { if (!e.Message.Contains("invalid_role")) throw; }
        using(var cancel=new CancellationTokenSource()) {
            var pending=ComponentGroupCreation.Begin(path,original,cancel.Token);
            cancel.Cancel();
            try { pending.Create("Cancelled",""); throw new Exception("Cancelled creation accepted"); }
            catch(OperationCanceledException) { }
        }
        if(Pin(path)!=original) throw new Exception("Rejected request modified the project");
        File.AppendAllText(path," ");
        var changed=Pin(path);
        try { review.Create("Stale",""); throw new Exception("Concurrent write overwritten"); }
        catch(InvalidOperationException e) { if (!e.Message.Contains("stale_project") || Pin(path)!=changed) throw; }
        File.WriteAllText(Path.Combine(root,"group-blockers.json"),Json.Serialize(new[]{"invalid_role","cancelled","stale_project"}));
    }

    public static void OfflineGuards(string root,string workingProject)
    {
        var pin=Pin(workingProject);
        try {
            ComponentGroupCreation.Begin(workingProject,pin,CancellationToken.None);
            throw new Exception("A linked working copy was accepted as the source");
        }
        catch(InvalidOperationException failure) {
            if(!failure.Message.Contains("source_project") || Pin(workingProject)!=pin) throw;
        }

        // Rewrite only an isolated test project's source path to a CAD file that has never existed.
        var fixture=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(Path.Combine(root,"native-project.json")));
        var missing=Path.Combine(root,"unavailable-source.SLDASM");
        if(File.Exists(missing)) throw new Exception("Choose an isolated fixture directory");
        fixture["SourceDocument"]=missing;
        var path=Path.Combine(root,"unavailable-source-project.json");
        File.WriteAllText(path,Json.Serialize(fixture));
        var input=Pin(path);
        var result=ComponentGroupCreation.Begin(path,input,CancellationToken.None).Create("Offline group","panel");
        if(result.SavedProjectSha256!=Pin(path) || result.InputProjectSha256!=input || File.Exists(missing))
            throw new Exception("Offline receipt mismatch");
        File.WriteAllText(Path.Combine(root,"offline-group-guards.json"),Json.Serialize(new Dictionary<string,object> {
            {"workingProjectSha256",pin},{"workingBlocker","source_project"},{"unavailableSource",true},
            {"offlineInputSha256",input},{"offlineSavedSha256",result.SavedProjectSha256},{"group",result.ComponentId}
        }));
    }

    public static void Button(ISldWorks app,string root,string configuration)
    {
        var path=CopyProject(root,"button");
        var document=File.ReadAllText(Path.Combine(root,"document.txt")).Trim();
        int error=0, warning=0;
        var model=(ModelDoc2)app.OpenDoc6(document,2,3,configuration,ref error,ref warning);
        if (error!=0 || model==null) throw new Exception("Could not open the fixture assembly");
        try {
            var dll=typeof(ComponentGroupCreation).Assembly;
            var vehicle=dll.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
            var prefs=Activator.CreateInstance(dll.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{Path.Combine(root,"settings.xml")});
            prefs.GetType().GetMethod("SelectProject").Invoke(prefs,new[]{vehicle});
            prefs.GetType().GetMethod("Save").Invoke(prefs,null);
            var type=dll.GetType("BeamNG.Cad.UI.ComponentWorkflow");
            using(var form=(Form)Activator.CreateInstance(type,Members,null,new object[]{app,model,prefs,true},null)) {
                form.Show();type.GetMethod("ShowStage",Members).Invoke(form,new object[]{"Components"});
                var tabs=(TabControl)form.Controls.Find("ComponentDetails",true).Single();
                tabs.SelectedTab=tabs.TabPages.Cast<TabPage>().Single(p=>p.Text=="CAD assignment");
                Application.DoEvents();
                var create=(Button)form.Controls.Find("NewCadGroup",true).Single();
                var log=(Control)type.GetField("log",Members).GetValue(form);
                for(int i=0;i<Names.Length;i++){
                    int start=log.Text.Length;
                    using(var timer=new System.Windows.Forms.Timer {Interval=25}){
                        timer.Tick+=(sender,e)=>{
                            var dialog=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Text=="New CAD group");
                            if(dialog==null)return;
                            timer.Stop();
                            var roles=(ComboBox)dialog.Controls.Find("NewGroupRole",true).Single();
                            roles.SelectedItem=roles.Items.Cast<ComponentGroupRole>().Single(r=>r.Id==Roles[i]);
                            dialog.Controls.Find("NewGroupName",true).Single().Text=Names[i];
                            dialog.AcceptButton.PerformClick();
                        };
                        timer.Start();
                        create.PerformClick();
                        Application.DoEvents();
                    }
                    var text=log.Text.Substring(start);
                    var receipt=text.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries).SingleOrDefault(l=>l.StartsWith("{"));
                    if(receipt==null) throw new Exception("Missing New component receipt: "+text);
                    Save(root,path,"button",i,receipt);
                }
            }
        }
        finally { app.CloseDoc(model.GetTitle()); }
        File.WriteAllText(Path.Combine(root,"group-button-result.txt"),"PASS four native New component commands");
    }
}
