using System;
using System.IO;
using System.Linq;
using System.Collections;
using System.Collections.Generic;
using System.Reflection;
using System.Windows.Forms;
using System.Security.Cryptography;
using System.Web.Script.Serialization;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

public static class VehicleConfigurationCheck
{
    static string Hash(string path) {
        using (var sha=SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(File.ReadAllBytes(path))).Replace("-","").ToLowerInvariant();
    }
    static void Check(bool ok,string text) { if (!ok) throw new Exception(text); }
    static void Block(Action attempt,string message) {
        try { attempt(); } catch(InvalidOperationException e) { if(e.Message.Contains(message))return;throw; }
        throw new Exception("Missing blocker: "+message);
    }
    static IEnumerable<Control> Children(Control root) {
        return root.Controls.Cast<Control>().SelectMany(c=>new[]{c}.Concat(Children(c)));
    }
    static void Press(Control root,string caption) {
        Children(root).OfType<Button>().Single(b=>b.Text==caption).PerformClick();
        Application.DoEvents();
    }
    static void Dialog(string title,Action<Form> fill,Action open) {
        Exception failure=null;
        using(var timer=new System.Windows.Forms.Timer {Interval=100}) {
            timer.Tick+=(s,e)=>{
                var form=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Text==title);
                if(form==null)return;
                timer.Stop();
                try {fill(form); ((Button)form.AcceptButton).PerformClick();}
                catch(Exception error){failure=error;form.Close();}
            };
            timer.Start();open();
            if(timer.Enabled)throw new Exception("No dialog opened: "+title);
        }
        if(failure!=null)throw failure;
    }
    static void SeatButton(ISldWorks app,ModelDoc2 doc,string root,string path) {
        var code=typeof(VehicleConfiguration).Assembly;
        var vehicle=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
        var prefs=Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{Path.Combine(root,"settings.xml")});
        var type=code.GetType("BeamNG.Cad.UI.ProjectWorkspace");
        const BindingFlags flags=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Public;
        using(var window=new Form())
        using(var workspace=(Control)Activator.CreateInstance(type,flags,null,new object[]{app,prefs},null)) {
            window.Controls.Add(workspace);window.Show();
            var session=type.GetProperty("Session",flags).GetValue(workspace,null);
            session.GetType().GetMethod("Select").Invoke(session,new[]{vehicle,doc});
            type.GetMethod("Navigate",flags).Invoke(workspace,new object[]{"Project"});
            Dialog("Seat camera",form=>{
                Children(form).OfType<ComboBox>().Single().SelectedItem="Block A";
                Children(form).OfType<NumericUpDown>().Single().Value=650;
            },()=>Press(workspace,"Seat camera..."));
        }
    }
    public static void Run(ISldWorks app,string root,string configuration)
    {
        var doc=(ModelDoc2)app.ActiveDoc;
        var document=doc.GetPathName();
        var path=document+".beamng-project.json";
        var pin=Hash(path);
        var seat=VehicleConfiguration.SetSeatCamera(path,pin,"ownerA",.65);
        Block(()=>VehicleConfiguration.SetSeatCamera(path,pin,null,0),"stale_project");
        VehicleConfiguration.SetSeatCamera(path,seat.SavedProjectSha256,null,0);
        SeatButton(app,doc,root,path);
        var json=new JavaScriptSerializer();
        var savedSeat=(Dictionary<string,object>)json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path))["SeatCamera"];
        Check((string)savedSeat["ComponentId"]==seat.ComponentId && Convert.ToDouble(savedSeat["HeightM"])==seat.HeightM,"seat button and API agree");
        var brake=VehicleConfiguration.SetBrakeComponent(path,Hash(path),"ownerA","caliper","hub","FL");
        var rotor=VehicleConfiguration.SetBrakeComponent(path,brake.SavedProjectSha256,"ownerB","rotor","axle","rear");
        Func<bool,VehicleConfigurationReceipt> measure=saved=>VehicleConfiguration.MeasureCaliperFaces(app,path,Hash(path),document,configuration,"ownerA",saved);
        var parts=((object[])((AssemblyDoc)doc).GetComponents(true)).Cast<Component2>().OrderBy(c=>((double[])c.Transform2.ArrayData)[9]).ToArray();
        var faceSets=parts.Select(c=>{
            object info;
            var body=((object[])c.GetBodies3(0,out info)).Cast<Body2>().Single();
            return ((object[])body.GetFaces()).Cast<Face2>().ToArray();
        }).ToArray();
        doc.ClearSelection2(true);
        Block(()=>measure(false),"at least one");
        Check(((Entity)faceSets[1][0]).Select4(false,null),"select wrong occurrence");
        Block(()=>measure(false),"wrong_owner");
        Check(Hash(path)==rotor.SavedProjectSha256,"rejected capture wrote a project");
        Check(((Entity)faceSets[0][0]).Select4(false,null) && ((Entity)faceSets[0][1]).Select4(true,null),"select two contact faces");
        var captured=measure(false);
        Check(captured.FaceCount==2 && Math.Abs(captured.ContactAreaM2.Value-.02)<1e-8,"area of two 100 mm square faces");
        doc.ClearSelection2(true);
        var refreshed=measure(true);
        Check(refreshed.FaceCount==2 && refreshed.ContactAreaM2==captured.ContactAreaM2,"saved face area");
        Block(()=>VehicleConfiguration.MeasureCaliperFaces(app,path,Hash(path),document,"other","ownerA",true),"wrong_configuration");
        var axle=VehicleConfiguration.SetBrakeComponent(path,Hash(path),"ownerA","caliper","axle","front");
        Check(axle.ContactAreaM2==null,"new mounting assignment requires new faces");
        using(var form=AssignmentFixture.OpenGroup(app,doc,root,path,"ownerA","CAD assignment")) {
            Dialog("Block A brake settings",dialog=>{
                var boxes=Children(dialog).OfType<ComboBox>().ToList();
                boxes.Single(b=>b.Items.Contains("caliper")).SelectedItem="caliper";
                boxes.Single(b=>b.Items.Contains("hub")).SelectedItem="hub";
                boxes.Single(b=>b.Items.Contains("FL")).SelectedItem="FL";
            },()=>Press(form,"Brake component settings..."));
            Check(((Entity)faceSets[0][0]).Select4(false,null) && ((Entity)faceSets[0][1]).Select4(true,null),"select contact faces for button");
            Press(form,"Set caliper contact faces");
            doc.ClearSelection2(true);
            Press(form,"Remeasure caliper faces");
            var data=(Dictionary<string,object>)AssignmentFixture.Group(path,"ownerA")["Brake"];
            Check((string)data["Mount"]==brake.Mount && (string)data["Station"]==brake.Station,"brake settings button and API agree");
            var contact=(Dictionary<string,object>)data["Contact"];
            Check(Math.Abs(Convert.ToDouble(contact["AreaM2"])-captured.ContactAreaM2.Value)<1e-12 && ((IList)contact["Faces"]).Count==2,"contact buttons and API agree");
        }
        var strap=(Dictionary<string,object>)((IList)json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path))["LimitStraps"])[0];
        app.CloseDoc(doc.GetTitle());
        int errors=0,warnings=0;
        doc=(ModelDoc2)app.OpenDoc6(document,2,1,configuration,ref errors,ref warnings);
        Check(doc!=null,"reopen brake fixture");
        var reopened=measure(true);
        Check(reopened.FaceCount==2 && Math.Abs(reopened.ContactAreaM2.Value-.02)<1e-8,"area after reopening CAD");
        var strapId=(string)strap["Id"];
        VehicleConfiguration.SetLimitStrap(app,path,Hash(path),document,configuration,"remove",strapId,null,null,0,0,0);
        var added=VehicleConfiguration.SetLimitStrap(app,path,Hash(path),document,configuration,"add",null,
            (string)strap["AnchorA"],(string)strap["AnchorB"],.45,19000,0);
        var edited=VehicleConfiguration.SetLimitStrap(app,path,Hash(path),document,configuration,"edit",added.StrapId,
            (string)strap["AnchorA"],(string)strap["AnchorB"],.45,20000,0);
        Check(added.StrapId==edited.StrapId,"strap identity across API edits");
        VehicleConfiguration.SetSeatCamera(path,Hash(path),null,0);
        File.WriteAllText(Path.Combine(root,"vehicle-configuration-result.json"),
            json.Serialize(new {seat,rotor,captured,refreshed,reopened,axle,added,edited,
                seatButtonMatches=true,brakeButtonMatches=true}));
    }
}
