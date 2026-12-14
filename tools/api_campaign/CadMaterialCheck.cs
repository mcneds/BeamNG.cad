using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

public static class CadMaterialCheck
{
    const string Owner = "11223344556677889900aabbccddeeff";
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(CadMaterialAudit).Assembly.GetType("BeamNG.Cad."+name,true); }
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
            if (DateTime.UtcNow > deadline) throw new Exception("Material operation timed out");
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
    static void CheckGroup(Form form,string property,CadMaterialInspection expected)
    {
        form.Show();
        Application.DoEvents();
        if (property=="LastComponentMaterials")
        {
            Call(form,"ShowStage","Components");
            Call(form,"FocusComponent","spring");
        }
        var button=Children(form).OfType<Button>().Single(item=>item.Text=="Refresh materials");
        for(Control parent=button.Parent;parent!=null;parent=parent.Parent)
            if(parent is TabPage)((TabControl)parent.Parent).SelectedTab=(TabPage)parent;
        Application.DoEvents();
        Require(button.Visible&&button.Enabled,"Disabled refresh "+property);
        var initial=Get(form,property);
        button.PerformClick();
        if(property=="LastComponentMaterials")Pump(()=>Field(form,"cancel")==null);
        var receipt=Get(form,property);
        Require(receipt!=null&&!ReferenceEquals(initial,receipt)&&Json.Serialize(receipt)==Json.Serialize(expected),
            "Wrong group "+property+" "+((Control)Field(form,"status")).Text);
        Console.WriteLine("PASS "+property);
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
                Configuration="Default",Selections=new[]{Pick("AQ=="),Pick("Ag==")},
                BodyIds=new[]{BodyId("AQ=="),BodyId("Ag==")},
                CoiloverMassMaterials=new[]{new {BodyId=BodyId("AQ=="),Material="aluminum_6061"}}}}
        }));
        File.WriteAllText(cad.Document+".truemesh-prep.json",Json.Serialize(new {
            Format="beamng-cad-preparation",Version=1,SourceDocument=cad.Document,
            Assignments=new[]{new {Id="frame",Role="frame",Configuration="Default",Selections=new[]{Pick("Aw==")},
                Hull=new {Orientation="X-ZY", CoordinateConvention="solidworks-y-up-to-beamng-z-up-v1"}}}
        }));
        return project;
    }

    static void Reject(Action action,string code)
    {
        try { action(); throw new Exception("Accepted "+code); }
        catch(Exception error) { if (!error.Message.StartsWith(code+":")) throw; }
        Console.WriteLine("PASS refused "+code);
    }

    public static void Run(string folder)
    {
        using (var host = new Form {Width=1050,Height=780,ShowInTaskbar=false})
        {
            var cad = new MaterialAssemblyFixture(folder,host.Handle);
            var path = Prepare(folder,cad);
            var app = cad.App;
            var pin = Digest(path);
            string frame = cad.Document+".truemesh-prep.json";
            var original = Directory.GetFiles(folder).ToDictionary(file=>file,Digest);
            var token = CancellationToken.None;
            var clientTask = CadMaterialAudit.ReadAsync(app,path,Owner,pin,cad.Document,"Default",12,token);
            Pump(()=>clientTask.IsCompleted);
            var audit = clientTask.GetAwaiter().GetResult();
            Console.WriteLine(Json.Serialize(audit));
            var steel = audit.Bodies.Single(item=>item.BodyId==BodyId("AQ=="));
            var aluminium = audit.Bodies.Single(item=>item.BodyId==BodyId("Ag=="));
            Require(audit.Bodies.Count==3 && steel.State=="Ready" && steel.Assignment=="body" &&
                steel.DensityKgPerM3==7850 && steel.YoungPa==200e9 && steel.ShearPa==80e9 &&
                steel.DatabaseSha256==Digest(cad.Database) && steel.ProjectMassMaterial!=null &&
                aluminium.Assignment=="inherited part" && aluminium.DensityKgPerM3==2700,"Material source or units");
            var group = CadMaterialAudit.ReadGroup(app,cad.Document,"Default",12,"component","spring",token,path,Owner,pin);
            var savedFrame = CadMaterialAudit.ReadGroup(app,cad.Document,"Default",12,"frame","frame",token);
            Require(group.Bodies.Count==2 && savedFrame.Bodies.Single().BodyId==BodyId("Aw==") &&
                savedFrame.FrameSha256==Digest(frame),"Group identity");
            cad.Selected.Add(cad.Bodies[0]);
            cad.RejectSelection=true;
            Reject(()=>CadMaterialAudit.Show(app,audit,aluminium,token),"selection_failed");
            Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]),"Selection was not restored");
            cad.RejectSelection=false;
            cad.MissingOwner=true;
            Reject(()=>CadMaterialAudit.Show(app,audit,aluminium,token),"selection_failed");
            Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[0]),"Missing owner changed selection");
            cad.MissingOwner=false;
            var selection = CadMaterialAudit.Show(app,audit,aluminium,token);
            Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[1]),"Wrong selected body");
            Reject(()=>CadMaterialAudit.Show(app,audit,group.Bodies[0],token),"stale_audit");
            Reject(()=>CadMaterialAudit.Show(app,audit,steel,token,2),"unsupported_version");
            cad.Stamp++;
            Reject(()=>CadMaterialAudit.Show(app,audit,steel,token),"stale_document");
            cad.Stamp--;
            cad.Configuration="Other";
            Reject(()=>CadMaterialAudit.Show(app,audit,steel,token),"wrong_configuration");
            cad.Configuration="Default";
            Reject(()=>CadMaterialAudit.ReadGroup(app,cad.Document,"Default",12,"component","spring",token,path,"foreign",pin),"wrong_identity");
            Reject(()=>CadMaterialAudit.ReadGroup(app,cad.Document,"Default",12,"frame","unknown",token),"missing_frame");
            Task.Run(()=>Reject(()=>CadMaterialAudit.Show(app,audit,steel,token),"wrong_thread")).GetAwaiter().GetResult();
            var bytes=File.ReadAllBytes(path);
            try
            {
                File.AppendAllText(path," ");
                Reject(()=>CadMaterialAudit.Show(app,audit,steel,token),"stale_project");
                Reject(()=>CadMaterialAudit.ReadGroup(app,cad.Document,"Default",12,"component","spring",token,path,Owner,pin),"stale_project");
            }
            finally { File.WriteAllBytes(path,bytes); }
            bytes=File.ReadAllBytes(frame);
            try
            {
                File.WriteAllText(frame,File.ReadAllText(frame).Replace("X-ZY","XYZ"));
                var legacy=Digest(frame);
                Reject(()=>CadMaterialAudit.Show(app,audit,steel,token),"stale_frame");
                Reject(()=>CadMaterialAudit.ReadGroup(app,cad.Document,"Default",12,"frame","frame",token),"stale_frame");
                Require(Digest(frame)==legacy &&
                    Directory.GetFiles(folder).Length==original.Count,"Inspection migrated the saved frame");
            }
            finally { File.WriteAllBytes(frame,bytes); }
            cad.Sheet=true;
            var sheet=CadMaterialAudit.ReadGroup(app,cad.Document,"Default",12,"component","spring",token,path,Owner,pin)
                .Bodies.Single(item=>item.BodyId==aluminium.BodyId);
            var sheetTask=CadMaterialAudit.ReadAsync(app,path,Owner,pin,cad.Document,"Default",12,token);
            Pump(()=>sheetTask.IsCompleted);
            var projectSheet=sheetTask.GetAwaiter().GetResult().Bodies.Single(item=>item.BodyId==aluminium.BodyId);
            Require(sheet.IsSurface && sheet.NeedsThickness && projectSheet.IsSurface && projectSheet.NeedsThickness &&
                sheet.Assignment=="inherited part","Surface thickness and inheritance");
            cad.Sheet=false;
            Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[1]),"Refusal changed selection");
            Console.WriteLine("PASS client audit, selection, component and frame");
            cad.Selected.Clear();
            var settings=New("UI.ExporterSettings",Path.Combine(folder,"settings.xml"));
            using(var view=(Control)New("UI.ProjectWorkspace",app,settings))
            {
                host.Controls.Add(view);host.Show();
                var project=TypeOf("Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
                Call(view,"SelectProject",project,app.ActiveDoc);
                Require((bool)Call(view,"Navigate","Materials"),"Open Materials");
                Pump(()=>Field(view,"materialTask")==null);
                var page=(Control)Field(view,"materials");
                var refresh=(Button)page.Controls.Find("RefreshMaterials",true).Single();
                var first=Get(view,"LastMaterialAudit");
                refresh.PerformClick();
                Pump(()=>Field(view,"materialTask")==null);
                var result=Get(view,"LastMaterialAudit");
                Require(first!=null && !ReferenceEquals(first,result) && Json.Serialize(result)==Json.Serialize(audit),
                    "Different audit: "+Field(view,"materialTaskLog"));
                Call(page,"FocusScope","spring");
                ((ComboBox)page.Controls.Find("MaterialsStatusFilter",true).Single()).SelectedIndex=1;
                var list=(ListView)page.Controls.Find("MaterialsRows",true).Single();
                foreach(ListViewItem row in list.Items) row.Selected=Equals(Get(row.Tag,"BodyId"),aluminium.BodyId);
                Application.DoEvents();
                var show=(Button)page.Controls.Find("ShowMaterialBodyInSolidWorks",true).Single();
                Require(show.Enabled && list.SelectedItems.Count==1,"Select the inherited material in All bodies");
                show.PerformClick();
                Require(Json.Serialize(Get(view,"LastMaterialSelection"))==Json.Serialize(selection) &&
                    ReferenceEquals(cad.Selected.Single(),cad.Bodies[1]),"Different selected body: "+((Control)Field(page,"feedback")).Text);
                Console.WriteLine("PASS workspace audit and highlight");
            }
            using(var components=(Form)New("UI.ComponentWorkflow",app,app.ActiveDoc,settings))
                CheckGroup(components,"LastComponentMaterials",group);
            using(var editor=(Form)New("UI.FrameWorkflow",app,app.ActiveDoc,settings))
            {
                CheckGroup(editor,"LastFrameMaterials",savedFrame);
                try
                {
                    File.WriteAllText(frame, File.ReadAllText(frame).Replace("Aw==","Ag=="));
                    try { Call(editor,"RefreshMaterials"); throw new Exception("Displayed a changed frame"); }
                    catch(TargetInvocationException failure)
                    {
                        Require(failure.GetBaseException().Message.StartsWith("stale_frame:") &&
                            Get(editor,"LastFrameMaterials")==null,"Unexpected changed frame result");
                    }
                }
                finally { File.WriteAllBytes(frame,bytes); }
            }
            Require(cad.Writes==0 && original.All(pair=>Digest(pair.Key)==pair.Value),"Inspection wrote an input");
            File.WriteAllText(Path.Combine(folder,"audit.json"),Json.Serialize(audit));
        }
    }
}
