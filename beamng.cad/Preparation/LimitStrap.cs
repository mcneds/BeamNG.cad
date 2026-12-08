using System;
using System.Collections.Generic;
using System.Linq;
using System.Runtime.Serialization;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class LimitStrap
    {
        [DataMember] public string Id = Guid.NewGuid().ToString("N");
        [DataMember] public string AnchorA, AnchorB, OwnerA, OwnerB;
        [DataMember] public double TautLengthM, StiffnessNPerM, ExtensionDampingNsPerM;

        internal void Validate(VehicleProject project, MountAnchors mounts)
        {
            CheckMounts(project, mounts, project.LimitStraps?.Where(other => !ReferenceEquals(other, this)), null);
        }

        private void CheckMounts(VehicleProject project, MountAnchors mounts, IEnumerable<LimitStrap> otherStraps,
            Dictionary<MountAnchor, MountAnchor> staged)
        {
            MountAnchor Resolve(string id, string ownerId)
            {
                var anchor = project.Anchors.SingleOrDefault(a => a.Id == id);
                var owner = project.Components.SingleOrDefault(c => c.Id == ownerId);
                if (owner == null || owner.Representation == "visual_only" || anchor == null ||
                    anchor.ComponentId != ownerId || anchor.CoordinateSpace != "component" ||
                    !string.IsNullOrEmpty(anchor.GeneratedSource) || anchor.References?.Count < 1 ||
                    anchor.BodyReferences == null || anchor.BodyReferences.Count != anchor.References?.Count)
                    throw new InvalidOperationException("Choose a CAD mount on its assigned physical component.");
                var current = staged == null ? anchor : anchor.CopyForResolution();
                mounts.Update(current);
                mounts.ValidateOwner(owner, current);
                if (staged != null) staged.Add(anchor, current);
                return current;
            }
            if (string.IsNullOrWhiteSpace(Id) || OwnerA == OwnerB)
                throw new InvalidOperationException("A strap needs an ID and two different physical owners.");
            var a = Resolve(AnchorA, OwnerA);
            var b = Resolve(AnchorB, OwnerB);
            var span = Math.Sqrt(a.Position.Zip(b.Position, (x,y) => (x-y)*(x-y)).Sum());
            if (new[]{span,TautLengthM,StiffnessNPerM,ExtensionDampingNsPerM}.Any(v => double.IsNaN(v) || double.IsInfinity(v)) ||
                span <= 0 || TautLengthM <= 0 || TautLengthM + 1e-12 < span || StiffnessNPerM <= 0 || ExtensionDampingNsPerM < 0)
                throw new InvalidOperationException("Enter a positive taut length at least as long as the installed span, positive stiffness and nonnegative damping.");
            foreach (var other in otherStraps ?? Enumerable.Empty<LimitStrap>())
                if (other.Id == Id || (other.AnchorA == AnchorA && other.AnchorB == AnchorB) ||
                    (other.AnchorA == AnchorB && other.AnchorB == AnchorA))
                    throw new InvalidOperationException("Duplicate strap ID or mounting point pair.");
        }

        internal static void Store(VehicleProject project, MountAnchors mounts, LimitStrap previous, LimitStrap next)
            => Edit(project, mounts, previous, next, true);

        internal static void Apply(VehicleProject project, MountAnchors mounts, LimitStrap previous, LimitStrap next)
            => Edit(project, mounts, previous, next, false);

        private static void Edit(VehicleProject project, MountAnchors mounts, LimitStrap previous, LimitStrap next, bool save)
        {
            var resolved = new Dictionary<MountAnchor, MountAnchor>();
            var revised = new List<LimitStrap>(project.LimitStraps ?? Enumerable.Empty<LimitStrap>());
            if (previous != null && !revised.Remove(previous))throw new InvalidOperationException("Reload the strap before editing.");
            if (next != null)
            {
                next.CheckMounts(project, mounts, revised, resolved);
                revised.Add(next);
            }
            var originalStraps = project.LimitStraps;
            var originalAnchors = project.Anchors;
            project.LimitStraps = revised.Count == 0 ? null : revised;
            if (save)
            {
                try
                {
                    project.Anchors = originalAnchors.Select(a => resolved.TryGetValue(a, out var updated) ? updated : a).ToList();
                    project.Save();
                }
                catch { project.LimitStraps = originalStraps; throw; }
                finally { project.Anchors = originalAnchors; }
            }
            foreach (var pair in resolved) pair.Key.StoreResolvedGeometry(pair.Value);
        }
    }
}
