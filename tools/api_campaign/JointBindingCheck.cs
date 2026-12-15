using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

public static class JointBindingCheck
{
    const string Owner="11223344556677889900aabbccddeeff";
    const string Target="FL.shock_top";
    const string Other="FR.shock_top";
    const BindingFlags Flags=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    static object Field(object o,string key){return o.GetType().GetField(key,Flags).GetValue(o);}
    static object Get(object o,string key){return o.GetType().GetProperty(key,Flags).GetValue(o,null);}
    static object Call(object o,string key,params object[] args){return o.GetType().GetMethod(key,Flags).Invoke(o,args);}
    static object New(string type,params object[] args)
    {
        var target=typeof(JointBindings).Assembly.GetType("BeamNG.Cad.UI."+type,true);
        return Activator.CreateInstance(target,Flags,null,args,null);
    }
    static string Hash(string file)
    {
        using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(file))).Replace("-","").ToLowerInvariant();
    }
    static string Snapshot(string dir)
    {
        return Json.Serialize(Directory.GetFiles(dir,"*",SearchOption.AllDirectories).OrderBy(x=>x).ToDictionary(x=>x,Hash));
    }
    static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
    static void Pump(Func<bool> done)
    {
        var deadline=DateTime.UtcNow.AddSeconds(10);
        while(!done())
        {
            if(DateTime.UtcNow>deadline)throw new Exception("Binding timed out");
            Application.DoEvents();
            Thread.Sleep(5);
        }
    }
    static string Body(string reference)
    {
        using(var sha=SHA256.Create())return "body_"+BitConverter.ToString(sha.ComputeHash(
            System.Text.Encoding.UTF8.GetBytes("AQ==|"+reference))).Replace("-","").ToLowerInvariant().Substring(0,24);
    }
    static object Group(string id,string role,string document)
    {
        return new {Id=id,Name=id,MvpRole=role,CadSourceDocument=document,Configuration="Default",
            BodyIds=id=="left"?new[]{Body("Aw=="),Body("BA==")}:new string[0],
            Selections=new[]{new {Kind="component",Name=id,Reference=id=="left"?"AQ==":"Ag=="}}};
    }
    static string Prepare(string document,string mode)
    {
        var left=mode!="offMirror" && mode!="add" && mode!="rightToLeft" && mode!="mirror" && mode!="remove";
        var points=new List<object>();
        var bindings=new List<object>();
        Action<string,string> point=(id,request)=>{
            points.Add(new {Id=id+"-point",ComponentId=id,Status=mode=="broken"?"needs_repair":"resolved",
                Position=new[]{id=="left"?.002:-.002,1,mode=="offPoint"||mode=="offMirror"?.0042:.004},ComponentReference=id=="left"?"AQ==":"Ag==",BodyReferences=new string[0]});
            bindings.Add(new {Request=request,ComponentId=id,AnchorId=id+"-point",Status="resolved",Point="anchor"});
        };
        if(left)point("left",Target);
        if(mode!="leftToRight")point("right",Other);
        if(mode=="mirror"||mode=="remove"||mode=="offMirror")bindings.Add(new {Request=Target,ComponentId="left",MirrorRequest=Other,Point="mirror",Status="resolved"});
        var member=mode=="endpoint"||mode=="outside"||mode=="staleMember"||mode=="coincident";
        if(member)points.Add(new {Id="axis-point",ComponentId="left",Status="resolved",ComponentReference="AQ==",
            BodyReferences=new[]{mode=="outside"?"BA==":"Aw=="},Position=new[]{mode=="coincident"?.002:.202,.003,.004}});
        var members=new List<object>();
        if(member)members.Add(new {Id="slider",ComponentId="left",Name="Slider",BodyIds=new[]{Body(mode=="staleMember"?"BQ==":"Aw==")}});
        var joint=new {Id="hinge",Kind=mode=="unsupported"?"unresolved":mode=="sphere"?"spherical":mode=="rigid"?"rigid":"revolute",
            ParentMember=member?"slider":null,Name="Fixture pivot",
            Parent="left",Child="right",Status=mode=="review"?"review":"approved",Issue=mode=="issue"?"missing geometry":"",
            Center=new[]{.002,.003,.004},Axis=new[]{0,mode=="zeroAxis"?0:1,0},SourceHash="revision-1"};
        object graph=member ? Json.DeserializeObject(File.ReadAllText(Path.Combine(Path.GetDirectoryName(document),"endpoint-input.json"))) :
            new {version=2,devices=new object[0],connections=new object[0],shafts=new object[0],
                endpoints=new[]{new {id="port",name="Drive port",component="left",position=new[]{.1,.2,.3},axis=new[]{1,0,0}}}};
        var groups=new List<object>{Group("left",member?"engine":"fl_spring_damper",document),Group("right","fr_spring_damper",document)};
        if(member)
        {
            bindings.Clear();
            foreach(var key in new[]{"variable","reduction","final","rl_wheel","rr_wheel"})groups.Add(Group(key,key,document));
        }
        return Json.Serialize(new {Version=4,SourceDocument=document,Identity=new {id=Owner,@namespace="binding_11223344"},
            Components=groups,
            Anchors=points,JointWorkspace=new {Mode="authored",Bindings=bindings,Joints=new[]{joint},Members=members},
            Driveline=graph});
    }

    static JointBindingReceipt Client(string path,string hash,string action)
    {
        if(action=="endpoint")return JointBindings.BindEndpoint(path,Owner,hash,"port","left","hinge");
        if(action=="add"||action=="remove"||action.EndsWith("Left")||action.EndsWith("Right"))
            return JointBindings.Mirror(path,Owner,hash,action,action=="add"||action=="remove"?Target:null);
        return JointBindings.Bind(path,Owner,hash,Target,"left","hinge",action,
            action=="anchor"?"left-point":action=="mirror"?Other:null);
    }

    static void Click(Button button)
    {
        for(Control c=button.Parent;c!=null;c=c.Parent)
            if(c is TabPage)((TabControl)c.Parent).SelectedTab=(TabPage)c;
        Application.DoEvents();
        Check(button.Visible&&button.Enabled,"Button unavailable "+button.Text);
        button.PerformClick();
    }

    static JointBindingReceipt Editor(ISldWorks app,string settings,string action)
    {
        using(var form=(Form)New("ComponentWorkflow",app,app.ActiveDoc,New("ExporterSettings",settings)))
        {
            form.Show();
            Application.DoEvents();
            bool port=action=="endpoint";
            Call(form,"ShowStage",port?"Driveline":"Joints");
            Button button;
            if(port)
            {
                var panel=(Control)Field(form,"drivelinePanel");
                Call(panel,"FocusGraphItem","endpoint","port");
                Application.DoEvents();
                button=(Button)panel.Controls.Find("DrivelineBindJoint",true).Single();
            }
            else
            {
                var panel=(Control)Field(form,"jointsPanel");
                var list=(ListBox)panel.Controls.Find("JointRequests",true).Single();
                list.SelectedItem=list.Items.Cast<object>().Single(row=>Equals(Field(row,"Id"),Target));
                Application.DoEvents();
                var key=action=="add"?"mirrorAction":action=="remove"?"removeMirrorAction":
                    action=="leftToRight"?"mirrorLeft":action=="rightToLeft"?"mirrorRight":"bindAction";
                button=(Button)Field(panel,key);
            }
            Exception failure=null;
            using(var timer=new System.Windows.Forms.Timer{Interval=20})
            {
                timer.Tick+=(sender,args)=>{
                    var picker=Application.OpenForms.Cast<Form>().SingleOrDefault(f=>f.Visible &&
                        (f.Text.StartsWith("Choose reviewed joint")||f.Text=="Bind driveline endpoint"));
                    if(picker==null)return;
                    timer.Stop();
                    try
                    {
                        if(action=="cancel"){picker.Close();return;}
                        if(!port)
                        {
                            var keep=picker.Controls.OfType<CheckBox>().Single();
                            Check(keep.Enabled,"No retained point");
                            keep.Checked=action!="center";
                        }
                        var ok=picker.Controls.OfType<Button>().Single(b=>b.DialogResult==DialogResult.OK);
                        ok.PerformClick();
                    }
                    catch(Exception error){failure=error;picker.Close();}
                };
                timer.Start();
                Click(button);
                Pump(()=>Field(form,"cancel")==null);
            }
            if(failure!=null)throw failure;
            var result=(JointBindingReceipt)Get(form,"LastJointBinding");
            Check((result==null)==(action=="cancel"),action+": "+((Control)Field(form,"status")).Text);
            return result;
        }
    }
    static void CheckSaved(string path,string action,JointBindingReceipt receipt)
    {
        var saved=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
        var joint=(Dictionary<string,object>)saved["JointWorkspace"];
        Check((string)joint["Mode"]==receipt.Mode,"Workspace mode");
        var change=receipt.Changes.Single();
        if(action=="endpoint")
        {
            var graph=(Dictionary<string,object>)saved["Driveline"];
            var endpoints=((System.Collections.IEnumerable)graph["endpoints"]).Cast<Dictionary<string,object>>();
            var port=endpoints.Single(row=>(string)row["id"]=="port");
            Check((string)port["component"]=="left" && (string)port["joint"]=="hinge","Saved port");
            return;
        }
        var records=((System.Collections.IEnumerable)joint["Bindings"]).Cast<Dictionary<string,object>>();
        var key=action=="leftToRight"?Other:Target;
        var binding=records.SingleOrDefault(row=>(string)row["Request"]==key);
        if(action=="remove"){Check(binding==null,"Mirror was retained");return;}
        var current=change.Current;
        Check(current.TargetId==key && (string)binding["Point"]==current.Point &&
            (string)binding["ComponentId"]==current.ComponentId && (string)binding["JointId"]==current.JointId &&
            (string)binding["AnchorId"]==current.AnchorId && (binding.ContainsKey("MirrorRequest")?(string)binding["MirrorRequest"]:null)==current.MirrorRequest,
            "Saved binding differs "+action);
        Check(((System.Collections.IEnumerable)saved["Anchors"]).Cast<Dictionary<string,object>>()
            .Any(row=>(string)row["Id"]==(action=="leftToRight"?"left-point":"right-point")),"Lost source anchor");
    }

    static void Reject(Action action,string code)
    {
        try{action();throw new Exception("Accepted "+code);}
        catch(Exception error){if(!error.Message.StartsWith(code+":"))throw;}
    }

    public static void Run(string dir)
    {
        var document=Path.Combine(dir,"binding.SLDASM");
        var project=document+".beamng-project.json";
        File.WriteAllText(document,"Managed assembly");
        var settings=Path.Combine(dir,"profile.xml");
        using(var host=new Form())
        {
            var app=HandbookAssemblyFixture.CreateWithFrame(document,host.Handle);
            foreach(var action in new[]{"center","anchor","mirror","add","remove","leftToRight","rightToLeft","endpoint","cancel"})
            {
                var input=Prepare(document,action);
                File.WriteAllText(project,input);
                var pin=Hash(project);
                if(action=="cancel")
                {
                    Editor(app,settings,action);
                    Check(Hash(project)==pin,"Cancel wrote project");
                    continue;
                }
                var expected=Client(project,pin,action);
                var saved=Hash(project);
                Check(saved==expected.SavedProjectSha256 && saved!=pin && Hash(project+".bak")==pin &&
                    expected.Changes.Length==1 && expected.ProjectId==Owner && expected.InputProjectSha256==pin,"Client commit "+action);
                CheckSaved(project,action,expected);
                var item=expected.Changes[0];
                if(action=="remove")Check(item.Current==null && item.Previous.MirrorRequest==Other,"Remove");
                else if(action=="add"||action.EndsWith("Left")||action.EndsWith("Right"))
                    Check(item.Current.MirrorRequest==(action=="leftToRight"?Target:Other) && item.Previous==null,"Mirror direction");
                else Check(item.Current.ComponentId=="left" && item.Current.JointId=="hinge" &&
                    item.Current.Point==(action=="endpoint"?"center":action) &&
                    item.Current.AnchorId==(action=="anchor"?"left-point":null) &&
                    item.Current.MirrorRequest==(action=="mirror"?Other:null) &&
                    item.JointCenterMetres.SequenceEqual(new[]{.002,.003,.004}) && item.JointAxis.SequenceEqual(new[]{0d,1,0}),"Joint or SI coordinates");
                File.WriteAllText(project,input);
                var actual=Editor(app,settings,action);
                Check(Hash(project)==saved && Hash(project+".bak")==pin && Json.Serialize(actual)==Json.Serialize(expected),
                    "Different state or receipt "+action);
                CheckSaved(project,action,actual);
                File.WriteAllText(Path.Combine(dir,action+".receipt.json"),Json.Serialize(actual));
                File.Copy(project,Path.Combine(dir,action+".project.json"));
                if(action=="endpoint")Check(item.EffectiveEndpointAxis.SequenceEqual(new[]{1d,0,0}) &&
                    item.Current.MemberId=="slider" && item.Current.AxisAnchorId=="axis-point","Wrong effective axis");
                if(action=="anchor"||action=="mirror")Check(item.ResolvedPointMetres.SequenceEqual(new[]{.002,1,.004}),"Wrong retained point");
                if(action=="add")
                {
                    var snapshot=Snapshot(dir);
                    Reject(()=>JointBindings.Bind(project,Owner,saved,Other,"right","hinge","center"),"mirror_source");
                    Check(Snapshot(dir)==snapshot,"Orphaned dependent mirror");
                }
                Console.WriteLine("PASS "+action);
            }
            foreach(var invalid in new[]{
                new[]{"offPoint","anchor","off_joint"},new[]{"offMirror","mirror","off_joint"},
                new[]{"sphere","anchor","off_joint"},new[]{"rigid","anchor","invalid_point"},
                new[]{"zeroAxis","anchor","unreviewed_joint"},new[]{"coincident","endpoint","invalid_axis"},
                new[]{"outside","endpoint","invalid_graph"},new[]{"staleMember","endpoint","invalid_graph"}})
            {
                File.WriteAllText(project,Prepare(document,invalid[0]));
                var pin=Hash(project);
                var before=Snapshot(dir);
                Reject(()=>Client(project,pin,invalid[1]),invalid[2]);
                Check(Snapshot(dir)==before,"Unexpected refusal writes "+invalid[0]);
                Console.WriteLine("PASS refused "+invalid[0]);
            }
            foreach(var mode in new[]{"review","issue","unsupported","broken","anchor"})
            {
                File.WriteAllText(project,Prepare(document,mode));
                var pin=Hash(project);
                var before=Snapshot(dir);
                if(mode=="anchor")
                {
                    Reject(()=>JointBindings.Bind(project,Owner,pin,Target,"right","hinge","center"),"wrong_owner");
                    Reject(()=>JointBindings.Bind(project,Owner,pin,Target,"left","hinge","anchor","right-point"),"unresolved_point");
                    Reject(()=>JointBindings.Bind(project,Owner,pin,Target,"left","hinge","center",null,2),"unsupported_version");
                    Reject(()=>JointBindings.Mirror(project,Owner,pin,"remove",Target),"not_mirrored");
                    Reject(()=>JointBindings.Mirror(project,Owner,pin,"add",Target),"missing_opposite");
                    Reject(()=>Client(project,new string('0',64),"endpoint"),"stale_project");
                    Reject(()=>JointBindings.BindEndpoint(project,Owner,pin,"port","right","hinge"),"wrong_owner");
                    Reject(()=>JointBindings.BindEndpoint(project,"wrong",pin,"port","left","hinge"),"wrong_identity");
                }
                else
                {
                    Reject(()=>Client(project,pin,"anchor"),mode=="broken"?"unresolved_point":"unreviewed_joint");
                    if(mode!="broken")Reject(()=>Client(project,pin,"endpoint"),"unreviewed_joint");
                }
                Check(Snapshot(dir)==before,"Unexpected refusal files "+mode);
            }
            Console.WriteLine("PASS cancellation and refusals");
        }
    }
}
