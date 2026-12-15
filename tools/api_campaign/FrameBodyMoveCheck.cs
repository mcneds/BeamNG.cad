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

public static class FrameBodyMoveCheck
{
    const string Owner = "11223344556677889900aabbccddeeff";
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(FrameBodyMove).Assembly.GetType("BeamNG.Cad."+name,true); }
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

    static string Prepare(string folder,MaterialAssemblyFixture cad,bool toTabs)
    {
        var project = cad.Document+".beamng-project.json";
        File.WriteAllText(cad.Document, "Managed assembly");
        var frameRefs=toTabs ? new[]{"AQ==","Ag=="} : new[]{"AQ=="};
        var tabRefs=toTabs ? new[]{"Aw=="} : new[]{"Ag==","Aw=="};
        File.WriteAllText(project,Json.Serialize(new {
            Version=4,Identity=new {id=Owner,@namespace="mass_11223344"},SourceDocument=cad.Document,
            Components=new object[]{
                new {Id="structure",Name="Calibrated frame",Template="calibrated_frame",MvpRole="frame",Configuration="Default",
                    CadSourceDocument=cad.Document,Selections=frameRefs.Select(Pick).ToArray(),BodyIds=frameRefs.Select(BodyId).ToArray()},
                new {Id="supports",Name="Tabs",Template="bulk",MvpRole="accessory",Configuration="Default",
                    FrameAttachment="fixed",CadSourceDocument=cad.Document,Selections=tabRefs.Select(Pick).ToArray(),BodyIds=tabRefs.Select(BodyId).ToArray()}
            }
        }));
        var hull=new {Width=5,Height=7,Length=9,Offset=0.012,Weld=0.17,ProxyDivisor=6.5,ProxyOffsetRatio=90,
            Symmetry=true,SymmetryBisectFlip=true,SymmetryMergeDistance=0.0003,Orientation="X-ZY",CoordinateConvention="solidworks-y-up-to-beamng-z-up-v1"};
        File.WriteAllText(cad.Document+".truemesh-prep.json",Json.Serialize(new {
            Format="beamng-cad-preparation",Version=1,SourceDocument=cad.Document,
            Assignments=new object[]{
                new {Id="frame",Role="frame",Configuration="Default",Selections=frameRefs.Select(Pick).ToArray(),Hull=hull},
                new {Id="other",Role="frame",Configuration="Alternate",Selections=new[]{Pick("Aw==")},Hull=hull}
            }
        }));
        return project;
    }

    static void CheckRollback(string prep,string project)
    {
        var targets = new[]{ prep, project };
        var batch = New("Preparation.SavedFileBatch",
            new Func<InvalidDataException>(()=>new InvalidDataException("changed")), "frame_recovery_required");
        foreach(var path in targets)
        {
            File.WriteAllText(path+".bak","earlier "+Path.GetFileName(path));
            Call(batch,"Plan",path,Digest(path),File.ReadAllBytes(path).Concat(new byte[]{32}).ToArray(),true);
        }
        var paths=targets.Concat(targets.Select(t=>t+".bak")).ToArray();
        var before=paths.Select(Digest).ToArray();
        var changes=(System.Collections.IEnumerable)Field(batch,"writes");
        foreach(var change in changes)Call(change,"Stage");
        bool refused=false;
        using(File.OpenRead(project))
        {
            try { Call(batch,"Publish",new Action(()=>{})); }
            catch(TargetInvocationException e) {refused=e.InnerException is IOException;}
        }
        foreach(var change in changes)Call(change,"Cleanup");
        Require(refused && paths.Select(Digest).SequenceEqual(before),"Late project failure left a partial move");
        Console.WriteLine("PASS late project replace refused and preparation and backups restored");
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

    static void Confirm(Form editor,bool toTabs,bool accept,Action before)
    {
        bool answered=false;
        using(var timer=new System.Windows.Forms.Timer {Interval=25})
        {
            timer.Tick+=(s,e)=>{
                var window=GetActiveWindow();
                var caption=new StringBuilder(100);
                GetWindowText(window,caption,100);
                if(caption.ToString()!="Move CAD bodies")return;
                timer.Stop();
                if(before!=null)before();
                answered=PostMessage(window,0x111,new IntPtr(accept?1:2),IntPtr.Zero);
            };
            timer.Start();
            Click(editor,Children(editor).OfType<Button>().Single(item=>item.Text==(toTabs?"Move selection to Tabs":"Move selection to Frame")));
        }
        Require(answered,"No confirmation: "+((Control)Field(editor,"status")).Text);
    }

    static void CheckSaved(string prep, string project, FrameBodyMoveReceipt receipt, bool toTabs)
    {
        var f = (toTabs ? new[]{"AQ=="} : new[]{"AQ==","Ag=="}).Select(BodyId).OrderBy(x=>x).ToArray();
        var t = (toTabs ? new[]{"Ag==","Aw=="} : new[]{"Aw=="}).Select(BodyId).OrderBy(x=>x).ToArray();
        Require(receipt.ProjectId==Owner && receipt.FrameId=="frame" && receipt.FrameGroupId=="structure" &&
            receipt.TabsGroupId=="supports" && receipt.MovedBodyIds.Single()==BodyId("Ag==") &&
            receipt.FrameBodyIds.SequenceEqual(f) && receipt.TabsBodyIds.SequenceEqual(t) &&
            receipt.SavedPreparationSha256==Digest(prep) && receipt.SavedProjectSha256==Digest(project) &&
            receipt.InputPreparationSha256==Digest(prep+".bak") && receipt.InputProjectSha256==Digest(project+".bak"),
            "Owner or revision mismatch");
        var assignments=(System.Collections.IList)Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(prep))["Assignments"];
        var first=(System.Collections.Generic.Dictionary<string,object>)assignments[0];
        var hull=(System.Collections.Generic.Dictionary<string,object>)first["Hull"];
        Require(Convert.ToDouble(hull["Weld"])==0.17 && Json.Serialize(assignments[1]).Contains("Alternate") &&
            Json.Serialize(assignments[1]).Contains("Aw==") && Json.Serialize(first["Selections"]).Contains("Ag==")!=toTabs,
            "Reopened preparation lost hull or configuration");
        var groups=(System.Collections.IList)Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(project))["Components"];
        foreach(System.Collections.Generic.Dictionary<string,object> group in groups)
        {
            bool frame=(string)group["Id"]=="structure";
            Require(((System.Collections.IList)group["BodyIds"]).Cast<string>().OrderBy(x=>x).SequenceEqual(frame?f:t) &&
                Json.Serialize(group["Selections"]).Contains("Ag==")==(frame!=toTabs),"Reopened assignment");
        }
    }

    static void Standalone(string folder,IntPtr handle)
    {
        var root=Directory.CreateDirectory(Path.Combine(folder,"standalone")).FullName;
        var cad=new MaterialAssemblyFixture(root,handle);
        var path=Prepare(root,cad,true);
        Select(cad,1);
        Func<string[]> state=()=>Directory.GetFiles(root,"*",SearchOption.AllDirectories).OrderBy(file=>file)
            .Select(file=>file+" "+Digest(file)).ToArray();
        var before=state();
        using(var editor=(Form)New("UI.FrameWorkflow",cad.App,cad.App.ActiveDoc,New("UI.ExporterSettings",Path.Combine(root,"empty.xml"))))
        {
            editor.Show();
            Application.DoEvents();
            Confirm(editor,true,false,null);
            Require(Get(editor,"LastBodyMove")==null,"Cancelled move produced a receipt");
        }
        Require(before.SequenceEqual(state()),"Cancel created settings, choices, profile or project");
        File.Move(path,path+".original");
        before=state();
        using(var editor=(Form)New("UI.FrameWorkflow",cad.App,cad.App.ActiveDoc,New("UI.ExporterSettings",Path.Combine(root,"absent.xml"))))
        {
            editor.Show();
            Application.DoEvents();
            Click(editor,Children(editor).OfType<Button>().Single(b=>b.Text=="Move selection to Tabs"));
            Require(((Control)Field(editor,"status")).Text.Contains("missing_project"),"Missing project was not refused");
        }
        Require(before.SequenceEqual(state()),"Missing project created a project, profile or preferences");
        Console.WriteLine("PASS standalone cancellation and missing project without writes");
    }

    static void Dependencies(MaterialAssemblyFixture cad,string project,string prep,bool toTabs)
    {
        var files=new[]{project,prep,project+".bak",prep+".bak"};
        Func<string,string> pin=file=>File.Exists(file)?Digest(file):null;
        var bytes=File.ReadAllBytes(project);
        var input=File.ReadAllBytes(prep);
        var owner=toTabs?"structure":"supports";
        Func<FrameBodyMove> begin=()=>FrameBodyMove.Begin(cad.App,cad.Document,"Default",12,"frame",
            Digest(prep),project,Owner,Digest(project),toTabs?"tabs":"frame",CancellationToken.None);
        Action<string> refused=code=>{
            var expected=files.Select(pin).ToArray();
            Reject(()=>begin(),code);
            Require(expected.SequenceEqual(files.Select(pin)),"Rejected "+code+" changed a project or preparation revision");
        };
        Select(cad,1);
        var source=File.ReadAllText(project);
        File.WriteAllText(project,source.Replace("\"MvpRole\":\"frame\"","\"MvpRole\":\"accessory\""));
        refused("ambiguous_frame");
        File.WriteAllText(project,source.Replace("\"Id\":\"supports\"","\"Id\":\"frame\""));
        refused("wrong_owner");
        var data=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(source);
        Func<string,object> anchors=reference=>new[]{new {Id="datum",ComponentId=owner,ComponentReference=reference,
            BodyReferences=new string[]{null},Status="resolved",Position=new double[]{0,0,0}}};
        data["Anchors"]=anchors("AA==");
        File.WriteAllText(project,Json.Serialize(data));
        Require(begin().MovedBodyIds.Length==1,"A retained occurrence lost its mount");
        cad.SecondOccurrence=true;
        Func<string,string> split=text=>text.Replace("\"Reference\":\"Ag==\",\"ComponentReference\":\"AA==\"",
            "\"Reference\":\"Ag==\",\"ComponentReference\":\"BQ==\"")
            .Replace(BodyId("Ag=="),"body_"+Hash(Encoding.UTF8.GetBytes("BQ==|Ag==")).Substring(0,24));
        File.WriteAllText(prep,split(File.ReadAllText(prep)));
        data["Anchors"]=anchors("BQ==");
        File.WriteAllText(project,split(Json.Serialize(data)));
        refused("point_in_use");
        data.Remove("Anchors");
        foreach(var scan in new object[]{
            new {Placements=new[]{new {ComponentId=owner,ComponentReference="BQ=="}}},
            new {Mates=new[]{new {Id="hinge",Entities=new[]{new {ComponentId=owner,ComponentReference="BQ=="}}}}}
        })
        {
            data["JointWorkspace"]=scan;
            File.WriteAllText(project,split(Json.Serialize(data)));
            refused("scan_in_use");
        }
        if(!toTabs)
        {
            // Returning an unrelated Tabs body flattens the destination's
            // whole subassembly into two body selections on its child.
            data.Remove("JointWorkspace");
            var groups=(System.Collections.IList)data["Components"];
            var frame=(System.Collections.Generic.Dictionary<string,object>)groups[0];
            var tabs=(System.Collections.Generic.Dictionary<string,object>)groups[1];
            var parent=new[]{new {Kind="component",Reference="CA==",Name="Subassembly-1"}};
            frame["Selections"]=parent;
            frame["BodyIds"]=new[]{BodyId("AQ=="),BodyId("Aw==")};
            tabs["Selections"]=new[]{Pick("Ag==")};
            tabs["BodyIds"]=new[]{BodyId("Ag==")};
            var preparation=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(prep));
            var rows=(System.Collections.IList)preparation["Assignments"];
            ((System.Collections.Generic.Dictionary<string,object>)rows[0])["Selections"]=parent;
            File.WriteAllText(prep,Json.Serialize(preparation));
            owner="structure";
            data["Anchors"]=anchors("AA==");
            File.WriteAllText(project,split(Json.Serialize(data)));
            Require(begin().MovedBodyIds.Length==1,"Child occurrence datum should survive flattening");
            data["Anchors"]=anchors("CA==");
            File.WriteAllText(project,split(Json.Serialize(data)));
            refused("point_in_use");
            Console.WriteLine("PASS nested destination datum and retained leaf");
        }
        cad.SecondOccurrence=false;
        File.WriteAllBytes(project,bytes);
        File.WriteAllBytes(prep,input);
        Console.WriteLine("PASS frame role, ID and occurrence-dependent record guards");
    }

    public static void Run(string folder)
    {
        using(var host=new Form())
        {
            Standalone(folder,host.Handle);
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            var app=cad.App;
            var prep=cad.Document+".truemesh-prep.json";
            var settings=New("UI.ExporterSettings",Path.Combine(folder,"profile.xml"));
            foreach(var toTabs in new[]{true,false})
            {
                string destination=toTabs?"tabs":"frame";
                var project=Prepare(folder,cad,toTabs);
                Dependencies(cad,project,prep,toTabs);
                if(toTabs)CheckRollback(prep,project);
                var before=new[]{File.ReadAllBytes(prep),File.ReadAllBytes(project)};
                var pins=new[]{Digest(prep),Digest(project)};
                var backups=new[]{Digest(prep+".bak"),Digest(project+".bak")};
                Action restore=()=>{File.WriteAllBytes(prep,before[0]);File.WriteAllBytes(project,before[1]);};
                Select(cad,1);
                Func<FrameBodyMove> begin=()=>FrameBodyMove.Begin(app,cad.Document,"Default",12,"frame",pins[0],project,Owner,pins[1],destination,CancellationToken.None);
                Reject(()=>FrameBodyMove.Begin(app,cad.Document,"Default",12,"frame",pins[0],project,Owner,pins[1],destination,CancellationToken.None,2),"unsupported_version");
                Reject(()=>FrameBodyMove.Begin(app,cad.Document,"Default",12,"wrong",pins[0],project,Owner,pins[1],destination,CancellationToken.None),"stale_frame");
                Reject(()=>FrameBodyMove.Begin(app,cad.Document,"Default",12,"frame",pins[0],project,"other",pins[1],destination,CancellationToken.None),"wrong_project");
                var data=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(project));
                data["JointWorkspace"]=new {Members=new[]{new {Id="joint-member",ComponentId=toTabs?"structure":"supports",
                    BodyIds=new[]{BodyId("Ag==")}}}};
                File.WriteAllText(project,Json.Serialize(data));
                var protectedPin=Digest(project);
                Reject(()=>FrameBodyMove.Begin(app,cad.Document,"Default",12,"frame",pins[0],project,Owner,protectedPin,destination,CancellationToken.None),"body_in_use");
                Require(protectedPin==Digest(project),"Moved protected joint member");
                restore();
                cad.ForeignOccurrence=true;
                Reject(()=>begin(),"foreign_body");
                cad.ForeignOccurrence=false;
                if(toTabs)
                {
                    cad.Selected.Add(cad.Bodies[0]);
                    Reject(()=>begin(),"empty_frame");
                    Select(cad,1);
                }
                var stale=begin();
                cad.Stamp++;
                Reject(()=>stale.Commit(),"stale_document");
                cad.Stamp--;
                stale=begin();
                Select(cad,toTabs?2:0);
                Reject(()=>stale.Commit(),"stale_selection");
                Reject(()=>begin(),"wrong_owner");
                Select(cad,1);
                stale=begin();
                File.AppendAllText(project," ");
                Reject(()=>stale.Commit(),"stale_project");
                Require(Digest(prep)==pins[0] && File.ReadAllBytes(project).SequenceEqual(before[1].Concat(new byte[]{32})),"Project conflict");
                restore();
                stale=begin();
                File.AppendAllText(prep," ");
                Reject(()=>stale.Commit(),"stale_frame");
                Require(Digest(project)==pins[1] && File.ReadAllBytes(prep).SequenceEqual(before[0].Concat(new byte[]{32})),"Preparation conflict");
                restore();
                using(var editor=(Form)New("UI.FrameWorkflow",app,app.ActiveDoc,settings))
                {
                    editor.Show();
                    Application.DoEvents();
                    Confirm(editor,toTabs,false,null);
                    var pending=editor.GetType().GetField("pendingHullStamp",Flags);
                    Confirm(editor,toTabs,true,()=>pending.SetValue(editor,cad.Stamp));
                    Require(Get(editor,"LastBodyMove")==null && ((Control)Field(editor,"status")).Text.Contains("pending_hull"),
                        "Move lost the unsaved hull after confirmation");
                    pending.SetValue(editor,null);
                    Confirm(editor,toTabs,true,()=>Select(cad,toTabs?2:0));
                    Require(Get(editor,"LastBodyMove")==null && ((Control)Field(editor,"status")).Text.Contains("stale_selection"),"Modal stale selection");
                }
                Require(Digest(prep)==pins[0] && Digest(project)==pins[1] && backups[0]==Digest(prep+".bak") &&
                    backups[1]==Digest(project+".bak") && cad.Writes==0,"Refusal changed CAD or saved files");
                Select(cad,1);
                var move=begin();
                Require(move.MovedBodyIds.Single()==BodyId("Ag=="),"Review");
                move.MovedBodyIds[0]="other";
                var receipt=move.Commit();
                Reject(()=>move.Commit(),"expired_edit");
                CheckSaved(prep,project,receipt,toTabs);
                restore();
                using(var editor=(Form)New("UI.FrameWorkflow",app,app.ActiveDoc,settings))
                {
                    editor.Show();
                    Application.DoEvents();
                    Confirm(editor,toTabs,true,null);
                    var actual=(FrameBodyMoveReceipt)Get(editor,"LastBodyMove");
                    Require(Json.Serialize(receipt)==Json.Serialize(actual),"Editor differs: "+((Control)Field(editor,"status")).Text);
                    CheckSaved(prep,project,actual,toTabs);
                    File.WriteAllText(Path.Combine(folder,destination+".receipt.json"),Json.Serialize(actual));
                }
                Require(cad.Writes==0,"Unexpected CAD write");
                Console.WriteLine("PASS move to "+destination);
            }
            var path=Prepare(folder,cad,true);
            var initial=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(path));
            initial["Components"]=new[]{((System.Collections.IList)initial["Components"])[0]};
            File.WriteAllText(path,Json.Serialize(initial));
            Select(cad,1);
            Func<string,FrameBodyMove> review=target=>FrameBodyMove.Begin(app,cad.Document,"Default",12,"frame",
                Digest(prep),path,Owner,Digest(path),target,CancellationToken.None);
            var create=review("tabs");
            var beforeSplit=File.ReadAllBytes(path);
            initial["JointWorkspace"]=new {Placements=new[]{new {ComponentId="structure",ComponentReference="AA=="}}};
            File.WriteAllText(path,Json.Serialize(initial));
            var splitPin=Digest(path);
            var splitPrep=Digest(prep);
            Reject(()=>review("tabs"),"scan_in_use");
            Require(Digest(path)==splitPin && Digest(prep)==splitPrep,"Split a scanned occurrence");
            File.WriteAllBytes(path,beforeSplit);
            var created=create.Commit();
            Require(created.TabsGroupId==create.TabsGroupId && created.TabsBodyIds.Single()==BodyId("Ag==") &&
                created.FrameBodyIds.Single()==BodyId("AQ=="),"New fixed group");
            var withTabs=File.ReadAllBytes(path);
            foreach(var scan in new object[]{
                new {Placements=new[]{new {ComponentId=created.TabsGroupId,ComponentReference="other"}}},
                new {Mates=new[]{new {Id="hinge",Entities=new[]{new {ComponentId=created.TabsGroupId,ComponentReference="other"}}}}}
            })
            {
                var anchored=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(path));
                anchored["JointWorkspace"]=scan;
                File.WriteAllText(path,Json.Serialize(anchored));
                var protectedFiles=new[]{path,prep,path+".bak",prep+".bak"};
                var hashes=protectedFiles.Select(Digest).ToArray();
                Reject(()=>review("frame"),"scan_in_use");
                Require(hashes.SequenceEqual(protectedFiles.Select(Digest)),"Removed an owner of a saved native scan");
                File.WriteAllBytes(path,withTabs);
            }
            var withFrame=Digest(prep);
            var model=Json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(path));
            var group=(System.Collections.Generic.Dictionary<string,object>)((System.Collections.IList)model["Components"])[1];
            group["AppearanceSelections"]=new[]{Pick("Ag==")};
            File.WriteAllText(path,Json.Serialize(model));
            var protectedRevision=Digest(path);
            Reject(()=>review("frame"),"tabs_in_use");
            Require(Digest(path)==protectedRevision && Digest(prep)==withFrame,"Removed an appearance owner");
            File.WriteAllBytes(path,withTabs);
            var removed=review("frame").Commit();
            Require(removed.TabsGroupId==created.TabsGroupId && removed.TabsBodyIds.Length==0 &&
                removed.FrameBodyIds.Length==2 && !File.ReadAllText(path).Contains(created.TabsGroupId),
                "Last body did not return to Frame");
            Console.WriteLine("PASS create and remove fixed Tabs");
        }
    }
}
