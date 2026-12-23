using System.Collections.Generic;
using System.Linq;
using System.Runtime.Serialization;

namespace BeamNG.Cad.Preparation
{
    [DataContract]
    internal sealed class WheelBodyRole
    {
        [DataMember] public string BodyId;
        [DataMember] public string Role;
        [DataMember(EmitDefaultValue=false)] public bool AlignTireMeshToAxle;

        internal static readonly (string Id, string Label)[] Choices =
        {
            ("tire", "Tire"), ("rim", "Rim"), ("rotating_hub", "Rotating hub"), ("rotor", "Brake rotor")
        };

        internal static bool IsWheel(string role) => role == "fl_wheel" || role == "fr_wheel" ||
            role == "rl_wheel" || role == "rr_wheel";

        internal static string Issue(List<WheelBodyRole> roles, IEnumerable<string> owned,
            string representation, string massPolicy)
        {
            if (roles == null) return null;
            var bodies = new HashSet<string>(owned ?? Enumerable.Empty<string>());
            if (roles.Count != bodies.Count || !bodies.SetEquals(roles.Select(role => role?.BodyId)))
                return "Review wheel body roles after the CAD assignment changed.";
            if (roles.Any(role => role == null || string.IsNullOrEmpty(role.BodyId) || !Choices.Any(choice => choice.Id == role.Role)))
                return "Choose a rotation role for every wheel body.";
            if (roles.Any(role => role.AlignTireMeshToAxle && role.Role != "tire"))
                return "Only a tire mesh can be aligned to the wheel axle.";
            if (!roles.Any(role => role.Role == "tire") || roles.All(role => role.Role == "tire"))
                return "The wheel needs tire and rotating metal bodies.";
            if (representation == "visual_only" || !string.IsNullOrEmpty(massPolicy) && massPolicy != "cad")
                return "Wheel body roles require a physical component using CAD material mass.";
            return null;
        }

        // Both lists come from the same verified copy operation and share its order.
        // Keep the old IDs when the operation cannot map every reviewed body.
        internal static void RemapCopiedBodies(ComponentDefinition group, IReadOnlyList<string> sourceReferenceKeys,
            IReadOnlyList<string> copiedBodyIds)
        {
            var roles = group.WheelBodyRoles;
            if (roles == null || roles.Count != sourceReferenceKeys.Count || roles.Count != copiedBodyIds.Count) return;
            var sourceIds = sourceReferenceKeys.Select(FrameSelection.BodyIdFromReferenceKey).ToArray();
            if (Issue(roles, sourceIds, group.Representation, group.MassPolicy) != null ||
                copiedBodyIds.Distinct().Count() != copiedBodyIds.Count) return;
            var copied = sourceIds.Zip(copiedBodyIds, (source, id) => (Source: source, Id: id)).ToDictionary(pair => pair.Source, pair => pair.Id);
            group.WheelBodyRoles = roles.Select(role => new WheelBodyRole
                { BodyId = copied[role.BodyId], Role = role.Role, AlignTireMeshToAxle = role.AlignTireMeshToAxle }).ToList();
        }
    }
}
