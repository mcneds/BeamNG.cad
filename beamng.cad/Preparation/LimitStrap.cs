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

        private object checkedAttempt;
        private string checkedState;

        private string Binding(VehicleProject project) => VehicleConfiguration.State(new {
            // Resolving CAD references can change the reflection order of public fields
            // on .NET Framework. Pin the same strap values in a fixed order on both reads.
            Strap=new { Id, AnchorA, AnchorB, OwnerA, OwnerB, TautLengthM, StiffnessNPerM, ExtensionDampingNsPerM },
            Mounts=project.Anchors.Where(a=>a.Id==AnchorA || a.Id==AnchorB).OrderBy(a=>a.Id)
                .Select(a=>new { a.Id, a.ComponentId, a.CoordinateSpace, a.GeneratedSource, a.References,
                    a.BodyReferences, a.ComponentReference, a.Offset, a.LocalPosition, a.Position }),
            Owners=project.Components.Where(c=>c.Id==OwnerA || c.Id==OwnerB).OrderBy(c=>c.Id)
                .Select(c=>new { c.Id, c.Representation, c.BodyIds, c.Configuration, c.CadSourceDocument,
                    c.GeometryDirectory, Selections=c.Selections?.Select(s=>new { s.Reference, s.ComponentReference }) })
        });

        internal static void ValidateSave(VehicleProject project, VehicleProject previous)
        {
            var straps=project.LimitStraps;
            if (straps==null) return;
            if (straps.Any(s=>s==null) || straps.Select(s=>s.Id).Distinct().Count()!=straps.Count)
                throw new InvalidOperationException("Duplicate or missing strap ID.");
            foreach (var strap in straps)
            {
                var saved=previous?.LimitStraps?.SingleOrDefault(s=>s?.Id==strap.Id);
                var state=strap.Binding(project);
                if (saved!=null && state==saved.Binding(previous)) continue;
                strap.Check(project,straps.Where(s=>s!=strap),(anchor,owner)=>anchor);
                if (VehicleConfiguration.State(saved)!=VehicleConfiguration.State(strap) &&
                    (strap.checkedAttempt!=project.SaveAttempt || strap.checkedState!=state))
                    throw new InvalidOperationException("unchecked_strap: resolve both CAD mounts before editing the strap.");
            }
        }

        internal void Validate(VehicleProject project, MountAnchors mounts)
        {
            CheckMounts(project, mounts, project.LimitStraps?.Where(other => !ReferenceEquals(other, this)), null);
        }

        private void CheckMounts(VehicleProject project, MountAnchors mounts, IEnumerable<LimitStrap> otherStraps,
            Dictionary<MountAnchor, MountAnchor> staged)
        {
            Check(project,otherStraps,(anchor,owner) => {
                var current = staged == null ? anchor : anchor.CopyForResolution();
                mounts.Update(current);
                mounts.ValidateOwner(owner, current);
                if (staged != null) staged.Add(anchor, current);
                return current;
            });
        }

        private static bool ValidReference(string reference)
        {
            if (string.IsNullOrWhiteSpace(reference)) return false;
            try { return Convert.FromBase64String(reference).Length>0; }
            catch (FormatException) { return false; }
        }

        private void Check(VehicleProject project, IEnumerable<LimitStrap> otherStraps,
            Func<MountAnchor, ComponentDefinition, MountAnchor> resolve)
        {
            MountAnchor Resolve(string id, string ownerId)
            {
                var anchor = project.Anchors.SingleOrDefault(a => a.Id == id);
                var owner = project.Components.SingleOrDefault(c => c.Id == ownerId);
                if (owner == null || owner.Representation == "visual_only" || anchor == null ||
                    anchor.ComponentId != ownerId || anchor.CoordinateSpace != "component" ||
                    !string.IsNullOrEmpty(anchor.GeneratedSource) || anchor.References==null ||
                    !ValidReference(anchor.ComponentReference) || anchor.References.Count<1 || anchor.References.Count>2 ||
                    anchor.References.Any(r=>!ValidReference(r)) || anchor.BodyReferences == null ||
                    anchor.BodyReferences.Count != anchor.References.Count || anchor.BodyReferences.Any(r=>r!=null && !ValidReference(r)))
                    throw new InvalidOperationException("Choose a CAD mount on its assigned physical component.");
                if (anchor.Offset?.Length!=3 || anchor.Offset.Any(v=>double.IsNaN(v) || double.IsInfinity(v)))
                    throw new InvalidOperationException("Mount offsets require three finite coordinates.");
                return resolve(anchor,owner);
            }
            if (string.IsNullOrWhiteSpace(Id) || OwnerA == OwnerB)
                throw new InvalidOperationException("A strap needs an ID and two different physical owners.");
            var a = Resolve(AnchorA, OwnerA);
            var b = Resolve(AnchorB, OwnerB);
            if (a.Position?.Length!=3 || b.Position?.Length!=3)
                throw new InvalidOperationException("Each strap mount needs three coordinates.");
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
            try
            {
                project.Anchors = originalAnchors.Select(a => resolved.TryGetValue(a, out var updated) ? updated : a).ToList();
                if (next!=null)
                {
                    next.checkedAttempt=project.SaveAttempt;
                    next.checkedState=next.Binding(project);
                }
                if (save) project.Save();
            }
            catch { project.LimitStraps = originalStraps; throw; }
            finally { project.Anchors = originalAnchors; }
            foreach (var pair in resolved) pair.Key.StoreResolvedGeometry(pair.Value);
        }
    }
}
