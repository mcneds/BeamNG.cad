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

public static class JointDecisionCheck
{
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(JointBindings).Assembly.GetType("BeamNG.Cad."+name,true); }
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
    static string Body(string reference,string occurrence="AA==") { return "body_"+Hash(Encoding.UTF8.GetBytes(occurrence+"|"+reference)).Substring(0,24); }
    static object Group(string document,string id,string role,string reference,string occurrence="AA==")
    {
        return new {Id=id,Name=id,Template="bulk",MvpRole=role,CadSourceDocument=document,Configuration="Default",
            Selections=new[]{new {Kind="body",Name=id,Reference=reference,ComponentReference=occurrence}},
            BodyIds=new[]{Body(reference,occurrence)}};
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
    const string Target="FL.shock_top";

    static string Prepare(MaterialAssemblyFixture cad,string mode)
    {
        var path=cad.Document+".beamng-project.json";
        cad.GroundedHighlight=mode=="ground";
        bool nested=mode=="nested";
        var members=new List<object>();
        if(mode=="member" || mode=="unrecorded" || mode=="duplicateMember")
            members.Add(new {Id="housing",ComponentId="left",ComponentReference="AA==",BodyIds=new[]{Body("AQ==")}});
        if(mode=="duplicateMember")
            members.Add(new {Id="carrier",ComponentId="left",ComponentReference="AA==",BodyIds=new[]{Body("AQ==")}});
        var entities=new List<object>();
        for(int slot=0;slot<2;slot++)
        {
            var mapped=New("Preparation.NativeMateEntity");
            // Two placements of the same local datum have different root references.
            var method=TypeOf("Preparation.NativeMateScanner").GetMethod("CaptureSelection",BindingFlags.NonPublic|BindingFlags.Static);
            var geometry=cad.Datums[slot*3];
            method.Invoke(null,new object[]{mapped,cad.App.ActiveDoc,nested?cad.Placement(geometry):null,
                slot==0 && cad.GroundedHighlight?null:cad.Occurrences[slot],nested?cad.Datums[2]:geometry});
            Require((string)Field(mapped,"RootReference")== (slot==0?"CQ==":"DA=="),"occurrence mapping");
            entities.Add(new { ComponentId=slot==0 || mode=="mispaired"?"left":"right",
                Reference=nested?"Cw==":(slot==0?"CQ==":"DA=="),
                RootReference=mode=="oldScan"?null:Field(mapped,"RootReference"),
                SelectionComponentReference=Field(mapped,"SelectionComponentReference"),
                ComponentReference=slot==0 || mode=="ambiguous"?"AA==":"BQ==",
                MemberId=slot==0 && mode=="member"?"housing":null });
        }
        var mates=new List<object>{new {Id="pin",Name="Pin",PositioningOnly=mode=="ignored",
            Type=mode=="wrongAngle"?"CONCENTRIC":"HINGE",LockRotation=mode=="wrongAngle",Entities=entities}};
        var ids=new List<string>{"pin"};
        if(mode!="missingLimit")
        {
            mates.Add(new {Id="stop",Name="Stop",Type=mode=="wrongDistance"?"LIMITDISTANCE":"LIMITANGLE",
                HasLimits=mode!="flag",Minimum=-.5,Maximum=mode=="mismatch"?.5:.75,Entities=entities});
            ids.Add("stop");
        }
        if(mode=="extra" || mode=="unlisted")
        {
            mates.Add(new {Id="extra",Name="Extra",Type="LIMITANGLE",HasLimits=true,Minimum=-.5,Maximum=.75,Entities=entities});
            if(mode=="extra")ids.Add("extra");
        }
        File.WriteAllText(path,Json.Serialize(new {
            Version=4, SourceDocument=cad.Document, Identity=new {id=Owner,@namespace="joint_11223344"},
            Components=new[]{Group(cad.Document,"left","fl_spring_damper","AQ=="),
                Group(cad.Document,"right","fr_spring_damper","Ag==",mode=="ambiguous"?"AA==":"BQ==")},
            Anchors=new[]{new {Id="mount",Name="Shock",ComponentId="left",ComponentReference="AA==",Position=new[]{.01,0,0},
                Offset=new[]{0,0,0},Kind="point",References=new[]{"CQ=="},Status="resolved",BodyReferences=new[]{"AQ=="}}},
            Connections=mode=="shared"?new[]{new {Id="shared",AnchorA="mount",AnchorB="another"}}:null,
            JointWorkspace=new {
                Mode="authored", ScanStamp=mode=="stale"?11:12,ScanConfiguration="Default",
                ScanDocument=cad.Document,ScanHash="managed",
                Parameters=new[]{new {Key="rack_half_travel_m",Value=.04},new {Key="previous",Value=4.0}},
                Bindings=new[]{new {ComponentId="left",Request=Target,AnchorId="mount",Status="resolved",Point="anchor"}},
                Members=members,Mates=mates,
                Joints=new[]{new {Id="pivot",Name="Fixture pivot",Parent="left",Child="right",Status=mode=="member"?"needs_repair":"review",
                    ParentMember=mode=="member"?"housing":"left",ChildMember="right",
                    HasLimits=mode!="omitted",Minimum=-.5,Maximum=mode=="limits"?-.5:.75,
                    Kind=mode=="wrongAngle"?"prismatic":"revolute",Source="mates",SourceHash="source",MateIds=ids,
                    Center=new[]{.02,.05,.1},Axis=new[]{0,mode=="zero"?0:1,0}}}
            }
        }));
        File.WriteAllText(path+".bak","previous");
        return path;
    }

    static object Client(MaterialAssemblyFixture cad,SavedProjectOpening source,string mode)
    {
        var token=CancellationToken.None;
        if(mode=="parameters")
            return JointBindings.SetParameters(source,new Dictionary<string,double>{{"shaft.left.plunge_m",.015}},token);
        if(mode=="capture"||mode=="shared")
            return JointBindings.CapturePoint(cad.App,source,cad.Document,"Default",12,Target,"left",token);
        return JointBindings.Approve(cad.App,source,cad.Document,"Default",12,"pivot",token);
    }

    static void Parameters(Form editor)
    {
        bool seen=false;
        using(var timer=new System.Windows.Forms.Timer{Interval=25})
        {
            timer.Tick+=(s,e)=>{
                var window=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.GetType().Name=="JointParametersPanel");
                if(window==null)return;
                timer.Stop();
                var grid=(DataGridView)Field(window,"grid");
                grid.Rows.Clear();
                grid.Rows.Add("shaft.left.plunge_m","0.015");
                seen=true;
                Children(window).OfType<Button>().Single(b=>b.Text=="Save parameters").PerformClick();
            };
            timer.Start();
            Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text=="Physical parameters"));
            Pump(()=>Field(editor,"cancel")==null);
        }
        Require(seen,"parameter editor did not open");
    }

    static void Compare(MaterialAssemblyFixture cad,string folder,string mode)
    {
        var path=Prepare(cad,mode);
        cad.PointSelection=new[]{0,1};
        var original=File.ReadAllBytes(path);
        var source=SavedProjectOpening.Open(path);
        var expected=Client(cad,source,mode);
        var saved=File.ReadAllBytes(path);
        if(mode=="capture")
        {
            var receipt=(JointBindingReceipt)expected;
            Require(receipt.Changes.Single().Current.AnchorId=="mount" &&
                receipt.Changes.Single().ResolvedPointMetres.SequenceEqual(new[]{.05,0,0}),"midpoint or retained ID mismatch");
        }
        else
        {
            var receipt=(JointDecisionReceipt)expected;
            if(mode=="approve"||mode=="member")Require(receipt.Status=="approved" &&
                receipt.PreviousStatus==(mode=="member"?"needs_repair":"review") &&
                receipt.ParentMember==(mode=="member"?"housing":"left") && receipt.ChildMember=="right" &&
                receipt.Kind=="revolute" && receipt.MinimumSI==-.5 && receipt.MaximumSI==.75 &&
                receipt.CenterMetres.SequenceEqual(new[]{.02,.05,.1}) && receipt.MateIds.SequenceEqual(new[]{"pin","stop"}),"approval metadata");
            else Require(receipt.ParametersSI.Count==2 && receipt.ParametersSI["rack_half_travel_m"]==.04 &&
                receipt.ParametersSI["shaft.left.plunge_m"]==.015,"accepted SI parameters");
        }
        Require(original.SequenceEqual(File.ReadAllBytes(path+".bak")),"client backup");
        File.WriteAllBytes(path,original);
        File.WriteAllText(path+".bak","previous");
        var preferences=New("UI.ExporterSettings",Path.Combine(folder,mode+".xml"));
        using(var editor=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,preferences))
        {
            editor.Show();Application.DoEvents();
            Call(editor,"ShowStage","Joints");
            if(mode=="parameters")Parameters(editor);
            else
            {
                var panel=(Control)Field(editor,"jointsPanel");
                var list=(ListBox)panel.Controls.Find("JointRequests",true).Single();
                list.SelectedItem=list.Items.Cast<object>().Single(r=>Equals(Field(r,"Id"),mode=="capture"?Target:"pivot"));
                Application.DoEvents();
                Click(editor,(Button)Field(panel,mode=="capture"?"captureAction":"approveAction"));
                Pump(()=>Field(editor,"cancel")==null);
            }
            var actual=Get(editor,mode=="capture"?"LastJointBinding":"LastJointDecision");
            Require(actual!=null,((Control)Field(editor,"status")).Text);
            Require(Json.Serialize(actual)==Json.Serialize(expected) && saved.SequenceEqual(File.ReadAllBytes(path)) &&
                original.SequenceEqual(File.ReadAllBytes(path+".bak")),"mismatched "+mode+" bytes or receipt");
            File.WriteAllText(Path.Combine(folder,mode+".receipt.json"),Json.Serialize(actual));
        }
        Console.WriteLine("PASS "+mode+" production and public client, input, saved project and backup");
    }

    static void RefuseApproval(MaterialAssemblyFixture cad,string folder,string mode,string code)
    {
        var path=Prepare(cad,mode);
        var pin=Digest(path)+Digest(path+".bak");
        Reject(()=>Client(cad,SavedProjectOpening.Open(path),mode),code);
        Require(pin==Digest(path)+Digest(path+".bak"),"client refusal changed "+mode);
        using(var editor=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,New("UI.ExporterSettings",Path.Combine(folder,mode+".xml"))))
        {
            editor.Show();Application.DoEvents();
            Call(editor,"ShowStage","Joints");
            var panel=(Control)Field(editor,"jointsPanel");
            var list=(ListBox)panel.Controls.Find("JointRequests",true).Single();
            list.SelectedItem=list.Items.Cast<object>().Single(r=>Equals(Field(r,"Id"),"pivot"));
            Application.DoEvents();
            Click(editor,(Button)Field(panel,"approveAction"));
            Pump(()=>Field(editor,"cancel")==null);
            var message=((Control)Field(editor,"status")).Text;
            Require(Get(editor,"LastJointDecision")==null && message.Contains(code),mode+" editor: "+message);
        }
        Require(pin==Digest(path)+Digest(path+".bak"),"editor refusal changed "+mode);
        Console.WriteLine("PASS editor and client refused "+mode);
    }

    static void Selection(MaterialAssemblyFixture cad,string folder,string entry,string name)
    {
        var path=Prepare(cad,name);
        cad.PointSelection=null;
        cad.Selected.Clear();
        cad.Highlighted.Clear();
        var before=Digest(path)+Digest(path+".bak");
        var source=SavedProjectOpening.Open(path);
        var zoom=cad.Zooms;
        var expected=JointBindings.Show(cad.App,source,cad.Document,"Default",12,entry,CancellationToken.None);
        if(entry=="pivot")Require(expected.SelectedCount==2 && cad.Highlighted.SequenceEqual(new[]{cad.Datums[0],cad.Datums[3]}),"mate references");
        else if(entry==Target)Require(expected.AnchorId=="mount" && cad.Highlighted.Single()==cad.Datums[0],"mount selection");
        else Require(expected.Assignment.ComponentId=="left" && cad.Selected.Single()==cad.Bodies[0],"panel selection");
        var geometry=cad.Highlighted.ToArray();
        var physical=cad.Selected.ToArray();
        cad.Highlighted.Clear();
        cad.Selected.Clear();
        var preferences=New("UI.ExporterSettings",Path.Combine(folder,name+".xml"));
        using(var editor=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,preferences))
        {
            editor.Show();Application.DoEvents();
            Call(editor,"ShowStage","Joints");
            var panel=(Control)Field(editor,"jointsPanel");
            var list=(ListBox)panel.Controls.Find("JointRequests",true).Single();
            list.SelectedItem=list.Items.Cast<object>().Single(r=>Equals(Field(r,"Id"),entry));
            Application.DoEvents();
            Click(editor,(Button)Field(panel,"highlightAction"));
            Pump(()=>Field(editor,"cancel")==null);
            var actual=Get(editor,"LastJointSelection");
            Require(actual!=null,((Control)Field(editor,"status")).Text);
            Require(Json.Serialize(actual)==Json.Serialize(expected) && cad.Zooms==zoom+2 &&
                cad.Highlighted.SequenceEqual(geometry) && cad.Selected.SequenceEqual(physical),"highlight mismatch");
            File.WriteAllText(Path.Combine(folder,name+".receipt.json"),Json.Serialize(actual));
        }
        cad.Selected.Clear();
        cad.Highlighted.Clear();
        cad.Selected.Add(cad.Bodies[1]);cad.SelectionMark=37;
        if(entry=="pivot")
        {
            cad.RejectSecondHighlight=true;
            Reject(()=>JointBindings.Show(cad.App,source,cad.Document,"Default",12,entry,CancellationToken.None),"selection_failed");
            cad.RejectSecondHighlight=false;
            Require(cad.SelectionMark==37 && cad.Selected.Single()==cad.Bodies[1] && cad.Highlighted.Count==0,"partial selection");
            cad.WrongHighlightOwner=true;
            Reject(()=>JointBindings.Show(cad.App,source,cad.Document,"Default",12,entry,CancellationToken.None),"wrong_owner");
            cad.WrongHighlightOwner=false;
            Require(cad.SelectionMark==37 && cad.Selected.Single()==cad.Bodies[1] && cad.Highlighted.Count==0,"wrong occurrence");
        }
        Require(cad.Zooms==zoom+2 && before==Digest(path)+Digest(path+".bak"),"selection changed files or zoom");
        Console.WriteLine("PASS public and editor "+entry+" CAD selection");
    }

    public static void Run(string folder)
    {
        using(var host=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            File.WriteAllText(cad.Document,"Managed assembly");
            foreach(var mode in new[]{"approve","capture","parameters","member"})Compare(cad,folder,mode);
            foreach(var code in new[]{"ignored","stale","zero","shared","limits","mispaired","ambiguous"})
            {
                var path=Prepare(cad,code);
                var review=SavedProjectOpening.Open(path);
                var before=Digest(path)+Digest(path+".bak");
                Reject(()=>Client(cad,review,code),(code=="mispaired"||code=="ambiguous")?"wrong_owner":code=="limits"?"invalid_limits":code=="ignored"?"inactive_mate":code=="stale"?"stale_scan":code=="zero"?"invalid_geometry":"shared_datum");
                Require(before==Digest(path)+Digest(path+".bak"),"refusal changed "+code);
            }
            foreach(var mode in new[]{"wrongDistance","wrongAngle","missingLimit","extra","unlisted","mismatch","omitted","flag"})
                RefuseApproval(cad,folder,mode,"invalid_limits");
            foreach(var mode in new[]{"unrecorded","duplicateMember"})
                RefuseApproval(cad,folder,mode,"wrong_owner");
            var oldScan=SavedProjectOpening.Open(Prepare(cad,"oldScan"));
            Reject(()=>JointBindings.Show(cad.App,oldScan,cad.Document,"Default",12,"pivot",CancellationToken.None),"missing_geometry");
            Selection(cad,folder,"pivot","mate");
            Selection(cad,folder,"pivot","nested");
            Selection(cad,folder,"pivot","ground");
            Selection(cad,folder,Target,"anchor");
            Selection(cad,folder,"panel:left","panel");
            cad.PointSelection=new[]{0,1};
            var file=Prepare(cad,"valid");
            var current=SavedProjectOpening.Open(file);
            var pin=Digest(file)+Digest(file+".bak");
            var token=CancellationToken.None;
            Reject(()=>JointBindings.Approve(cad.App,current,cad.Document,"Default",12,"pivot",token,2),"invalid_review");
            Reject(()=>JointBindings.Approve(cad.App,current,cad.Document,"Default",14,"pivot",token),"stale_document");
            Reject(()=>JointBindings.Approve(cad.App,current,cad.Document,"Default",12,"missing",token),"invalid_joint");
            Reject(()=>JointBindings.Approve(cad.App,current,cad.Document,"Other",12,"pivot",token),"wrong_configuration");
            Reject(()=>JointBindings.CapturePoint(cad.App,current,cad.Document+"x","Default",12,Target,"left",token),"wrong_document");
            Reject(()=>JointBindings.CapturePoint(cad.App,current,cad.Document,"Default",12,Target,"right",token),"wrong_owner");
            Reject(()=>JointBindings.SetParameters(current,new Dictionary<string,double>{{"rack_speed_m_s",.1}},token),"rack_parameter");
            Reject(()=>JointBindings.SetParameters(current,new Dictionary<string,double>{{"k",double.NaN}},token),"invalid_parameter");
            var cancelled=new CancellationToken(true);
            foreach(var request in new Action[]{
                ()=>JointBindings.Approve(cad.App,current,cad.Document,"Default",12,"pivot",cancelled),
                ()=>JointBindings.CapturePoint(cad.App,current,cad.Document,"Default",12,Target,"left",cancelled),
                ()=>JointBindings.SetParameters(current,new Dictionary<string,double>(),cancelled),
                ()=>JointBindings.Show(cad.App,current,cad.Document,"Default",12,"pivot",cancelled)})
            {
                try { request(); throw new Exception("accepted cancelled joint request"); }
                catch(OperationCanceledException) { Require(pin==Digest(file)+Digest(file+".bak"),"cancelled joint request wrote files"); }
            }
            Console.WriteLine("PASS cancelled approval, capture, parameters and highlight");
            using(var held=File.OpenRead(file+".bak"))
            {
                try { Client(cad,current,"capture"); throw new Exception("accepted file lock"); }
                catch(IOException) { Console.WriteLine("PASS locked backup"); }
            }
            Require(pin==Digest(file)+Digest(file+".bak"),"changed state on refusal");
            File.AppendAllText(file," ");
            pin=Digest(file)+Digest(file+".bak");
            foreach(var mode in new[]{"approve","capture","parameters"})
                Reject(()=>Client(cad,current,mode),"stale_project");
            Require(pin==Digest(file)+Digest(file+".bak"),"stale request changed project or backup");
        }
    }
}
