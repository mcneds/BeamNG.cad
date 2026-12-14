using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

public static class DrivelineRouteCheck
{
    const string Owner="11223344556677889900aabbccddeeff";
    const BindingFlags Members=BindingFlags.NonPublic|BindingFlags.Public|BindingFlags.Instance;
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    static object Field(object o,string key){return o.GetType().GetField(key,Members).GetValue(o);}
    static object New(string type,params object[] args)
    {
        var target=typeof(DrivelineCheck).Assembly.GetType("BeamNG.Cad.UI."+type,true);
        return Activator.CreateInstance(target,Members,null,args,null);
    }
    static string Hash(string path)
    {
        using(var stream=File.OpenRead(path))using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
    }
    static string Snapshot(string root)
    {
        return Json.Serialize(Directory.GetFiles(root,"*",SearchOption.AllDirectories).OrderBy(p=>p).ToDictionary(p=>p,Hash));
    }
    static void WaitUntil(Func<bool> done)
    {
        var deadline=DateTime.UtcNow.AddSeconds(90);
        while(!done()){
            if(DateTime.UtcNow>deadline)throw new Exception("Graph check timed out");
            Application.DoEvents();
            Thread.Sleep(10);
        }
    }
    static void Require(bool ok,string message){if(!ok)throw new Exception(message);}

    static DrivelineCheckReceipt Client(ISldWorks app,string path,string document,string pin,string settings,string action)
    {
        var result=DrivelineCheck.RunAsync(app,path,action=="wrong_identity"?"wrong":Owner,pin,
            action=="wrong_document"?document+".other":document,action=="wrong_configuration"?"Other":"Default",
            action=="stale_document"?1:0,new CancellationToken(action=="cancelled"),settings,new Progress<string>(Console.WriteLine),action=="unsupported_version"?2:1);
        WaitUntil(()=>result.IsCompleted);
        return result.GetAwaiter().GetResult();
    }

    delegate bool Visitor(IntPtr window,IntPtr unused);
    [System.Runtime.InteropServices.DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool EnumThreadWindows(uint id,Visitor visit,IntPtr arg);
    [System.Runtime.InteropServices.DllImport("user32.dll",CharSet=System.Runtime.InteropServices.CharSet.Unicode)]
    static extern int GetWindowText(IntPtr window,System.Text.StringBuilder title,int size);
    [System.Runtime.InteropServices.DllImport("user32.dll")] static extern bool PostMessage(IntPtr window,uint msg,IntPtr command,IntPtr arg);

    static void CheckStops(string root,string project,string settings,ISldWorks app)
    {
        foreach(var action in new[]{"pending","clutch"}){
            File.WriteAllBytes(project,File.ReadAllBytes(Path.Combine(root,action=="pending"?"explicit.json":"clutch.json")));
            using(var view=(Form)New("ComponentWorkflow",app,app.ActiveDoc,New("ExporterSettings",settings))){
                var panel=(Control)Field(view,"drivelinePanel");
                var button=panel.Controls.OfType<ToolStrip>().SelectMany(t=>t.Items.Cast<ToolStripItem>())
                    .OfType<ToolStripButton>().Single(b=>b.Text=="Check graph");
                var before=Snapshot(root);
                var draft=Field(panel,"draft");
                if(action=="pending"){
                    panel.GetType().GetField("graphDirty",Members).SetValue(panel,true);
                    bool answered=false;
                    using(var timer=new System.Windows.Forms.Timer{Interval=50}){
                        timer.Tick+=(s,e)=>EnumThreadWindows(GetCurrentThreadId(),(w,arg)=>{
                            var title=new System.Text.StringBuilder(150);
                            GetWindowText(w,title,150);
                            if(title.ToString()!="Driveline")return true;
                            answered=PostMessage(w,0x111,new IntPtr(2),IntPtr.Zero);
                            return false;
                        },IntPtr.Zero);
                        timer.Start();button.PerformClick();
                    }
                    Require(answered&&(bool)Field(panel,"graphDirty"),"Cancel must retain the unapplied edit");
                }else{
                    button.PerformClick();
                    Require((string)Field(panel,"selectedId")=="motor"&&panel.Controls.Find("DrivelineRepairLaunchClutch",true).Length==1,
                        "Expected a launch clutch repair offer on the connected engine");
                }
                Require(ReferenceEquals(draft,Field(panel,"draft"))&&before==Snapshot(root)&&Field(view,"cancel")==null&&
                    view.GetType().GetProperty("LastDrivelineCheck",Members).GetValue(view,null)==null,
                    "Unexpected check or file change for "+action);
                Console.WriteLine("PASS stopped before graph check "+action);
            }
        }
    }

    static void RejectMixedReports(DrivelineCheckReceipt receipt)
    {
        var saved=receipt.GetType().GetProperty("SavedProject",Members).GetValue(receipt,null);
        var graph=Field(saved,"Driveline");
        var check=typeof(DrivelineCheck).GetMethod("CheckReport",BindingFlags.NonPublic|BindingFlags.Static);
        foreach(var field in new[]{"target","port","shafts"}){
            var data=(Dictionary<string,object>)Json.DeserializeObject(File.ReadAllText(receipt.ReportPath));
            var routes=((object[])data["routes"]).Cast<Dictionary<string,object>>()
                .Where(row=>Equals(row["source"],"final")).ToArray();
            var original=routes[0][field];
            routes[0][field]=routes[1][field];
            routes[1][field]=original;
            try{
                check.Invoke(null,new object[]{System.Text.Encoding.UTF8.GetBytes(Json.Serialize(data)),graph});
                throw new Exception("Accepted swapped "+field+" in report");
            }catch(TargetInvocationException e){
                if(!e.InnerException.Message.StartsWith("invalid_report:"))throw;
                Console.WriteLine("PASS refused exchanged "+field);
            }
        }
    }

    public static void Run(string root)
    {
        var document=Path.Combine(root,"example.SLDASM");
        var project=document+".beamng-project.json";
        var settings=Path.Combine(root,"settings.xml");
        Require(!File.Exists(project),"Start in a fresh managed fixture");
        using(var host=new Form{ShowInTaskbar=false}){
            var app=HandbookAssemblyFixture.CreateWithFrame(document,host.Handle);
            CheckStops(root,project,settings,app);
            foreach(var action in new[]{"explicit","generated","locked","disconnected","invalid","missing","wrongconfiguration","foreign","reassigned","unassigned","stalecad","stalejoint","jointissue","stale",
                "wrong_configuration","wrong_document","wrong_identity","unsupported_version","stale_document","cancelled"}){
                var failure=action=="explicit"||action=="generated"?null:action=="locked"?"check_io":
                    action=="disconnected"?"graph_check_failed":action=="invalid"?"unresolved_reference":
                    action=="missing"?"missing_graph":action=="wrongconfiguration"?"wrong_configuration":
                    action=="foreign"?"wrong_assignment":action=="reassigned"||action=="unassigned"?"unresolved_reference":
                    action=="stalecad"||action=="stalejoint"||action=="jointissue"?"graph_check_failed":action=="stale"?"stale_project":action;
                var fixture=Path.Combine(root,(action=="locked"?"generated":action)+".json");
                var paired=File.Exists(fixture)||action=="stale";
                var initial=File.ReadAllBytes(paired&&action!="stale"?fixture:Path.Combine(root,"explicit.json"));
                File.WriteAllBytes(project,initial);
                var pin=Hash(project);
                if(action=="stale")File.AppendAllText(project," ");
                var before=Snapshot(root);
                DrivelineCheckReceipt api=null;
                try{using(action=="locked"?File.OpenRead(project):null)api=Client(app,project,document,pin,settings,action);}
                catch(Exception error){
                    if(failure==null||!(action=="cancelled"?error is OperationCanceledException:error.Message.StartsWith(failure)))throw;
                    if (action=="reassigned") Require(error.Message.Contains("nested mounting point"),error.Message);
                    if (action=="unassigned") Require(error.Message.Contains("Assign physical CAD"),error.Message);
                    if (action=="stalecad") Require(error.Message.Contains("geometry changed. Review Auto-connect"),error.Message);
                    if (action=="stalejoint" || action=="jointissue") Require(error.Message.Contains("approved source joint"),error.Message);
                    Require(before==Snapshot(root),action+" client left unexpected files");
                    Console.WriteLine("PASS client refused "+action+" "+error.Message);
                }
                Require((failure==null)==(api!=null),"Unexpected result for "+action);
                if(!paired)continue;
                if(api!=null){
                    if(action=="explicit")RejectMixedReports(api);
                    File.WriteAllText(Path.Combine(root,action+"-client.json"),Json.Serialize(api));
                    File.Copy(project,Path.Combine(root,action+"-saved.json"));
                    if(File.Exists(project+".bak"))File.Move(project+".bak",Path.Combine(root,action+"-backup.json"));
                }
                File.WriteAllBytes(project,initial);
                using(var view=(Form)New("ComponentWorkflow",app,app.ActiveDoc,New("ExporterSettings",settings))){
                    var panel=(Control)Field(view,"drivelinePanel");
                    var check=panel.Controls.OfType<ToolStrip>().SelectMany(t=>t.Items.Cast<ToolStripItem>())
                        .OfType<ToolStripButton>().Single(b=>b.Text=="Check graph");
                    if(action=="stale")File.AppendAllText(project," ");
                    before=Snapshot(root);
                    int extra=0;check.Click+=(s,e)=>extra++;
                    using(action=="locked"?File.OpenRead(project):null){
                        check.PerformClick();
                        WaitUntil(()=>Field(view,"cancel")==null);
                    }
                    var receipt=(DrivelineCheckReceipt)view.GetType().GetProperty("LastDrivelineCheck",Members).GetValue(view,null);
                    var status=((Control)Field(view,"status")).Text;
                    Require(extra==0,action+" second click handler ran");
                    if(failure!=null){
                        Require(receipt==null&&status.StartsWith(failure)&&before==Snapshot(root),action+" button: "+status);
                        Console.WriteLine("PASS button refused "+action+" "+status);
                        continue;
                    }
                    Require(receipt!=null&&Hash(project)==api.SavedProjectSha256&&Hash(receipt.ReportPath)==api.ReportSha256,
                        "Different saved project or report for "+action+" "+status);
                    if(File.Exists(project+".bak"))File.Move(project+".bak",Path.Combine(root,action+"-button-backup.json"));
                    File.WriteAllText(Path.Combine(root,action+"-button.json"),Json.Serialize(receipt));
                    Console.WriteLine("PASS button "+action+" "+status);
                }
            }
        }
    }
}
