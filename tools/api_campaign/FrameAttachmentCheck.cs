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
    static Type TypeOf(string name) { return typeof(FrameAttachments).Assembly.GetType("BeamNG.Cad."+name,true); }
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
        return FrameAttachments.Inspect(cad.App,path,Owner,Digest(path),cad.Document,cad.Configuration,cad.Stamp,CancellationToken.None);
    }

    static void Choose(Form window,string id,string label)
    {
        var rows=(ListView)window.Controls.Find("AttachmentChecklistRows",true).Single();
        var mode=(ComboBox)window.Controls.Find("FrameAttachmentMode",true).Single();
        var item=rows.Items.Cast<ListViewItem>().Single(i=>((FrameAttachments.AttachmentRow)i.Tag).Id==id);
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
        var receipt=FrameAttachments.Save(review,changes);
        Require(receipt.ChangedIds.SequenceEqual(new[]{"floor","seat"}) && receipt.WeldReviewIds.Single()=="floor" &&
            receipt.SavedSha256==Digest(path) && receipt.InputSha256==Digest(path+".bak"),"Incomplete save receipt");
        var reopened=Inspect(cad,path);
        Require(reopened.Rows.Single(r=>r.Id=="floor").Status=="Review welds" &&
            reopened.Rows.Single(r=>r.Id=="seat").Status=="Fixed to frame" &&
            Json.Serialize(reopened.Rows)==Json.Serialize(receipt.Rows),"Saved modes on reopen");
        Reject(()=>FrameAttachments.Save(review,changes),"stale_project");
        var unchanged=FrameAttachments.Save(reopened,changes);
        Require(unchanged.ChangedIds.Length==0 && receipt.SavedSha256==Digest(path) &&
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
            }
        }
        var latest=Inspect(cad,path);
        var separate=FrameAttachments.Save(latest,new Dictionary<string,string>{{"seat",null}});
        Require(separate.ChangedIds.Single()=="seat" && separate.Rows.Single(r=>r.Id=="seat").Mode==null &&
            separate.Rows.Single(r=>r.Id=="floor").Mode=="welded","Separate choice affected another group");
        Console.WriteLine("PASS checklist, filtered batch, duplicate labels, review flags and separate choice");
    }

    static void Refusals(MaterialAssemblyFixture cad,string path)
    {
        var review=Inspect(cad,path);
        var backup=Digest(path+".bak");
        var invalid=new Dictionary<string,string>{{"floor","welded"},{"seat","welded"}};
        Reject(()=>FrameAttachments.Save(review,invalid),"invalid_attachment");
        invalid["seat"]="loose";
        Reject(()=>FrameAttachments.Save(review,invalid),"invalid_mode");
        invalid["seat"]="fixed";
        Reject(()=>FrameAttachments.Save(review,invalid,2),"unsupported_version");
        Reject(()=>FrameAttachments.Save(review,new Dictionary<string,string>{{"frame","fixed"}}),"wrong_owner");
        Reject(()=>FrameAttachments.Inspect(cad.App,path,"other",Digest(path),cad.Document,"Default",12,CancellationToken.None),"wrong_project");
        cad.Configuration="Other";
        Reject(()=>FrameAttachments.Save(review,invalid),"wrong_configuration");
        cad.Configuration="Default";
        using(var stop=new CancellationTokenSource())
        {
            var cancelled=FrameAttachments.Inspect(cad.App,path,Owner,Digest(path),cad.Document,"Default",12,stop.Token);
            stop.Cancel();
            try { FrameAttachments.Save(cancelled,invalid); throw new Exception("Cancelled batch succeeded"); }
            catch(OperationCanceledException) { }
        }
        using(File.OpenRead(path))
        {
            try {FrameAttachments.Save(review,invalid);throw new Exception("Locked batch succeeded");}
            catch(IOException) { }
        }
        Require(Digest(path)==review.ProjectSha256 && Digest(path+".bak")==backup,"Refusals changed files");
        Console.WriteLine("PASS invalid batch, unknown owners, wrong configuration, cancellation and locked project");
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
        Reject(()=>FrameAttachments.Save(review,choices),"dependent_fastener");
        Require(Digest(path)==review.ProjectSha256 && Digest(path+".bak")==backup,"Dependent fastener changed files");
        choices["floor"]="welded";
        var saved=FrameAttachments.Save(review,choices);
        Require(saved.ChangedIds.Length==2 && Digest(path+".bak")==review.ProjectSha256 &&
            Digest(path)==saved.SavedSha256 && File.ReadAllText(path).Contains("bolt"),"Lost the saved fastener");
        Reject(()=>FrameAttachments.Save(Inspect(cad,path),new Dictionary<string,string>{{"floor",null}}),"dependent_fastener");
        Require(Digest(path)==saved.SavedSha256 && Digest(path+".bak")==review.ProjectSha256,"Released a supported child");
        Console.WriteLine("PASS refuse to attach a support alone or detach a dependent child");
    }

    public static void Run(string folder)
    {
        using(var host=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            Compare(cad,folder,Prepare(cad));
            Refusals(cad,Prepare(cad));
            CheckSupports(cad,Prepare(cad));
            Require(cad.Loads==0 && cad.Writes==0,"Attachment changes modified CAD");
        }
    }
}
