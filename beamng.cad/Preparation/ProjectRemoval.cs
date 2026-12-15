using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;

namespace BeamNG.Cad.Preparation
{
    public sealed class ProjectRemovalReceipt
    {
        internal ProjectRemovalReceipt() { }
        public int Version => 1;
        public string Operation => "project.removeSelection";
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string Kind { get; internal set; }
        public string[] ComponentIds { get; internal set; }
        public string[] AnchorIds { get; internal set; }
        public string[] ConnectionIds { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        internal VehicleProject Saved { get; set; }
    }

    public static class ProjectRemoval
    {
        public static ProjectRemovalReceipt Apply(SavedProjectOpening review, string kind, string[] selectedIds,
            CancellationToken token, int version = 1)
        {
            if (version != 1 || review == null)
                throw new ArgumentException("invalid_review: supply a saved project review and version 1.");
            var requested = selectedIds?.ToArray();
            if (requested == null || requested.Length == 0 || requested.Any(string.IsNullOrWhiteSpace) ||
                requested.Distinct().Count() != requested.Length ||
                (kind != "anchors" && (requested.Length != 1 || kind != "component" && kind != "connection")))
                throw new ArgumentException("invalid_selection: choose one component, one connection or distinct anchors by saved ID.");
            token.ThrowIfCancellationRequested();
            try
            {
                return VehicleProject.WithProjectLock(review.ProjectPath, () => {
                    var project = SavedProjectOpening.Open(review.ProjectPath, review.ProjectId, review.ProjectSha256,
                        requiredDocument:review.SourceDocument, expectedNamespace:review.VehicleNamespace).Project;
                    var result = Remove(project, kind, requested);
                    result.ProjectId = review.ProjectId;
                    result.VehicleNamespace = review.VehicleNamespace;
                    result.InputProjectSha256 = review.ProjectSha256;
                    var files = new SavedFileBatch(
                        () => new InvalidDataException("stale_project: reopen the changed project and select the items again."),
                        "removal_recovery_required");
                    using (var input = File.OpenRead(project.FilePath))
                    {
                        if (FramePipeline.ModPackage.Hash(input) != review.ProjectSha256)
                            throw new InvalidDataException("stale_project: reopen the changed project and select the items again.");
                        project.PlanSave(files);
                    }
                    token.ThrowIfCancellationRequested();
                    result.CleanupPending = files.Commit(() => {
                        var saved = VehicleProject.Load(project.FilePath);
                        if (saved.Identity.Id != result.ProjectId || saved.Identity.Namespace != result.VehicleNamespace ||
                            !saved.Components.Select(c => c.Id).SequenceEqual(project.Components.Select(c => c.Id)) ||
                            !saved.Anchors.Select(a => a.Id).SequenceEqual(project.Anchors.Select(a => a.Id)) ||
                            !saved.Connections.Select(c => c.Id).SequenceEqual(project.Connections.Select(c => c.Id)))
                            throw new InvalidDataException("removal_mismatch: reopen the project and check surviving IDs.");
                        result.SavedProjectSha256 = saved.OpenedRevision;
                        result.Saved = saved;
                        token.ThrowIfCancellationRequested();
                    });
                    return result;
                });
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                throw new IOException("removal_write_failed: check the project and backup, close other editors and try again. " + error.Message, error);
            }
        }

        private static void RequireUnique(IEnumerable<string> ids, string label)
        {
            var used = new HashSet<string>();
            if (ids.Any(id => string.IsNullOrWhiteSpace(id) || !used.Add(id)))
                throw new InvalidDataException("ambiguous_owner: repair missing or duplicate " + label + " IDs before removing items.");
        }

        private static void RequireIndependent(VehicleProject project, ComponentDefinition owner)
        {
            var id = owner.Id;
            if (CompanionAssemblyLink.IsWorkingCopy(project))
                throw new InvalidOperationException("working_copy: remove groups in the source project and update the companion.");
            if (owner.Template == "calibrated_frame" || owner.MvpRole == "frame")
                throw new InvalidOperationException("frame_owner: edit the saved frame in the Frame workflow.");
            if (project.SeatCamera?.ComponentId == id || project.Components.Any(c => c.VisualParentId == id))
                throw new InvalidOperationException("component_in_use: reassign the seat camera or visual children before removing this group.");
            var joints = project.JointWorkspace;
            if (joints.Members.Any(m => m.ComponentId == id) || joints.Joints.Any(j => j.Parent == id || j.Child == id) ||
                joints.Bindings.Any(b => b.ComponentId == id) || joints.Placements.Any(p => p.ComponentId == id) ||
                joints.Mates.SelectMany(m => m.Entities).Any(e => e.ComponentId == id))
                throw new InvalidOperationException("component_in_use: review members, mates, joints and bindings for this group.");
            if (project.Driveline?.Devices.Any(d => d.Component == id) == true ||
                project.Driveline?.Endpoints.Any(d => d.Component == id) == true ||
                project.Driveline?.Shafts.Any(d => d.Component == id) == true)
                throw new InvalidOperationException("component_in_use: reassign the driveline before removing this group.");
        }

        private static ProjectRemovalReceipt Remove(VehicleProject project, string kind, string[] requested)
        {
            RequireUnique(project.Components.Select(c => c?.Id), "component");
            RequireUnique(project.Anchors.Select(a => a?.Id), "mount");
            RequireUnique(project.Connections.Select(c => c?.Id), "connection");
            var anchors = new HashSet<string>();
            var connections = new HashSet<string>();
            var components = new HashSet<string>();
            InvalidOperationException Missing() =>
                new InvalidOperationException("missing_selection: select a saved " + kind + " entry in this project.");
            if (kind == "connection")
            {
                var connection = project.Connections.SingleOrDefault(c => c.Id == requested[0]) ?? throw Missing();
                connections.Add(connection.Id);
                project.Connections.Remove(connection);
                var used = project.ReferencedMountAnchorIds();
                anchors.UnionWith(project.Anchors.Where(a => a.GeneratedSource == "auto_connect" &&
                    (a.Id == connection.AnchorA || a.Id == connection.AnchorB) && !used.Contains(a.Id)).Select(a => a.Id));
            }
            else
            {
                if (kind == "component")
                {
                    var owner = project.Components.SingleOrDefault(c => c.Id == requested[0]) ?? throw Missing();
                    RequireIndependent(project, owner);
                    components.Add(owner.Id);
                    anchors.UnionWith(project.Anchors.Where(a => a.ComponentId == owner.Id).Select(a => a.Id));
                    project.Components.Remove(owner);
                }
                else
                {
                    anchors.UnionWith(requested);
                    if (!anchors.IsSubsetOf(project.Anchors.Select(a => a.Id))) throw Missing();
                }
                connections.UnionWith(project.Connections.Where(c => anchors.Contains(c.AnchorA) ||
                    anchors.Contains(c.AnchorB)).Select(c => c.Id));
                project.Connections.RemoveAll(c => connections.Contains(c.Id));
                if (anchors.Overlaps(project.ReferencedMountAnchorIds()))
                    throw new InvalidOperationException("mount_in_use: edit the limit strap, binding, joint, steering or driveline reference first.");
            }
            project.Anchors.RemoveAll(a => anchors.Contains(a.Id));
            string[] Ordered(HashSet<string> ids) => ids.OrderBy(x => x, StringComparer.Ordinal).ToArray();
            return new ProjectRemovalReceipt {
                Kind=kind, ComponentIds=Ordered(components), AnchorIds=Ordered(anchors), ConnectionIds=Ordered(connections)
            };
        }
    }
}
