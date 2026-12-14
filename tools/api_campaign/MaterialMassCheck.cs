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
using SolidWorks.Interop.sldworks;

// Offscreen production workspace with managed document and audit rows. Only the
// application side uses reflection. The independent editor uses the public API.
public static class MaterialMassCheck
{
    const string Id="11223344556677889900aabbccddeeff";
    const BindingFlags Flags=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(ProjectMassEdit).Assembly.GetType("BeamNG.Cad."+name,true); }
    static object New(string name,params object[] args) { return Activator.CreateInstance(TypeOf(name),Flags,null,args,null); }
    static object Call(object owner,string name,params object[] args) { return owner.GetType().GetMethod(name,Flags).Invoke(owner,args); }
    static object Get(object owner,string name) { return owner.GetType().GetField(name,Flags).GetValue(owner); }
    static object Property(object owner,string name) { return owner.GetType().GetProperty(name,Flags).GetValue(owner,null); }
    static void Set(object owner,string name,object value) { owner.GetType().GetField(name,Flags).SetValue(owner,value); }
    static void Prop(object owner,string name,object value) { owner.GetType().GetProperty(name,Flags).SetValue(owner,value,null); }
    static object Load(string path) { return TypeOf("Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path}); }
    static string Hash(string path) { using(var f=File.OpenRead(path))using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(f)).Replace("-","").ToLowerInvariant(); }
    static string State(string root) { return Json.Serialize(Directory.GetFiles(root,"*",SearchOption.AllDirectories).OrderBy(p=>p).ToDictionary(p=>p,Hash)); }
    static void Check(bool ok,string text) { if(!ok)throw new Exception(text);Console.WriteLine("PASS "+text); }
    static void Pump(Control view)
    {
        var limit=DateTime.UtcNow.AddSeconds(10);
        do {
            Application.DoEvents();
            if(DateTime.UtcNow>limit)throw new TimeoutException("Material audit did not complete.");
        } while((bool)Property(view,"IsBusy"));
    }

    static object Row(string group,string body,bool sheet)
    {
        var row=New("Preparation.MaterialAuditRow");
        Prop(row,"GroupId",group);Prop(row,"ProjectId",Id);Prop(row,"GroupName",group);
        Prop(row,"IsRequiredForFrame",true);Prop(row,"IsSurface",sheet);Prop(row,"NeedsThickness",sheet);
        var material=New("Preparation.BodyMaterial");
        Set(material,"BodyId",body);Set(material,"Body",body);
        Set(material,"ReadState",Enum.Parse(TypeOf("Preparation.MaterialAuditState"),"Missing"));
        Prop(row,"Material",material);
        return row;
    }

    static bool GroupReset(string action) { return action=="group"||action=="retired"||action=="overlap-group"||action=="overlap-expanded"; }
    static MassEditReceipt Client(string path,string pin,string action)
    {
        var targets=new Dictionary<string,string[]> {{"spring",new[]{"rod"}}};
        if(action=="sheet")return ProjectMassEdit.SetSheetThickness(path,Id,pin,new[]{"right","left"},0.00275,1);
        if(action=="foreign")targets["spring"]=new[]{"unassigned"};
        if(action=="retired")targets["spring"]=new[]{"case"};
        return ProjectMassEdit.SetCoiloverMaterial(path,Id,pin,targets,GroupReset(action)?"groups":"bodies",
            action=="steel"?"steel":action=="alloy"?"aluminum_6061":null,1);
    }

    static void Sheet(Control page,bool cancel)
    {
        var command=(Button)page.Controls.Find("SetMaterialSheetThickness",true).Single();
        bool opened=false;
        using(var timer=new System.Windows.Forms.Timer {Interval=30}){
            timer.Tick+=(s,e)=>{
                var form=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Modal&&f.Text=="Set sheet thickness");
                if(form==null)return;
                timer.Stop();opened=true;
                if(cancel){form.Close();return;}
                var controls=form.Controls[0].Controls.Cast<Control>().ToArray();
                controls.OfType<NumericUpDown>().Single().Value=2.75m;
                controls.OfType<Button>().Single(b=>b.Text=="Apply thickness").PerformClick();
            };
            timer.Start();command.PerformClick();
        }
        Check(opened,"actual bulk thickness dialog");
    }

    [DllImport("user32.dll")] static extern IntPtr GetActiveWindow();
    [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetWindowText(IntPtr window,System.Text.StringBuilder text,int size);
    [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window,uint message,IntPtr w,IntPtr l);
    static void ApplyDraft(ToolStripItem item)
    {
        var answered=false;
        using(var timer=new System.Windows.Forms.Timer {Interval=30}){
            timer.Tick+=(s,e)=>{
                var window=GetActiveWindow();var title=new System.Text.StringBuilder(100);
                GetWindowText(window,title,100);
                if(title.ToString()!="Pending physical properties")return;
                timer.Stop();answered=PostMessage(window,0x111,new IntPtr(6),IntPtr.Zero);
            };
            timer.Start();item.PerformClick();
        }
        Check(answered,"applied the earlier physical draft");
    }

    static void Menu(Control page,string action)
    {
        var button=(Button)page.Controls.Find("CoiloverMassMaterial",true).Single();
        button.PerformClick();
        var menu=ToolStripManager.FindToolStrip("CoiloverMaterialChoices") as ContextMenuStrip;
        Check(menu!=null&&menu.Visible,"typed material menu "+action);
        var index=action=="steel"?1:action=="alloy"?2:GroupReset(action)?4:0;
        var item=menu.Items[index];
        Check(item.ToolTipText.Contains("F1"),"menu help "+action);
        // The menu belongs to the original selection, even across a row change.
        var list=(ListView)page.Controls.Find("MaterialsRows",true).Single();
        foreach(ListViewItem row in list.Items)row.Selected=(string)Property(row.Tag,"BodyId")=="case";
        item.Text="Translated caption";
        var extra=0;
        item.Click+=(s,e)=>extra++;
        if(action=="draft")ApplyDraft(item);else item.PerformClick();
        Check(extra==0,"menu command has one dispatch "+action);
        Application.DoEvents();
        Check(menu.IsDisposed,"menu released after dispatch "+action);
    }

    static void Fixture(string path,string document,string initial="steel",string action="")
    {
        var moved=action=="retired";
        var shared=action=="overlap-expanded"?"case":"rod";
        var project=new {
            Version=3,Identity=new {id=Id, @namespace="mass_11223344"}, SourceDocument=document,
            Components=new object[]{
                new {Id="left",Name="Left",Thickness=.001,MassPolicy="cad",SurfaceMassMode="thickness",WeldedToFrame=true},
                new {Id="right",Name="Right",Thickness=.002,MassPolicy="cad",SurfaceMassMode="thickness"},
                new {Id="excluded",Name="Ignored",MassPolicy="cad",SurfaceMassMode="ignore"},
                new {Id="custom",Name="Custom",MassPolicy="custom",CustomMassKg=15.0},
                new {Id="spring",Name="Spring",MassPolicy="cad",MvpRole="fl_spring_damper",BodyIds=moved?new[]{"case"}:new[]{"rod","case"},
                    CoiloverMassMaterials=new[]{new {BodyId="rod",Material=initial}, new {BodyId="case",Material="aluminum_6061"}}},
                new {Id="other",Name="Other",MassPolicy="cad",MvpRole="fr_spring_damper",
                    BodyIds=moved||action.StartsWith("overlap-")?new[]{"retained",shared}:new[]{"retained"},
                    CoiloverMassMaterials=moved?new[]{new {BodyId="retained",Material="steel"},new {BodyId="rod",Material="aluminum_6061"}}:
                        new[]{new {BodyId="retained",Material="steel"}}}
            }
        };
        File.WriteAllText(path,Json.Serialize(project));
    }

    static void Pair(string root,string action)
    {
        var folder=Directory.CreateDirectory(Path.Combine(root,action)).FullName;
        var fixture=Directory.CreateDirectory(Path.Combine(folder,"input")).FullName;
        var document=Path.Combine(fixture,"mass.SLDASM");
        var path=Path.Combine(fixture,"mass.beamng-project.json");
        File.WriteAllText(document,"Managed document fixture");
        Fixture(path,document,action=="steel"?"aluminum_6061":"steel",action);
        var locked=action=="lock-project"||action=="lock-backup";
        var overlap=action.StartsWith("overlap-");
        File.WriteAllText(path+".tmp","unrelated");
        if(overlap){
            File.WriteAllText(path+".bak","existing backup");
            var state=State(fixture);
            try{Client(path,Hash(path),action);throw new Exception("Accepted "+action);}
            catch(InvalidOperationException error){Check(error.Message.StartsWith("wrong_body:")&&state==State(fixture),
                action+" client refused ambiguous ownership without writes");}
        }
        if(locked){
            File.WriteAllText(path,File.ReadAllText(path).Replace("\"Version\":3","\"Version\":2"));
            File.WriteAllText(path+".bak","existing backup");
            var state=State(fixture);
            using(File.OpenRead(action=="lock-backup"?path+".bak":path)){
                try{Client(path,Hash(path),"alloy");throw new Exception("Unexpected save");}
                catch(IOException e){Check(e.Message.StartsWith("mass_write_failed:")&&state==State(fixture),
                    action+" client preserved original, backup, migration and staging files");}
            }
        }
        var original=File.ReadAllBytes(path);
        var pin=Hash(path);
        var reject=locked||new[]{"foreign","stale","stamp","cancel","draft","row-owner","sheet-stale","document","configuration"}.Contains(action);
        reject|=overlap;
        if(!reject){
            var api=Client(path,pin,action);
            File.WriteAllText(Path.Combine(folder,"api.json"),Json.Serialize(api));
            File.Copy(path,Path.Combine(folder,"api.project.json"));
            Check(Hash(path+".bak")==pin&&Hash(path)==api.SavedProjectSha256,action+" client hashes");
            File.WriteAllBytes(path,original);
            File.Delete(path+".bak");
        }
        using(var host=new Form {Width=950,Height=780,StartPosition=FormStartPosition.Manual,Location=new Point(-20000,-20000),ShowInTaskbar=false}){
            var app=HandbookAssemblyFixture.CreateWithFrame(document,host.Handle);
            var settings=New("UI.ExporterSettings",Path.Combine(fixture,"settings.xml"));
            var view=(Control)New("UI.ProjectWorkspace",app,settings);
            host.Controls.Add(view);host.Show();
            var project=Load(path);
            Call(view,"SelectProject",project,app.ActiveDoc);
            Check((bool)Call(view,"Navigate","Materials"),action+" workspace");
            Pump(view);
            var page=(Control)Get(view,"materials");
            var sheet=action=="sheet"||action=="cancel"||action=="sheet-stale";
            var rows=Array.CreateInstance(TypeOf("Preparation.MaterialAuditRow"),2);
            rows.SetValue(sheet?Row("left","skin",true):Row("spring",action=="foreign"?"unassigned":action=="retired"?"case":"rod",false),0);
            rows.SetValue(sheet?Row("right","panel",true):action=="retired"?Row("other","rod",false):Row("spring","case",false),1);
            foreach(var row in rows){
                Prop(row,"Document",action=="document"?Path.Combine(fixture,"other.SLDASM"):document);
                Prop(row,"AssemblyConfiguration",action=="configuration"?"Another configuration":
                    Property(Get(view,"session"),"Configuration"));
            }
            if(action=="row-owner")Prop(rows.GetValue(0),"ProjectId","another project");
            Call(page,"ShowRows",rows);
            Set(view,"materialAuditRows",rows);Set(view,"materialAuditProject",project);
            Set(view,"materialsModel",app.ActiveDoc);Set(view,"materialsStamp",action=="stamp"?-1:0);
            var list=(ListView)page.Controls.Find("MaterialsRows",true).Single();
            foreach(ListViewItem row in list.Items)row.Selected=sheet||row.Tag==rows.GetValue(0);
            if(action=="stale"||action=="sheet-stale")File.AppendAllText(path," ");
            if(action=="stale"||action=="sheet-stale")
                view.GetType().GetProperty("LastMassEdit",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(view,new MassEditReceipt(),null);
            if(action=="draft"){
                var group=((IList)Get(project,"Components")).Cast<object>().Single(g=>(string)Get(g,"Id")=="left");
                Call(page,"LoadPhysicalGroup",group);
                ((NumericUpDown)page.Controls.Find("SurfaceThickness",true).Single()).Value=4;
            }
            var before=State(fixture);
            using(locked?File.OpenRead(action=="lock-backup"?path+".bak":path):null){
                if(sheet)Sheet(page,action=="cancel");else Menu(page,action);
            }
            Pump(view);
            var result=(MassEditReceipt)Property(view,"LastMassEdit");
            if(reject){
                var error=page.Controls.Find("MaterialsFeedback",true).Single().Text;
                var reason=locked?"mass_write_failed":action=="foreign"||overlap?"wrong_body":action=="stale"||action=="sheet-stale"?"stale_project":"stale_audit";
                if(action!="cancel")Check(error.StartsWith(reason+":"),action+" refusal: "+error);
                if(action=="draft"){
                    var parts=((IList)Get(Load(path),"Components")).Cast<object>().ToDictionary(g=>(string)Get(g,"Id"));
                    Check(result==null&&Hash(path+".bak")==pin&&(double)Get(parts["left"],"Thickness")==.004&&
                        ((IList)Get(parts["spring"],"CoiloverMassMaterials")).Count==2,"earlier save persists, stale override does not");
                    return;
                }
                Check(result==null&&before==State(fixture),action+" refused or cancelled without writes");
                return;
            }
            Check(File.ReadAllText(path+".tmp")=="unrelated",action+" retained unrelated temporary file");
            if(result==null)throw new Exception(action+" no receipt: "+string.Join(" / ",page.Controls.Find("MaterialsFeedback",true).Select(c=>c.Text)));
            File.WriteAllText(Path.Combine(folder,"button.json"),Json.Serialize(result));
            File.Copy(path,Path.Combine(folder,"button.project.json"));
            Check(result.CleanupPending.Length==0&&Hash(path+".bak")==pin&&Hash(path)==result.SavedProjectSha256&&
                Hash(path)==Hash(Path.Combine(folder,"api.project.json"))&&
                Hash(Path.Combine(folder,"button.json"))==Hash(Path.Combine(folder,"api.json")),action+" identical projects and receipts");
            var components=((IList)Get(Load(path),"Components")).Cast<object>().ToDictionary(g=>(string)Get(g,"Id"));
            if(sheet)Check(new[]{"left","right"}.All(id=>(double)Get(components[id],"Thickness")==.00275),"2.75 mm saved as 0.00275 m");
            else {
                var entries=(IList)Get(components["spring"],"CoiloverMassMaterials");
                var keys=entries==null?new Dictionary<string,string>():entries.Cast<object>().ToDictionary(e=>(string)Get(e,"BodyId"),e=>(string)Get(e,"Material"));
                Check((GroupReset(action)?keys.Count==0:keys["case"]=="aluminum_6061"&&
                    (action=="bodies"?!keys.ContainsKey("rod"):keys["rod"]==(action=="steel"?"steel":"aluminum_6061")))&&
                    ((IList)Get(components["other"],"CoiloverMassMaterials")).Count==(action=="retired"?2:1),action+" reopened body scope");
                if(action=="retired"){
                    var retired=result.Changes.Single(c=>c.BodyId=="rod");
                    var moved=((IList)Get(components["other"],"CoiloverMassMaterials")).Cast<object>().Single(e=>(string)Get(e,"BodyId")=="rod");
                    Check(retired.GroupId=="spring"&&retired.RetiredOverride&&retired.PreviousMaterial=="steel"&&retired.Material==null&&
                        (string)Get(moved,"Material")=="aluminum_6061"&&
                        !result.Changes.Single(c=>c.BodyId=="case").RetiredOverride&&
                        result.Changes.Single(c=>c.BodyId=="case").PreviousMaterial=="aluminum_6061"&&
                        ((IList)Get(components["other"],"BodyIds")).Contains("rod"),"retired assignment reported and new owner preserved");
                }
            }
        }
    }

    public static void Run(string root)
    {
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.ThrowException);
        foreach(var action in new[]{"overlap-body","overlap-group","overlap-expanded","retired"})Pair(root,action);
        foreach(var action in new[]{"sheet","cancel","alloy","steel","bodies","group","foreign","stale","stamp","row-owner","sheet-stale","draft","document","configuration","lock-project","lock-backup"})Pair(root,action);
        var path=Path.Combine(root,"input.json");
        Fixture(path,Path.Combine(root,"managed.SLDASM"));
        var pin=Hash(path);
        Action<Action,string> reject=(invoke,code)=>{
            var before=State(root);
            try{invoke();throw new Exception("Accepted "+code);}
            catch(Exception e){Check(e.Message.StartsWith(code+":")&&before==State(root),code+" refused without writes: "+e.Message);}
        };
        reject(()=>Client(path,pin,"foreign"),"wrong_body");
        reject(()=>Client(path,"changed","sheet"),"stale_project");
        reject(()=>ProjectMassEdit.SetSheetThickness(path,"other",pin,new[]{"left"},.002),"wrong_identity");
        reject(()=>ProjectMassEdit.SetSheetThickness(path,Id,pin,new[]{"left"},double.NaN),"invalid_thickness");
        reject(()=>ProjectMassEdit.SetSheetThickness(path,Id,pin,new[]{"left"},.002,2),"unsupported_version");
        reject(()=>ProjectMassEdit.SetSheetThickness(path,Id,pin,new[]{"left","missing"},.002),"missing_component");
        reject(()=>ProjectMassEdit.SetSheetThickness(path,Id,pin,new[]{"left","excluded"},.002),"ignored_sheet");
        reject(()=>ProjectMassEdit.SetSheetThickness(path,Id,pin,new[]{"left","custom"},.002),"mass_policy");
        var selected=new Dictionary<string,string[]> {{"spring",new[]{"rod"}}};
        reject(()=>ProjectMassEdit.SetCoiloverMaterial(path,Id,pin,selected,"groups","steel"),"invalid_override");
        reject(()=>ProjectMassEdit.SetCoiloverMaterial(path,Id,pin,selected,"bodies","unknown"),"invalid_override");
        reject(()=>ProjectMassEdit.SetCoiloverMaterial(path,Id,pin,selected,"bodies","steel",2),"unsupported_version");
        reject(()=>ProjectMassEdit.SetCoiloverMaterial(path,Id,pin,
            new Dictionary<string,string[]> {{"spring",new[]{"rod","rod"}}},"bodies",null),"invalid_targets");
        var original=File.ReadAllText(path);
        File.WriteAllText(path,original.Replace("\"rod\",\"case\"","\"rod\",\"rod\""));
        reject(()=>Client(path,Hash(path),"alloy"),"wrong_body");
        File.WriteAllText(path,original.Replace("\"BodyId\":\"case\"","\"BodyId\":\"rod\""));
        reject(()=>Client(path,Hash(path),"bodies"),"invalid_overrides");
        File.WriteAllText(path,original.Replace("\"rod\",\"case\"","\"rod\""));
        reject(()=>Client(path,Hash(path),"alloy"),"invalid_overrides");
        File.WriteAllText(path,original.Replace("\"MassPolicy\":\"cad\",\"MvpRole\"","\"MassPolicy\":\"custom\",\"MvpRole\""));
        reject(()=>Client(path,Hash(path),"bodies"),"mass_policy");
    }
}
