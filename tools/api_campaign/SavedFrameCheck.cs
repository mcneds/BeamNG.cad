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

public static class SavedFrameCheck
{
    const string Owner = "11223344556677889900aabbccddeeff";
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(SavedFrame).Assembly.GetType("BeamNG.Cad."+name,true); }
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

    static void CompareAssignment(MaterialAssemblyFixture cad,string path,string prep,string id,string reference,bool first)
    {
        var original = File.ReadAllBytes(path);
        var pin = Digest(path);
        var rev = Digest(prep);
        var client = SavedFrame.Assign(cad.App,cad.Document,"Default",12,id,rev,path,Owner,pin,CancellationToken.None);
        Require(client.ComponentId=="frame" && client.FrameId==id && client.RequiresCalibration &&
            client.PreviousBodyIds.SequenceEqual(first?new string[0]:new[]{BodyId("Aw==")}) &&
            client.BodyIds.SequenceEqual(new[]{BodyId(reference)}) && client.Grid.SequenceEqual(new[]{5,7,9}) &&
            client.OffsetMetres==0.012 && client.WeldMetres==0.17 && client.SymmetryMergeDistanceMetres==0.0003 &&
            client.ProxyDivisor==6.5 && client.ProxyOffsetRatio==90 && client.Symmetry && client.SymmetryBisectFlip &&
            client.Orientation=="X-ZY" && client.CoordinateConvention=="solidworks-y-up-to-beamng-z-up-v1" &&
            client.SavedProjectSha256==Digest(path) && Digest(path+".bak")==pin && rev==Digest(prep),"Assignment receipt");
        var settings=New("UI.ExporterSettings",Path.Combine(Path.GetDirectoryName(path),"settings.xml"));
        File.WriteAllBytes(path,original);
        using(var form=(Form)New("UI.ComponentWorkflow",cad.App,cad.App.ActiveDoc,settings))
        {
            form.Show();
            Call(form,"ShowStage","Components");
            Application.DoEvents();
            if(first)
            {
                ((ListBox)Field(form,"components")).SelectedIndex=-1;
                var role=(ComboBox)Field(form,"mvpRole");
                role.SelectedItem=role.Items.Cast<object>().Single(r=>(string)Field(r,"Id")=="frame");
            }
            else Call(form,"FocusComponent","frame");
            var button=(Button)form.Controls.Find("UseSavedFrame",true).Single();
            using(var timer=new System.Windows.Forms.Timer {Interval=40})
            {
                timer.Tick+=(s,e)=>{
                    var window=GetActiveWindow();
                    var title=new StringBuilder(100);
                    GetWindowText(window,title,100);
                    // Choosing Frame while a different group is selected can
                    // prompt to edit that group. Decline that unrelated edit.
                    if(title.ToString()=="Pending component changes")
                        PostMessage(window,0x111,new IntPtr(7),IntPtr.Zero);
                };
                timer.Start();
                Click(form,button);
            }
            Pump(()=>Field(form,"cancel")==null);
            var receipt=Get(form,"LastSavedFrame");
            Require(Json.Serialize(client)==Json.Serialize(receipt) && Digest(path)==client.SavedProjectSha256 &&
                Digest(path+".bak")==pin && Digest(prep)==rev,"Assignment differs "+((Control)Field(form,"status")).Text);
            File.WriteAllText(Path.Combine(Path.GetDirectoryName(path),id+".receipt.json"),Json.Serialize(receipt));
        }
        var project=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(path));
        var rows=((System.Collections.IEnumerable)project["Components"]).Cast<System.Collections.Generic.Dictionary<string,object>>();
        var group=rows.Single(c=>(string)c["Id"]=="frame");
        var hull=(System.Collections.Generic.Dictionary<string,object>)group["Hull"];
        Require(rows.Count()==2 && (string)group["MvpRole"]=="frame" && (string)group["Template"]=="calibrated_frame" &&
            (string)group["Configuration"]=="Default" && (string)group["CadSourceDocument"]==cad.Document &&
            ((System.Collections.IEnumerable)group["BodyIds"]).Cast<string>().Single()==BodyId(reference) &&
            (int)hull["Height"]==7 && Convert.ToDouble(hull["Weld"])==0.17 && (bool)hull["Symmetry"],"Reopened state");
        Console.WriteLine("PASS assignment "+id);
    }

    public static void Run(string folder)
    {
        using(var host=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            var path=Prepare(folder,cad);
            var prep=cad.Document+".truemesh-prep.json";
            var rev=Digest(prep);
            var pin=Digest(path);
            var app=cad.App;
            var token=CancellationToken.None;
            Action previous=()=>{cad.Selected.Clear();cad.Selected.Add(cad.Bodies[0]);};
            Action selected=()=>Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[2]),"Wrong highlight");
            previous();
            var client=SavedFrame.Show(app,cad.Document,"Default",12,"frame",rev,token);
            selected();
            Require(client.SelectedItemCount==1 && client.BodyIds.Single()==BodyId("Aw=="),"Show receipt");
            previous();
            var command=TypeOf("MainSwAddIn").GetMethod("ShowSavedFrame",BindingFlags.NonPublic|BindingFlags.Static);
            var result=command.Invoke(null,new object[]{app,app.ActiveDoc});
            selected();
            Require(Json.Serialize(result)==Json.Serialize(client),"Command differs");
            var settings=New("UI.ExporterSettings",Path.Combine(folder,"frame.xml"));
            using(var editor=(Form)New("UI.FrameWorkflow",app,app.ActiveDoc,settings))
            {
                editor.Show();
                previous();
                Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text=="Show saved selection"));
                selected();
                Require(Json.Serialize(Get(editor,"LastFrameHighlight"))==Json.Serialize(client),"Frame editor differs");
                foreach (bool missing in new[]{true,false})
                {
                    previous();
                    cad.MissingOwner=missing;
                    cad.WrongHighlightOwner=!missing;
                    Reject(()=>SavedFrame.Show(app,cad.Document,"Default",12,"frame",rev,token),"selection_failed");
                    Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]),"Client lost previous selection");
                    try { command.Invoke(null,new object[]{app,app.ActiveDoc}); throw new Exception("Command accepted foreign owner"); }
                    catch(TargetInvocationException error) {
                        Require(error.GetBaseException().Message.StartsWith("selection_failed:"),"Command owner refusal");
                    }
                    Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]),"Command lost previous selection");
                    Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text=="Show saved selection"));
                    Require(Get(editor,"LastFrameHighlight")==null && ((Control)Field(editor,"status")).Text.StartsWith("selection_failed:") &&
                        ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]),"Frame editor accepted foreign occurrence");
                    cad.MissingOwner=cad.WrongHighlightOwner=false;
                    Console.WriteLine("PASS all three callers restored selection for "+(missing?"missing":"wrong")+" owner");
                }
                previous();
                cad.Lightweight=true;
                var loaded=SavedFrame.Load(app,cad.Document,"Default",12,"frame",rev,token);
                Require(!cad.Lightweight && cad.Loads==1 && loaded.Operation=="frame.loadSaved" &&
                    loaded.Materials.Bodies.Single().BodyId==BodyId("Aw==") &&
                    loaded.Materials.Bodies.Single().DensityKgPerM3==7850 &&
                    ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]),"Client lightweight load");
                cad.Lightweight=true;
                Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text=="Load frame data"));
                Require(!cad.Lightweight && cad.Loads==2 && Json.Serialize(Get(editor,"LastFrameLoad"))==Json.Serialize(loaded) &&
                    ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]),"Different frame load");
                File.WriteAllText(Path.Combine(folder,"load.receipt.json"),Json.Serialize(loaded));
                var bytes=File.ReadAllBytes(prep);
                File.WriteAllText(prep,File.ReadAllText(prep).Replace("Aw==","Ag=="));
                try { Call(editor,"ShowSavedSelection"); throw new Exception("Accepted changed selection"); }
                catch(TargetInvocationException e){Require(e.GetBaseException().Message.StartsWith("stale_frame:"),"Stale editor");}
                cad.Lightweight=true;
                Reject(()=>SavedFrame.Load(app,cad.Document,"Default",12,"frame",rev,token),"stale_frame");
                Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text=="Load frame data"));
                Require(cad.Lightweight && cad.Loads==2 && Get(editor,"LastFrameLoad")==null &&
                    Get(editor,"LastFrameMaterials")==null,"Stale input loaded bodies");
                cad.Lightweight=false;
                File.WriteAllBytes(prep,bytes);
            }
            Require(rev==Digest(prep)&&pin==Digest(path),"Show wrote an input");
            File.WriteAllText(Path.Combine(folder,"show.receipt.json"),Json.Serialize(client));
            Console.WriteLine("PASS frame and command highlight");
            previous();
            Action assign=()=>SavedFrame.Assign(app,cad.Document,"Default",12,"frame",rev,path,Owner,pin,token);
            Reject(()=>SavedFrame.Show(app,cad.Document,"Default",12,"frame",rev,token,2),"unsupported_version");
            Reject(()=>SavedFrame.Assign(app,cad.Document,"Default",12,"frame",rev,path,Owner,pin,token,2),"unsupported_version");
            cad.Lightweight=true;
            var count=cad.Loads;
            Action unchanged=()=>Require(cad.Loads==count && cad.Lightweight && ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]) &&
                Digest(path)==pin && !File.Exists(path+".bak"),"Project refusal resolved lightweight CAD or changed files");
            Reject(()=>SavedFrame.Assign(app,cad.Document,"Default",12,"frame",rev,path,"foreign",pin,token),"wrong_identity");
            unchanged();
            Reject(()=>SavedFrame.Assign(app,cad.Document,"Default",12,"frame",rev,path,Owner,new string('0',64),token),"stale_project");
            unchanged();
            Reject(()=>SavedFrame.Assign(app,cad.Document,"Default",12,"frame",new string('0',64),path,Owner,pin,token),"stale_frame");
            Reject(()=>SavedFrame.Show(app,cad.Document,"Default",12,"other",rev,token),"wrong_frame");
            cad.Stamp++;
            Reject(assign,"stale_document");
            cad.Stamp--;
            cad.Configuration="Other";
            Reject(assign,"wrong_configuration");
            cad.Configuration="Default";
            unchanged();
            cad.Lightweight=false;
            cad.ForeignOccurrence=true;
            Reject(assign,"foreign_body");
            cad.ForeignOccurrence=false;
            cad.FailHighlight=true;
            try { SavedFrame.Show(app,cad.Document,"Default",12,"frame",rev,token); throw new Exception("Accepted failed selection"); }
            catch(InvalidOperationException error){if(!error.Message.Contains("highlighted"))throw;}
            cad.FailHighlight=false;
            var link=Path.Combine(folder,"working-assembly.json");
            File.WriteAllText(link,Json.Serialize(new {Format="beamng-association-assembly",Version=5,Status="completed",
                Project=path,SourceProject=Path.Combine(folder,"source.json"),Assembly=cad.Document}));
            cad.Lightweight=true;
            Reject(assign,"source_project");
            unchanged();
            File.Move(link,Path.Combine(folder,"reviewed-link.json"));
            Require(rev==Digest(prep)&&pin==Digest(path)&&!File.Exists(path+".bak")&&
                ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]),"Refusal changed inputs or selection");
            var prepBytes=File.ReadAllBytes(prep);
            try
            {
                File.WriteAllText(prep,File.ReadAllText(prep).Replace("Aw==","AQ=="));
                try
                {
                    SavedFrame.Assign(app,cad.Document,"Default",12,"frame",Digest(prep),path,Owner,pin,token);
                    throw new Exception("Accepted another group's body");
                }
                catch(InvalidOperationException error){if (!error.Message.Contains("already belong"))throw;}
                unchanged();
                File.WriteAllBytes(prep,prepBytes);
                File.WriteAllText(prep,File.ReadAllText(prep).Replace("X-ZY","XYZ"));
                var legacy=Digest(prep);
                Reject(()=>SavedFrame.Assign(app,cad.Document,"Default",12,"frame",legacy,path,Owner,pin,token),"stale_frame");
                Require(legacy==Digest(prep)&&!File.Exists(prep+".bak")&&
                    Directory.GetFiles(folder,"*.coordinates-*.bak").Length==0,"Migrated on rejection");
            }
            finally { File.WriteAllBytes(prep,prepBytes); }
            Require(pin==Digest(path)&&!File.Exists(path+".bak"),"Conflicting selection changed project");
            unchanged();
            cad.Lightweight=false;
            CompareAssignment(cad,path,prep,"frame","Aw==",true);
            var ownedBytes=File.ReadAllBytes(path);
            var ownedBackup=Digest(path+".bak");
            var state=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(path));
            var owners=((System.Collections.IEnumerable)state["Components"]).Cast<System.Collections.Generic.Dictionary<string,object>>();
            owners.Single(c=>(string)c["Id"]=="frame")["CadSourceDocument"]=cad.Document+".foreign";
            File.WriteAllText(path,Json.Serialize(state));
            var foreign=Digest(path);
            previous();
            count=cad.Loads;
            cad.Lightweight=true;
            Reject(()=>SavedFrame.Assign(app,cad.Document,"Default",12,"frame",rev,path,Owner,foreign,token),"wrong_owner");
            Require(cad.Loads==count && cad.Lightweight && ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]) &&
                Digest(path)==foreign && Digest(path+".bak")==ownedBackup,"Foreign group loaded CAD or changed files");
            cad.Lightweight=false;
            File.WriteAllBytes(path,ownedBytes);
            Console.WriteLine("PASS zero lightweight loads for invalid project and saved owner");
            File.WriteAllText(prep,File.ReadAllText(prep).Replace("Aw==","Ag==").Replace("\"Id\":\"frame\"","\"Id\":\"replacement\""));
            CompareAssignment(cad,path,prep,"replacement","Ag==",false);
            using(var form=(Form)New("UI.ComponentWorkflow",app,app.ActiveDoc,settings))
            {
                form.Show();
                Call(form,"ShowStage","Components");
                Call(form,"FocusComponent","frame");
                Application.DoEvents();
                var saved=Digest(path);
                var backup=Digest(path+".bak");
                var original=File.ReadAllBytes(prep);
                try
                {
                    File.AppendAllText(prep," ");
                    Click(form,(Button)form.Controls.Find("UseSavedFrame",true).Single());
                    Pump(()=>Field(form,"cancel")==null);
                    Require(Get(form,"LastSavedFrame")==null && ((Control)Field(form,"status")).Text.Contains("stale_frame") &&
                        saved==Digest(path) && backup==Digest(path+".bak"),"Accepted a changed definition");
                }
                finally { File.WriteAllBytes(prep,original); }
            }
            Require(cad.Writes==0,"CAD materials changed");
            Console.WriteLine("PASS stale editor, conflicting body and read-only migration refusal");
        }
    }
}
