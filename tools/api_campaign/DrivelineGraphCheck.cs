using System;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Security.Cryptography;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;


// Offscreen production workflow with a managed assembly. Only the
// application side uses reflection. The independent editor uses the public API.
public static class DrivelineGraphCheck
{
    const string Id="11223344556677889900aabbccddeeff";
    const BindingFlags Flags=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(DrivelineEdit).Assembly.GetType("BeamNG.Cad."+name,true); }
    static object New(string name,params object[] args) { return Activator.CreateInstance(TypeOf(name),Flags,null,args,null); }
    static object Call(object owner,string name,params object[] args) { return owner.GetType().GetMethod(name,Flags).Invoke(owner,args); }
    static object Get(object owner,string name) { return owner.GetType().GetField(name,Flags).GetValue(owner); }
    static object Property(object owner,string name) { return owner.GetType().GetProperty(name,Flags).GetValue(owner,null); }
    static object Load(string path) { return TypeOf("Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path}); }
    static string Hash(string path) { using(var f=File.OpenRead(path))using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(f)).Replace("-","").ToLowerInvariant(); }
    static string State(string root) { return Json.Serialize(Directory.GetFiles(root,"*",SearchOption.AllDirectories).OrderBy(p=>p).ToDictionary(p=>p,Hash)); }
    static void Check(bool ok,string text) { if(!ok)throw new Exception(text);Console.WriteLine("PASS "+text); }

    static string Draft(string action)
    {
        bool reversed=action=="swap"||action=="addMemberSwap"||action=="removeMemberSwap";
        bool member=action=="addMemberSwap"||action=="memberBody"||action=="retainMember"||action=="foreignBody";
        var owner=action=="missing"?"unrelated":action=="wrongrole"?"shaft":"drive";
        return Json.Serialize(new {
            version=action=="v1"?1:action=="v2"?2:3,
            devices=new object[]{
                new {id="gear",type="reduction",component=owner,parameters=new {gearRatio=2.75},
                    ports=new[]{new {id="out",direction="output",index=1,endpoint="a"},
                        new {id="in",direction="input",index=1,endpoint="c"}}},
                new {id="motor",type="engine",component=owner,ports=new[]{
                    new {id="out",direction="output",index=1,endpoint="d"}}},
                new {id="next",type="reduction",component="box",ports=new[]{new {id="in",direction="input",index=1,endpoint="b"}}}
            },
            endpoints=new object[]{
                new {id="a",component=action=="housing"?"box":owner,position=new[]{.125,.25,.5},
                    member=action=="member"?"foreign":null,anchor=action=="datum"?"unrelated":null},
                new {id="b",component="box"},new {id="c",component=owner},new {id="d",component=owner}
            },
            shafts=new object[]{new {id="gear",component="shaft",representation="fixed_axis",a="a",b=action=="dangling"?"absent":"b",
                member=member?"rotor":null,half_travel_m=.0125,
                measurement=action=="retain"||action=="body"||reversed||member||action=="removeMember"?
                    new {shaft_axis="axis",input_cap=reversed?"kept":"cap",output_cap=reversed?"cap":"kept"}:null}},
            connections=new[]{new {id="torque",kind="internal",a="d",b=action=="brokenlink"?"absent":"c"}}
        });
    }

    static object Datum(string id,string kind,double x)
    {
        return new {Id=id,ComponentId="shaft",Kind=kind,Status="resolved",BodyReferences=new[]{"shaft-body"},
            Position=new[]{x,0,0},CircleAxis=new[]{1,0,0}};
    }

    static void Fixture(string document,string path,string action)
    {
        File.WriteAllText(document,"Managed assembly");
        string body;
        using(var sha=SHA256.Create())
            body="body_"+BitConverter.ToString(sha.ComputeHash(System.Text.Encoding.UTF8.GetBytes("|shaft-body")))
                .Replace("-","").ToLowerInvariant().Substring(0,24);
        File.WriteAllText(path,Json.Serialize(new {
            Version=3,Identity=new {id=Id,@namespace="graph_11223344"},SourceDocument=document,
            LastBuildReceipt="retained-build.json",TemplateDefinitionPath=action=="template"?"reviewed.json":"",
            Components=new object[]{
                new {Id="drive",Name="Drive",MvpRole="drive_housing"},
                new {Id="box",Name="Box",MvpRole="drive_housing"},
                new {Id="shaft",Name="Shaft",MvpRole="drive_shaft",BodyIds=action=="foreignBody"?new[]{body,"other"}:new[]{action=="body"||action=="memberBody"?"different":body}}
            },
            JointWorkspace=new {Mode="legacy",Members=new object[]{new {Id="foreign",ComponentId="box"},
                new {Id="rotor",ComponentId="shaft",BodyIds=new[]{action=="foreignBody"?"other":body}}},
                Bindings=new[]{new {AnchorId="kept",ComponentId="shaft"}}},
            Anchors=new[]{
                Datum("axis","shaft_axis",0),Datum("cap","shaft_cap",.05),Datum("kept","shaft_cap",.45),
                new {Id="unrelated",ComponentId="box",Kind="point",Status="resolved"}
            },
            Driveline=new {version=2,shafts=new[]{new {id="old",component="shaft",a="start",b="finish",
                member=action=="removeMemberSwap"||action=="removeMember"?"rotor":null,
                measurement=new {shaft_axis="axis",input_cap="cap",output_cap="kept"}}}}
        }));
        File.WriteAllText(path+".driveline-layout.local.json","[]");
    }

    static void Exercise(string root,string action)
    {
        var folder=Directory.CreateDirectory(Path.Combine(root,action)).FullName;
        var inputs=Directory.CreateDirectory(Path.Combine(folder,"inputs")).FullName;
        var document=Path.Combine(inputs,"graph.SLDASM");
        var path=document+".beamng-project.json";
        var layout=path+".driveline-layout.local.json";
        Fixture(document,path,action);
        var initial=File.ReadAllBytes(path);
        var pin=Hash(path);
        var json=Draft(action);
        var stale=action=="stale";
        var locked=action=="locked";
        bool retains=action=="retain"||action=="retainMember"||action=="removeMember";
        var failure=stale?"stale_project":locked?"driveline_write_failed":
            new[]{"memberBody","foreignBody","addMemberSwap","removeMemberSwap","wrongrole","brokenlink","housing","missing","datum","member","dangling","swap","body"}.Contains(action)?"invalid_graph":null;
        if(stale)File.AppendAllText(path," ");
        var before=State(inputs);
        DrivelineEditReceipt api=null;
        using(locked?File.OpenRead(path):null)
        {
            try{api=DrivelineEdit.Apply(path,Id,pin,json,1);}
            catch(Exception e){
                if(failure==null||!e.Message.StartsWith(failure))throw;
                Check(before==State(inputs),action+" client refusal preserved every file");
            }
        }
        if(failure==null){
            Check(api.Operation=="driveline.applyGraph"&&api.Version==1&&api.ProjectId==Id&&api.VehicleNamespace=="graph_11223344"&&
                api.InputProjectSha256==pin&&api.SavedProjectSha256==Hash(path)&&api.GraphSha256.Length==64&&
                api.Mode==(action=="template"?"legacy":"authored")&&api.CleanupPending.Length==0&&
                api.RetainedAnchorIds.SequenceEqual(retains?new[]{"axis","cap","kept","unrelated"}:new[]{"kept","unrelated"})&&
                api.RemovedAnchorIds.SequenceEqual(retains?new string[0]:new[]{"axis","cap"}),
                action+" client receipt, owners and cleanup");
            var saved=Load(path);
            var graph=Get(saved,"Driveline");
            var shaft=((IList)Property(graph,"Shafts"))[0];
            var device=((IList)Property(graph,"Devices"))[0];
            Check((int)Get(saved,"Version")==4&&(string)Get(saved,"LastBuildReceipt")=="retained-build.json"&&
                Hash(path+".v3.bak")==pin&&api.GraphVersion==(int)Property(graph,"Version")&&
                (string)Property(shaft,"Member")== (action=="retainMember"?"rotor":null)&&
                (double)Property(shaft,"HalfTravel")==.0125&&(string)Property(shaft,"Id")=="gear"&&
                (string)Property(device,"Id")=="gear"&&((Dictionary<string,double>)Property(device,"Parameters"))["gearRatio"]==2.75,
                action+" reload, units, typed IDs, ratio and migration backup");
            var link=((IList)Property(graph,"Connections"))[0];
            var port=((IList)Property(device,"Ports"))[1];
            Check((string)Property(link,"Id")=="torque"&&(string)Property(link,"A")=="d"&&(string)Property(link,"B")=="c"&&
                (string)Property(port,"Id")=="in"&&(string)Property(port,"Endpoint")=="c"&&
                (string)Property(port,"Direction")=="input"&&(int)Property(port,"Index")==1,
                action+" connection, port and endpoint IDs");
            File.Copy(path,Path.Combine(folder,"client.json"));
            File.WriteAllText(Path.Combine(folder,"client-receipt.json"),Json.Serialize(api));
            if(action=="normal"){
                var persisted=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
                var graphJson=Json.Serialize(persisted["Driveline"]);
                var replay=DrivelineEdit.Apply(path,Id,api.SavedProjectSha256,graphJson);
                Check(replay.GraphSha256==api.GraphSha256&&replay.SavedProjectSha256==api.SavedProjectSha256&&
                    replay.RemovedAnchorIds.Length==0,"saved Key/Value settings replay without losing the ratio or changing the revision");
            }
            File.Delete(path+".v3.bak");
            if(api.GraphVersion==3){
                Check(Hash(path+".driveline-v2.bak")==pin,action+" graph upgrade backup");
                File.Delete(path+".driveline-v2.bak");
            }
        }else Check(api==null,action+" client refused");
        File.WriteAllBytes(path,initial);

        using(var host=new Form {ShowInTaskbar=false}){
            var app=HandbookAssemblyFixture.CreateWithFrame(document,host.Handle);
            var settings=New("UI.ExporterSettings",Path.Combine(inputs,"settings.xml"));
            using(var view=(Form)New("UI.ComponentWorkflow",app,app.ActiveDoc,settings)){
                var panel=Get(view,"drivelinePanel");
                var graph=TypeOf("Preparation.Driveline").GetMethod("FromJson").Invoke(null,new object[]{json});
                Call(panel,"Adopt",graph);
                var button=(ToolStripButton)Get(panel,"applyButton");
                var extra=0;
                button.Click+=(s,e)=>extra++;
                if(stale){
                    File.AppendAllText(path," ");
                    Call(panel,"Configure",Load(path),false);
                }
                before=State(inputs);
                using(locked?File.OpenRead(path):action=="layout"?File.OpenRead(layout):null)button.PerformClick();
                var result=(DrivelineEditReceipt)Property(view,"LastDrivelineEdit");
                var message=((Label)Get(panel,"state")).Text;
                Check(extra==0&&button.Name=="DrivelineApply",action+" single typed button callback");
                if(failure!=null){
                    Check(result==null&&message.StartsWith(failure)&&(bool)Property(panel,"HasChanges")&&State(inputs)==before,
                        action+" button refusal kept the draft and every file: "+message);
                    return;
                }
                Check(result!=null&&Json.Serialize(result)==Json.Serialize(api)&&Hash(path)==api.SavedProjectSha256&&
                    Hash(path+".v3.bak")==pin,action+" button and client match after reload: "+message);
                File.WriteAllText(Path.Combine(folder,"button-receipt.json"),Json.Serialize(result));
                if(action=="layout"){
                    Check((bool)Property(panel,"HasChanges")&&!(bool)Get(panel,"graphDirty")&&(bool)Get(panel,"layoutDirty"),
                        "layout remains pending after graph commit");
                    using(File.OpenRead(path))button.PerformClick();
                    Check(ReferenceEquals(result,Property(view,"LastDrivelineEdit"))&&Hash(path)==api.SavedProjectSha256,
                        "retry with project locked writes only the layout");
                }
                Check(!(bool)Property(panel,"HasChanges"),action+" clean after Apply");
            }
        }
    }

    public static void Run(string root)
    {
        var directory=Directory.CreateDirectory(Path.Combine(root,"request")).FullName;
        var document=Path.Combine(directory,"graph.SLDASM");
        var path=document+".beamng-project.json";
        Fixture(document,path,"request");
        var before=State(directory);
        foreach(var reason in new[]{"unsupported_version","wrong_identity","incomplete","settings","unsupported_graph","unnamedPort","unindexedPort"}){
            var draft=Draft("request");
            if(reason=="unnamedPort")draft=draft.Replace("\"id\":\"out\",","");
            if(reason=="unindexedPort")draft=draft.Replace("\"index\":1,","");
            if(reason=="incomplete")draft="{\"version\":3}";
            if(reason=="settings")draft=draft.Replace("{\"gearRatio\":2.75}","[{\"gearRatio\":2.75}]");
            if(reason=="unsupported_graph")draft=draft.Replace("\"version\":3","\"version\":4");
            try{
                DrivelineEdit.Apply(path,reason=="wrong_identity"?"other":Id,Hash(path),draft,reason=="unsupported_version"?2:1);
                throw new Exception("Accepted "+reason);
            }
            catch(Exception error){
                Check(error.Message.StartsWith(reason=="wrong_identity"||reason=="unsupported_version"?reason:"invalid_graph")&&
                    before==State(directory),reason+" refused without writes: "+error.Message);
            }
        }
        foreach(var action in new[]{"memberBody","addMemberSwap","removeMemberSwap","foreignBody","retainMember","removeMember",
            "wrongrole","brokenlink","retain","swap","body","normal","template","layout","stale","locked","missing","housing","member","datum","dangling","v1","v2"})
            Exercise(root,action);
    }
}
