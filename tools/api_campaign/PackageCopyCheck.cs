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

using BeamNG.Cad.FramePipeline;

public static class PackageCopyCheck
{
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(WorkstationPreferences).Assembly.GetType("BeamNG.Cad."+name,true); }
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
    const string Id="11223344556677889900112233445566";
    static Button ActionButton(Form window,string label)
    {
        return Children(window).OfType<Button>().Single(b=>b.Text==label);
    }

    static void RejectDuringPublication(MaterialAssemblyFixture cad, Form manager, SavedProjectOpening source,
        string profile, string folder)
    {
        var original=File.Exists(profile)?File.ReadAllBytes(profile):null;
        var prior=(string)Field(manager,"imagePath");
        var assets=Path.GetDirectoryName(prior);
        var count=Directory.GetFiles(assets,"*.jpg").Length;
        var files=Inventory(folder);
        var button=ActionButton(manager,"Capture SolidWorks viewport");
        foreach(var code in new[]{"stale_profile","stale_view","cancel"})
        foreach(var ui in new[]{false,true})
        using(var cancel=new CancellationTokenSource())
        {
            bool injected=false;
            cad.ReadCamera=()=>{
                if (injected || Directory.GetFiles(assets,"*.jpg").Length==count) return;
                injected=true;
                if(code=="stale_profile") File.AppendAllText(profile," ");
                else if(code=="stale_view") cad.TranslationX+=0.02;
                else if(ui) manager.Close();
                else cancel.Cancel();
            };
            try
            {
                if(ui)
                {
                    Click(manager,button);
                    Require(Get(manager,"LastViewport")==null && manager.Visible &&
                        (string)Field(manager,"imagePath")==prior &&
                        (code=="cancel" || ((string)Get(manager,"TaskMessage")).StartsWith(code+":")),
                        "manager accepted "+code+" "+Get(manager,"TaskMessage"));
                }
                else
                {
                    Action capture=()=>ViewportThumbnail.Capture(cad.App,source,cad.Document,"Default",cad.Stamp,
                        cancel.Token,1,source==null?(SolidWorks.Interop.sldworks.ModelDoc2)cad.App.ActiveDoc:null,
                        source==null?profile:null,null);
                    if(code!="cancel") Reject(capture,code);
                    else
                    {
                        try {capture();throw new Exception("accepted late cancellation");}
                        catch(OperationCanceledException){}
                    }
                }
                Require(injected && !File.Exists(cad.LastBitmap),"late change missed or bitmap retained");
                if(code=="stale_profile")
                {
                    Require(File.ReadAllText(profile)==(original==null?"":Encoding.UTF8.GetString(original))+" ",
                        "overwrote concurrent profile");
                    if(original==null)File.Delete(profile);else File.WriteAllBytes(profile,original);
                }
                Require(Inventory(folder)==files,"JPEG or other write survived "+code);
            }
            finally {cad.ReadCamera=null;cad.TranslationX=0;}
        }
        Console.WriteLine("PASS late profile, camera and cancellation in client and manager, draft and files retained");
    }

    static void Capture(MaterialAssemblyFixture cad, Form manager, SavedProjectOpening source, string folder)
    {
        var token=CancellationToken.None;
        var expected=ViewportThumbnail.Capture(cad.App,source,cad.Document,"Default",cad.Stamp,token);
        var button=ActionButton(manager,"Capture SolidWorks viewport");
        Click(manager,button);
        var result=(ViewportReceipt)Get(manager,"LastViewport");
        Require(result!=null,(string)Get(manager,"TaskMessage"));
        Require(result.Version==1 && result.Operation=="package.captureViewport" && result.ProjectId==source.ProjectId &&
            result.Configuration=="Default" && result.UpdateStamp==12 && result.Scale==0.5 &&
            result.WidthPixels==1024 && result.HeightPixels==576 && result.PreviewSha256==Digest(result.PreviewImage) &&
            expected.PreviewSha256==Digest(expected.PreviewImage) && expected.PreviewImage!=result.PreviewImage &&
            result.BitmapSha256.Length==64 && result.CleanupPending==null && !File.Exists(cad.LastBitmap) &&
            Json.Serialize(result).Replace(Json.Serialize(result.PreviewImage),Json.Serialize(expected.PreviewImage))==Json.Serialize(expected),
            "Capture state, normalized JPEG, input bitmap or receipt mismatch");
        using(var image=new System.Drawing.Bitmap(result.PreviewImage))
            Require(image.Width==1024 && image.Height==576 && image.GetPixel(20,20)!=image.GetPixel(800,420),"viewport contents");
        Require(!File.Exists(source.ProfilePath+".bak") && Digest(source.ProfilePath)==source.ProfileSha256,
            "capture changed saved profile");
        File.WriteAllText(Path.Combine(folder,"viewport.json"),Json.Serialize(new[]{result,expected}));
        var before=Inventory(folder);
        Reject(()=>ViewportThumbnail.Capture(cad.App,source,Path.Combine(folder,"other.SLDASM"),"Default",cad.Stamp,token),"wrong_document");
        Reject(()=>ViewportThumbnail.Capture(cad.App,source,cad.Document,"Other",cad.Stamp,token),"wrong_configuration");
        Reject(()=>ViewportThumbnail.Capture(cad.App,source,cad.Document,"Default",cad.Stamp+1,token),"stale_view");
        Reject(()=>ViewportThumbnail.Capture(cad.App,source,cad.Document,"Default",cad.Stamp,token,2),"unsupported_version");
        var wrong=new MaterialAssemblyFixture(Path.Combine(folder,"foreign"),manager.Handle);
        Set(manager,"SolidWorksApplication",wrong.App);
        Click(manager,button);
        Require(Get(manager,"LastViewport")==null && ((string)Get(manager,"TaskMessage")).StartsWith("wrong_document:") &&
            manager.Visible && wrong.LastBitmap==null && before==Inventory(folder),"wrong document captured");
        Set(manager,"SolidWorksApplication",cad.App);
        foreach(var code in new[]{"stale_view","capture_failed"})
        {
            cad.PanDuringCapture=code=="stale_view";
            cad.FailBitmap=!cad.PanDuringCapture;
            Reject(()=>ViewportThumbnail.Capture(cad.App,source,cad.Document,"Default",cad.Stamp,token),code);
            Require(!File.Exists(cad.LastBitmap),"client bitmap retained");
            Click(manager,button);
            Require(Get(manager,"LastViewport")==null && ((string)Get(manager,"TaskMessage")).StartsWith(code+":") &&
                manager.Visible && !File.Exists(cad.LastBitmap) && (string)Field(manager,"imagePath")==result.PreviewImage &&
                before==Inventory(folder),"capture refusal changed state "+code+" "+Get(manager,"TaskMessage"));
        }
        cad.FailBitmap=false;
        cad.PanDuringCapture=false;
        cad.TranslationX=0;
        RejectDuringPublication(cad,manager,source,source.ProfilePath,folder);
        Console.WriteLine("PASS bitmap, normalized JPEG, camera, profile and failure cleanup");
    }

    static string Check(PackageCopyReceipt result, SavedProjectOpening source, string settings, string target, string image)
    {
        var copy=result.Copy;
        Require(copy.ProjectPath==target && result.Operation=="package.copyProject" && result.Version==1 &&
            copy.ProjectId!=source.ProjectId && copy.VehicleNamespace!=source.VehicleNamespace &&
            copy.VehicleNamespace=="trail_copy_"+copy.ProjectId.Substring(0,8) && copy.SourceDocument==source.SourceDocument &&
            result.SourceProfile.ProjectId==source.ProjectId && Digest(source.ProjectPath)==source.ProjectSha256 &&
            result.SourceProfile.ProfileSha256==Digest(source.ProfilePath) && Digest(source.ProfilePath+".bak")==source.ProfileSha256 &&
            copy.ProfileSha256==Digest(copy.ProfilePath) && copy.ProfileSha256==Digest(source.ProfilePath) &&
            copy.ProjectSha256==Digest(target) && copy.ProfileName=="Trail copy" && result.SourceProfile.PreviewImage==image &&
            result.SourceProfile.PreviewSha256==Digest(image) && result.CleanupPending.Length==0 &&
            result.SettingsSha256==Digest(settings) && result.ChoicesSha256==Digest(settings+".projects.xml") &&
            SavedProjectOpening.Resume(source.SourceDocument,settings).ProjectId==copy.ProjectId,"wrong project copy or settings");
        var raw=File.ReadAllText(target);
        var project=Json.Deserialize<Dictionary<string,object>>(raw);
        foreach(var key in new[]{"FrameBuildReceipt","LastBuildReceipt","PhysicsBuildReceipt","PhysicsTemplateReceipt"})
            Require((string)project[key]=="","inherited "+key);
        Require(raw.Contains("preserved_component"),"copy lost source component");
        return (Json.Serialize(result)+"|"+raw+"|"+File.ReadAllText(settings)+"|"+File.ReadAllText(settings+".projects.xml"))
            .Replace(copy.ProjectId,"ID").Replace(copy.VehicleNamespace,"NS")
            .Replace(copy.ProjectSha256,"digest").Replace(result.SettingsSha256,"settings").Replace(result.ChoicesSha256,"choices")
            .Replace(Path.GetFileName(target),"TARGET");
    }
    static void CaptureDefaults(MaterialAssemblyFixture cad, string folder, SavedProjectOpening source)
    {
        var root=Directory.CreateDirectory(Path.Combine(folder,"defaults")).FullName;
        var path=Path.Combine(root,"profile.json");
        var model=(SolidWorks.Interop.sldworks.ModelDoc2)cad.App.ActiveDoc;
        var token=CancellationToken.None;
        Func<string,ViewportReceipt> capture=pin=>ViewportThumbnail.Capture(cad.App,null,cad.Document,"Default",
            cad.Stamp,token,1,model,path,pin);
        using(var manager=(Form)New("UI.ModManager",New("UI.ExporterSettings",Path.Combine(root,"store.xml")),path,null))
        {
            Set(manager,"SolidWorksApplication",cad.App);
            manager.Show();Application.DoEvents();
            var button=ActionButton(manager,"Capture SolidWorks viewport");
            var expected=capture(null);
            Click(manager,button);
            var actual=(ViewportReceipt)Get(manager,"LastViewport");
            Require(actual!=null && actual.ProjectId==null && actual.ProfilePath==path && actual.ProfileSha256==null &&
                actual.PreviewSha256==Digest(actual.PreviewImage) && !File.Exists(path) && !File.Exists(cad.LastBitmap) &&
                Json.Serialize(actual).Replace(Json.Serialize(actual.PreviewImage),Json.Serialize(expected.PreviewImage))==Json.Serialize(expected),
                "Defaults capture did not match client: "+Get(manager,"TaskMessage"));
            File.WriteAllText(Path.Combine(folder,"defaults.json"),Json.Serialize(new[]{actual,expected}));
            RejectDuringPublication(cad,manager,null,path,folder);
            File.WriteAllText(path,File.ReadAllText(source.ProfilePath));
            var files=Inventory(folder);
            Reject(()=>capture(null),"stale_profile");
            Reject(()=>ViewportThumbnail.Capture(cad.App,null,cad.Document+"other","Default",cad.Stamp,token,1,model,path,Digest(path)),"wrong_document");
            Click(manager,button);
            Require(Get(manager,"LastViewport")==null && manager.Visible &&
                ((string)Get(manager,"TaskMessage")).StartsWith("stale_profile:") &&
                (string)Field(manager,"imagePath")==actual.PreviewImage,"Defaults ignored a new profile");
            Reject(()=>ViewportThumbnail.Capture(cad.App,source,cad.Document,"Default",cad.Stamp,token,1,model,path,Digest(path)),"ambiguous_review");
            Reject(()=>ViewportThumbnail.Capture(cad.App,null,cad.Document,"Other",cad.Stamp,token,1,model,path,Digest(path)),"wrong_configuration");
            Reject(()=>ViewportThumbnail.Capture(cad.App,null,cad.Document,"Default",cad.Stamp,token,1,model,source.ProfilePath,source.ProfileSha256),"missing_review");
            try {ViewportThumbnail.Capture(cad.App,null,cad.Document,"Default",cad.Stamp,new CancellationToken(true),1,model,path,Digest(path));
                throw new Exception("accepted cancelled defaults capture");}
            catch(OperationCanceledException){}
            Require(files==Inventory(folder) && cad.Writes==0,"Defaults refusal wrote files or CAD");
            var reviewed=capture(Digest(path));
            Require(reviewed.ProfileSha256==Digest(path) && reviewed.ProfilePath==path &&
                reviewed.PreviewSha256==expected.PreviewSha256 && !File.Exists(path+".bak"),"Reviewed defaults changed");
        }
        Console.WriteLine("PASS projectless manager and client matched, stale defaults preserved the draft and all files");
    }

    public static void Run(string folder)
    {
        RunCases(folder,false);
        RunCases(Directory.CreateDirectory(Path.Combine(folder,"calibrated")).FullName,true);
    }

    static void RunCases(string folder,bool calibrated)
    {
        using (var sta=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,sta.Handle);
            File.WriteAllText(cad.Document,"assembly");
            var path=Path.Combine(folder,"original.beamng-project.json");
            var settings=Path.Combine(folder,"store.xml");
            var output=calibrated?Directory.CreateDirectory(Path.Combine(folder,"other")).FullName:folder;
            var target=Path.Combine(output,"copy.beamng-project.json");
            var second=Path.Combine(output,"client.beamng-project.json");
            var record=Path.Combine(folder,"record.json");
            var seal=new string('a',64);
            var data=Encoding.UTF8.GetBytes(Json.Serialize(new {
                format="beamng-cad-vehicle-calibration",version=1,name="Fixture",
                inputs=new {definition=seal,frame=seal,reference=seal,components=new {preserved_component=seal}},
                mass=new {loaded_kg=1.5,wheel_kg=1.5,hardpoints_kg=new {upper_ball=6.0},upright="hardpoint_lumped"},
                steering=new {front_damping=150,rear_damping=25,rack_multiplier=1.5},
                internal_capacity=new Dictionary<string,int>(),rear_pickups=new Dictionary<string,int>(),
                remove_frame_support_links=0
            }));
            if(calibrated) File.WriteAllBytes(record,data);
            var sidecar=target+".calibration-"+Hash(data)+".json";
            File.WriteAllText(path,Json.Serialize(new {
                VehicleCalibration=calibrated?new {Name="Fixture",File="record.json",Sha256=Hash(data)}:null,
                Version=3, SourceDocument=cad.Document, Identity=new {id=Id,@namespace="original_11223344"},
                LastBuildReceipt=Path.Combine(folder,"absent.json"), FrameBuildReceipt="frame",
                PhysicsBuildReceipt="physics", PhysicsTemplateReceipt="template",
                Components=new[]{new {Id="preserved_component",Name="Source",Template="rigid",Configuration="Default"}}
            }));
            File.WriteAllText(path+".profile.json",Json.Serialize(new {
                Name="Original",Brand="Trail",Author="Tester",Description="Managed",Configuration="Fixture",PreviewImage=""
            }));
            var source=SavedProjectOpening.Open(path);
            CaptureDefaults(cad,folder,source);
            var owner=New("UI.ExporterSettings",settings);
            var project=Get(source,"Project");
            Call(owner,"SelectProject",project);
            Set(owner,"LastBuildReceipt",Path.Combine(folder,"absent.json"));
            Call(owner,"Save");
            var choices=settings+".projects.xml";
            var originals=new[]{settings,choices,source.ProfilePath}.ToDictionary(x=>x,x=>File.ReadAllBytes(x));
            var preferences=WorkstationPreferences.Inspect(settings);
            using(var manager=(Form)New("UI.ModManager",New("UI.ExporterSettings",settings),null,project))
            {
                Set(manager,"SolidWorksApplication",cad.App);
                manager.Show();Application.DoEvents();
                Capture(cad,manager,source,folder);
                string image=(string)Field(manager,"imagePath");
                string hash=Digest(image);
                var button=ActionButton(manager,"Create independent mod copy...");
                var edit=Children(manager).OfType<TextBox>().Single(c=>c.Name=="ModName");
                edit.Text="Trail copy";
                Func<CancellationToken,int,PackageCopyReceipt> client=(cancel,version)=>PackageCopy.Create(source,preferences,
                    target,"Trail copy","Trail","Tester","Managed","Fixture",image,hash,cancel,version);
                var before=Inventory(folder);
                Set(manager,"CopyPicker",new Func<string>(()=>null));
                Click(manager,button);
                Reject(()=>client(CancellationToken.None,0),"invalid_review");
                try {client(new CancellationToken(true),1);throw new Exception("accepted cancellation");}
                catch(OperationCanceledException){}
                Require(before==Inventory(folder),"cancelled project changed");
                Set(manager,"CopyPicker",new Func<string>(()=>target));
                Action<string> refused=code=>{
                    var baseline=Inventory(folder);
                    Reject(()=>client(CancellationToken.None,1),code);
                    Click(manager,button);
                    Require(Get(manager,"LastCopy")==null && ((string)Get(manager,"TaskMessage")).StartsWith(code+":") &&
                        edit.Text=="Trail copy" && (string)Get(Get(manager,"CurrentProject"),"FilePath")==path &&
                        Inventory(folder)==baseline,"copy refusal changed files or view "+code+" "+Get(manager,"TaskMessage"));
                };
                File.WriteAllText(target+".profile.json","reserved");
                refused("destination_occupied");
                File.Delete(target+".profile.json");
                File.WriteAllText(choices,File.ReadAllText(choices).Replace(Id,"ffffffffffffffffffffffffffffffff"));
                refused("stale_selection");
                File.WriteAllBytes(choices,originals[choices]);
                var projectBytes=File.ReadAllBytes(path);
                File.AppendAllText(path," ");
                refused("stale_project");
                File.WriteAllBytes(path,projectBytes);
                File.AppendAllText(source.ProfilePath," ");
                refused("stale_profile");
                File.WriteAllBytes(source.ProfilePath,originals[source.ProfilePath]);
                if(calibrated)
                {
                    File.WriteAllText(record,"changed");refused("stale_calibration");
                    File.Delete(record);refused("missing_calibration");
                    File.WriteAllBytes(record,data);
                    File.WriteAllText(sidecar,"occupied");refused("calibration_occupied");
                    File.Delete(sidecar);
                }
                using(var locked=File.Open(choices,FileMode.Open,FileAccess.Read,FileShare.Read))
                    refused("copy_write_failed");
                Require(before==Inventory(folder),"refusals changed settings");
                if(calibrated)
                {
                    var clientOwner=Field(preferences,"Owner");
                    var managerOwner=Field(manager,"settings");
                    foreach(var file in originals.Keys)
                        if(!File.Exists(file+".bak"))File.WriteAllText(file+".bak","prior "+Path.GetFileName(file));
                    var prior=Inventory(folder);
                    var observed=new List<string>();
                    Action<SavedProjectOpening> refusePublished=provisional=>{
                        var active=SavedProjectOpening.Resume(cad.Document,settings);
                        Require(active.ProjectId==provisional.ProjectId && active.ProjectId!=source.ProjectId &&
                            active.ProjectPath==target && Digest(sidecar)==Hash(data) &&
                            Digest(source.ProfilePath)==active.ProfileSha256 && active.ProfileSha256!=source.ProfileSha256 &&
                            Digest(target)==active.ProjectSha256 && Digest(target+".profile.json")==active.ProfileSha256 &&
                            originals.All(item=>Digest(item.Key+".bak")==Hash(item.Value)) &&
                            Digest(settings)!=Hash(originals[settings]) && Digest(choices)!=Hash(originals[choices]),
                            "refusal must follow publication of the complete copy and backups");
                        observed.Add(active.ProjectId);
                        throw new InvalidDataException("declined_copy: restore the source selection.");
                    };
                    Set(clientOwner,"ValidatePublishedCopy",refusePublished);
                    Set(managerOwner,"ValidatePublishedCopy",refusePublished);
                    try
                    {
                        Reject(()=>client(CancellationToken.None,1),"declined_copy");
                        Require(observed.Count==1 && Inventory(folder)==prior &&
                            SavedProjectOpening.Resume(cad.Document,settings).ProjectId==source.ProjectId,
                            "client rollback lost prior files or selection");
                        Click(manager,button);
                        Require(observed.Count==2 && observed.Distinct().Count()==2 &&
                            Get(manager,"LastCopy")==null && ((string)Get(manager,"TaskMessage")).StartsWith("declined_copy:") &&
                            (string)Get(Get(manager,"CurrentProject"),"FilePath")==path && edit.Text=="Trail copy" &&
                            (bool)Field(manager,"metadataDirty") && (bool)Field(manager,"unappliedEdits") &&
                            (string)Field(manager,"imagePath")==image && (string)Field(manager,"imagePin")==hash &&
                            Inventory(folder)==prior && SavedProjectOpening.Resume(cad.Document,settings).ProjectId==source.ProjectId,
                            "manager rollback lost files, source, draft or image: "+Get(manager,"TaskMessage"));
                    }
                    finally
                    {
                        Set(clientOwner,"ValidatePublishedCopy",null);
                        Set(managerOwner,"ValidatePublishedCopy",null);
                    }
                    File.WriteAllText(Path.Combine(folder,"rollback.json"),Json.Serialize(new {
                        ProjectIds=observed,RestoredId=source.ProjectId,BeforeSha256=Hash(Encoding.UTF8.GetBytes(prior)),
                        AfterSha256=Hash(Encoding.UTF8.GetBytes(Inventory(folder)))
                    }));
                    Console.WriteLine("PASS both callers restored published calibration, project, profiles, backups, choices and draft");
                }
                Click(manager,button);
                var result=(PackageCopyReceipt)Get(manager,"LastCopy");
                Require(result!=null,(string)Get(manager,"TaskMessage"));
                var expected=Check(result,source,settings,target,image);
                Require((string)Get(Get(manager,"CurrentProject"),"FilePath")==target &&
                    Children(manager).OfType<TextBox>().Single(c=>c.Name=="ModReceipt").Text=="","UI failed to switch");
                foreach(var original in originals)File.WriteAllBytes(original.Key,original.Value);
                var other=PackageCopy.Create(source,preferences,second,"Trail copy","Trail","Tester","Managed",
                    "Fixture",image,hash,CancellationToken.None);
                Require(result.Copy.ProjectId!=other.Copy.ProjectId &&
                    Check(other,source,settings,second,image)==expected,"receipt, selection or saved copy differs");
                if(calibrated)
                {
                    Require(result.CalibrationPath==sidecar && result.CalibrationSha256==Digest(record) &&
                        Digest(sidecar)==Digest(record) && other.CalibrationPath!=sidecar &&
                        Digest(other.CalibrationPath)==Digest(record),"Calibration bytes or ownership changed");
                }
                else Require(result.CalibrationPath==null && other.CalibrationSha256==null,"Unexpected calibration");
                File.WriteAllText(Path.Combine(folder,"copies.json"),Json.Serialize(new[]{result,other}));
                Console.WriteLine("PASS production and client copy, reopened selection, profile, backups and receipts");
            }
        }
    }
}
