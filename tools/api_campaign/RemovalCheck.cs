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

public static class RemovalCheck
{
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(ProjectRemoval).Assembly.GetType("BeamNG.Cad."+name,true); }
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

    static void Set(object target,string key,object value) { target.GetType().GetProperty(key,Flags).SetValue(target,value,null); }
    static string Inventory(string folder)
    {
        return string.Join("|",Directory.GetFiles(folder,"*",SearchOption.AllDirectories).OrderBy(x=>x).Select(x=>x+":"+Digest(x)));
    }
    const string ProjectId="11223344556677889900112233445566";
    static object Anchor(string id,string component,bool automatic)
    {
        return new {Id=id,ComponentId=component,Name="Same name",Kind="point",
            Position=new[]{.02,.04,.06},Status="resolved",GeneratedSource=automatic?"auto_connect":""};
    }

    static object Connection(string id,string a,string b)
    {
        return new {Id=id,Name="Same fastener",Template="breakable_fastener",AnchorA=a,AnchorB=b};
    }

    static string Prepare(MaterialAssemblyFixture cad)
    {
        var path=cad.Document+".beamng-project.json";
        File.WriteAllText(path,Json.Serialize(new{
            SourceDocument=cad.Document,Version=4,Identity=new{id=ProjectId,@namespace="removal_11223344"},
            Components=new[]{"group","other"}.Select(id=>new{Id=id,Name="Accessory",Template="bulk",
                MvpRole="accessory",Configuration="Default",CadSourceDocument=cad.Document,MassPolicy="cad"}).ToArray(),
            Anchors=new[]{Anchor("a","group",true),Anchor("b","group",false),Anchor("c","group",false),
                Anchor("shared","other",true),Anchor("manual","other",false)},
            Connections=new[]{Connection("one","shared","a"),Connection("two","shared","b"),
                Connection("three","manual","c"),Connection("keep","manual","shared")}
        }));
        File.WriteAllText(path+".bak","prior backup");
        return path;
    }

    static void Confirm(Form editor,bool recovery,bool accept)
    {
        var label=recovery?"Recover and hide":"Remove and hide";
        bool seen=false;
        string error=null;
        using(var timer=new System.Windows.Forms.Timer{Interval=30})
        {
            timer.Tick+=(s,e)=>{
                var d=Application.OpenForms.Cast<Form>().FirstOrDefault(x=>x.Name=="ConfirmCompanionBodyRemoval");
                if(d==null)return;
                timer.Stop();
                seen=true;
                var detail=d.Controls.Find("CompanionBodyRemovalSummary",true).Single().Text;
                var confirm=(Button)d.AcceptButton;
                if(confirm.Text!=label || !detail.Contains("2 bodies") || !detail.Contains("Accessory") ||
                    d.ActiveControl!=d.CancelButton || confirm.DialogResult!=DialogResult.OK || confirm.GetType().Name=="Button")
                    error="wrong review or default action for "+label;
                if(accept)confirm.PerformClick();else d.CancelButton.PerformClick();
            };
            timer.Start();
            bool result=(bool)Call(editor,"ConfirmBodyRemoval","Accessory",2,recovery);
            Require(seen && error==null && result==accept,error??"confirmation did not return the reviewed decision");
        }
    }

    static void Compare(MaterialAssemblyFixture cad,string folder,string kind)
    {
        var path=Prepare(cad);
        var original=File.ReadAllBytes(path);
        var review=SavedProjectOpening.Open(path);
        var ids=kind=="component"?new[]{"group"}:kind=="connection"?new[]{"one"}:new[]{"a","c"};
        var result=ProjectRemoval.Apply(review,kind,ids,CancellationToken.None);
        var expected=File.ReadAllBytes(path);
        Require(result.Version==1 && result.Operation=="project.removeSelection" && result.SavedProjectSha256==Digest(path) &&
            result.InputProjectSha256==Digest(path+".bak") && result.ProjectId==ProjectId && result.CleanupPending.Length==0 &&
            string.Join(",",result.ComponentIds)==(kind=="component"?"group":"") &&
            string.Join(",",result.AnchorIds)==(kind=="component"?"a,b,c":kind=="anchors"?"a,c":"a") &&
            string.Join(",",result.ConnectionIds)==(kind=="component"?"one,three,two":kind=="anchors"?"one,three":"one"),
            "public removal receipt differs "+Json.Serialize(result));
        var next=File.ReadAllText(path);
        Require(next.Contains("shared")&&next.Contains("manual")&&next.Contains("keep")&&
            (next.Contains("\"Id\":\"b\"")==(kind!="component")),"unexpected surviving mount IDs");
        File.WriteAllBytes(path,original);
        File.WriteAllText(path+".bak","prior backup");
        var settings=New("UI.ExporterSettings",Path.Combine(folder,kind+".xml"));
        using(var editor=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,settings))
        {
            editor.Show();Application.DoEvents();
            Call(editor,"FocusComponent","group");
            if(kind=="component")
            {
                Call(editor,"ShowStage","Components");
                var baseline=Inventory(folder);
                foreach(bool recovery in new[]{false,true})foreach(bool accept in new[]{false,true})Confirm(editor,recovery,accept);
                Require(baseline==Inventory(folder),"confirmation wrote project files");
                Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text=="Remove component"));
            }
            else
            {
                Call(editor,"ShowStage","Joints");
                var list=(ListBox)editor.Controls.Find(kind=="anchors"?"MountAnchors":"MountConnections",true).Single();
                for(Control p=list.Parent;p!=null;p=p.Parent)
                    if(p is TabPage)((TabControl)p.Parent).SelectedTab=(TabPage)p;
                Application.DoEvents();
                list.ClearSelected();
                for(int index=0;index<list.Items.Count;index++)
                    if(ids.Contains((string)Field(list.Items[index],"Id")))list.SetSelected(index,true);
                Require(list.SelectedItems.Count==ids.Length,"missing "+kind+" rows");
                Click(editor,Children(editor).OfType<Button>().Single(b=>b.Visible&&b.Text=="Remove"));
            }
            Application.DoEvents();
            Require(Field(editor,"cancel")==null,"removal did not finish");
            var actual=(ProjectRemovalReceipt)Get(editor,"LastRemoval");
            Require(actual!=null,((Control)Field(editor,"status")).Text);
            Require(Json.Serialize(result)==Json.Serialize(actual) && expected.SequenceEqual(File.ReadAllBytes(path)) &&
                original.SequenceEqual(File.ReadAllBytes(path+".bak")),"project, backup or receipt differs "+kind);
            File.WriteAllText(Path.Combine(folder,kind+".receipt.json"),Json.Serialize(result));
        }
        Console.WriteLine("PASS "+kind+" production button, public client, reopened project and backup");
    }
    static void StaleEditor(MaterialAssemblyFixture cad,string folder)
    {
        var path=Prepare(cad);
        var source=SavedProjectOpening.Open(path);
        var settings=New("UI.ExporterSettings",Path.Combine(folder,"stale.xml"));
        using(var editor=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,settings))
        {
            editor.Show();
            Application.DoEvents();
            Call(editor,"FocusComponent","group");
            Call(editor,"ShowStage","Joints");
            var list=(ListBox)editor.Controls.Find("MountAnchors",true).Single();
            for(Control parent=list.Parent;parent!=null;parent=parent.Parent)
                if(parent is TabPage)((TabControl)parent.Parent).SelectedTab=(TabPage)parent;
            Application.DoEvents();
            list.ClearSelected();
            list.SelectedItem=list.Items.Cast<object>().Single(point=>(string)Field(point,"Id")=="b");
            var project=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
            var points=(System.Collections.IList)project["Anchors"];
            var moved=points.Cast<Dictionary<string,object>>().Single(point=>(string)point["Id"]=="b");
            moved["ComponentId"]="other";
            File.WriteAllText(path,Json.Serialize(project));
            var before=Inventory(folder);
            Reject(()=>ProjectRemoval.Apply(source,"anchors",new[]{"b"},CancellationToken.None),"stale_project");
            Click(editor,Children(editor).OfType<Button>().Single(b=>b.Visible&&b.Text=="Remove"));
            Application.DoEvents();
            Require(Get(editor,"LastRemoval")==null && ((Control)Field(editor,"status")).Text.Contains("stale_project") &&
                before==Inventory(folder) && cad.Writes==0,"A stale editor removed a reassigned point or changed files");
        }
        Console.WriteLine("PASS refuse reassigned point in the open editor and client");
    }

    static void Refusals(MaterialAssemblyFixture cad,string folder)
    {
        var path=Prepare(cad);
        var source=SavedProjectOpening.Open(path);
        var token=CancellationToken.None;
        var untouched=Inventory(folder);
        Reject(()=>ProjectRemoval.Apply(source,"component",new[]{"group"},token,0),"invalid_review");
        Reject(()=>ProjectRemoval.Apply(source,"anchors",new[]{"a","a"},token),"invalid_selection");
        Reject(()=>ProjectRemoval.Apply(source,"connection",new[]{"a"},token),"missing_selection");
        Reject(()=>ProjectRemoval.Apply(source,"anchors",new[]{"b","other"},token),"missing_selection");
        try {ProjectRemoval.Apply(source,"component",new[]{"group"},new CancellationToken(true));throw new Exception("accepted cancellation");}
        catch(OperationCanceledException){}
        using(var locked=File.Open(path,FileMode.Open,FileAccess.Read,FileShare.Read))
            Reject(()=>ProjectRemoval.Apply(source,"anchors",new[]{"b"},token),"removal_write_failed");
        Require(untouched==Inventory(folder),"invalid selection or locked project changed files");
        var project=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
        project["JointWorkspace"]=new {Bindings=new[]{new {ComponentId="group",Request="lower",AnchorId="a",Status="resolved"}}};
        File.WriteAllText(path,Json.Serialize(project));
        var guarded=SavedProjectOpening.Open(path);
        untouched=Inventory(folder);
        Reject(()=>ProjectRemoval.Apply(source,"anchors",new[]{"b"},token),"stale_project");
        Reject(()=>ProjectRemoval.Apply(guarded,"anchors",new[]{"a","b"},token),"mount_in_use");
        Reject(()=>ProjectRemoval.Apply(guarded,"component",new[]{"group"},token),"component_in_use");
        Require(untouched==Inventory(folder),"binding refusal changed files");
        var removed=ProjectRemoval.Apply(guarded,"connection",new[]{"one"},token);
        Require(removed.AnchorIds.Length==0,"deleted a bound automatic anchor");
        Console.WriteLine("PASS bound datum retained after disconnect");
    }

    public static void Run(string folder)
    {
        using(var sta=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,sta.Handle);
            File.WriteAllText(cad.Document,"assembly");
            foreach(var kind in new[]{"component","connection","anchors"})Compare(cad,folder,kind);
            StaleEditor(cad,folder);
            Refusals(cad,folder);
        }
    }
}
