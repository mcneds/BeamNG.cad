using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.Serialization;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class MountAnchor
    {
        public string Label=>Name+" ["+Status+"]";
        [DataMember] public string Id=Guid.NewGuid().ToString("N");
        [DataMember] public string Name="Mount";
        [DataMember] public string ComponentId;
        [DataMember] public string Kind="point";
        [DataMember] public List<string> References=new List<string>();
        [DataMember] public List<string> BodyReferences=new List<string>();
        [DataMember] public string ComponentReference;
        [DataMember(EmitDefaultValue=false)] public string CoordinateSpace;
        [DataMember] public double[] LocalPosition;
        [DataMember] public double[] Offset=new double[3];
        [DataMember] public double[] Position;
        // Native circle normal in vehicle coordinates. The consumer chooses its sign.
        [DataMember(EmitDefaultValue=false)] public double[] CircleAxis;
        [DataMember] public string Status="needs_repair";
        [DataMember(EmitDefaultValue=false)] public string GeneratedSource,GeometryHash;

        internal MountAnchor CopyForResolution()
        {
            var copy = (MountAnchor)MemberwiseClone();
            // Native resolution can refresh individual persistent body references in place.
            copy.BodyReferences = BodyReferences?.ToList();
            return copy;
        }

        internal void StoreResolvedGeometry(MountAnchor current)
        {
            Status=current.Status;
            if(current.Status!="resolved")return;
            Position=current.Position;
            References=current.References;
            BodyReferences=current.BodyReferences;
            LocalPosition=current.LocalPosition;
            CircleAxis=current.CircleAxis;
            CoordinateSpace=current.CoordinateSpace;
            ComponentReference=current.ComponentReference;
        }
    }
}
