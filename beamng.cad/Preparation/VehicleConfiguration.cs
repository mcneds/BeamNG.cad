using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.Serialization;
using System.Threading;
using System.Web.Script.Serialization;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class BrakeComponentSettings
    {
        [DataMember] public string Type, Mount, Station;
        [DataMember(EmitDefaultValue=false)] public BrakeContactPatch Contact;
    }

    // A saved measurement can be reported offline after its face records agree.
    // Only ReadContact resolves those faces against the live CAD occurrence.
    internal sealed class SavedBrakeContact
    {
        internal readonly int FaceCount;
        internal readonly double AreaM2;

        private SavedBrakeContact(int count, double area) { FaceCount=count; AreaM2=area; }

        internal static SavedBrakeContact From(BrakeContactPatch patch)
        {
            if (patch==null) return null;
            var seen=new HashSet<(string occurrence,string face)>();
            double sum=0;
            if (patch.Faces==null || patch.Faces.Count==0 || string.IsNullOrWhiteSpace(patch.Document) ||
                string.IsNullOrWhiteSpace(patch.Configuration)) throw Invalid();
            foreach (var face in patch.Faces) {
                if (face==null || string.IsNullOrWhiteSpace(face.BodyId) ||
                    string.IsNullOrWhiteSpace(face.ComponentReference) || string.IsNullOrWhiteSpace(face.FaceReference) ||
                    !seen.Add((face.ComponentReference,face.FaceReference)) || !(face.AreaM2>0) ||
                    double.IsInfinity(face.AreaM2)) throw Invalid();
                sum+=face.AreaM2;
            }
            if (double.IsInfinity(sum) || !(patch.AreaM2>0) || double.IsInfinity(patch.AreaM2) ||
                Math.Abs(sum-patch.AreaM2)>sum*1e-12) throw Invalid();
            return new SavedBrakeContact(patch.Faces.Count,sum);
        }

        private static InvalidOperationException Invalid() =>
            new InvalidOperationException("invalid_contact: reselect and measure the caliper contact faces.");
    }

    [DataContract] internal sealed class BrakeContactFace
    {
        [DataMember] public string FaceReference, ComponentReference, BodyId;
        [DataMember] public double AreaM2;
    }

    public sealed class VehicleConfigurationReceipt
    {
        public int Version => 1;
        public string Operation { get; internal set; }
        public string ProjectId { get; internal set; }
        public string ComponentId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string ComponentType { get; internal set; }
        public string Mount { get; internal set; }
        public string Station { get; internal set; }
        public double? HeightM { get; internal set; }
        public int FaceCount { get; internal set; }
        public double? ContactAreaM2 { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int? DocumentStamp { get; internal set; }
        public string StrapId { get; internal set; }
    }

    public static class VehicleConfiguration
    {
        internal static string State(object value) => value == null ? null : new JavaScriptSerializer().Serialize(value);

        private static ComponentDefinition Group(VehicleProject project, string id) =>
            project.Components.SingleOrDefault(c=>c.Id==id) ??
                throw new InvalidOperationException("missing_component: select a saved component.");

        private static void CheckSeat(VehicleProject project, string componentId, double heightM)
        {
            Group(project,componentId);
            if (double.IsNaN(heightM) || heightM<0 || heightM>3)
                throw new ArgumentOutOfRangeException(nameof(heightM),"Seat height must be between zero and three metres.");
        }

        private static void CheckBrake(string type, string mount, string station)
        {
            if (type!="rotor" && type!="caliper") throw new ArgumentException("Choose rotor or caliper.",nameof(type));
            if (mount!="hub" && mount!="axle") throw new ArgumentException("Choose hub or axle.",nameof(mount));
            bool corner=new[]{"FL","FR","RL","RR"}.Contains(station);
            if (!corner && !(mount=="axle" && (station=="front" || station=="rear")))
                throw new ArgumentException("Choose a corner, or a shared front or rear station for an axle brake.",nameof(station));
        }

        internal static void ValidateSave(VehicleProject project, VehicleProject previous)
        {
            var seat=project.SeatCamera;
            if (seat!=null && (previous?.SeatCamera==null ||
                SeatCameraSettings.State(seat)!=SeatCameraSettings.State(previous.SeatCamera) ||
                previous.Components.Count(c=>c.Id==seat.ComponentId)!=project.Components.Count(c=>c.Id==seat.ComponentId)))
                CheckSeat(project,seat.ComponentId,seat.HeightM);

            foreach (var group in project.Components.Where(c=>c.Brake!=null)) {
                var brake=group.Brake;
                var saved=previous?.Components.SingleOrDefault(c=>c.Id==group.Id)?.Brake;
                if (State(brake)==State(saved)) continue;
                CheckBrake(brake.Type,brake.Mount,brake.Station);
                if (brake.Contact==null) continue;
                SavedBrakeContact.From(brake.Contact);
                if (brake.Type!="caliper" || !brake.Contact.MeasuredFor(project,group))
                    throw new InvalidOperationException("unmeasured_contact: measure the contact faces on this caliper.");
            }
            LimitStrap.ValidateSave(project,previous);
        }

        private static VehicleConfigurationReceipt Change(string path, string pin, string operation, string componentId,
            Action<VehicleProject,VehicleConfigurationReceipt> apply, PinnedCadProject context=null)
        {
            return VehicleProject.WithProjectLock(path, () => {
                if (string.IsNullOrEmpty(pin) || ModPackage.Hash(path)!=pin)
                    throw new InvalidOperationException("stale_project: reload the saved project and review the settings.");
                var project=context?.Project ?? VehicleProject.Load(path);
                if (CompanionAssemblyLink.IsWorkingCopy(project))
                    throw new InvalidOperationException("source_project: edit these settings in the source project.");
                var result=new VehicleConfigurationReceipt { Operation=operation, ComponentId=componentId,
                    InputProjectSha256=pin, ProjectId=project.Identity.Id };
                apply(project,result);
                project.Save();
                result.SavedProjectSha256=ModPackage.Hash(path);
                return result;
            });
        }

        public static VehicleConfigurationReceipt SetSeatCamera(string path, string pin, string componentId, double heightM) =>
            Change(path,pin,"project.setSeatCamera",componentId,(project,result) => {
                if (componentId==null) { project.SeatCamera=null; return; }
                CheckSeat(project,componentId,heightM);
                project.SeatCamera=new SeatCameraSettings { ComponentId=componentId, HeightM=heightM };
                result.HeightM=heightM;
            });

        public static VehicleConfigurationReceipt SetBrakeComponent(string path, string pin, string componentId,
            string type, string mount, string station) =>
            Change(path,pin,"component.setBrakeType",componentId,(project,result) => {
                var group=Group(project,componentId);
                if (type==null) { group.Brake=null; return; }
                CheckBrake(type,mount,station);
                var contact=type=="caliper" && group.Brake?.Type==type && group.Brake.Mount==mount &&
                    group.Brake.Station==station ? group.Brake.Contact : null;
                var measurement=SavedBrakeContact.From(contact);
                group.Brake=new BrakeComponentSettings { Type=type, Mount=mount, Station=station, Contact=contact };
                result.ComponentType=type; result.Mount=mount; result.Station=station;
                result.FaceCount=measurement?.FaceCount ?? 0; result.ContactAreaM2=measurement?.AreaM2;
            });

        public static VehicleConfigurationReceipt MeasureCaliperFaces(ISldWorks app, string path, string pin,
            string document, string configuration, string componentId, bool useSavedFaces)
        {
            var context=new PinnedCadProject(app,path,pin,document,configuration,CancellationToken.None);
            return Change(path,pin,"component.measureCaliperFaces",componentId,(project,result) => {
                var group=Group(project,componentId);
                var patch=BrakeContactPatch.Measure(context,group,useSavedFaces);
                group.Brake.Contact=patch;
                result.ComponentType=group.Brake.Type; result.Mount=group.Brake.Mount; result.Station=group.Brake.Station;
                result.FaceCount=patch.Faces.Count; result.ContactAreaM2=patch.AreaM2;
                result.Document=patch.Document; result.Configuration=patch.Configuration; result.DocumentStamp=patch.DocumentStamp;
            },context);
        }

        public static VehicleConfigurationReceipt SetLimitStrap(ISldWorks app, string path, string pin,
            string document, string configuration, string action, string strapId, string anchorA, string anchorB,
            double tautLengthM, double stiffnessNPerM, double extensionDampingNsPerM)
        {
            var context=new PinnedCadProject(app,path,pin,document,configuration,CancellationToken.None);
            return Change(path,pin,"suspension.setLimitStrap",null,(project,result) => {
                if (action!="add" && action!="edit" && action!="remove") throw new ArgumentException("Choose add, edit or remove.");
                var previous=project.LimitStraps?.SingleOrDefault(s=>s.Id==strapId);
                if (action=="add" ? strapId!=null : previous==null)
                    throw new InvalidOperationException("Choose a saved strap to edit or remove. New straps receive a new ID.");
                LimitStrap next=null;
                if (action!="remove") {
                    string Owner(string id) {
                        var anchor=project.Anchors.SingleOrDefault(a=>a.Id==id) ??
                            throw new InvalidOperationException("missing_anchor: select a saved CAD mount.");
                        var owner=Group(project,anchor.ComponentId);
                        if (owner.Configuration!=configuration || !ComponentAssignments.SameDocument(ComponentAssignments.Source(owner,false),document))
                            throw new InvalidOperationException("wrong_context: recapture the mount in the requested assembly and configuration.");
                        return owner.Id;
                    }
                    next=new LimitStrap { AnchorA=anchorA, OwnerA=Owner(anchorA), AnchorB=anchorB, OwnerB=Owner(anchorB),
                        TautLengthM=tautLengthM, StiffnessNPerM=stiffnessNPerM, ExtensionDampingNsPerM=extensionDampingNsPerM };
                    if (previous!=null) next.Id=previous.Id;
                }
                LimitStrap.Apply(project,new MountAnchors(app,context.Model),previous,next);
                context.VerifyContext(); context.VerifyPin();
                result.StrapId=(next ?? previous).Id;
                result.Document=document; result.Configuration=configuration;
            },context);
        }
    }

    [DataContract] internal sealed class BrakeContactPatch
    {
        [DataMember] public string Document, Configuration;
        [DataMember] public int DocumentStamp;
        [DataMember] public double AreaM2;
        [DataMember] public List<BrakeContactFace> Faces;

        private object measuredAttempt;
        private BrakeComponentSettings measuredFor;
        private string measurement;

        internal static BrakeContactPatch Measure(PinnedCadProject context, ComponentDefinition group, bool useSaved)
        {
            var patch=ReadContact(context.Model,context.Selection,group,useSaved);
            context.VerifyContext(); context.VerifyPin();
            patch.measuredAttempt=context.Project.SaveAttempt;
            patch.measuredFor=group.Brake;
            patch.measurement=patch.State(group);
            return patch;
        }

        private string State(ComponentDefinition group) => VehicleConfiguration.State(new {
            group.Id, group.BodyIds, group.CadSourceDocument, group.Configuration,
            group.Brake.Type, group.Brake.Mount, group.Brake.Station, Patch=this
        });

        internal bool MeasuredFor(VehicleProject project, ComponentDefinition group) =>
            measuredAttempt==project.SaveAttempt && measuredFor==group.Brake && measurement==State(group);

        private static BrakeContactPatch ReadContact(ModelDoc2 model, FrameSelection selection, ComponentDefinition group, bool useSaved)
        {
            selection.ValidateDocument();
            if (group.Brake?.Type!="caliper") throw new InvalidOperationException("Select a caliper component first.");
            if (!ComponentAssignments.SameDocument(selection.Document,ComponentAssignments.Source(group,false)) || selection.Configuration!=group.Configuration)
                throw new InvalidOperationException("Activate the caliper's saved physical assembly and configuration.");
            var owned=new HashSet<string>(selection.BodyIds(AssignmentInspection.Capture(group,false)));
            if (!owned.SetEquals(group.BodyIds)) throw new InvalidOperationException("stale_assignment: refresh the caliper's assigned CAD bodies.");
            var patch=new BrakeContactPatch { Document=selection.Document, Configuration=selection.Configuration,
                DocumentStamp=model.GetUpdateStamp(), Faces=new List<BrakeContactFace>() };
            string Reference(object entity) {
                var bytes=model.Extension.GetPersistReference3(entity) as byte[];
                if (bytes==null || bytes.Length==0) throw new InvalidOperationException("The selected face has no persistent CAD reference.");
                return Convert.ToBase64String(bytes);
            }
            void Add(Face2 face, Component2 instance, BrakeContactFace saved) {
                if (face==null || instance==null || !(face.GetBody() is Body2 body))
                    throw new InvalidOperationException("Select contact faces on the caliper's assigned bodies.");
                var id=selection.BodyId(instance,body);
                var reference=Reference(face); var occurrence=Reference(instance);
                if (!owned.Contains(id) || (saved!=null && (saved.ComponentReference!=occurrence || saved.BodyId!=id)))
                    throw new InvalidOperationException("wrong_owner: select faces on the assigned caliper occurrence.");
                if (patch.Faces.Any(f=>f.FaceReference==reference && f.ComponentReference==occurrence))
                    throw new InvalidOperationException("Select each pad-contact face once.");
                var area=face.GetArea();
                if (!(area>0) || double.IsInfinity(area)) throw new InvalidOperationException("SolidWorks returned an invalid face area.");
                patch.Faces.Add(new BrakeContactFace { FaceReference=reference, ComponentReference=occurrence, BodyId=id, AreaM2=area });
            }
            if (useSaved) {
                var prior=group.Brake.Contact;
                if (prior==null || !ComponentAssignments.SameDocument(prior.Document,selection.Document) || prior.Configuration!=selection.Configuration)
                    throw new InvalidOperationException("Capture the contact faces in the current configuration first.");
                if (prior.Faces==null || prior.Faces.Any(f=>f==null))
                    throw new InvalidOperationException("stale_face: reselect and capture the caliper contact faces.");
                foreach (var item in prior.Faces) {
                    var face=model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(item.FaceReference),out int status) as Face2;
                    if (status!=0 || face==null) throw new InvalidOperationException("stale_face: reselect and capture the caliper contact faces.");
                    Add(face,((Entity)face).GetComponent() as Component2,item);
                }
            } else {
                var manager=(SelectionMgr)model.SelectionManager;
                for(int i=1;i<=manager.GetSelectedObjectCount2(-1);i++)
                    Add(manager.GetSelectedObject6(i,-1) as Face2,manager.GetSelectedObjectsComponent4(i,-1) as Component2,null);
            }
            if (patch.Faces.Count==0) throw new InvalidOperationException("Select at least one caliper pad-contact face.");
            patch.Faces=patch.Faces.OrderBy(f=>f.ComponentReference,StringComparer.Ordinal)
                .ThenBy(f=>f.FaceReference,StringComparer.Ordinal).ToList();
            patch.AreaM2=patch.Faces.Sum(f=>f.AreaM2);
            return patch;
        }
    }
}
