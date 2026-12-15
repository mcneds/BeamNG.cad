using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using Row = System.Collections.Generic.Dictionary<string,object>;

public static class MovingMemberCheck
{
    const string Owner = "11223344556677889900aabbccddeeff";
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(MovingMembers).Assembly.GetType("BeamNG.Cad."+name,true); }
    static object New(string name, params object[] args) { return Activator.CreateInstance(TypeOf(name),Flags,null,args,null); }
    static object Field(object owner,string key) { return owner.GetType().GetField(key,Flags).GetValue(owner); }
    static object Get(object owner,string key) { return owner.GetType().GetProperty(key,Flags).GetValue(owner,null); }
    static object Call(object owner,string key,params object[] args) { return owner.GetType().GetMethod(key,Flags).Invoke(owner,args); }
    static void Require(bool ok,string message) { if (!ok) throw new Exception(message); }
    static void Pump(Func<bool> done)
    {
        var deadline = DateTime.UtcNow.AddSeconds(20);
        while (!done())
        {
            if (DateTime.UtcNow > deadline) throw new Exception("Moving member operation timed out");
            Application.DoEvents();
            Thread.Sleep(5);
        }
    }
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
    static string BodyId(string body) { return "body_"+Hash(Encoding.UTF8.GetBytes("AA==|"+body)).Substring(0,24); }
    static object Pick(string reference)
    {
        return new {Kind="body",Name="Component-1",Reference=reference,ComponentReference="AA=="};
    }

    static void Reject(Action action,string code)
    {
        try { action(); throw new Exception("Accepted "+code); }
        catch(Exception error) { if (!error.Message.StartsWith(code+":")) throw; }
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

    static string Prepare(MaterialAssemblyFixture cad,bool rack)
    {
        File.WriteAllText(cad.Document,"Managed moving pieces");
        var path=cad.Document+".beamng-project.json";
        var kind=rack?"rack":"shaft";
        var role=rack?"steering_rack":"fl_spring_damper";
        var bodies=new[]{"AQ==","Ag==","Aw=="};
        File.WriteAllText(path,Json.Serialize(new {
            Version=4,Identity=new {id=Owner,@namespace="moving_11223344"},SourceDocument=cad.Document,
            Components=new[]{new {Id="assembly",Name="Assembly",Template="bulk",MvpRole=role,MassPolicy="cad",
                Configuration="Default",CadSourceDocument=cad.Document,Selections=bodies.Select(Pick).ToArray(),
                BodyIds=bodies.Select(BodyId).ToArray()}},
            JointWorkspace=new {ScanHash="existing",Mode=rack?"authored":"legacy",Members=new object[]{
                new {Id="case",Name="Housing",Kind="housing",ComponentId="assembly",BodyIds=bodies.Take(2).Select(BodyId).ToArray(),
                    Selections=bodies.Take(2).Select(Pick).ToArray(),PlacementFixed=true},
                new {Id="sliding",Name="Moving",Kind=kind,ComponentId="assembly",BodyIds=new[]{BodyId("Aw==")},
                    Selections=new[]{Pick("Aw==")},PlacementFixed=false}
            },Joints=new[]{new {Id="axis",Name="Axis",Parent="assembly",Child="frame",Status="approved",Kind="prismatic",
                ParentMember="sliding",AnchorIds=new string[0],MateIds=new string[0],Center=new[]{0.1,0.2,0.3},Axis=new[]{0,1,0}}},
              Bindings=new[]{
                new {Request="support",ComponentId="assembly",JointId="axis",Point="center",Status="resolved"},
                new {Request="opposite",ComponentId="frame",JointId="axis",Point="center",Status="resolved"},
                new {Request="unrelated",ComponentId="frame",JointId="",Point="center",Status="resolved"}}}
        }));
        return path;
    }

    static void VerifySaved(string path,MovingMemberReceipt saved)
    {
        var data=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(path));
        var ws=(System.Collections.Generic.Dictionary<string,object>)data["JointWorkspace"];
        var rows=((System.Collections.IEnumerable)ws["Members"]).Cast<System.Collections.Generic.Dictionary<string,object>>();
        var moving=rows.Single(row=>(string)row["Id"]=="sliding");
        var ids=((System.Collections.IEnumerable)moving["BodyIds"]).Cast<string>();
        Require(ids.OrderBy(x=>x).SequenceEqual(new[]{BodyId("Ag=="),BodyId("Aw==")}.OrderBy(x=>x)) &&
            !(bool)moving["PlacementFixed"] && rows.Count()==2 && Json.Serialize(rows.Single(row=>(string)row["Id"]=="case")["BodyIds"])==
            Json.Serialize(new[]{BodyId("AQ==")}),"Reopened group members");
        Require(ws["ScanHash"]==null && Json.Serialize(ws["Joints"]).Contains("needs_repair") &&
            Json.Serialize(ws["Bindings"]).Contains("needs_repair") && saved.ScanInvalidated && saved.MembershipChanged &&
            saved.JointIdsForRepair.Single()=="axis" && saved.BindingsForRepair.SequenceEqual(new[]{"opposite","support"}) &&
            saved.Bodies.Single(b=>b.BodyId==BodyId("Ag==")).MemberId=="sliding","Missing repair markers");
        var bindings=((System.Collections.IEnumerable)ws["Bindings"]).Cast<Row>().ToDictionary(b=>(string)b["Request"],b=>(string)b["Status"]);
        Require(bindings["opposite"]=="needs_repair" && bindings["support"]=="needs_repair" &&
            bindings["unrelated"]=="resolved","Wrong opposite-endpoint repair");
        Require(Digest(path)==saved.SavedSha256 && Digest(path+".bak")==saved.InputSha256,"Revisions");
    }

    static MovingMemberReview Inspect(MaterialAssemblyFixture cad,string path)
    {
        return MovingMembers.Inspect(cad.App,path,Owner,Digest(path),cad.Document,"Default",cad.Stamp,"assembly",CancellationToken.None);
    }

    static void Compare(MaterialAssemblyFixture cad,string folder,string route)
    {
        string path=Prepare(cad,route=="rack");
        string kind=route=="rack"?"rack":"shaft";
        var original=File.ReadAllBytes(path);
        var pin=Digest(path);
        var review=Inspect(cad,path);
        var draft=review.Bodies.ToDictionary(row=>row.BodyId,row=>row.Kind);
        Require(draft.Count==3 && draft[BodyId("Ag==")]=="housing" && review.Choices.Contains(kind),"Initial review");
        var selected=new[]{BodyId("Ag==")};
        var change=MovingMembers.Assign(review,draft,selected,kind);
        Require(draft[BodyId("Ag==")]=="housing" && change.Bodies.Single(b=>b.BodyId==selected[0]).Kind==kind,"Draft mutated");
        var highlight=MovingMembers.Show(review,selected,true);
        Require(cad.Zooms==1 && ReferenceEquals(cad.Selected.Single(),cad.Bodies[1]) && Digest(path)==pin,"Client CAD zoom");
        var saved=MovingMembers.Save(review,change.Bodies.ToDictionary(b=>b.BodyId,b=>b.Kind));
        VerifySaved(path,saved);
        Reject(()=>MovingMembers.Save(review,draft),"stale_project");
        File.WriteAllBytes(path,original);
        cad.Selected.Clear();
        var preferences=New("UI.ExporterSettings",Path.Combine(folder,route+".xml"));
        using(var editor=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,preferences))
        {
            editor.Show();
            Application.DoEvents();
            Call(editor,"ShowStage","Components");
            Call(editor,"FocusComponent","assembly");
            if(route!="component")
            {
                Call(editor,"ShowStage","Joints");
                Call(editor,"SelectSuspensionSetup","assembly");
            }
            Application.DoEvents();
            var caption=route=="component"?"Moving pieces / split for mates":route=="rack"?"Classify steering rack parts":"Set up coilover parts and springs";
            Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text==caption));
            Pump(()=>Field(editor,"cancel")==null);
            var dialog=editor.OwnedForms.SingleOrDefault(f=>f.GetType().Name=="MovingMembersPanel");
            Require(dialog!=null,"Did not open "+route+": "+((Control)Field(editor,"status")).Text);
            using(dialog)
            {
                Application.DoEvents();
                Require(Json.Serialize(Get(dialog,"LastMemberReview"))==Json.Serialize(review),"Inspection differs");
                var grid=(DataGridView)dialog.Controls.Find("MovingBodyRows",true).Single();
                grid.CurrentCell=grid.Rows[1].Cells[0];
                grid.ClearSelection();
                grid.Rows[1].Selected=true;
                Application.DoEvents();
                Click(dialog,Children(dialog).OfType<Button>().Single(b=>b.Text=="Zoom to selected bodies"));
                Require(cad.Zooms==2 && ReferenceEquals(cad.Selected.Single(),cad.Bodies[1]) &&
                    Json.Serialize(Get(dialog,"LastMemberHighlight"))==Json.Serialize(highlight),"Different CAD zoom");
                ((ComboBox)dialog.Controls.Find("MovingPieceChoice",true).Single()).SelectedItem=kind;
                Click(dialog,(Button)dialog.Controls.Find("AssignPhysicalMovingPieces",true).Single());
                Require(Json.Serialize(Get(dialog,"LastMemberAssignment"))==Json.Serialize(change) &&
                    (string)grid.Rows[1].Cells[1].Value==kind && Digest(path)==pin,"Draft differs or wrote project");
                Click(dialog,Children(dialog).OfType<Button>().Single(b=>b.Text=="Save classifications"));
                var actual=(MovingMemberReceipt)Get(dialog,"LastMemberSave");
                Require(Json.Serialize(actual)==Json.Serialize(saved),"Saved receipt differs");
                VerifySaved(path,actual);
                File.WriteAllText(Path.Combine(folder,route+".receipt.json"),Json.Serialize(new {review,change,highlight,saved}));
            }
        }
        Require(cad.Writes==0,"Changed CAD material");
        cad.Zooms=0;
        Console.WriteLine("PASS "+route+" review, highlight, draft, save and invalidation");
    }

    static void Refusals(MaterialAssemblyFixture cad)
    {
        string path=Prepare(cad,false);
        var original=File.ReadAllBytes(path);
        var pin=Digest(path);
        var backup=Digest(path+".bak");
        var review=Inspect(cad,path);
        var draft=review.Bodies.ToDictionary(b=>b.BodyId,b=>b.Kind);
        var one=new[]{review.Bodies[0].BodyId};
        Reject(()=>MovingMembers.Assign(review,draft,one,"slider"),"unknown_kind");
        Reject(()=>MovingMembers.Assign(review,draft,new[]{"other"},"shaft"),"wrong_body");
        Reject(()=>MovingMembers.Assign(review,draft,one,"shaft",2),"unsupported_version");
        Reject(()=>MovingMembers.Show(review,new[]{one[0],one[0]},true),"wrong_body");
        Reject(()=>MovingMembers.Save(review,new System.Collections.Generic.Dictionary<string,string>()),"incomplete_draft");
        Reject(()=>MovingMembers.Inspect(cad.App,path,"other",pin,cad.Document,"Default",12,"assembly",CancellationToken.None),"wrong_project");
        Reject(()=>MovingMembers.Inspect(cad.App,path,Owner,pin,cad.Document,"Default",12,"other",CancellationToken.None),"wrong_owner");
        cad.Configuration="Other";
        Reject(()=>MovingMembers.Save(review,draft),"wrong_configuration");
        cad.Configuration="Default";
        cad.Stamp++;
        Reject(()=>MovingMembers.Save(review,draft),"stale_document");
        cad.Stamp--;
        cad.Selected.Clear();
        cad.Selected.Add(cad.Bodies[2]);
        cad.MissingOwner=true;
        Reject(()=>MovingMembers.Show(review,one,true),"selection_failed");
        cad.MissingOwner=false;
        Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[2]) && cad.Zooms==0,"Wrong selection after failed zoom");
        cad.ForeignOccurrence=true;
        Reject(()=>MovingMembers.Save(review,draft),"foreign_body");
        cad.ForeignOccurrence=false;
        File.AppendAllText(path," ");
        var changed=Digest(path);
        Reject(()=>MovingMembers.Save(review,draft),"stale_project");
        Require(changed==Digest(path) && backup==Digest(path+".bak"),"Refused stale write");
        File.WriteAllBytes(path,original);
        using(File.OpenRead(path))
        {
            try {MovingMembers.Save(review,draft);throw new Exception("Accepted locked project");}
            catch(IOException) { }
        }
        Require(pin==Digest(path) && backup==Digest(path+".bak"),"Refusal changed files");
        var unchanged=MovingMembers.Save(review,draft);
        Require(!unchanged.MembershipChanged && !unchanged.ScanInvalidated && File.ReadAllText(path).Contains("existing") &&
            !File.ReadAllText(path).Contains("needs_repair"),"Unchanged membership invalidated scan");
        Console.WriteLine("PASS refusals and unchanged membership");
    }

    static void Ownership(MaterialAssemblyFixture cad)
    {
        var path = Prepare(cad,true);
        var data = Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(path));
        var workspace = (System.Collections.Generic.Dictionary<string,object>)data["JointWorkspace"];
        var backup = Digest(path+".bak");
        foreach (var owner in new[]{"assembly","different"})
        {
            workspace["Members"] = new[]{new {Id="bad",Kind="rack",ComponentId=owner,
                BodyIds=new[]{owner=="assembly"?"unknown":BodyId("Ag==")}}};
            File.WriteAllText(path,Json.Serialize(data));
            var pin = Digest(path);
            Reject(()=>Inspect(cad,path),"stale_assignment");
            Require(pin==Digest(path) && backup==Digest(path+".bak"),"Ownership rejection changed the project or backup");
        }

        workspace["Members"] = new object[0];
        workspace["Joints"] = new object[0];
        workspace["Bindings"] = new object[0];
        File.WriteAllText(path,Json.Serialize(data));
        var first = Inspect(cad,path);
        Require(first.Bodies.All(row=>row.MemberId==null),"Expected unclassified bodies");
        var draft = first.Bodies.ToDictionary(row=>row.BodyId,row=>row.BodyId==BodyId("Aw==")?"rack":"housing");
        var saved = MovingMembers.Save(first,draft);
        var reopened = Inspect(cad,path);
        Require(saved.MembershipChanged && saved.Bodies.All(row=>!String.IsNullOrWhiteSpace(row.MemberId)) &&
            saved.Bodies.Select(row=>row.MemberId).Distinct().Count()==2 &&
            saved.Bodies.All(row=>row.Kind==draft[row.BodyId]) &&
            Json.Serialize(saved.Bodies)==Json.Serialize(reopened.Bodies) &&
            Digest(path+".bak")==first.ProjectSha256 && saved.SavedSha256==reopened.ProjectSha256,
            "First classification lost a body or identity");
        var unchanged = MovingMembers.Save(reopened,draft);
        Require(!unchanged.MembershipChanged && Json.Serialize(saved.Bodies)==Json.Serialize(unchanged.Bodies),
            "Unchanged classification replaced generated member IDs");
        Console.WriteLine("PASS new member IDs retained after reopening and saving again");
    }

    static void DependentOwners(MaterialAssemblyFixture cad)
    {
        var path=Prepare(cad,false);
        var clean=File.ReadAllBytes(path);
        File.WriteAllText(path+".bak","previous saved project");
        var backup=Digest(path+".bak");
        var issues=new System.Collections.Generic.List<string>();
        foreach(var test in new[]{"swapped","visual","whole-parent","retained-parent","endpoint","shaft","port-body","cap-body","coilover"})
        {
            File.WriteAllBytes(path,clean);
            var project=Json.Deserialize<Row>(File.ReadAllText(path));
            var workspace=(Row)project["JointWorkspace"];
            var components=((System.Collections.IEnumerable)project["Components"]).Cast<Row>().ToList();
            if(test=="swapped")
            {
                var members=((System.Collections.IEnumerable)workspace["Members"]).Cast<Row>().ToArray();
                var selected=members[0]["Selections"];
                members[0]["Selections"]=members[1]["Selections"];
                members[1]["Selections"]=selected;
            }
            if(test=="visual"||test.EndsWith("-parent"))
                project["Components"]=new object[]{components[0],new {Id="trim",Name="Trim",Representation="visual_only",
                    VisualParentId="assembly",VisualParentMemberId=test=="whole-parent"?"":"case"}};
            if(test=="whole-parent")
            {
                workspace["Members"]=new object[0];
                workspace["Joints"]=new object[0];
                workspace["Bindings"]=new object[0];
            }
            if(test=="coilover")
                components[0]["AppearanceCoilover"]=new {Pieces=new[]{new {Kind="housing",SourceDocument=cad.Document,
                    Configuration="Default",Selections=new[]{Pick("Ag==")},BodyIds=new[]{BodyId("Ag==")}}}};
            if(test=="endpoint"||test=="shaft"||test.EndsWith("-body"))
            {
                project["Anchors"]=new[]{new {Id="port",Kind="shaft_axis",Status="resolved",ComponentId="assembly",
                    ComponentReference="AA==",BodyReferences=new[]{"Ag=="},Position=new[]{0,0,0}}};
                var graph=new Row{{"version",3}};
                if(test=="endpoint"||test=="port-body")
                    graph["endpoints"]=new[]{new {id="out",component="assembly",member="case",anchor="port"}};
                else
                    graph["shafts"]=new[]{new {id="tube",component="assembly",member="case",measurement=new {shaft_axis="port"}}};
                project["Driveline"]=graph;
            }
            File.WriteAllText(path,Json.Serialize(project));
            string before=Digest(path);
            try
            {
                var review=Inspect(cad,path);
                if(test=="swapped")issues.Add("inspection accepted swapped selections");
                var draft=review.Bodies.ToDictionary(b=>b.BodyId,b=>b.Kind);
                if(test=="coilover")
                {
                    draft[BodyId("Ag==")]="";
                    var clear=MovingMembers.Save(review,draft);
                    var opened=Inspect(cad,path);
                    var again=MovingMembers.Save(opened,opened.Bodies.ToDictionary(b=>b.BodyId,b=>b.Kind));
                    Require(!again.MembershipChanged && opened.Bodies.Single(b=>b.BodyId==BodyId("Ag==")).Kind=="" &&
                        Json.Serialize(clear.Bodies)==Json.Serialize(opened.Bodies),"appearance restored physical assignment");
                    Console.WriteLine("PASS explicit unassignment survived coilover appearance and reopen");
                    continue;
                }
                if(test=="retained-parent")
                {
                    draft[BodyId("Ag==")]="shaft";
                    var result=MovingMembers.Save(review,draft);
                    var latest=Json.Deserialize<Row>(File.ReadAllText(path));
                    var visual=((System.Collections.IEnumerable)latest["Components"]).Cast<Row>().Single(c=>(string)c["Id"]=="trim");
                    Require(result.MembershipChanged && Digest(path+".bak")==before && (string)visual["VisualParentMemberId"]=="case" &&
                        Inspect(cad,path).Bodies.Single(b=>b.BodyId==BodyId("AQ==")).MemberId=="case","retained parent changed");
                    File.WriteAllText(path+".bak","previous saved project");
                    Console.WriteLine("PASS visual child retained its assigned parent member");
                    continue;
                }
                if(test!="swapped")
                {
                    draft[BodyId("Ag==")]="shaft";
                    if(!test.EndsWith("-body"))draft[BodyId("AQ==")]="shaft";
                }
                if(test=="whole-parent")draft[BodyId("Aw==")]="housing";
                if(test=="port-body"||test=="whole-parent")
                {
                    var owner=Field(review,"Owner");
                    using(var panel=(Form)New("UI.MovingMembersPanel",cad.App,cad.App.ActiveDoc,
                        Field(Field(review,"Context"),"Project"),owner))
                    {
                        panel.Show();
                        Application.DoEvents();
                        var grid=(DataGridView)panel.Controls.Find("MovingBodyRows",true).Single();
                        var index=review.Bodies.Select(b=>b.BodyId).ToList().IndexOf(BodyId("Ag=="));
                        for(int i=0;i<review.Bodies.Count;i++)grid.Rows[i].Cells[1].Value=draft[review.Bodies[i].BodyId];
                        var reason=test=="port-body"?"invalid_graph:":"member_in_use:";
                        Click(panel,Children(panel).OfType<Button>().Single(b=>b.Text=="Save classifications"));
                        Require(Get(panel,"LastMemberSave")==null && (string)grid.Rows[index].Cells[1].Value=="shaft" &&
                            panel.Controls.Find("MovingOperationFeedback",true).Single().Text.StartsWith("Failed: "+reason) &&
                            Digest(path)==before && Digest(path+".bak")==backup,"editor accepted conflicting ownership "+test);
                    }
                    cad.Selected.Clear();
                    Console.WriteLine("PASS editor refused "+test+" and kept the draft");
                }
                MovingMembers.Save(review,draft);
                issues.Add(test+" accepted");
            }
            catch(Exception error)
            {
                var prefix=test=="swapped"?"stale_member:":(test=="visual"||test=="whole-parent")?"member_in_use:":"invalid_graph:";
                if(!error.Message.StartsWith(prefix))issues.Add(test+" "+error.Message);
                else Console.WriteLine("PASS refused "+test+" "+prefix);
            }
            if(Digest(path)!=before || Digest(path+".bak")!=backup)issues.Add(test+" altered files");
            File.WriteAllText(path+".bak","previous saved project");
        }
        Require(issues.Count==0,string.Join(", ",issues));
    }

    public static void Run(string folder)
    {
        using(var host=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            DependentOwners(cad);
            foreach(var route in new[]{"component","coilover","rack"}) Compare(cad,folder,route);
            Refusals(cad);
            Ownership(cad);
        }
    }
}
