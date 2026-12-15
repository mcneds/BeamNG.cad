using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class JointWorkspace
    {
        [DataMember] public string Mode="legacy";
        [DataMember] public List<JointDefinition> Joints=new List<JointDefinition>();
        [DataMember] public List<HardpointBinding> Bindings=new List<HardpointBinding>();
        [DataMember] public List<NativeMateRecord> Mates=new List<NativeMateRecord>();
        [DataMember] public List<MovingMember> Members=new List<MovingMember>();
        [DataMember] public List<NativePlacement> Placements=new List<NativePlacement>();
        [DataMember] public Dictionary<string,double> Parameters=new Dictionary<string,double>();
        [DataMember(EmitDefaultValue=false)] public RackMotionSettings RackMotion;
        [DataMember] public string ScanDocument,ScanConfiguration,ScanHash;
        [DataMember] public int ScanStamp;
        internal string RackAxisSource=>RackMotion==null?RackMotionSettings.NativeMate:RackMotion.AxisSource;
        public void Normalize()
        {
            Mode=Mode??"legacy";Joints=Joints??new List<JointDefinition>();Bindings=Bindings??new List<HardpointBinding>();
            Mates=Mates??new List<NativeMateRecord>();Members=Members??new List<MovingMember>();Parameters=Parameters??new Dictionary<string,double>();
            Placements=Placements??new List<NativePlacement>();
            foreach(var joint in Joints){joint.MateIds=joint.MateIds??new List<string>();joint.AnchorIds=joint.AnchorIds??new List<string>();}
            foreach(var mate in Mates)mate.Entities=mate.Entities??new List<NativeMateEntity>();
            foreach(var member in Members){member.Selections=member.Selections??new List<SelectionReference>();member.BodyIds=member.BodyIds??new List<string>();}
        }
        public (string[] JointIds, string[] Requests) Invalidate(IEnumerable<string> owners,string reason)
        {
            var changed=new HashSet<string>(owners);
            var affected=Joints.Where(j=>changed.Contains(j.Parent)||changed.Contains(j.Child)).ToArray();
            var jointIds=new HashSet<string>(affected.Select(j=>j.Id).Where(id=>!string.IsNullOrEmpty(id)));
            var bindings=Bindings.Where(b=>changed.Contains(b.ComponentId)||jointIds.Contains(b.JointId)).ToArray();
            foreach(var joint in affected) {joint.Status="needs_repair";joint.Issue=reason;}
            foreach(var binding in bindings)binding.Status="needs_repair";
            ScanHash=null;
            return (jointIds.ToArray(),bindings.Select(b=>b.Request).ToArray());
        }

        internal JointWorkspace CopyForScan()=>(JointWorkspace)MemberwiseClone();

        internal JointWorkspace WithoutMateScan(IEnumerable<MountAnchor> anchors)
        {
            var result=CopyForScan();
            var discarded=new HashSet<string>(Joints.Where(j=>j.Source=="mates"||j.MateIds.Count>0).Select(j=>j.Id));
            var manualPoints=new HashSet<string>(anchors.Where(a=>string.IsNullOrEmpty(a.GeneratedSource)).Select(a=>a.Id));
            result.Joints=Joints.Where(j=>!discarded.Contains(j.Id)).ToList();
            result.Bindings=new List<HardpointBinding>();
            foreach(var binding in Bindings)
            {
                if(binding.GeneratedSource=="joint_inference")continue;
                if(!discarded.Contains(binding.JointId))result.Bindings.Add(binding);
                else if(manualPoints.Contains(binding.AnchorId)||!string.IsNullOrEmpty(binding.MirrorRequest))
                    result.Bindings.Add(new HardpointBinding {Request=binding.Request,ComponentId=binding.ComponentId,
                        AnchorId=binding.AnchorId,MirrorRequest=binding.MirrorRequest,
                        Point=string.IsNullOrEmpty(binding.MirrorRequest)?"anchor":"mirror",Status="needs_repair"});
            }
            result.Mates=new List<NativeMateRecord>();
            result.Placements=new List<NativePlacement>();
            result.ScanDocument=result.ScanConfiguration=result.ScanHash=null;
            result.ScanStamp=0;
            return result;
        }

        internal static JointWorkspace ForCurrentAssembly(VehicleProject project)
        {
            var workspace=project.JointWorkspace;
            if(string.IsNullOrEmpty(workspace.ScanDocument)||string.IsNullOrEmpty(project.FilePath))return workspace;
            // Revisions have different CAD paths too. Only discard a scan if the
            // receipt identifies it as a scan of this companion's original source.
            try
            {
                if(ComponentAssignments.SameDocument(workspace.ScanDocument,project.SourceDocument))return workspace;
                var adjacent=Path.Combine(Path.GetDirectoryName(project.FilePath),"working-assembly.json");
                if(File.Exists(adjacent)&&FromOriginalSource(CompanionAssemblyLink.Read(adjacent),project))
                    return workspace.WithoutMateScan(project.Anchors);
                var linked=CompanionAssemblyLink.Find(project);
                if(linked!=null&&!ComponentAssignments.SameDocument(linked,adjacent)&&FromOriginalSource(CompanionAssemblyLink.Read(linked),project))
                    return workspace.WithoutMateScan(project.Anchors);
            }
            catch(Exception error) when(error is IOException||error is InvalidDataException||error is UnauthorizedAccessException||error is SerializationException||error is ArgumentException)
            { /* Without valid provenance, keep the saved review history. */ }
            return workspace;
        }

        private static bool FromOriginalSource(AssociationAssembly.Receipt receipt,VehicleProject project)=>
            ComponentAssignments.SameDocument(receipt.Project,project.FilePath)&&
            ComponentAssignments.SameDocument(receipt.Assembly,project.SourceDocument)&&
            ComponentAssignments.SameDocument(receipt.SourceDocument,project.JointWorkspace.ScanDocument);
    }
    [DataContract] internal sealed class RackMotionSettings
    {
        internal const string NativeMate="native_mate",TieRodPoints="tie_rod_points",AxisPoints="axis_points",Unconfigured="unconfigured";
        internal const string HalfTravelParameter="rack_half_travel_m",SpeedParameter="rack_speed_m_s";
        internal const double DefaultHalfTravel=.04,DefaultSpeed=.1;
        [DataMember] public string AxisSource;
        [DataMember(EmitDefaultValue=false)] public string AxisPointAId,AxisPointBId;
        [DataMember(EmitDefaultValue=false)] public string FixedHousingMemberId;

        internal bool ContainsAnchor(string id)=>!string.IsNullOrEmpty(id)&&(id==AxisPointAId||id==AxisPointBId);
        internal static bool IsHalfTravel(double value)=>value>=.001&&value<=.15;
        internal static bool IsSpeed(double value)=>value>=.005&&value<=.5;
    }
    [DataContract] internal sealed class NativePlacement
    {
        [DataMember] public string ComponentId,ComponentReference,MemberId;
        [DataMember] public bool Fixed;
    }
    [DataContract] internal sealed class JointDefinition : IExtensibleDataObject
    {
        public ExtensionDataObject ExtensionData { get; set; }
        [DataMember] public string Id=Guid.NewGuid().ToString("N");
        [DataMember] public string Name="Joint",Kind="unresolved",Parent,Child,ParentMember,ChildMember;
        [DataMember] public string Status="review",Issue,Source="manual",SourceHash;
        [DataMember] public List<string> MateIds=new List<string>();
        [DataMember] public List<string> AnchorIds=new List<string>();
        [DataMember] public double[] Center,Axis;
        [DataMember] public bool HasLimits;
        [DataMember] public double Minimum,Maximum;
        public string Label=>Name+" | "+Kind+" | "+Status;
    }
    [DataContract] internal sealed class HardpointBinding
    {
        [DataMember] public string Request,ComponentId,AnchorId,JointId,Point="center",Status="resolved";
        [DataMember] public string GeneratedSource;
        [DataMember(EmitDefaultValue=false)] public string MirrorRequest;
    }
    [DataContract] internal sealed class MovingMember
    {
        [DataMember] public string Id=Guid.NewGuid().ToString("N"),ComponentId,Name,Kind,ComponentReference,Part;
        [DataMember] public string GeometryDirectory;
        [DataMember] public List<SelectionReference> Selections=new List<SelectionReference>();
        [DataMember] public List<string> BodyIds=new List<string>();
        [DataMember] public bool PlacementFixed=true;
    }
    [DataContract] internal sealed class NativeMateRecord
    {
        [DataMember] public string Id,Name,Type,Reference,Issue;
        [DataMember] public bool Suppressed,PositioningOnly,LockRotation;
        [DataMember] public List<NativeMateEntity> Entities=new List<NativeMateEntity>();
        [DataMember] public double Value,Minimum,Maximum;
        [DataMember] public bool HasLimits;
    }
    [DataContract] internal sealed class NativeMateEntity
    {
        [DataMember] public string ComponentId,MemberId,ComponentReference,Reference,Kind;
        // Reference belongs to the mate document. Selection uses the root assembly.
        [DataMember(EmitDefaultValue=false)] public string RootReference,SelectionComponentReference;
        [DataMember] public double[] Point,Axis;
        [DataMember] public double[][] AxisSites;
        [DataMember] public double Radius;
    }
}
