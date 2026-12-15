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
            CheckAssignments(cad,path,pin,audit,aluminium);
        }
    }

    static CadMaterialAssignmentReceipt Apply(MaterialAssemblyFixture cad,CadMaterialReview review,string name)
    {
        var task=CadMaterialAssignment.ApplyAsync(cad.App,review,review.Choices.Single(option=>option.Name==name),CancellationToken.None);
        Pump(()=>task.IsCompleted);
        var receipt=task.GetAwaiter().GetResult();
        if(receipt.Review.ProjectId!=null && receipt.MayHaveWritten)
        {
            var path=cad.Document+".beamng-project.json";
            Require(receipt.SavedProjectSha256==Digest(path) && Digest(path+".bak")==Hash(initial),
                "Client project or backup mismatch "+receipt.Error);
        }
        return receipt;
    }

    static void PickMaterial(Control view,string caption,string material,Action whileOpen,Func<bool> done)
    {
        var button=Children(view).OfType<Button>().Single(item=>item.Text.TrimEnd((char)0x2026,'.')==caption);
        for(Control parent=button.Parent;parent!=null;parent=parent.Parent)
            if(parent is TabPage)((TabControl)parent.Parent).SelectedTab=(TabPage)parent;
        Application.DoEvents();
        Require(button.Visible&&button.Enabled,"Disabled "+caption);
        Exception problem=null;
        bool seen=false;
        using(var timer=new System.Windows.Forms.Timer {Interval=20})
        {
            timer.Tick+=(sender,args)=>{
                var picker=Application.OpenForms.Cast<Form>().SingleOrDefault(form=>form.Name=="MaterialPicker" && form.Visible);
                if(picker==null)return;
                timer.Stop();
                seen=true;
                try
                {
                    if(whileOpen!=null)whileOpen();
                    if(material==null){((Button)picker.Controls.Find("MaterialPickerCancel",true).Single()).PerformClick();return;}
                    var list=(ListView)picker.Controls.Find("MaterialPickerChoices",true).Single();
                    list.Items.Cast<ListViewItem>().Single(row=>row.Text==material).Selected=true;
                    var apply=(Button)picker.Controls.Find("MaterialPickerApply",true).Single();
                    Require(apply.Enabled,"Picker disabled");
                    apply.PerformClick();
                }
                catch(Exception error){problem=error;picker.Close();}
            };
            timer.Start();
            button.PerformClick();
            Pump(done);
        }
        if(problem!=null)throw problem;
        if(!seen)throw new Exception("Picker did not open for "+caption+" "+string.Join(" ",Children(view)
            .Where(c=>c is Label || c is TextBox).Select(c=>c.Text).Where(t=>!string.IsNullOrEmpty(t)&&t.Length>40).Take(5)));
    }

    static void Compare(Control view,string property,CadMaterialAssignmentReceipt expected,string path)
    {
        var actual=(CadMaterialAssignmentReceipt)Get(view,property);
        Require(actual!=null,property+" no receipt");
        var left=Json.Serialize(actual);
        var right=Json.Serialize(expected);
        if(left!=right)
        {
            int at=0;
            while(at<left.Length && at<right.Length && left[at]==right[at])at++;
            throw new Exception(property+" differed at "+at+" "+left.Substring(at,Math.Min(left.Length-at,100))+
                " vs "+right.Substring(at,Math.Min(right.Length-at,100)));
        }
        if (expected.Review.ProjectId != null)
        {
            Require(expected.SavedProjectSha256==Digest(path) && expected.SavedProjectSha256!=expected.Review.ProjectSha256 &&
                Digest(path+".bak")==Hash(initial) && expected.InvalidatedGroups.SequenceEqual(new[]{"spring"}),
                "Saved revision or invalidation mismatch "+expected.Error);
        }
        else Require(Digest(path)==Hash(initial),"Frame wrote project");
        var folder=Path.GetDirectoryName(path);
        var name=expected.Review.Scope+(expected.Review.IncludesPartTargets?"-sheet":"")+(expected.Error==null?"":"-incomplete");
        File.WriteAllText(Path.Combine(folder,name+"-client.json"),right);
        File.WriteAllText(Path.Combine(folder,name+"-button.json"),left);
        Console.WriteLine("PASS paired "+name);
    }

    static byte[] initial;
    static void Reset(MaterialAssemblyFixture cad)
    {
        File.WriteAllBytes(cad.Document+".beamng-project.json",initial);
        cad.Materials[0]="Steel";cad.Materials[1]=null;cad.Materials[2]="Steel";
        cad.Inherited="Aluminium";
        cad.Selected.Clear();
        cad.Selected.Add(cad.Bodies[1]);
        cad.Writes=0;
    }

    static void CompareWrites(MaterialAssemblyFixture cad,string path,string pin,CadMaterialInspection audit,CadMaterialBody aluminium)
    {
        var token=CancellationToken.None;
        var app=cad.App;
        var settings=New("UI.ExporterSettings",Path.Combine(Path.GetDirectoryName(path),"assign.xml"));
        Reset(cad);
        // The client temporarily activates a part and pumps messages. Finish that
        // run before opening the workspace so its timer cannot invalidate the
        // assembly audit while the other caller is editing the part.
        var auditRequest=CadMaterialAssignment.Review(app,cad.Document,"Default",12,"audit",token,path,Owner,pin,
            null,audit,new[]{aluminium});
        var expectedAudit=Apply(cad,auditRequest,"Steel");
        Reset(cad);
        using(var host=new Form {Width=1050,Height=780,ShowInTaskbar=false})
        using(var view=(Control)New("UI.ProjectWorkspace",app,settings))
        {
            host.Controls.Add(view);host.Show();
            var project=TypeOf("Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
            Call(view,"SelectProject",project,app.ActiveDoc);
            Require((bool)Call(view,"Navigate","Materials"),"Open Materials");
            Func<bool> done=()=>Field(view,"materialTask")==null;
            Pump(done);
            var page=(Control)Field(view,"materials");
            Call(page,"FocusScope","spring");
            ((ComboBox)page.Controls.Find("MaterialsStatusFilter",true).Single()).SelectedIndex=1;
            var list=(ListView)page.Controls.Find("MaterialsRows",true).Single();
            foreach(ListViewItem row in list.Items) row.Selected=Equals(Get(row.Tag,"BodyId"),aluminium.BodyId);
            Application.DoEvents();
            PickMaterial(page,"Assign material",null,null,done);
            Require(cad.Writes==0 && Get(view,"LastProjectAssignment")==null,"Picker cancellation wrote");
            PickMaterial(page,"Assign material","Steel",null,done);
            Compare(view,"LastProjectAssignment",expectedAudit,path);
            Require(cad.Writes==1 && cad.Materials[1]=="Steel","Wrong audit target");
            Reset(cad);
            var review=CadMaterialAssignment.Review(app,cad.Document,"Default",12,"selection",token,path,Owner,pin);
            var expected=Apply(cad,review,"Aluminium");
            Reset(cad);
            PickMaterial(page,"Assign to CAD selection","Aluminium",null,done);
            Compare(view,"LastProjectAssignment",expected,path);
            Require(cad.Writes==1 && cad.Materials[1]=="Aluminium","Wrong selection");
            Reset(cad);
            PickMaterial(page,"Assign to CAD selection","Steel",()=>cad.Selected[0]=cad.Bodies[2],done);
            Require(cad.Writes==0 && Digest(path)==pin && Get(view,"LastProjectAssignment")==null &&
                ((Control)Field(page,"feedback")).Text.Contains("stale_selection"),"Changed selection accepted");
            Reset(cad);
            cad.Sheet=true;
            review=CadMaterialAssignment.Review(app,cad.Document,"Default",12,"selection",token,path,Owner,pin);
            expected=Apply(cad,review,"Steel");
            Reset(cad);
            PickMaterial(page,"Assign to CAD selection","Steel",null,done);
            Compare(view,"LastProjectAssignment",expected,path);
            Require(cad.Writes==1 && cad.Materials[1]==null && cad.Inherited=="Steel","Replaced sheet override");
            Reset(cad);
            PickMaterial(page,"Assign to CAD selection","Steel",()=>cad.Materials[0]=null,done);
            Require(cad.Writes==0 && Digest(path)==pin && Get(view,"LastProjectAssignment")==null &&
                ((Control)Field(page,"feedback")).Text.Contains("stale_scope"),"Expanded part scope accepted");
            cad.Sheet=false;
            Reset(cad);
            cad.FailReadback=true;
            review=CadMaterialAssignment.Review(app,cad.Document,"Default",12,"selection",token,path,Owner,pin);
            expected=Apply(cad,review,"Steel");
            Reset(cad);
            PickMaterial(page,"Assign to CAD selection","Steel",null,done);
            Compare(view,"LastProjectAssignment",expected,path);
            Require(cad.Writes==1 && expected.Unconfirmed.Count==1,"Lost unconfirmed body");
            cad.FailReadback=false;
        }
        Reset(cad);
        foreach(var scope in new[]{"component","solidSelection"})
        using(var form=(Form)New("UI.ComponentWorkflow",app,app.ActiveDoc,settings))
        {
            form.Show();Application.DoEvents();
            Call(form,"ShowStage","Components");Call(form,"FocusComponent","spring");Application.DoEvents();
            {
                var review=CadMaterialAssignment.Review(app,cad.Document,"Default",12,scope,token,path,Owner,pin,
                    scope=="component"?"spring":null);
                var expected=Apply(cad,review,"Steel");
                Reset(cad);
                PickMaterial(form,scope=="component"?"Set material for saved component":"Set material for current CAD selection",
                    "Steel",null,()=>Field(form,"cancel")==null);
                Compare(form,"LastComponentAssignment",expected,path);
                Require(cad.Writes==1 && cad.Materials[1]=="Steel","Wrong component target");
                Reset(cad);
            }
        }
        using(var form=(Form)New("UI.FrameWorkflow",app,app.ActiveDoc,settings))
        {
            form.Show();Application.DoEvents();
            var review=CadMaterialAssignment.Review(app,cad.Document,"Default",12,"frame",token,null,null,null,"frame");
            var expected=Apply(cad,review,"Aluminium");
            Reset(cad);
            PickMaterial(form,"Set material for saved frame","Aluminium",null,()=>Field(form,"cancellation")==null);
            Compare(form,"LastFrameAssignment",expected,path);
            Require(cad.Writes==1 && cad.Materials[2]=="Aluminium","Wrong saved frame target");
            Reset(cad);
            var frame=cad.Document+".truemesh-prep.json";
            var before=File.ReadAllBytes(frame);
            try
            {
                PickMaterial(form,"Set material for saved frame","Aluminium",()=>File.AppendAllText(frame," "),
                    ()=>Field(form,"cancellation")==null);
                Require(cad.Writes==0 && Get(form,"LastFrameAssignment")==null &&
                    ((Control)Field(form,"status")).Text.Contains("stale_frame"),"Changed frame accepted");
            }
            finally { File.WriteAllBytes(frame,before); }
        }
    }

    static void CheckWriteRefusals(MaterialAssemblyFixture cad,string path,string pin)
    {
        Reset(cad);
        var token=CancellationToken.None;
        var app=cad.App;
        Func<string,CadMaterialReview> review=scope=>CadMaterialAssignment.Review(app,cad.Document,
            "Default",12,scope,token,path,Owner,pin,scope=="component"?"spring":null);
        Func<CadMaterialReview> frameReview=()=>CadMaterialAssignment.Review(app,cad.Document,
            "Default",12,"frame",token,null,null,null,"frame");
        var before=frameReview();
        cad.ForeignOccurrence=true;
        Reject(()=>CadMaterialAudit.ReadGroup(app,cad.Document,"Default",12,"frame","frame",token),"foreign_body");
        Reject(()=>frameReview(),"foreign_body");
        Reject(()=>Apply(cad,before,"Aluminium"),"foreign_body");
        cad.ForeignOccurrence=false;
        Require(cad.Writes==0 && Digest(path)==pin,"Foreign occurrence changed a material");
        var selected = review("selection");
        var option = selected.Choices.Single(item=>item.Name=="Steel");
        var saved = review("component");
        Reject(()=>CadMaterialAssignment.Review(app,cad.Document,"Default",12,"selection",token,
            path,Owner,pin,null,null,null,2),"unsupported_version");
        Reject(()=>CadMaterialAssignment.ApplyAsync(app,selected,option,token,null,null,2).GetAwaiter().GetResult(),"unsupported_version");
        Reject(()=>CadMaterialAssignment.ApplyAsync(app,saved,option,token).GetAwaiter().GetResult(),"unreviewed_material");
        cad.Configuration="Other";
        Reject(()=>Apply(cad,selected,"Steel"),"wrong_configuration");
        cad.Configuration="Default";
        cad.Stamp++;
        Reject(()=>Apply(cad,selected,"Steel"),"stale_document");
        cad.Stamp--;
        cad.Selected[0]=cad.Bodies[2];
        Reject(()=>Apply(cad,selected,"Steel"),"stale_selection");
        cad.Selected[0]=cad.Bodies[1];
        File.AppendAllText(path," ");
        try { Reject(()=>Apply(cad,selected,"Steel"),"stale_project"); }
        finally { File.WriteAllBytes(path,initial); }
        try
        {
            CadMaterialAssignment.ApplyAsync(app,selected,option,new CancellationToken(true)).GetAwaiter().GetResult();
            throw new Exception("Ignored cancellation");
        }
        catch(OperationCanceledException){}
        var db=File.ReadAllBytes(cad.Database);
        try
        {
            File.WriteAllText(cad.Database,File.ReadAllText(cad.Database).Replace("7850","7900"));
            try {Apply(cad,selected,"Steel");throw new Exception("Accepted edited entry");}
            catch(InvalidOperationException error) {Require(error.Message.Contains("changed on disk"),error.Message);}
        }
        finally { File.WriteAllBytes(cad.Database,db); }
        cad.Sheet=true;
        var sheet=review("selection");
        Require(sheet.IncludesPartTargets && sheet.PartScope.Contains("Body 1"),"Missing sheet part scope");
        cad.Materials[0]=null;
        Reject(()=>Apply(cad,sheet,"Steel"),"stale_scope");
        cad.Materials[0]="Steel";
        Require(cad.Writes==0 && Digest(path)==pin && cad.Inherited=="Aluminium" && cad.Materials[1]==null,
            "Rejected material operation changed CAD or the project");
        var assigned=Apply(cad,sheet,"Steel");
        Require(assigned.Error==null && cad.Writes==1 && cad.Inherited=="Steel" && cad.Materials[1]==null &&
            assigned.Assigned.Count==1 && assigned.Unconfirmed.Count==0,"Sheet write "+assigned.Error);
        cad.Sheet=false;
        Reset(cad);
        cad.FailReadback=true;
        var failed=Apply(cad,review("selection"),"Steel");
        Require(failed.MayHaveWritten && failed.Unconfirmed.Count==1 && failed.Assigned.Count==0 &&
            failed.Error!=null && failed.InvalidatedGroups.Contains("spring"),"Failed readback not tracked");
        cad.FailReadback=false;
        Reset(cad);
        using(var stop=new CancellationTokenSource())
        {
            var batch=review("component");
            var task=CadMaterialAssignment.ApplyAsync(app,batch,batch.Choices.Single(item=>item.Name=="Aluminium"),
                stop.Token,(done,total,label)=>stop.Cancel());
            Pump(()=>task.IsCompleted);
            var partial=task.GetAwaiter().GetResult();
            Require(partial.Cancelled && partial.MayHaveWritten && partial.Unconfirmed.Count==1 &&
                partial.Assigned.Count==1 && cad.Writes==1 && cad.Materials[1]==null,"Partial cancellation lost outcome");
        }
        Reset(cad);
        foreach(var name in new[]{"Steel","Aluminium"})
        {
            var batch=review("component");
            var task=CadMaterialAssignment.ApplyAsync(app,batch,batch.Choices.Single(item=>item.Name==name),token,
                (done,total,label)=>{if(done==1)File.AppendAllText(path," ");});
            Pump(()=>task.IsCompleted);
            var partial=task.GetAwaiter().GetResult();
            var changed=name=="Aluminium";
            Require(partial.Error!=null && partial.Error.Contains("stale_project") &&
                partial.MayHaveWritten==changed && partial.SavedProjectSha256==null && partial.InvalidatedGroups.Count==0 &&
                partial.AlreadyAssigned.Count==(changed?0:1) && partial.Unconfirmed.Count==1 &&
                partial.Assigned.Count==(changed?1:0) && cad.Writes==partial.Assigned.Count && cad.Materials[1]==null &&
                File.ReadAllBytes(path).SequenceEqual(initial.Concat(new byte[]{32})),"Changed batch project "+partial.Error);
            Reset(cad);
        }
        var prep=cad.Document+".truemesh-prep.json";
        var source=File.ReadAllBytes(prep);
        try
        {
            File.WriteAllText(prep,File.ReadAllText(prep).Replace(Json.Serialize(Pick("Aw==")),
                Json.Serialize(Pick("AQ=="))+","+Json.Serialize(Pick("Aw=="))));
            var batch=frameReview();
            Require(batch.BodyIds.Count==2,"Expected a pair of frame bodies");
            var task=CadMaterialAssignment.ApplyAsync(app,batch,batch.Choices.Single(item=>item.Name=="Aluminium"),token,
                (done,total,label)=>{if(done==1)File.AppendAllText(prep," ");});
            Pump(()=>task.IsCompleted);
            var partial=task.GetAwaiter().GetResult();
            Require(partial.Error!=null && partial.Error.Contains("stale_frame") && partial.MayHaveWritten &&
                partial.Assigned.Count==1 && partial.Unconfirmed.Count==1 && cad.Writes==1,"Changed batch frame");
        }
        finally { File.WriteAllBytes(prep,source); Reset(cad); }
        cad.FailRestore=true;
        var restored=Apply(cad,review("selection"),"Steel");
        Require(restored.MayHaveWritten && restored.Assigned.Count==1 && restored.Error!=null &&
            restored.Error.Contains("Restore failed") && cad.Writes==1,"Lost result on restore failure");
        cad.FailRestore=false;
        Reset(cad);
        var backup=Digest(path+".bak");
        using(File.OpenRead(path))
        {
            var batch=review("selection");
            var task=CadMaterialAssignment.ApplyAsync(app,batch,batch.Choices.Single(item=>item.Name=="Steel"),token);
            Pump(()=>task.IsCompleted);
            var blocked=task.GetAwaiter().GetResult();
            Require(blocked.MayHaveWritten && blocked.Assigned.Count==1 && blocked.SavedProjectSha256==null &&
                blocked.InvalidatedGroups.Count==0 && blocked.Error!=null && blocked.Error.Contains("material_cache_pending") &&
                Digest(path)==pin && Digest(path+".bak")==backup,"Incorrect failed publication "+blocked.Error);
        }
        Reset(cad);
        Console.WriteLine("PASS occurrence, stale batch owners, persistent restore failure and locked project publication");
        var single=review("selection");
        var write=CadMaterialAssignment.ApplyAsync(app,single,single.Choices.Single(item=>item.Name=="Steel"),
            token,(done,total,label)=>File.AppendAllText(path," "));
        Pump(()=>write.IsCompleted);
        var lost=write.GetAwaiter().GetResult();
        Require(lost.Assigned.Count==1 && lost.SavedProjectSha256==null && lost.Error.Contains("material_cache_pending") &&
            File.ReadAllBytes(path).SequenceEqual(initial.Concat(new byte[]{32})),"Overwrote concurrent edit");
        Reset(cad);
        Console.WriteLine("PASS database, scope, sheet inheritance, cancellation, unconfirmed write and concurrent edit");
    }

    static void CheckAssignments(MaterialAssemblyFixture cad,string path,string pin,CadMaterialInspection audit,CadMaterialBody aluminium)
    {
        var token=CancellationToken.None;
        var app=cad.App;
        initial=File.ReadAllBytes(path);
        cad.AllowWrites=true;
        cad.Selected.Clear();
        cad.Selected.Add(cad.Bodies[1]);
        var review=CadMaterialAssignment.Review(app,cad.Document,"Default",12,"component",token,path,Owner,pin,"spring");
        var changed=Apply(cad,review,"Steel");
        Require(changed.Assigned.Count==1 && changed.AlreadyAssigned.Count==1 && cad.Writes==1 &&
            cad.Materials[1]=="Steel" && changed.Unconfirmed.Count==0 && changed.MayHaveWritten,
            "Component assignment "+Json.Serialize(changed));
        Require(ReferenceEquals(cad.Selected.Single(),cad.Bodies[1]),"Assignment lost selection");
        Reset(cad);
        var current=CadMaterialAssignment.Review(app,cad.Document,"Default",12,"selection",token,path,Owner,pin);
        var applied=Apply(cad,current,"Aluminium");
        Require(applied.Assigned.Count==1 && cad.Materials[1]=="Aluminium","Explicit override "+applied.Error);
        Console.WriteLine("PASS saved and selected assignment");
        CompareWrites(cad,path,pin,audit,aluminium);
        CheckWriteRefusals(cad,path,pin);
    }
}
