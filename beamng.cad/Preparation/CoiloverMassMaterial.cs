using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.Serialization;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class CoiloverMassMaterial
    {
        [DataMember] public string BodyId;
        [DataMember] public string Material;

        public static bool IsCoilover(string role) => role == "fl_spring_damper" || role == "fr_spring_damper" ||
            role == "rl_spring_damper" || role == "rr_spring_damper";

        public static string Label(string material) => material == "steel" ? "Steel (7,850 kg/m³)" :
            material == "aluminum_6061" ? "6061 aluminum (2,700 kg/m³)" : null;

        public static string State(IEnumerable<CoiloverMassMaterial> entries) => string.Join("|",
            (entries ?? Enumerable.Empty<CoiloverMassMaterial>()).OrderBy(e => e?.BodyId,StringComparer.Ordinal)
            .Select(e => e?.BodyId + ":" + e?.Material));

        public static void RemapCopiedBodies(ComponentDefinition group,IReadOnlyList<string> sourceKeys,IReadOnlyList<string> copiedIds)
        {
            if (group.CoiloverMassMaterials == null || sourceKeys.Count != copiedIds.Count) return;
            var sourceIds=sourceKeys.Select(FrameSelection.BodyIdFromReferenceKey).ToArray();
            if (sourceIds.Distinct().Count()!=sourceIds.Length || copiedIds.Distinct().Count()!=copiedIds.Count) return;
            var map=sourceIds.Zip(copiedIds,(source,id)=>(source,id)).ToDictionary(v=>v.source,v=>v.id);
            if (group.CoiloverMassMaterials.Any(e=>e == null || !map.ContainsKey(e.BodyId))) return;
            group.CoiloverMassMaterials=group.CoiloverMassMaterials.Select(e=>new CoiloverMassMaterial {
                BodyId=map[e.BodyId],Material=e.Material}).ToList();
        }
    }
}
