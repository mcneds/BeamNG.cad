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
        internal static string[] RecoveryRemovalKeys(Receipt previous, Receipt latest, string groupId)
        {
            if (!ComponentAssignments.SameDocument(latest.PreviousAssembly, previous.Assembly) ||
                !ComponentAssignments.SameDocument(latest.SourceProject, previous.SourceProject) ||
                latest.SourceComponents == null || previous.SourceComponents == null)
                throw new InvalidOperationException("The previous copy cannot be matched to this companion update.");

            var before = previous.Groups.ToDictionary(g => g.Id);
            var after = latest.Groups.ToDictionary(g => g.Id);
            var earlierSource = previous.SourceComponents.ToDictionary(c => c.Id);
            var laterSource = latest.SourceComponents.ToDictionary(c => c.Id);
            if (before.Count != after.Count || !previous.SourceComponents.Select(c => c.Id).SequenceEqual(latest.SourceComponents.Select(c => c.Id)) ||
                CompanionAssemblyLink.Serialized(previous.SourceTemplates, typeof(List<MvpTemplateChoice>)) !=
                    CompanionAssemblyLink.Serialized(latest.SourceTemplates, typeof(List<MvpTemplateChoice>)) ||
                CompanionAssemblyLink.Serialized(previous.SourceDriveline, typeof(Driveline)) !=
                    CompanionAssemblyLink.Serialized(latest.SourceDriveline, typeof(Driveline)) ||
                !before.ContainsKey(groupId) || !after.ContainsKey(groupId) ||
                !earlierSource.ContainsKey(groupId) || !laterSource.ContainsKey(groupId) ||
                before.Where(p => p.Key != groupId).Any(p => !after.TryGetValue(p.Key, out var group) ||
                    !ComponentAssignments.SameDocument(p.Value.Part, group.Part) || p.Value.Name != group.Name ||
                    !EqualScopes(p.Value.Scopes, group.Scopes)) ||
                earlierSource.Where(p => p.Key != groupId).Any(p => !laterSource.TryGetValue(p.Key, out var group) ||
                    CompanionAssemblyLink.State(p.Value) != CompanionAssemblyLink.State(group)))
                throw new InvalidOperationException("The later revision includes other source changes. This recovery is for a body removal only.");

            var earlierGroup = before[groupId];
            var laterGroup = after[groupId];
            var comparableSource = CopyDefinition(earlierSource[groupId]);
            comparableSource.Selections = laterSource[groupId].Selections;
            comparableSource.BodyIds = laterSource[groupId].BodyIds;
            comparableSource.CadSourceDocument = laterSource[groupId].CadSourceDocument;
            comparableSource.Configuration = laterSource[groupId].Configuration;
            var nonPhysical = new Func<Group, Dictionary<string, string[]>>(g =>
                g.Scopes.Where(p => p.Key != "cad").ToDictionary(p => p.Key, p => p.Value));
            if (KeepsReplacement(earlierGroup) || earlierGroup.Members?.Count > 0 ||
                CompanionAssemblyLink.State(comparableSource) != CompanionAssemblyLink.State(laterSource[groupId]) ||
                !earlierGroup.Scopes.TryGetValue("cad", out var earlierKeys) ||
                !laterGroup.Scopes.TryGetValue("cad", out var laterKeys) ||
                laterKeys.Except(earlierKeys).Any() || !EqualScopes(nonPhysical(earlierGroup), nonPhysical(laterGroup)))
                throw new InvalidOperationException("The later revision did not solely remove bodies from " + earlierGroup.Name + ".");
            var removed = earlierKeys.Except(laterKeys).ToArray();
            if (removed.Length == 0)
                throw new InvalidOperationException("There is no previous body removal to recover for " + earlierGroup.Name + ".");
            return removed;
        }

        internal string CommitFocusedBodyEdit(VehicleProject working, VehicleProject linkedSource, Receipt receipt,
            string receiptPath, string groupId, IReadOnlyCollection<string> removedKeys, bool recovery)
        {
            if (source.GetActiveSketch2() != null)
                throw new InvalidOperationException("Finish editing the sketch before removing bodies from the working copy.");
            RequireSavedCompanion(source);
            var group = receipt.Groups.Single(g => g.Id == groupId);
            var instance = RemovalInstance(group);
            var part = instance.GetModelDoc2() as ModelDoc2 ??
                throw new InvalidOperationException("Resolve the copied part for " + group.Name + " first.");
            var nativeBefore = CaptureNativeReferenceHealth(source);
            var workingLink = working.FilePath + ".companion.json";
            var sourceLink = linkedSource.FilePath + ".companion.json";
            var backup = new BodyEditBackup(Path.GetDirectoryName(receipt.Assembly), receipt.Assembly, group.Part,
                working.FilePath, linkedSource.FilePath, receiptPath, workingLink, sourceLink);
            var writes = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            BodyVisibilityEdit visibility = null;
            try
            {
                visibility = SetCompanionBodyVisibility(source, instance, RemovedCopyNames(group, removedKeys), Array.Empty<string>());
                Activate(source);
                source.EditRebuild3();
                VerifyNativeReferenceHealth(source, nativeBefore);
                var selector = new FrameSelection(app, source, true);
                var edited = working.Components.Single(c => c.Id == groupId);
                foreach (var scope in Scopes(edited)) selector.SnapshotBodies(scope.Item2);

                writes.Add(group.Part);
                SaveBodyEditDocument(part);
                writes.Add(receipt.Assembly);
                SaveBodyEditDocument(source);
                VerifyNativeReferenceHealth(source, nativeBefore);
                if (!recovery)
                {
                    writes.Add(linkedSource.FilePath);
                    linkedSource.Save();
                }
                writes.Add(working.FilePath);
                working.Save();
                writes.Add(receiptPath);
                if (recovery)
                {
                    writes.Add(workingLink);
                    writes.Add(sourceLink);
                    CompanionAssemblyLink.Promote(receiptPath, receipt);
                }
                else JsonFile.Write(receiptPath, receipt);
                return backup.Directory;
            }
            catch (Exception failure)
            {
                var problems = new List<Exception>();
                try { visibility?.Restore(); }
                catch (Exception error) { problems.Add(error); }
                try { backup.Restore(writes); }
                catch (Exception error) { problems.Add(error); }
                if (problems.Count > 0)
                    throw new InvalidOperationException("Cleanup could not fully restore the working copy. Use the recovery files at " +
                        backup.Directory + ".", new AggregateException(new[] { failure }.Concat(problems)));
                throw new InvalidOperationException(failure.Message + " The recovery backup is at " + backup.Directory + ".", failure);
            }
        }

        private void SaveBodyEditDocument(ModelDoc2 document)
        {
            int error = 0, warning = 0;
            if (!document.Save3((int)swSaveAsOptions_e.swSaveAsOptions_Silent, ref error, ref warning))
                throw new IOException("Could not save " + Path.GetFileName(document.GetPathName()) + " (" + error + ").");
        }

        private sealed class BodyEditBackup
        {
            private readonly Dictionary<string, string> files = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            internal string Directory { get; }

            internal BodyEditBackup(string parent, params string[] paths)
            {
                Directory = Path.Combine(parent, "body-edit-backup-" + DateTime.UtcNow.ToString("yyyyMMdd-HHmmss") +
                    "-" + Guid.NewGuid().ToString("N").Substring(0, 6));
                System.IO.Directory.CreateDirectory(Directory);
                foreach (var path in paths.Distinct(StringComparer.OrdinalIgnoreCase))
                {
                    var copy = File.Exists(path) ? Path.Combine(Directory, files.Count.ToString("D2") + "-" + Path.GetFileName(path)) : null;
                    if (copy != null) File.Copy(path, copy);
                    files.Add(path, copy);
                }
                File.WriteAllLines(Path.Combine(Directory, "files.txt"), files.Where(p => p.Value != null)
                    .Select(p => Path.GetFileName(p.Value) + "	" + p.Key));
            }

            internal void Restore(IEnumerable<string> writes)
            {
                var failures = new List<Exception>();
                foreach (var path in writes)
                {
                    try
                    {
                        var copy = files[path];
                        if (copy == null) File.Delete(path);
                        else File.Copy(copy, path, true);
                    }
                    catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
                    { failures.Add(error); }
                }
                if (failures.Count > 0) throw new AggregateException(failures);
            }
        }
    }
}
