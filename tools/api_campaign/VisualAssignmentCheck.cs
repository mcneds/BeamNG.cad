using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

public static class VisualAssignmentCheck
{
    private static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    private const string Hood="6267b7cfea8d45a4b628e3fb1365b9f0", Axle="aeec4069f65c46499a9c181ee557d6fe";

    private static Dictionary<string,object> Group(Dictionary<string,object> data,string id)
    {
        return ((IList)data["Components"]).Cast<Dictionary<string,object>>().Single(g=>(string)g["Id"]==id);
    }

    private static string FirstBody(string file,string id)
    {
        var group=AssignmentFixture.Group(file,id);
        return (string)((Dictionary<string,object>)((IList)group["Selections"])[0])["Reference"];
    }

    private static void Reject(string file,string code,Action action,List<string> blockers)
    {
        var pin=AssignmentFixture.Hash(file);
        try { action(); }
        catch(Exception e)
        {
            if (!(e.Message.StartsWith(code+":") || (code=="cancelled" && e is OperationCanceledException))) throw;
            if (AssignmentFixture.Hash(file)!=pin) throw new Exception(code+" changed saved bytes.");
            blockers.Add(code);
            return;
        }
        throw new Exception("Invalid visual assignment accepted: "+code);
    }

    private static IEnumerable<Control> Descendants(Control parent)
    {
        foreach(Control child in parent.Controls)
        {
            yield return child;
            foreach(var item in Descendants(child)) yield return item;
        }
    }

    public static void Run(ISldWorks app,string root,string config,string other)
    {
        var original=Path.Combine(root,"native-project.json");
        var data=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(original));
        var hood=Group(data,Hood);
        var document=(string)data["SourceDocument"];
        var cadPin=AssignmentFixture.Hash(document);
        var secondPin=AssignmentFixture.Hash(other);
        hood["AppearanceSelections"]=hood["Selections"];
        hood["AppearanceSourceDocument"]=document;
        hood["AppearanceConfiguration"]=config;
        hood["AppearancePackageState"]="failed";
        hood["AppearancePackageError"]="fixture previous packaging error";
        hood["AppearanceDirectory"]="fixture-previous-export";
        hood["AppearanceTransform"]=new double[]{1,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0};
        var seed=Path.Combine(root,"visual-input.json");
        File.WriteAllText(seed,Json.Serialize(data));
        var pin=AssignmentFixture.Hash(seed);
        var shaft=FirstBody(seed,Axle);
        var previous=FirstBody(seed,Hood);
        var token=CancellationToken.None;
        int error=0,warning=0;
        var model=(ModelDoc2)app.OpenDoc6(document,2,3,config,ref error,ref warning);
        if (model==null || error!=0) throw new Exception("Could not open source assembly.");
        try
        {
            File.WriteAllText(Path.Combine(root,"visual-runtime.txt"),app.RevisionNumber());
            foreach(var client in new[]{"api","button"})
            {
                var file=Path.Combine(root,"visual-"+client+".json");
                File.Copy(seed,file);
                string receipt;
                if (client=="api")
                {
                    AssignmentFixture.Pick(model,shaft);
                    receipt=Json.Serialize(VisualAssignmentEdit.Begin(app,file,pin,document,config,Hood,token).Commit());
                }
                else using(var form=AssignmentFixture.OpenGroup(app,model,root,file,Hood,"Appearance"))
                {
                    var button=Descendants(form).OfType<Button>().Single(c=>c.Text=="Save visual assignment");
                    if (!button.CanSelect) throw new Exception("Visual assignment button unavailable.");
                    var log=form.Controls.Find("ComponentLog",true).Single();
                    AssignmentFixture.Pick(model,shaft);
                    int start=log.Text.Length;
                    button.PerformClick();
                    Application.DoEvents();
                    var added=log.Text.Substring(start);
                    receipt=added.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries).SingleOrDefault(l=>l.StartsWith("{"));
                    if(receipt==null) throw new Exception("Visual assignment returned no receipt: "+added);
                }
                File.WriteAllText(Path.Combine(root,"visual-"+client+"-receipt.json"),receipt);
                foreach(var role in new[]{"physical","appearance"})
                {
                    var view=ComponentAssignmentApi.Show(app,file,AssignmentFixture.Hash(file),document,config,Hood,role,false,token);
                    File.WriteAllText(Path.Combine(root,client+"-reopen-"+role+".json"),Json.Serialize(view));
                }
            }

            var blockers=new List<string>();
            Func<string,CancellationToken,VisualAssignmentEdit> begin=(file,ct)=>
                VisualAssignmentEdit.Begin(app,file,AssignmentFixture.Hash(file),document,config,Hood,ct);
            AssignmentFixture.Pick(model,shaft);
            var pending=begin(seed,token);
            AssignmentFixture.Pick(model,previous);
            Reject(seed,"stale_selection",()=>pending.Commit(),blockers);
            Reject(seed,"wrong_configuration",()=>VisualAssignmentEdit.Begin(app,seed,pin,document,config+"-missing",Hood,token),blockers);
            Reject(seed,"missing_component",()=>VisualAssignmentEdit.Begin(app,seed,pin,document,config,"absent",token),blockers);
            using(var cancel=new CancellationTokenSource())
            {
                pending=begin(seed,cancel.Token);
                cancel.Cancel();
                Reject(seed,"cancelled",()=>pending.Commit(),blockers);
            }
            var concurrent=Path.Combine(root,"visual-concurrent.json");
            File.Copy(seed,concurrent);
            pending=begin(concurrent,token);
            File.AppendAllText(concurrent," ");
            Reject(concurrent,"stale_project",()=>pending.Commit(),blockers);

            var guarded=Path.Combine(root,"visual-moving-shaft.json");
            data["Driveline"]=new {version=3,shafts=new[]{new {id="fixture-shaft",component=Hood,member="fixture-member"}}};
            File.WriteAllText(guarded,Json.Serialize(data));
            Reject(guarded,"moving_shaft_members",()=>begin(guarded,token),blockers);
            data=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(seed));
            var group=Group(data,Hood);
            group["MvpRole"]="fl_spring_damper";
            var picks=new List<object>();
            foreach(var key in new[]{"housing_seat","shaft_seat","main_original"})
                picks.Add(new {Key=key,Value=new {Selection=((IList)group["Selections"])[0]}});
            group["AppearanceCoilover"]=new {Procedure=new {Enabled=true,Main=new {MeanDiameterM=.05,WireDiameterM=.005,Turns=5},Picks=picks}};
            guarded=Path.Combine(root,"visual-coilover.json");
            File.WriteAllText(guarded,Json.Serialize(data));
            Reject(guarded,"configured_coilover",()=>begin(guarded,token),blockers);
            pending=begin(seed,token);
            var second=(ModelDoc2)app.OpenDoc6(other,2,3,"",ref error,ref warning);
            if(second==null || error!=0) throw new Exception("Second assembly unavailable.");
            try { Reject(seed,"wrong_document",()=>pending.Commit(),blockers); }
            finally { app.CloseDoc(second.GetTitle()); }
            if (cadPin!=AssignmentFixture.Hash(document) || secondPin!=AssignmentFixture.Hash(other) || pin!=AssignmentFixture.Hash(seed))
                throw new Exception("Visual assignment modified its fixture.");
            File.WriteAllText(Path.Combine(root,"visual-blockers.json"),Json.Serialize(blockers));
        }
        finally { app.CloseDoc(model.GetTitle()); }
    }
}
