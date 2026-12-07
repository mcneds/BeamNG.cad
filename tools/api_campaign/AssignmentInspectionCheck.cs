using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

// Run in the disposable SolidWorks STA and read the actual selection independently of the add-in.
public static class AssignmentInspectionCheck
{
    private static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    private const BindingFlags Members = BindingFlags.Public | BindingFlags.NonPublic | BindingFlags.Instance;

    private static string Digest(byte[] bytes)
    {
        using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
    }

    public static void CheckExternalThread(object application, string project, string path, string config, string target)
    {
        try {
            BeamNG.Cad.Preparation.ComponentAssignmentApi.Show((ISldWorks)application,project,Digest(File.ReadAllBytes(project)),path,config,target,
                "physical",false,System.Threading.CancellationToken.None);
        }
        catch (InvalidOperationException e) { if (e.Message.StartsWith("wrong_thread:")) return; throw; }
        throw new Exception("An external STA was accepted for assignment inspection.");
    }

    private static string[] SelectedBodies(ModelDoc2 model)
    {
        var manager = (SelectionMgr)model.SelectionManager;
        var ids = new List<string>();
        for (int i = 1; i <= manager.GetSelectedObjectCount2(-1); i++)
        {
            var body = manager.GetSelectedObject6(i,-1) as Body2;
            var owner = manager.GetSelectedObjectsComponent4(i,-1);
            if (body == null || owner == null) throw new Exception("Native selection contains a different object type.");
            var key = Convert.ToBase64String((byte[])model.Extension.GetPersistReference3(owner)) + "|" +
                Convert.ToBase64String((byte[])model.Extension.GetPersistReference3(body));
            ids.Add("body_" + Digest(Encoding.UTF8.GetBytes(key)).Substring(0,24));
        }
        return ids.OrderBy(id => id).ToArray();
    }

    private static T ControlByName<T>(Form form, string name) where T : Control
    { return (T)form.Controls.Find(name,true).Single(); }

    private static void Expect(string code, Action call, ModelDoc2 model, List<string> observed)
    {
        var before = SelectedBodies(model);
        try { call(); }
        catch (Exception e)
        {
            if (!(e.Message.StartsWith(code+":") || (code=="cancelled" && e is OperationCanceledException))) throw;
            if (!SelectedBodies(model).SequenceEqual(before)) throw new Exception(code+" changed the native selection.");
            observed.Add(code);
            return;
        }
        throw new Exception("Accepted invalid request: "+code);
    }

    public static void Run(ISldWorks app,string run,string configuration,string other)
    {
        var project = Path.Combine(run,"native-project.json");
        var target = File.ReadAllText(Path.Combine(run,"assignment-component.txt")).Trim();
        var path = File.ReadAllText(Path.Combine(run,"document.txt")).Trim();
        var pin = Digest(File.ReadAllBytes(project));
        var assemblyPin = Digest(File.ReadAllBytes(path));
        var otherPin = Digest(File.ReadAllBytes(other));
        var blockers = new List<string>();
        var observations = new List<object>();
        var token = CancellationToken.None;
        int error=0, warning=0;
        var model=(ModelDoc2)app.OpenDoc6(path,2,3,configuration,ref error,ref warning);
        if (error!=0 || model==null) throw new Exception("Could not open source assembly");
        try
        {
            var assembly = typeof(ComponentAssignmentApi).Assembly;
            var vehicle = assembly.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{project});
            var settings = Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{Path.Combine(run,"settings.xml")});
            settings.GetType().GetMethod("SelectProject").Invoke(settings,new[]{vehicle});
            settings.GetType().GetMethod("Save").Invoke(settings,null);
            var formType = assembly.GetType("BeamNG.Cad.UI.ComponentWorkflow");
            using (var form=(Form)Activator.CreateInstance(formType,Members,null,new object[]{app,model,settings,true},null))
            {
                form.Show();
                formType.GetMethod("ShowStage",Members).Invoke(form,new object[]{"Components"});
                var list=(ListBox)formType.GetField("components",Members).GetValue(form);
                list.SelectedItem=list.Items.Cast<object>().Single(c=>(string)c.GetType().GetField("Id").GetValue(c)==target);
                Application.DoEvents();
                var source=ControlByName<ComboBox>(form,"AssignmentSource");
                var button=ControlByName<Button>(form,"ShowAssignedGeometry");
                var zoom=ControlByName<CheckBox>(form,"ZoomToAssignedGeometry");
                var log=(Control)formType.GetField("log",Members).GetValue(form);
                foreach(var role in new[]{"physical","appearance"})
                {
                    bool zoomRequested=role=="appearance";
                    source.SelectedIndex=zoomRequested ? 0 : 1;
                    zoom.Checked=zoomRequested;
                    string apiJson=null;
                    foreach(var client in new[]{"api","button"})
                    {
                        model.ClearSelection2(true);
                        model.ViewZoomtofit2();
                        var view=(ModelView)model.ActiveView;
                        var before=view.Scale2;
                        string clientJson;
                        if(client=="api") clientJson=apiJson=Json.Serialize(ComponentAssignmentApi.Show(app,project,pin,path,configuration,target,role,zoomRequested,token));
                        else
                        {
                            if(!button.CanSelect) throw new Exception("Normal inspection button unavailable");
                            var start=log.Text.Length;
                            button.PerformClick();
                            Application.DoEvents();
                            var newLog=log.Text.Substring(start);
                            clientJson=newLog.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries)
                                .SingleOrDefault(line=>line.StartsWith("{"));
                            if(clientJson!=apiJson) throw new Exception("Button receipt differs: "+newLog);
                        }
                        var after=view.Scale2;
                        var ids=SelectedBodies(model);
                        // Deserialize the public wire fields without depending on private setters.
                        var fields=Json.Deserialize<Dictionary<string,object>>(clientJson);
                        var reported=((System.Collections.IList)fields["BodyIds"]).Cast<string>().ToArray();
                        if(!ids.SequenceEqual(reported) || ids.Length==0 || (zoomRequested ? before==after : before!=after))
                            throw new Exception("Wrong selected bodies or camera scale for "+client+" "+role+" ("+before+" -> "+after+")");
                        File.WriteAllText(Path.Combine(run,client+"-"+role+".json"),clientJson);
                        observations.Add(new {client=client,role=role,bodyIds=ids,scaleBefore=before,scaleAfter=after});
                    }
                }
            }
            ComponentAssignmentApi.Show(app,project,pin,path,configuration,target,"appearance",false,token);
            if(SelectedBodies(model).Length==0) throw new Exception("No baseline selection for blocker checks.");
            Expect("stale_project",()=>ComponentAssignmentApi.Show(app,project,new string('0',64),path,configuration,target,"physical",false,token),model,blockers);
            Expect("wrong_configuration",()=>ComponentAssignmentApi.Show(app,project,pin,path,configuration+"-missing",target,"physical",false,token),model,blockers);
            Expect("missing_component",()=>ComponentAssignmentApi.Show(app,project,pin,path,configuration,"absent","physical",false,token),model,blockers);
            Expect("invalid_role",()=>ComponentAssignmentApi.Show(app,project,pin,path,configuration,target,"absent",false,token),model,blockers);
            Expect("cancelled",()=>ComponentAssignmentApi.Show(app,project,pin,path,configuration,target,"physical",false,new CancellationToken(true)),model,blockers);
            var broken=Path.Combine(run,"stale-assignment.json");
            var changed=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(project));
            var groups=((System.Collections.IList)changed["Components"]).Cast<Dictionary<string,object>>();
            groups.Single(g=>(string)g["Id"]==target)["BodyIds"]=new[]{"body_no_longer_assigned"};
            File.WriteAllText(broken,Json.Serialize(changed));
            Expect("stale_assignment",()=>ComponentAssignmentApi.Show(app,broken,Digest(File.ReadAllBytes(broken)),path,configuration,target,"physical",false,token),model,blockers);
            var second=(ModelDoc2)app.OpenDoc6(other,2,3,"",ref error,ref warning);
            if(second==null || error!=0) throw new Exception("Second assembly unavailable");
            try { Expect("wrong_document",()=>ComponentAssignmentApi.Show(app,project,pin,path,configuration,target,"physical",false,token),second,blockers); }
            finally { app.CloseDoc(second.GetTitle()); }
            if(pin!=Digest(File.ReadAllBytes(project)) || assemblyPin!=Digest(File.ReadAllBytes(path)) || otherPin!=Digest(File.ReadAllBytes(other)))
                throw new Exception("Inspection modified the project or a source assembly");
            File.WriteAllText(Path.Combine(run,"assignment-observations.json"),Json.Serialize(observations));
            File.WriteAllText(Path.Combine(run,"assignment-blockers.json"),Json.Serialize(blockers));
        }
        finally { app.CloseDoc(model.GetTitle()); }
    }
}
