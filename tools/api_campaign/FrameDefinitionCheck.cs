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

public static class FrameDefinitionCheck
{
    const string Owner = "11223344556677889900aabbccddeeff";
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(FrameDefinitionEdit).Assembly.GetType("BeamNG.Cad."+name,true); }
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
            if (DateTime.UtcNow > deadline) throw new Exception("Frame operation timed out");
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

    static string Prepare(string folder,MaterialAssemblyFixture cad)
    {
        var project = cad.Document+".beamng-project.json";
        File.WriteAllText(cad.Document, "Managed assembly");
        File.WriteAllText(cad.Database, "<materials><classification name='Metals'>"+
            "<material name='Steel'><physicalproperties><DENS value='7850'/><EX value='200000000000'/>"+
            "<NUXY value='0.25'/><SIGYLD value='350000000'/><SIGXT value='500000000'/></physicalproperties></material>"+
            "<material name='Aluminium'><physicalproperties><DENS value='2700'/><EX value='70000000000'/>"+
            "<NUXY value='0.33'/><SIGYLD value='240000000'/><SIGXT value='300000000'/></physicalproperties></material>"+
            "</classification></materials>");
        File.WriteAllText(project,Json.Serialize(new {
            Version=4,Identity=new {id=Owner,@namespace="mass_11223344"},SourceDocument=cad.Document,
            Components=new[]{new {Id="spring",Name="Spring",MassPolicy="cad",MvpRole="fl_spring_damper",
                Configuration="Default",Selections=new[]{Pick("AQ==")},
                BodyIds=new[]{BodyId("AQ==")},
                CoiloverMassMaterials=new[]{new {BodyId=BodyId("AQ=="),Material="aluminum_6061"}}}}
        }));
        File.WriteAllText(cad.Document+".truemesh-prep.json",Json.Serialize(new {
            Format="beamng-cad-preparation",Version=1,SourceDocument=cad.Document,
            Assignments=new[]{new {Id="frame",Role="frame",Configuration="Default",Selections=new[]{Pick("Aw==")},
                Hull=new {Width=5,Height=7,Length=9,Offset=0.012,Weld=0.17,ProxyDivisor=6.5,ProxyOffsetRatio=90,
                    Symmetry=true,SymmetryBisectFlip=true,SymmetryMergeDistance=0.0003,Orientation="X-ZY", CoordinateConvention="solidworks-y-up-to-beamng-z-up-v1"}}}
        }));
        var prep = cad.Document+".truemesh-prep.json";
        var data = Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(prep));
        var item = ((System.Collections.IEnumerable)data["Assignments"]).Cast<object>().Single();
        data["Assignments"]=new[]{item,Json.DeserializeObject(Json.Serialize(item).Replace("Default","Alternative").Replace("Aw==","AQ=="))};
        File.WriteAllText(prep,Json.Serialize(data));
        return project;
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

    [DllImport("user32.dll")] static extern IntPtr GetActiveWindow();
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr window,StringBuilder text,int size);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window,uint message,IntPtr w,IntPtr l);

    static void Select(MaterialAssemblyFixture cad,int index)
    {
        cad.Selected.Clear();
        cad.Selected.Add(cad.Bodies[index]);
    }

    static void Confirm(Form editor,bool accept,Action before)
    {
        bool answered=false;
        using(var timer=new System.Windows.Forms.Timer {Interval=25})
        {
            timer.Tick+=(s,e)=>{
                var window=GetActiveWindow();
                var caption=new StringBuilder(100);
                GetWindowText(window,caption,100);
                if(caption.ToString()!="Frame selection")return;
                timer.Stop();
                if(before!=null)before();
                answered=PostMessage(window,0x111,new IntPtr(accept?1:2),IntPtr.Zero);
            };
            timer.Start();
            Click(editor,Children(editor).OfType<Button>().Single(item=>item.Text=="Use current selection"));
        }
        Require(answered,"No confirmation: "+((Control)Field(editor,"status")).Text);
    }

    static void CheckSaved(string path,string mode)
    {
        var data=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(path));
        var rows=((System.Collections.IEnumerable)data["Assignments"]).Cast<System.Collections.Generic.Dictionary<string,object>>();
        var other=rows.Single(row=>(string)row["Configuration"]=="Alternative");
        Require(Json.Serialize(other["Selections"]).Contains("AQ==") && Json.Serialize(other["Hull"]).Contains("0.17"),"Lost other configuration");
        if(mode=="remove"){Require(rows.Count()==1,"Removal");return;}
        var frame=rows.Single(row=>(string)row["Configuration"]=="Default");
        var hull=(System.Collections.Generic.Dictionary<string,object>)frame["Hull"];
        Require((string)frame["Id"]=="frame" && (int)hull["Width"]==(mode=="hull"?3:5) &&
            (int)hull["Length"]==(mode=="hull"?7:9) && Convert.ToDouble(hull["Weld"])==(mode=="hull"?0.15:0.17) &&
            Json.Serialize(frame["Selections"]).Contains(mode=="capture"?"Ag==":"Aw=="),"Reopened "+mode);
    }

    public static void Run(string folder)
    {
        using(var host=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            Select(cad,1);
            var fresh=FrameDefinitionEdit.Begin(cad.App,cad.Document,"Default",12,null,null,"capture",CancellationToken.None);
            var created=fresh.Commit();
            var createdPath=cad.Document+".truemesh-prep.json";
            Require(created.InputSha256==null && created.SavedSha256==Digest(createdPath) &&
                created.FrameId==fresh.FrameId && !string.IsNullOrEmpty(created.FrameId) &&
                created.SavedReferenceCount==1 && created.PreviousReferenceCount==0 && !File.Exists(createdPath+".bak"),
                "First frame capture");
            Console.WriteLine("PASS initial capture");
            var project=Prepare(folder,cad);
            var untouched=Digest(project);
            var path=cad.Document+".truemesh-prep.json";
            var input=File.ReadAllBytes(path);
            var pin=Digest(path);
            var app=cad.App;
            var settings=New("UI.ExporterSettings",Path.Combine(folder,"profile.xml"));
            var token=CancellationToken.None;
            Func<string,FrameDefinitionEdit> begin=mode=>FrameDefinitionEdit.Begin(app,cad.Document,"Default",12,
                pin,"frame",mode,token,mode=="hull"?new FrameHullSettings():null);
            Select(cad,1);
            Reject(()=>FrameDefinitionEdit.Begin(app,cad.Document,"Default",12,pin,"frame","capture",token,null,2),"unsupported_version");
            Reject(()=>FrameDefinitionEdit.Begin(app,cad.Document,"Other",12,pin,"frame","remove",token),"wrong_configuration");
            Reject(()=>FrameDefinitionEdit.Begin(app,cad.Document,"Default",12,pin,"other","remove",token),"wrong_frame");
            Reject(()=>FrameDefinitionEdit.Begin(app,cad.Document+"x","Default",12,pin,"frame","remove",token),"wrong_document");
            Reject(()=>begin("invalid"),"invalid_mode");
            Reject(()=>FrameDefinitionEdit.Begin(app,cad.Document,"Default",12,pin,"frame","hull",token,
                new FrameHullSettings {WeldMetres=double.NaN}),"invalid_hull");
            using(var stop=new CancellationTokenSource())
            {
                var request=FrameDefinitionEdit.Begin(app,cad.Document,"Default",12,pin,"frame","remove",stop.Token);
                stop.Cancel();
                try { request.Commit(); throw new Exception("Accepted cancelled edit"); }
                catch(OperationCanceledException) { Console.WriteLine("PASS cancellation"); }
            }
            var changed=begin("capture");
            Select(cad,2);
            Reject(()=>changed.Commit(),"stale_selection");
            var foreign=begin("capture");
            cad.ForeignOccurrence=true;
            Reject(()=>begin("capture"),"foreign_body");
            Reject(()=>foreign.Commit(),"foreign_body");
            cad.ForeignOccurrence=false;
            cad.SelectEdge=true;
            var edge=begin("capture");
            Require(edge.CapturedBodyIds.Single()==BodyId("Aw=="),"Edge lost its owning occurrence");
            cad.ForeignEdge=true;
            Reject(()=>begin("capture"),"foreign_body");
            Reject(()=>edge.Commit(),"stale_selection");
            cad.ForeignEdge=false;
            cad.SelectEdge=false;
            var lightweight=begin("capture");
            Select(cad,0);
            cad.SelectionMark=37;
            cad.Lightweight=true;
            Reject(()=>lightweight.Commit(),"stale_selection");
            Require(cad.Loads==1 && ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]) &&
                cad.SelectionMark==37 && Digest(path)==pin && !File.Exists(path+".bak"),
                "Loading a reviewed occurrence lost the changed selection, mark or saved revision");
            cad.SelectionMark=0;
            Select(cad,1);
            var stale=begin("remove");
            cad.Stamp++;
            Reject(()=>stale.Commit(),"stale_document");
            cad.Stamp--;
            File.AppendAllText(path," ");
            var newer=Digest(path);
            Reject(()=>stale.Commit(),"stale_frame");
            Require(newer==Digest(path),"Overwrote revision");
            File.WriteAllBytes(path,input);
            using(var editor=(Form)New("UI.FrameWorkflow",app,app.ActiveDoc,settings))
            {
                editor.Show();
                Application.DoEvents();
                Confirm(editor,false,null);
                Require(Get(editor,"LastFrameEdit")==null && pin==Digest(path),"Cancel wrote definition");
                Confirm(editor,true,()=>Select(cad,2));
                Require(Get(editor,"LastFrameEdit")==null && pin==Digest(path) &&
                    ((Control)Field(editor,"status")).Text.Contains("stale_selection"),"Stale modal selection saved");
                Click(editor,Children(editor).OfType<Button>().Single(b=>b.Name=="ResetHullDefaults"));
                cad.Stamp++;
                Pump(()=>!((System.Windows.Forms.Timer)Field(editor,"saveTimer")).Enabled);
                Require(pin==Digest(path) && Get(editor,"LastFrameEdit")==null &&
                    ((Control)Field(editor,"status")).Text.Contains("stale_document"),"Timer used another document revision");
                cad.Stamp--;
                Click(editor,Children(editor).OfType<Button>().Single(b=>b.Name=="ResetHullDefaults"));
                File.AppendAllText(path," ");
                var external=Digest(path);
                Pump(()=>!((System.Windows.Forms.Timer)Field(editor,"saveTimer")).Enabled);
                Require(external==Digest(path) && Get(editor,"LastFrameEdit")==null &&
                    ((Control)Field(editor,"status")).Text.Contains("stale_frame"),"Timer overwrote intervening change");
                File.WriteAllBytes(path,input);
            }
            Require(!File.Exists(path+".bak") && pin==Digest(path),"Refusal changed files");
            foreach(var mode in new[]{"hull","capture"})
            foreach(var invalid in new[]{
                new FrameHullSettings {ProxyDivisor=0.0005},new FrameHullSettings {ProxyOffsetRatio=0.0005},
                new FrameHullSettings {ProxyDivisor=1000001},new FrameHullSettings {ProxyOffsetRatio=1000001},
                new FrameHullSettings {OffsetMetres=1000.01},new FrameHullSettings {WeldMetres=1000.01},
                new FrameHullSettings {SymmetryMergeDistanceMetres=1000.01}})
            {
                Reject(()=>FrameDefinitionEdit.Begin(app,cad.Document,"Default",12,pin,"frame",mode,token,invalid),"invalid_hull");
                Require(!File.Exists(path+".bak") && pin==Digest(path),"Invalid settings changed files");
            }
            foreach(var mode in new[]{"hull","capture"})
            foreach(var high in new[]{false,true})
            {
                File.WriteAllBytes(path,input);
                var grid=high?100:2;
                var distance=high?1000:0;
                var proxy=high?1000000:0.001;
                var limits=new FrameHullSettings {Width=grid,Height=grid,Length=grid,Symmetry=false,
                    WeldMetres=distance,OffsetMetres=distance,SymmetryMergeDistanceMetres=distance,
                    ProxyDivisor=proxy,ProxyOffsetRatio=proxy};
                var saved=FrameDefinitionEdit.Begin(app,cad.Document,"Default",12,pin,"frame",mode,token,limits).Commit();
                using(var editor=(Form)New("UI.FrameWorkflow",app,app.ActiveDoc,settings))
                {
                    editor.Show();
                    Application.DoEvents();
                    Func<string,decimal> number=name=>((NumericUpDown)editor.Controls.Find("Hull"+name,true).Single()).Value;
                    Require(number("Width")==grid && number("Height")==grid && number("Length")==grid &&
                        number("Offset")==distance && number("Weld")==distance && number("SymmetryMergeDistance")==distance &&
                        number("ProxyDivisor")== (decimal)proxy && number("ProxyOffsetRatio")== (decimal)proxy &&
                        Digest(path)==saved.SavedSha256 && Digest(path+".bak")==pin,"Cannot reopen "+mode+" limits");
                }
            }
            Console.WriteLine("PASS reopened both hull limits for capture and hull updates");
            File.WriteAllBytes(path,input);
            cad.SelectEdge=true;
            var edgeReceipt=begin("capture").Commit();
            cad.SelectEdge=false;
            Require(edgeReceipt.CapturedBodyIds.Single()==BodyId("Aw==") && Digest(path+".bak")==pin &&
                Digest(path)==edgeReceipt.SavedSha256 && File.ReadAllText(path).Contains("Aw=="),
                "Saved the part body instead of the occurrence body");
            Console.WriteLine("PASS assembly edge maps its part-context body to the owning occurrence");
            foreach(var mode in new[]{"capture","hull","remove"})
            {
                File.WriteAllBytes(path,input);
                Select(cad,1);
                var edit=begin(mode);
                if(mode=="capture")
                {
                    Require(edit.CapturedBodyIds.Single()==BodyId("Ag==") && edit.Hull.Width==5,"Reviewed capture");
                    edit.CapturedBodyIds[0]="other";
                    edit.Hull.Width=1;
                }
                var client=edit.Commit();
                Reject(()=>edit.Commit(),"expired_edit");
                Require(client.FrameId=="frame" && client.InputSha256==pin && client.SavedSha256==Digest(path) &&
                    Digest(path+".bak")==pin && client.Changed && client.PreviousReferenceCount==1 &&
                    client.SavedReferenceCount==(mode=="remove"?0:1),"Client receipt "+mode);
                CheckSaved(path,mode);
                File.WriteAllBytes(path,input);
                using(var editor=(Form)New("UI.FrameWorkflow",app,app.ActiveDoc,settings))
                {
                    editor.Show();
                    Application.DoEvents();
                    if(mode=="capture")Confirm(editor,true,null);
                    else if(mode=="remove")Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text=="Remove assignment"));
                    else
                    {
                        Click(editor,Children(editor).OfType<Button>().Single(b=>b.Name=="ResetHullDefaults"));
                        Pump(()=>!((System.Windows.Forms.Timer)Field(editor,"saveTimer")).Enabled);
                    }
                    var actual=Get(editor,"LastFrameEdit");
                    Require(Json.Serialize(client)==Json.Serialize(actual) && Digest(path)==client.SavedSha256 &&
                        Digest(path+".bak")==pin,"Different "+mode+": "+((Control)Field(editor,"status")).Text);
                    File.WriteAllText(Path.Combine(folder,mode+".receipt.json"),Json.Serialize(actual));
                }
                CheckSaved(path,mode);
                Require(Digest(project)==untouched && !File.Exists(project+".bak") && cad.Writes==0,"Edit changed project or CAD");
                Console.WriteLine("PASS saved "+mode);
            }
        }
    }
}
