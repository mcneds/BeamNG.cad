using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Security.Cryptography;
using System.Threading;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

public static class DatumCheck
{
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(DrivelineDatums).Assembly.GetType("BeamNG.Cad."+name,true); }
    static object New(string name, params object[] args) { return Activator.CreateInstance(TypeOf(name),Flags,null,args,null); }
    static object Field(object owner,string key) { return owner.GetType().GetField(key,Flags).GetValue(owner); }
    static object Get(object owner,string key) { return owner.GetType().GetProperty(key,Flags).GetValue(owner,null); }
    static object Call(object owner,string key,params object[] args) { return owner.GetType().GetMethod(key,Flags).Invoke(owner,args); }
    static void Require(bool ok,string message) { if (!ok) throw new Exception(message); }
    static string Hash(byte[] bytes)
    {
        using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
    }
    static string Digest(string path) { return Hash(File.ReadAllBytes(path)); }
    static System.Collections.Generic.IEnumerable<Control> Children(Control parent)
    {
        foreach (Control child in parent.Controls)
        {
            yield return child;
            foreach (var descendant in Children(child)) yield return descendant;
        }
    }
    static void Reject(Action action,string code)
    {
        try { action(); throw new Exception("Accepted "+code); }
        catch(Exception error) { if (!error.Message.StartsWith(code+":") && error.Message!=code) throw; }
        Console.WriteLine("PASS refused "+code);
    }

    static void Click(Form form,Button button)
    {
        for(Control parent=button.Parent;parent!=null;parent=parent.Parent)
            if(parent is TabPage)((TabControl)parent.Parent).SelectedTab=(TabPage)parent;
        Application.DoEvents();
        Require(button.Visible && button.Enabled,"Unavailable "+button.Text);
        button.PerformClick();
    }


    const string Owner="11223344556677889900aabbccddeeff";
    static string Body(string reference) { return "body_"+Hash(Encoding.UTF8.GetBytes("AA==|"+reference)).Substring(0,24); }
    static object Group(string document,string id,string role,string reference)
    {
        return new {Id=id,Name=id,Template="bulk",MvpRole=role,CadSourceDocument=document,Configuration="Default",
            Selections=new[]{new {Kind="body",Name=id,Reference=reference,ComponentReference="AA=="}},
            BodyIds=new[]{Body(reference)}};
    }
    static string Prepare(MaterialAssemblyFixture cad,bool halfshaft)
    {
        var layout=new {
            version=3,
            devices=new object[]{
                new {id="upstream",type=halfshaft?"differential":"cvt",component="up",ports=new[]{new {id="left",index=1,direction="output",endpoint="out"}}},
                new {id="downstream",type=halfshaft?"wheel":"reduction",wheel=halfshaft?"FR":null,component="down",ports=new[]{new {id="right",index=1,direction="input",endpoint="in"}}}
            },
            endpoints=new[]{new {id="out",name="Upstream output",component="up"},new {id="in",name="Downstream input",component="down"}},
            shafts=new[]{new {id="section",component="tube",a="in",b="out",representation=halfshaft?"ideal":"fixed_axis"}},
            connections=new object[0]
        };
        return Json.Serialize(new {Version=4,Identity=new {id=Owner,@namespace="datum_11223344"},SourceDocument=cad.Document,
            Components=new[]{Group(cad.Document,"up",halfshaft?"front_diff":"cvt","AQ=="),
                Group(cad.Document,"down",halfshaft?"fr_wheel":"rear_final_drive","Ag=="),Group(cad.Document,"tube","drive_shaft","Aw==")},
            JointWorkspace=new {Mode="authored"},Driveline=layout});
    }
    static void Pump(Func<bool> done)
    {
        var limit=DateTime.UtcNow.AddSeconds(8);
        while(!done())
        {
            if(DateTime.UtcNow>limit)throw new Exception("Control unavailable");
            Application.DoEvents();
            Thread.Sleep(5);
        }
    }
    static void Press(Form form,string kind,string record,string button,MaterialAssemblyFixture cad,params int[] picks)
    {
        cad.PointSelection=picks.Length==0?null:picks;
        var panel=(Control)Field(form,"drivelinePanel");
        if(kind!=null) Call(panel,"FocusGraphItem",kind,record);
        Application.DoEvents();
        Call(form,"QueueShaftSelectionProbe");
        Func<Button> target=()=>panel.Controls.Find(button,true).OfType<Button>().FirstOrDefault();
        try { Pump(()=>target()!=null && target().Enabled); }
        catch { throw new Exception(button+" unavailable. "+string.Join(" | ",Children(panel).Where(c=>c.Visible&&c is Label).Select(c=>c.Text))); }
        Click(form,target());
        Application.DoEvents();
        string status=((Control)Field(form,"status")).Text;
        if(status.StartsWith("Failed"))throw new Exception(button+" "+status);
    }

    static void Validate(DrivelineDatumReceipt receipt,string path,string pin,string action,int count)
    {
        Require(receipt!=null && receipt.Version==1 && receipt.Action==action &&
            receipt.InputProjectSha256==pin && receipt.SavedProjectSha256==Digest(path) &&
            Digest(path+".bak")==pin && receipt.ProjectId==Owner && receipt.AnchorIds.Length==count &&
            receipt.CleanupPending.Length==0,"Receipt "+action);
        var saved=File.ReadAllText(path);
        foreach(var id in receipt.AnchorIds)
            Require(saved.Split(new[]{id},StringSplitOptions.None).Length>=3,"Saved anchor reference "+id);
        foreach(var id in receipt.RemovedAnchorIds)Require(!saved.Contains(id),"Stale point "+id);
    }

    static DrivelineDatumReceipt Client(MaterialAssemblyFixture cad,string path,string action,string record,string group,int[] picks)
    {
        cad.PointSelection=picks;
        return DrivelineDatums.Apply(cad.App,path,Owner,Digest(path),cad.Document,"Default",cad.Stamp,
            record,group,action,CancellationToken.None);
    }
    static ShaftMeasurementEdit Start(MaterialAssemblyFixture cad,string path)
    {
        var edit=ShaftMeasurementEdit.Begin(cad.App,path,Owner,Digest(path),cad.Document,"Default",cad.Stamp,
            "section","tube",CancellationToken.None);
        Require(edit.ProjectPath==path && edit.ProjectId==Owner && edit.InputProjectSha256==Digest(path) &&
            edit.VehicleNamespace=="datum_11223344","Unexpected measurement owner");
        return edit;
    }

    static void SavePair(string folder, MaterialAssemblyFixture cad,string path,string name,string action,string record,params int[] picks)
    {
        var bytes=File.ReadAllBytes(path);
        string pin=Digest(path);
        var backup=File.Exists(path+".bak")?File.ReadAllBytes(path+".bak"):null;
        var group=record=="out"?"up":record=="in"?"down":"tube";
        var measuring=action=="measure";
        var count=measuring?3:action=="clearAxis"?0:1;
        DrivelineDatumReceipt expected;
        if(measuring)
        {
            var edit=Start(cad,path);
            Require(edit.InputEndpoint=="out" && edit.OutputEndpoint=="in","Reversed shaft order");
            foreach(int pick in new[]{5,6,7})
            {
                cad.PointSelection=new[]{pick};
                edit.Capture(edit.Next);
                Require(Digest(path)==pin,"Measurement draft saved early");
            }
            expected=edit.Commit();
            Require(expected.PositionsMetres[1][0]==-.25 && expected.PositionsMetres[2][0]==.25 &&
                expected.Direction.SequenceEqual(new[]{1d,0,0}),"Ordered shaft metres");
        }
        else expected=Client(cad,path,action,record,group,picks);
        Validate(expected,path,pin,action,count);
        var saved=File.ReadAllText(path);
        File.WriteAllBytes(path,bytes);
        if(backup!=null)File.WriteAllBytes(path+".bak",backup);else File.Delete(path+".bak");
        cad.PointSelection=null;
        using(var form=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,New("UI.ExporterSettings",Path.Combine(folder,"settings.xml"))))
        {
            form.Show();Application.DoEvents();
            Call(form,"ShowStage","Driveline");
            var shaft=measuring||name=="CaptureInput"||name=="CaptureOutput"||name=="CaptureReactionAxis";
            if(measuring)
            {
                Press(form,"shaft","section","DrivelineMeasureShaft",cad);
                Press(form,null,null,"DrivelineMeasureShaftPick0",cad,5);
                Press(form,null,null,"DrivelineCancelShaftMeasurement",cad);
                Require(Digest(path)==pin,"Cancellation saved a shaft draft");
                Press(form,"shaft","section","DrivelineMeasureShaft",cad);
                for(int i=0;i<3;i++)Press(form,null,null,"DrivelineMeasureShaftPick"+i,cad,i+5);
                Require(Digest(path)==pin && Children(form).Any(c=>c.Text.Contains("250")&&c.Text.Contains("mm")),"Shaft review millimetres");
                Press(form,null,null,"DrivelineSaveShaftMeasurement",cad);
            }
            else Press(form,shaft?"shaft":"endpoint",shaft?"section":record,"Driveline"+name,cad,picks);
            var actual=(DrivelineDatumReceipt)Get(form,"LastDrivelineDatum");
            Validate(actual,path,pin,action,count);
            string state=File.ReadAllText(path);
            string receipt=Json.Serialize(actual).Replace(actual.SavedProjectSha256,expected.SavedProjectSha256)
                .Replace(actual.GraphSha256,expected.GraphSha256);
            for(int i=0;i<count;i++)
            {
                state=state.Replace(actual.AnchorIds[i],expected.AnchorIds[i]);
                receipt=receipt.Replace(actual.AnchorIds[i],expected.AnchorIds[i]);
            }
            Require(state==saved && receipt==Json.Serialize(expected),"Mismatch in "+name);
            File.WriteAllText(Path.Combine(folder,name+".receipt.json"),Json.Serialize(actual));
            Console.WriteLine("PASS "+name);
        }
    }

    static void Highlight(string folder,MaterialAssemblyFixture cad,string path)
    {
        cad.PointSelection=null;
        var pin=Digest(path);
        var zooms=cad.Zooms;
        var client=ComponentAssignmentApi.Show(cad.App,path,pin,cad.Document,"Default","up","physical",true,CancellationToken.None);
        Require(client.BodyIds.Single()==Body("AQ==") && client.ZoomRequested && cad.Selected.Single()==cad.Bodies[0],"Show client");
        cad.Selected.Clear();cad.Selected.Add(cad.Bodies[2]);
        Reject(()=>ComponentAssignmentApi.Show(cad.App,path,pin,cad.Document+".other","Default","up","physical",true,CancellationToken.None),"wrong_document");
        Require(cad.Selected.Single()==cad.Bodies[2],"Changed selection on refusal");
        using(var form=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,New("UI.ExporterSettings",Path.Combine(folder,"settings.xml"))))
        {
            form.Show();Application.DoEvents();
            Call(form,"ShowStage","Driveline");
            Press(form,"endpoint","out","DrivelineShowCad",cad);
            Require(Json.Serialize(client)==Json.Serialize(Get(form,"LastEndpointInspection")) &&
                cad.Selected.Single()==cad.Bodies[0] && cad.Zooms==zooms+2 && Digest(path)==pin,"Show owner mismatch");
        }
        Console.WriteLine("PASS Show CAD matches component.showAssignment");
    }
    static void RejectEditor(string folder,MaterialAssemblyFixture cad,string path)
    {
        File.WriteAllText(path,Prepare(cad,false));
        cad.PointSelection=null;
        using(var form=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,New("UI.ExporterSettings",Path.Combine(folder,"settings.xml"))))
        {
            form.Show();Application.DoEvents();
            Call(form,"ShowStage","Driveline");
            var panel=(Control)Field(form,"drivelinePanel");
            Call(panel,"FocusGraphItem","shaft","section");
            cad.PointSelection=new[]{0};
            Call(form,"QueueShaftSelectionProbe");
            var input=(Button)panel.Controls.Find("DrivelineCaptureInput",true).Single();
            Pump(()=>input.Enabled);
            string before=Digest(path)+Digest(path+".bak");
            cad.PointSelection=new[]{3};
            input.PerformClick();
            Application.DoEvents();
            Require(Get(form,"LastDrivelineDatum")==null && ((Control)Field(form,"status")).Text.Contains("outside") &&
                before==Digest(path)+Digest(path+".bak"),"Editor accepted a changed body after a successful preview");
            Press(form,"shaft","section","DrivelineMeasureShaft",cad);
            for(int i=0;i<3;i++)Press(form,null,null,"DrivelineMeasureShaftPick"+i,cad,i+5);
            cad.ShiftCap=.05;
            ((Button)panel.Controls.Find("DrivelineSaveShaftMeasurement",true).Single()).PerformClick();
            Application.DoEvents();
            cad.ShiftCap=0;
            Require(Get(form,"LastDrivelineDatum")==null && ((Control)Field(form,"status")).Text.Contains("stale_measurement") &&
                before==Digest(path)+Digest(path+".bak"),"Editor saved a moved cap");
        }
        Console.WriteLine("PASS editor rechecks selected body and changed cap before publication");
    }
    static void RetainedPoints(string folder,MaterialAssemblyFixture cad,string path)
    {
        File.WriteAllText(path,Prepare(cad,false));
        Client(cad,path,"centre","out","up",new[]{0});
        Client(cad,path,"axis","out","up",new[]{1});
        var before=Digest(path)+Digest(path+".bak");
        cad.PointSelection=null;
        using(var form=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,New("UI.ExporterSettings",Path.Combine(folder,"settings.xml"))))
        {
            form.Show();Application.DoEvents();
            Call(form,"ShowStage","Driveline");
            var panel=(Control)Field(form,"drivelinePanel");
            foreach(bool axis in new[]{true,false})
            foreach(string fault in new[]{"moved","missing","coincident","foreign"})
            {
                var action=axis?"axis":"centre";
                var button=axis?"DrivelineCaptureAxis":"DrivelineCaptureCentre";
                var picks=new[]{2};
                cad.PointSelection=picks;
                Call(panel,"FocusGraphItem","endpoint","out");
                Application.DoEvents();
                Call(form,"QueueShaftSelectionProbe");
                Pump(()=>panel.Controls.Find(button,true).OfType<Button>().Any(b=>b.Enabled));
                var target=(Button)panel.Controls.Find(button,true).Single();
                cad.ChangedDatum=axis?0:1;
                cad.ShiftDatum=fault=="coincident"?(axis?.05:-.05):fault=="moved"?.02:0;
                cad.MissingDatum=fault=="missing";
                cad.ForeignDatum=fault=="foreign";
                cad.Stamp++;
                var code=cad.MissingDatum||cad.ForeignDatum?"unresolved_point":"stale_point";
                Reject(()=>Client(cad,path,action,"out","up",picks),code);
                Require(before==Digest(path)+Digest(path+".bak"),"Client wrote with "+fault+" retained point");
                ((Control)Field(form,"status")).Text="";
                target.PerformClick();
                Application.DoEvents();
                var message=((Control)Field(form,"status")).Text;
                Require(Get(form,"LastDrivelineDatum")==null && message.Contains(code) &&
                    before==Digest(path)+Digest(path+".bak") && cad.Writes==0,"Editor accepted "+fault+" "+action+": "+message);
                cad.ChangedDatum=-1;
                cad.MissingDatum=cad.ForeignDatum=false;
                cad.ShiftDatum=0;
                cad.Stamp++;
            }
        }
        Console.WriteLine("PASS editor and client refused moved, missing, coincident and foreign retained centres and axes");
    }

    static void SwitchDuringMeasurement(string folder,MaterialAssemblyFixture cad,string path)
    {
        var fork=Path.Combine(folder,"fork.beamng-project.json");
        var source=Prepare(cad,false);
        File.WriteAllText(path,source);
        File.WriteAllText(fork,source.Replace(Owner,"887766554433221100ffaabbccddeeff").Replace("datum_11223344","datum_88776655"));
        File.WriteAllText(fork+".bak","prior fork");
        Func<string> state=()=>Digest(path)+Digest(path+".bak")+Digest(fork)+Digest(fork+".bak");
        var before=state();
        cad.PointSelection=null;
        using(var form=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,New("UI.ExporterSettings",Path.Combine(folder,"settings.xml"))))
        {
            form.Show();Application.DoEvents();
            Call(form,"ShowStage","Driveline");
            var panel=(Control)Field(form,"drivelinePanel");
            Press(form,"shaft","section","DrivelineMeasureShaft",cad);
            for(int i=0;i<3;i++)Press(form,null,null,"DrivelineMeasureShaftPick"+i,cad,i+5);
            var original=(ShaftMeasurementEdit)Field(form,"shaftEdit");
            var client=Start(cad,path);
            Require(client.ProjectPath==original.ProjectPath && client.ProjectId==original.ProjectId &&
                client.VehicleNamespace==original.VehicleNamespace && client.InputProjectSha256==original.InputProjectSha256,
                "Different measurement owner in editor and client");
            client.Cancel();
            var second=Get(SavedProjectOpening.Open(fork),"Project");
            Call(form,"SwitchProject",second);
            Call(panel,"FocusGraphItem","shaft","section");
            Application.DoEvents();
            Require(original.Next=="closed" && Field(form,"shaftEdit")==null &&
                Field(panel,"shaftPicks")==null && Field(panel,"measuringShaft")==null &&
                panel.Controls.Find("DrivelineSaveShaftMeasurement",true).Length==0,"Fork inherited a measurement");
            Reject(()=>original.Commit(),"expired_measurement");
            try { Call(form,"MeasureDrivelineShaft","section",3);throw new Exception("Accepted a stale editor commit"); }
            catch(TargetInvocationException error) { Require(error.InnerException.Message.StartsWith("stale_project:"),error.ToString()); }
            Require(ReferenceEquals(Field(form,"project"),second)&&before==state()&&cad.Writes==0,"Switch wrote a project or changed the active fork");
            Call(form,"SwitchProject",Get(SavedProjectOpening.Open(path),"Project"));
        }
        Console.WriteLine("PASS same-assembly fork clears shaft picks and rejects the original commit without writing either project");
    }
    static void Failures(MaterialAssemblyFixture cad,string path)
    {
        var preparation=Prepare(cad,false);
        File.WriteAllText(path,preparation);
        Func<string> state=()=>Digest(path)+Digest(path+".bak");
        string before=state();
        Reject(()=>DrivelineDatums.Apply(cad.App,path,Owner,Digest(path),cad.Document,"Default",cad.Stamp,
            "out","up","centre",CancellationToken.None,2),"unsupported_version");
        Reject(()=>DrivelineDatums.Apply(cad.App,path,Owner,Digest(path),cad.Document,"Default",cad.Stamp+1,
            "out","up","centre",CancellationToken.None),"stale_document");
        Reject(()=>Client(cad,path,"axis","out","up",new[]{1}),"missing_centre");
        Reject(()=>Client(cad,path,"midpoint","out","up",new[]{0}),"wrong_selection");
        Reject(()=>Client(cad,path,"centre","out","down",new[]{0}),"wrong_port");
        Reject(()=>Client(cad,path,"centre","out","up",new[]{3}),"Selected mounting geometry belongs to a body outside this component's assignment.");
        var edit=Start(cad,path);
        Reject(()=>edit.Capture("input"),"wrong_step");
        cad.PointSelection=new[]{5};
        var preview=edit.Preview("axis");
        Require(edit.Next=="axis" && edit.PositionsMetres.Length==0,"preview advanced the draft");
        Require(edit.Capture("axis").SequenceEqual(preview),"preview differed from capture");
        cad.PointSelection=new[]{8};
        Reject(()=>edit.Capture("input"),"The cap centre must lie on the shaft cylinder axis and its face must be normal to the axis.");
        cad.PointSelection=new[]{6};
        edit.Capture("input");
        Reject(()=>edit.Capture("output"),"Pick distinct input and output caps at least 1 mm apart along the shaft axis.");
        cad.PointSelection=new[]{7};
        edit.Capture("output");
        cad.ShiftCap=.04;
        Reject(()=>edit.Commit(),"stale_measurement");
        cad.ShiftCap=0;
        Reject(()=>edit.Commit(),"expired_measurement");
        var other=Start(cad,path);
        cad.Configuration="Other";
        Reject(()=>other.Capture("axis"),"wrong_configuration");
        cad.Configuration="Default";
        other.Cancel();
        Reject(()=>other.Capture("axis"),"expired_measurement");
        Require(before==state(),"Changed project on failed capture");
        var model=Json.Deserialize<Dictionary<string,object>>(preparation);
        var graph=(Dictionary<string,object>)model["Driveline"];
        var section=((System.Collections.IList)graph["shafts"])[0];
        graph["shafts"]=new object[]{section,new {id="other",component="tube",a="out",b="in",representation="fixed_axis"}};
        File.WriteAllText(path,Json.Serialize(model));
        before=state();
        Reject(()=>Start(cad,path),"ambiguous_shaft");
        Require(before==state(),"Ambiguous shaft edit wrote files");
        File.WriteAllText(path,preparation);
        other=Start(cad,path);
        Client(cad,path,"centre","out","up",new[]{0});
        before=state();
        Reject(()=>other.Capture("axis"),"stale_project");
        Reject(()=>Client(cad,path,"axis","out","up",new[]{0}),"invalid_axis");
        bool blocked=false;
        using(var locked=File.OpenRead(path))
            try {Client(cad,path,"axis","out","up",new[]{1});}
            catch(IOException){blocked=true;}
        Require(blocked && before==state(),"Locked file or stale measurement changed project and backup");
        Client(cad,path,"axis","out","up",new[]{1});
        before=state();
        Reject(()=>Client(cad,path,"centre","out","up",new[]{1}),"invalid_axis");
        Require(before==state(),"Replacement centre coincides with axis");
        File.WriteAllText(path,Prepare(cad,true));
        before=state();
        Reject(()=>Client(cad,path,"centre","in","down",new[]{3}),"wrong_port");
        Reject(()=>Client(cad,path,"clearAxis","out","up",new int[0]),"required_axis");
        Require(before==state() && cad.Writes==0,"Refusal wrote to CAD or project");
        Console.WriteLine("PASS failed captures and locked save preserve project and backup");
    }

    public static void Run(string folder)
    {
        using(var host=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            File.WriteAllText(cad.Document,"fixture");
            var path=cad.Document+".beamng-project.json";
            File.WriteAllText(path,Prepare(cad,false));
            Highlight(folder,cad,path);
            SavePair(folder,cad,path,"CaptureInput","centre","out",0);
            SavePair(folder,cad,path,"CaptureOutput","centre","in",3);
            SavePair(folder,cad,path,"CaptureMidpoint","midpoint","out",0,1);
            SavePair(folder,cad,path,"CaptureAxis","axis","out",1);
            SavePair(folder,cad,path,"CaptureCentre","centre","out",2);
            SavePair(folder,cad,path,"ClearAxis","clearAxis","out");
            SavePair(folder,cad,path,"MeasureShaft","measure","section");
            File.WriteAllText(path,Prepare(cad,true));
            Client(cad,path,"centre","out","up",new[]{0});
            SavePair(folder,cad,path,"CaptureReactionAxis","axis","out",1);
            RejectEditor(folder,cad,path);
            RetainedPoints(folder,cad,path);
            SwitchDuringMeasurement(folder,cad,path);
            Failures(cad,path);
        }
    }
}
