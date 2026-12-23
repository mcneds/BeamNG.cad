using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    internal sealed partial class AssociationAssembly
    {
        internal string[] SourceBodyKeysForRemoval(VehicleProject companion, Receipt receipt, ComponentDefinition component)
        {
            var selection = new FrameSelection(app, source, true);
            selection.ValidateDocument();
            if (!ComponentAssignments.SameDocument(companion.FilePath, receipt.Project) ||
                !ComponentAssignments.SameDocument(selection.Document, receipt.Assembly))
                throw new InvalidOperationException("Use Open companion to switch to the latest revision before removing source bodies.");
            if (!string.IsNullOrEmpty(component.Configuration) && component.Configuration != selection.Configuration)
                throw new InvalidOperationException("Activate the companion configuration saved for " + component.Name + ".");

            var group = receipt.Groups.SingleOrDefault(item => item.Id == component.Id);
            if (group?.Members?.Count > 0)
                throw new InvalidOperationException("Edit this group's bodies and Moving members in the linked source project, then update the companion.");
            if (group == null || KeepsReplacement(group) || group.Scopes == null ||
                !group.Scopes.TryGetValue("cad", out var physicalKeys) || physicalKeys == null ||
                group.CopiedBodies == null || group.SourceBodies == null ||
                group.CopiedBodies.Count != group.SourceBodies.Count ||
                group.CopiedBodies.Any(string.IsNullOrWhiteSpace) || group.SourceBodies.Any(string.IsNullOrWhiteSpace) ||
                group.CopiedBodies.Distinct().Count() != group.CopiedBodies.Count ||
                group.SourceBodies.Distinct().Count() != group.SourceBodies.Count)
                throw new InvalidOperationException("The companion receipt has no unique source body mapping for " + component.Name +
                    ". Edit the linked source assignment and update the companion.");

            var picks = selection.SnapshotBodies(selection.Capture());
            var instance = Resolve(source, group.ComponentReference) as Component2;
            if (instance == null || !ComponentAssignments.SameDocument(instance.GetPathName(), group.Part))
                throw new InvalidOperationException("The copied part for " + component.Name + " cannot be verified. Update the companion and try again.");

            var copiedKeys = group.CopiedBodies.Zip(group.SourceBodies, (name, key) => new { Name = name, Key = key })
                .ToDictionary(body => body.Name, body => body.Key);
            var physical = new HashSet<string>(physicalKeys);
            var selectedKeys = new HashSet<string>();
            // The saved companion assignment can already omit a body that still exists in the copied part.
            foreach (var pick in picks)
            {
                if (app.IsSame(pick.Item1, instance) != (int)swObjectEquality.swObjectSame)
                    throw new InvalidOperationException("Select bodies from the copied part for " + component.Name + " only.");
                if (string.IsNullOrWhiteSpace(pick.Item2.Name) ||
                    !copiedKeys.TryGetValue(pick.Item2.Name, out var sourceKey) || !physical.Contains(sourceKey))
                    throw new InvalidOperationException("Selected body " + pick.Item2.Name + " has no source CAD assignment in " + component.Name + ".");
                if (!selectedKeys.Add(sourceKey))
                    throw new InvalidOperationException("Selected body " + pick.Item2.Name + " has an ambiguous source mapping. Update the companion and try again.");
            }
            return selectedKeys.ToArray();
        }

        internal void StageSourceBodyRemoval(VehicleProject linkedSource, Receipt receipt, string componentId,
            IReadOnlyCollection<string> sourceKeys, bool alreadyRemoved)
        {
            var selection = new FrameSelection(app, source, true);
            selection.ValidateDocument();
            if (!ComponentAssignments.SameDocument(selection.Document, linkedSource.SourceDocument) ||
                !ComponentAssignments.SameDocument(selection.Document, receipt.SourceDocument) || selection.Configuration != receipt.Configuration)
                throw new InvalidOperationException("Open the original assembly linked to this companion before removing source bodies.");

            var component = linkedSource.Components.SingleOrDefault(item => item.Id == componentId);
            if (component == null ||
                component.Template == "calibrated_frame" || component.MvpRole == "frame")
                throw new InvalidOperationException("This group no longer has an eligible source body assignment. Review the linked source project and update the companion.");
            var group = receipt.Groups.Single(g => g.Id == componentId);
            var baseline = receipt.SourceComponents.Single(c => c.Id == componentId);
            var baselineBodies = PhysicalBodyReferences(baseline, selection);
            var saved = PhysicalBodyReferences(component, selection);
            var requested = new HashSet<string>(sourceKeys);
            var baselineKeys = new HashSet<string>(baselineBodies.Values.Select(BodyReferenceKey));
            if (requested.Count == 0 || !baselineKeys.SetEquals(group.Scopes["cad"]) || !requested.IsSubsetOf(baselineKeys))
                throw new InvalidOperationException("The companion's recorded body assignment no longer matches the original assembly. Review the source assignment first.");
            CheckRemovalAppearance(component, selection, body => requested.Contains(Key(source, body)));

            var removedIds = saved.Where(pair => requested.Contains(BodyReferenceKey(pair.Value))).Select(pair => pair.Key).ToArray();
            var remaining = baselineBodies.Where(pair => !requested.Contains(BodyReferenceKey(pair.Value))).ToArray();
            if (alreadyRemoved)
            {
                if (!new HashSet<string>(saved.Values.Select(BodyReferenceKey)).SetEquals(remaining.Select(p => BodyReferenceKey(p.Value))))
                    throw new InvalidOperationException("The source body list has changed since the previous removal. Review the source assignment before recovery.");
            }
            else
            {
                if (removedIds.Length != requested.Count)
                    throw new InvalidOperationException("The selected bodies no longer match the saved source assignment for " + component.Name +
                        ". Review the source assignment before trying again.");
                ComponentAssignments.RemovePhysical(linkedSource, component, saved, removedIds, selection.Document);
            }

            // Advance the applied source body subset. Other pending group fields and bodies keep their prior baseline.
            if (remaining.Length == 0) ComponentAssignments.ClearPhysical(baseline);
            else
            {
                baseline.BodyIds = remaining.Select(p => p.Key).ToList();
                baseline.Selections = remaining.Select(p => p.Value).ToList();
                baseline.Configuration = selection.Configuration;
                baseline.CadSourceDocument = selection.Document;
            }
        }

        private static Dictionary<string, SelectionReference> PhysicalBodyReferences(ComponentDefinition component, FrameSelection selection)
        {
            if (!(component.Selections?.Count > 0)) return new Dictionary<string, SelectionReference>();
            AssignmentInspection.CheckDocument(component, false, selection.Document);
            return selection.BodyReferences(AssignmentInspection.Capture(component, false));
        }

        private static string BodyReferenceKey(SelectionReference body) => body.ComponentReference + "|" + body.Reference;

        private static void CheckRemovalAppearance(ComponentDefinition component, FrameSelection selection,
            Func<Tuple<Component2, Body2>, bool> matches)
        {
            foreach (var scope in Scopes(component).Where(s => s.Item1 != "cad"))
            {
                if (!string.IsNullOrEmpty(scope.Item3) && !ComponentAssignments.SameDocument(scope.Item3, selection.Document))
                    throw new InvalidOperationException("Review the appearance assignment for " + component.Name + ".");
                if (selection.SnapshotBodies(scope.Item2).Any(matches))
                    throw new InvalidOperationException("A selected body is still used by the saved appearance assignment for " +
                        component.Name + ". Review that assignment before removing bodies.");
            }
        }

        internal void StageWorkingBodyRemoval(VehicleProject companion, Receipt receipt, string componentId,
            IReadOnlyCollection<string> sourceKeys)
        {
            var selector = new FrameSelection(app, source, true);
            selector.ValidateDocument();
            var group = receipt.Groups.Single(g => g.Id == componentId);
            var component = companion.Components.Single(c => c.Id == componentId);
            var instance = RemovalInstance(group);
            var copiedNames = RemovedCopyNames(group, sourceKeys);
            bool Matches(Tuple<Component2, Body2> body) =>
                app.IsSame(body.Item1, instance) == (int)swObjectEquality.swObjectSame && copiedNames.Contains(body.Item2.Name);

            CheckRemovalAppearance(component, selector, Matches);
            var saved = PhysicalBodyReferences(component, selector);
            var selected = saved.Where(pair =>
            {
                var owner = Resolve(source, pair.Value.ComponentReference) as Component2;
                var body = Resolve(source, pair.Value.Reference) as Body2;
                if (owner == null || body == null)
                    throw new InvalidOperationException("A saved CAD body for " + component.Name + " could not be resolved.");
                return Matches(Tuple.Create(owner, body));
            }).Select(pair => pair.Key).ToArray();
            if (selected.Length > 0) ComponentAssignments.RemovePhysical(companion, component, saved, selected, selector.Document);
            ClearArtifacts(component);
            companion.LastBuildReceipt = companion.FrameBuildReceipt = companion.PhysicsBuildReceipt = "";

            var remaining = group.Scopes["cad"].Except(sourceKeys).ToArray();
            if (remaining.Length == 0) group.Scopes.Remove("cad");
            else group.Scopes["cad"] = remaining;
            group.HiddenSourceBodies = (group.HiddenSourceBodies ?? new List<string>()).Union(sourceKeys).ToList();
            receipt.Version = Math.Max(5, receipt.Version);
        }

        private Component2 RemovalInstance(Group group)
        {
            var instance = Resolve(source, group.ComponentReference) as Component2;
            if (instance == null || !ComponentAssignments.SameDocument(instance.GetPathName(), group.Part))
                throw new InvalidOperationException("The copied part for " + group.Name + " cannot be verified.");
            return instance;
        }

        private static HashSet<string> RemovedCopyNames(Group group, IReadOnlyCollection<string> sourceKeys)
        {
            var names = new HashSet<string>(sourceKeys.Select(key =>
            {
                var index = group.SourceBodies.IndexOf(key);
                if (index < 0 || index >= group.CopiedBodies.Count)
                    throw new InvalidOperationException("The copied body mapping for " + group.Name + " is incomplete.");
                return group.CopiedBodies[index];
            }));
            if (names.Count != sourceKeys.Count)
                throw new InvalidOperationException("The copied body mapping for " + group.Name + " is ambiguous.");
            return names;
        }
    }
}
