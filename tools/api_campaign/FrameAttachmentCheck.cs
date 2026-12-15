using System;
using System.Collections.Generic;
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

public static class FrameAttachmentCheck
{
    const string Owner = "11223344556677889900aabbccddeeff";
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(AttachmentModes).Assembly.GetType("BeamNG.Cad."+name,true); }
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
            if (DateTime.UtcNow > deadline) throw new Exception("Frame attachment operation timed out");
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

    static string Prepare(MaterialAssemblyFixture cad)
    {
        File.WriteAllText(cad.Document,"Managed frame attachment fixture");
        var path=cad.Document+".beamng-project.json";
        Func<string,string,string,string,object> group=(id,reference,template,role)=>new {
            Id=id,Name=id=="frame"?"Frame":"Matching group",Template=template,MvpRole=role,MassPolicy="cad",
            Configuration="Default",CadSourceDocument=cad.Document,Selections=new[]{Pick(reference)},
            BodyIds=new[]{BodyId(reference)}
        };
        File.WriteAllText(path,Json.Serialize(new {
            Version=4,Identity=new {id=Owner,@namespace="attach_11223344"},SourceDocument=cad.Document,
            Components=new[]{group("frame","AQ==","calibrated_frame","frame"),group("seat","Ag==","bulk","accessory"),
                group("floor","Aw==","panel","panel_floor")}
        }));
        return path;
    }

    static FrameAttachmentReview Inspect(MaterialAssemblyFixture cad,string path)
    {
        return AttachmentModes.Inspect(cad.App,path,Owner,Digest(path),cad.Document,cad.Configuration,cad.Stamp,CancellationToken.None);
    }

    static void Choose(Form window,string id,string label)
    {
        var rows=(ListView)window.Controls.Find("AttachmentChecklistRows",true).Single();
        var mode=(ComboBox)window.Controls.Find("FrameAttachmentMode",true).Single();
        var item=rows.Items.Cast<ListViewItem>().Single(i=>((AttachmentModes.AttachmentRow)i.Tag).Id==id);
        rows.SelectedItems.Clear();
        item.Selected=true;
        item.Focused=true;
        Application.DoEvents();
        mode.SelectedItem=mode.Items.Cast<object>().Single(choice=>mode.GetItemText(choice)==label);
        Application.DoEvents();
    }

    static void Compare(MaterialAssemblyFixture cad,string folder,string path)
    {
        var original=File.ReadAllBytes(path);
        var review=Inspect(cad,path);
        Require(review.Rows.Count==2 && review.Rows.All(r=>r.Mode==null && r.Status=="Unjoined") &&
            review.Rows.Single(r=>r.Id=="floor").CanWeld && !review.Rows.Single(r=>r.Id=="seat").CanWeld,"Eligibility");
        var changes=new Dictionary<string,string>{{"seat","fixed"},{"floor","welded"}};
        var receipt=AttachmentModes.Save(review,changes);
        Require(receipt.ChangedIds.SequenceEqual(new[]{"floor","seat"}) && receipt.WeldReviewIds.Single()=="floor" &&
            receipt.SavedSha256==Digest(path) && receipt.InputSha256==Digest(path+".bak"),"Incomplete save receipt");
        var reopened=Inspect(cad,path);
        Require(reopened.Rows.Single(r=>r.Id=="floor").Status=="Review welds" &&
            reopened.Rows.Single(r=>r.Id=="seat").Status=="Fixed to frame" &&
            Json.Serialize(reopened.Rows)==Json.Serialize(receipt.Rows),"Saved modes on reopen");
        Reject(()=>AttachmentModes.Save(review,changes),"stale_project");
        var unchanged=AttachmentModes.Save(reopened,changes);
        Require(unchanged.ChangedIds.Length==0 && unchanged.WeldReviewIds.Single()=="floor" && receipt.SavedSha256==Digest(path) &&
            receipt.InputSha256==Digest(path+".bak"),"Repeated save touched a revision");
        File.WriteAllBytes(path,original);
        var preferences=New("UI.ExporterSettings",Path.Combine(folder,"fixture.xml"));
        using(var editor=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,preferences))
        {
            editor.Show();
            Application.DoEvents();
            Call(editor,"ShowStage","Joints");
            var open=Children(editor).OfType<Button>().Single(b=>b.Text.StartsWith("Frame attachments"));
            Click(editor,open);
            using(var window=(Form)Field(editor,"attachmentChecklist"))
            {
                Application.DoEvents();
                Require(Json.Serialize(Get(window,"Review"))==Json.Serialize(review),"Different editor inspection");
                Choose(window,"seat","Fixed to frame");
                Choose(window,"floor","Weld to frame");
                window.Controls.Find("AttachmentChecklistSearch",true).Single().Text="Hidden choices";
                var save=(Button)window.Controls.Find("FrameAttachmentSave",true).Single();
                Require(save.Enabled && Digest(path)==review.ProjectSha256,"Draft changed the project");
                cad.Stamp++;
                Click(window,save);
                Require(Get(editor,"LastAttachmentSave")==null && Digest(path)==review.ProjectSha256 &&
                    Digest(path+".bak")==review.ProjectSha256 && save.Enabled &&
                    window.Controls.Find("FrameAttachmentFeedback",true).Single().Text.Contains("stale_document"),
                    "Stale editor lost pending choices or changed the project");
                cad.Stamp--;
                Click(window,save);
                var actual=Get(editor,"LastAttachmentSave");
                Require(!save.Enabled && Json.Serialize(actual)==Json.Serialize(receipt) &&
                    Digest(path)==receipt.SavedSha256 && Digest(path+".bak")==review.ProjectSha256,
                    "Save all differed: "+window.Controls.Find("FrameAttachmentFeedback",true).Single().Text);
                Require(Json.Serialize(Inspect(cad,path))==Json.Serialize(reopened),"Different reopened review");
                File.WriteAllText(Path.Combine(folder,"attachment.receipt.json"),Json.Serialize(new {review,receipt,reopened}));
                window.Close();
                var saved=File.ReadAllBytes(path);
                var backup=File.ReadAllBytes(path+".bak");
                var current=Field(editor,"project");
                var groups=((System.Collections.IEnumerable)Field(current,"Components")).Cast<object>();
                var frame=groups.Single(c=>Equals(Field(c,"Id"),"frame"));
                frame.GetType().GetField("Name",Flags).SetValue(frame,"Updated frame");
                var other=AttachmentModes.Save(Inspect(cad,path),new Dictionary<string,string>{{"seat",null}});
                Require(other.WeldReviewIds.Single()=="floor","Lost pending review on unrelated save");
                Call(current,"Save");
                Require(Inspect(cad,path).Rows.Single(r=>r.Id=="seat").Mode==null &&
                    File.ReadAllText(path).Contains("Updated frame") && Digest(path+".bak")==other.SavedSha256,
                    "Unrelated save overwrote a newer attachment decision");
                File.WriteAllBytes(path,saved);
                File.WriteAllBytes(path+".bak",backup);
            }
        }
        CompareBatch(cad,path,new Dictionary<string,string>{{"seat",null}});
        var separate=Inspect(cad,path);
        Require(separate.Rows.Single(r=>r.Id=="seat").Mode==null &&
            separate.Rows.Single(r=>r.Id=="floor").Mode=="welded","Separate choice affected another group");
        Console.WriteLine("PASS checklist, filtered batch, duplicate labels, review flags and separate choice");
    }

    static void Refusals(MaterialAssemblyFixture cad,string path)
    {
        var review=Inspect(cad,path);
        var backup=Digest(path+".bak");
        var invalid=new Dictionary<string,string>{{"floor","welded"},{"seat","welded"}};
        Reject(()=>AttachmentModes.Save(review,invalid),"invalid_attachment");
        invalid["seat"]="loose";
        Reject(()=>AttachmentModes.Save(review,invalid),"invalid_mode");
        invalid["seat"]="fixed";
        Reject(()=>AttachmentModes.Save(review,invalid,2),"unsupported_version");
        Reject(()=>AttachmentModes.Save(review,new Dictionary<string,string>{{"frame","fixed"}}),"wrong_owner");
        Reject(()=>AttachmentModes.Inspect(cad.App,path,"other",Digest(path),cad.Document,"Default",12,CancellationToken.None),"wrong_project");
        cad.Configuration="Other";
        Reject(()=>AttachmentModes.Save(review,invalid),"wrong_configuration");
        cad.Configuration="Default";
        using(var stop=new CancellationTokenSource())
        {
            var cancelled=AttachmentModes.Inspect(cad.App,path,Owner,Digest(path),cad.Document,"Default",12,stop.Token);
            stop.Cancel();
            try { AttachmentModes.Save(cancelled,invalid); throw new Exception("Cancelled batch succeeded"); }
            catch(OperationCanceledException) { }
        }
        using(File.OpenRead(path))
        {
            try {AttachmentModes.Save(review,invalid);throw new Exception("Locked batch succeeded");}
            catch(IOException) { }
        }
        Require(Digest(path)==review.ProjectSha256 && Digest(path+".bak")==backup,"Refusals changed files");
        Console.WriteLine("PASS invalid batch, unknown owners, wrong configuration, cancellation and locked project");
    }

    static Dictionary<string,object> Group(Dictionary<string,object> project,string id)
    {
        return ((System.Collections.IEnumerable)project["Components"]).Cast<Dictionary<string,object>>()
            .Single(c=>Equals(c["Id"],id));
    }

    static void CompareBatch(MaterialAssemblyFixture cad,string path,Dictionary<string,string> choices,
        string refusal=null,bool restoredWeld=false)
    {
        var original=File.ReadAllBytes(path);
        var backup=File.ReadAllBytes(path+".bak");
        var before=Inspect(cad,path);
        FrameAttachmentReceipt receipt=null;
        if(refusal==null) receipt=AttachmentModes.Save(before,choices);
        else Reject(()=>AttachmentModes.Save(before,choices),refusal);
        var reopened=Inspect(cad,path);
        var saved=Digest(path);
        var previous=Digest(path+".bak");
        Require(previous==(refusal==null?Hash(original):Hash(backup)) &&
            saved==(refusal==null?receipt.SavedSha256:Hash(original)),"Automation changed unexpected files");
        File.WriteAllBytes(path,original);
        File.WriteAllBytes(path+".bak",backup);
        var preferences=New("UI.ExporterSettings",Path.Combine(Path.GetDirectoryName(path),"fixture.xml"));
        using(var editor=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,preferences))
        {
            editor.Show();
            Application.DoEvents();
            Call(editor,"ShowStage","Joints");
            Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text.StartsWith("Frame attachments")));
            using(var window=(Form)Field(editor,"attachmentChecklist"))
            {
                ((ComboBox)window.Controls.Find("AttachmentChecklistFilter",true).Single()).SelectedIndex=1;
                foreach(var item in choices)
                {
                    if(restoredWeld && item.Value=="welded")
                    {
                        // The picker blocks this mode. Simulate an obsolete pending choice to
                        // exercise Save all's validation independently of the picker.
                        var rows=(ListView)window.Controls.Find("AttachmentChecklistRows",true).Single();
                        rows.SelectedItems.Clear();
                        rows.Items.Cast<ListViewItem>().Single(i=>((AttachmentModes.AttachmentRow)i.Tag).Id==item.Key).Selected=true;
                        Application.DoEvents();
                        var mode=(ComboBox)window.Controls.Find("FrameAttachmentMode",true).Single();
                        Require(!mode.Items.Cast<object>().Any(i=>mode.GetItemText(i)=="Weld to frame"),"Offered invalid weld");
                        ((Dictionary<string,string>)Field(window,"drafts"))[item.Key]=item.Value;
                    }
                    else Choose(window,item.Key,item.Value==null?"Separate component":item.Value=="fixed"?"Fixed to frame":"Weld to frame");
                }
                var button=(Button)window.Controls.Find("FrameAttachmentSave",true).Single();
                Click(window,button);
                var actual=Get(editor,"LastAttachmentSave");
                var feedback=window.Controls.Find("FrameAttachmentFeedback",true).Single().Text;
                Require(Json.Serialize(actual)==Json.Serialize(receipt) && Digest(path)==saved &&
                    Digest(path+".bak")==previous && Json.Serialize(Inspect(cad,path))==Json.Serialize(reopened),
                    "Different Save all decision: "+feedback);
                var drafts=(IReadOnlyDictionary<string,string>)Call(window,"DraftChoices");
                if(refusal==null) Require(!button.Enabled && drafts.Count==0,"Saved draft retained");
                else
                {
                    Require(button.Enabled && feedback.Contains(refusal) && drafts.Count==choices.Count &&
                        choices.All(item=>drafts[item.Key]==item.Value),"Rejected drafts changed: "+feedback);
                    // Discard pending choices through the checklist.
                    window.Close();
                }
            }
        }
        Console.WriteLine("PASS both callers "+(refusal??"saved")+" "+string.Join(",",choices.Keys));
    }

    static void CheckBrakeHardware(MaterialAssemblyFixture cad)
    {
        var path=Prepare(cad);
        var data=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
        var caliper=Group(data,"seat");
        caliper["MvpRole"]="brake";
        caliper["Brake"]=new {Type="caliper",Mount="axle",Station="rear"};
        File.WriteAllText(path,Json.Serialize(data));
        var review=Inspect(cad,path);
        var row=review.Rows.Single(r=>r.Id=="seat");
        Require(row.HasFixedOwner && !row.CanWeld,"Brake hardware must support fixed mounting only");
        Reject(()=>AttachmentModes.Save(review,new Dictionary<string,string>{{"seat","welded"}}),"invalid_attachment");
        CompareBatch(cad,path,new Dictionary<string,string>{{"seat","fixed"}});
        var saved=Group(Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path)),"seat");
        var brake=(Dictionary<string,object>)saved["Brake"];
        Require((string)saved["FrameAttachment"]=="fixed" && (string)saved["MvpRole"]=="brake" &&
            (string)brake["Type"]=="caliper" && (string)brake["Mount"]=="axle" && (string)brake["Station"]=="rear","Mounting changed the brake configuration");
        Console.WriteLine("PASS frame-mounted caliper in the checklist and automation");
    }

    static void CheckEligibility(MaterialAssemblyFixture cad)
    {
        foreach(var scenario in new[]{"duplicate visual frame","fixed frame","welded frame"})
        {
            var path=Prepare(cad);
            var data=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
            if(scenario=="duplicate visual frame")
            {
                var components=((System.Collections.IEnumerable)data["Components"]).Cast<object>();
                data["Components"]=components.Concat(new object[]{new {Id="extra",Name="Extra",
                    Template="calibrated_frame",Representation="visual_only",Configuration="Default"}}).ToArray();
            }
            else Group(data,"frame")["FrameAttachment"]=scenario=="fixed frame"?"fixed":"welded";
            File.WriteAllText(path,Json.Serialize(data));
            var review=Inspect(cad,path);
            Require(review.Rows.Count==2 && review.Rows.All(r=>!r.HasFixedOwner && !r.CanWeld),
                "Inspection accepted "+scenario);
            var backup=Digest(path+".bak");
            foreach(var mode in new[]{"fixed","welded"})
            {
                Reject(()=>AttachmentModes.Save(review,new Dictionary<string,string>{{"floor",mode}}),"missing_frame");
                Require(Digest(path)==review.ProjectSha256 && Digest(path+".bak")==backup,"Changed files for "+scenario);
            }
        }
        Console.WriteLine("PASS refuse duplicate and self-attached frames on inspection and both save modes");
        foreach(var scenario in new[]{"missing","legacy","old graph","wheel","foreign","valid"})
        {
            var path=Prepare(cad);
            var data=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
            Group(data,"seat")["MvpRole"]="engine";
            data["JointWorkspace"]=new {Mode=scenario=="legacy"?"legacy":"authored"};
            if(scenario!="missing")
                data["Driveline"]=new {version=scenario=="old graph"?2:3,devices=new[]{
                    new {id="engine",type=scenario=="wheel"?"wheel":"engine",component=scenario=="foreign"?"floor":"seat"}}};
            File.WriteAllText(path,Json.Serialize(data));
            var review=Inspect(cad,path);
            var valid=scenario=="valid";
            Require(review.Rows.Single(row=>row.Id=="seat").HasFixedOwner==valid,"Housing eligibility "+scenario);
            var backup=Digest(path+".bak");
            var choices=new Dictionary<string,string>{{"seat","fixed"}};
            if(valid) CompareBatch(cad,path,choices);
            else
            {
                Reject(()=>AttachmentModes.Save(review,choices),"invalid_attachment");
                Require(Digest(path)==review.ProjectSha256 && Digest(path+".bak")==backup,"Rejected housing changed files");
            }
        }
        foreach(var invalidMass in new[]{false,true})
        {
            var path=Prepare(cad);
            var data=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
            var floor=Group(data,"floor");
            if(invalidMass) floor["MassPolicy"]="exclude";
            else floor["BodyIds"]=new[]{BodyId("Aw=="),BodyId("BA==")};
            File.WriteAllText(path,Json.Serialize(data));
            Require(!Inspect(cad,path).Rows.Single(row=>row.Id=="floor").CanWeld,"Weld eligibility");
            CompareBatch(cad,path,new Dictionary<string,string>{{"seat","fixed"},{"floor","welded"}},"invalid_attachment",true);
        }
        Console.WriteLine("PASS authored housing owner, single panel body and CAD mass");
    }

    static void CheckSupports(MaterialAssemblyFixture cad,string path)
    {
        var project=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
        var pos=new double[]{0.1,0.2,0.3};
        project["Anchors"]=new[]{
            new {Id="from",Name="Parent",ComponentId="seat",Position=pos,Status="resolved"},
            new {Id="to",Name="Child",ComponentId="floor",Position=pos,Status="resolved"}
        };
        project["Connections"]=new[]{new {Id="bolt",Name="Bolt",AnchorA="from",AnchorB="to",Template="fixed"}};
        File.WriteAllText(path,Json.Serialize(project));
        var backup=Digest(path+".bak");
        var review=Inspect(cad,path);
        Require(review.Rows.Single(r=>r.Id=="floor").Status=="Needs repair","Disconnected support was accepted");
        var choices=new Dictionary<string,string>{{"seat","fixed"}};
        CompareBatch(cad,path,choices,"dependent_fastener");
        Require(Digest(path)==review.ProjectSha256 && Digest(path+".bak")==backup,"Dependent fastener changed files");
        choices["floor"]="welded";
        CompareBatch(cad,path,choices);
        var saved=Inspect(cad,path);
        Require(saved.Rows.All(r=>r.Mode==choices[r.Id]) && Digest(path+".bak")==review.ProjectSha256 &&
            Digest(path)==saved.ProjectSha256 && File.ReadAllText(path).Contains("bolt"),"Lost the saved fastener");
        CompareBatch(cad,path,new Dictionary<string,string>{{"floor",null}},"dependent_fastener");
        Require(Digest(path)==saved.ProjectSha256 && Digest(path+".bak")==review.ProjectSha256,"Released a supported child");
        CompareBatch(cad,path,new Dictionary<string,string>{{"floor",null},{"seat",null}});
        Require(Inspect(cad,path).Rows.Single(r=>r.Id=="floor").Status=="Needs repair","Lost the disconnected fastener");
        project["Anchors"]=((object[])project["Anchors"]).Concat(new object[]{
            new {Id="base",Name="Frame",ComponentId="frame",Position=pos,Status="resolved"}}).ToArray();
        project["Connections"]=((object[])project["Connections"]).Concat(new object[]{
            new {Id="ground",Name="Ground",AnchorA="base",AnchorB="from",Template="fixed"}}).ToArray();
        File.WriteAllText(path,Json.Serialize(project));
        Require(Inspect(cad,path).Rows.All(r=>r.Status=="Saved fasteners"),"Grounded support");
        CompareBatch(cad,path,choices);
        Require(Inspect(cad,path).Rows.All(r=>r.Mode!=null && r.Status!="Saved fasteners"),"Inactive fasteners");
        CompareBatch(cad,path,new Dictionary<string,string>{{"floor",null},{"seat",null}});
        Require(Inspect(cad,path).Rows.All(r=>r.Status=="Saved fasteners"),"Restored fasteners");
        foreach(var id in new[]{"frame","seat","floor"})
        {
            var group=Group(project,id);
            group.Remove("Configuration");
            File.WriteAllText(path,Json.Serialize(project));
            var missing=Inspect(cad,path);
            Require(missing.Rows.All(r=>r.Id!=id) &&
                (id=="floor" ? missing.Rows.Single().Status=="Saved fasteners" :
                    missing.Rows.Single(r=>r.Id=="floor").Status=="Needs repair"),"Missing configuration "+id);
            var old=Digest(path+".bak");
            Reject(()=>AttachmentModes.Save(missing,new Dictionary<string,string>{{id=="frame"?"floor":id,"fixed"}}),
                id=="frame"?"missing_frame":"wrong_owner");
            Require(Digest(path)==missing.ProjectSha256 && Digest(path+".bak")==old,"Missing configuration wrote files");
            group["Configuration"]="Default";
        }
        Console.WriteLine("PASS support activation, dependent fasteners and missing configurations");
    }

    public static void Run(string folder)
    {
        using(var host=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            Compare(cad,folder,Prepare(cad));
            Refusals(cad,Prepare(cad));
            CheckSupports(cad,Prepare(cad));
            CheckEligibility(cad);
            CheckBrakeHardware(cad);
            Require(cad.Loads==0 && cad.Writes==0,"Attachment changes modified CAD");
        }
    }
}
