using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class FrameAttachmentReview
    {
        internal FrameAttachmentReview() { }
        public int Version => 1;
        public string Operation => "frame.inspectAttachments";
        public string ProjectId { get; internal set; }
        public string ProjectPath { get; internal set; }
        public string ProjectSha256 { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public int MissingChildren { get; internal set; }
        public IReadOnlyList<AttachmentModes.AttachmentRow> Rows { get; internal set; }
        internal PinnedCadProject Context;
    }

    public sealed class FrameAttachmentReceipt
    {
        internal FrameAttachmentReceipt() { }
        public int Version => 1;
        public string Operation => "frame.saveAttachments";
        public string ProjectId { get; internal set; }
        public string Configuration { get; internal set; }
        public string InputSha256 { get; internal set; }
        public string SavedSha256 { get; internal set; }
        public string[] ChangedIds { get; internal set; }
        public string[] WeldReviewIds { get; internal set; }
        public AttachmentModes.AttachmentRow[] Rows { get; internal set; }
        public int MissingChildren { get; internal set; }
        public string[] CleanupPending { get; internal set; } = Array.Empty<string>();
        internal VehicleProject Saved;
    }

    public static class AttachmentModes
    {
        private static void RequireVersion(int version)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: use frame attachment version 1.");
        }

        private static void Verify(PinnedCadProject context)
        {
            context.VerifyContext();
            context.VerifyPin();
        }

        public static FrameAttachmentReview Inspect(ISldWorks app, string projectPath, string projectId,
            string projectSha256, string document, string configuration, int updateStamp, CancellationToken token, int version = 1)
        {
            RequireVersion(version);
            if (new[] {projectPath,projectId,projectSha256,document,configuration}.Any(string.IsNullOrWhiteSpace))
                throw new ArgumentException("missing_owner: supply project path, ID, revision, source assembly and configuration.");
            var context = new PinnedCadProject(app,projectPath,projectSha256,document,configuration,token);
            var project = context.Project;
            if (project.Identity.Id != projectId || project.OpenedRevision != projectSha256)
                throw new InvalidOperationException("wrong_project: reopen the reviewed project.");
            if (context.Model.GetUpdateStamp() != updateStamp)
                throw new InvalidOperationException("stale_document: review the current assembly again.");
            if (project.Components.GroupBy(c=>c.Id).Any(g=>string.IsNullOrWhiteSpace(g.Key) || g.Count()!=1) ||
                project.Anchors.GroupBy(a=>a.Id).Any(g=>string.IsNullOrWhiteSpace(g.Key) || g.Count()!=1))
                throw new InvalidOperationException("ambiguous_owner: repair missing or repeated group or mounting point IDs.");
            var rows = AttachmentRows(project,configuration,out var missing);
            Verify(context);
            return new FrameAttachmentReview {
                ProjectPath=projectPath, ProjectId=projectId, ProjectSha256=projectSha256,
                Document=document, Configuration=configuration, UpdateStamp=updateStamp,
                Rows=Array.AsReadOnly(rows), MissingChildren=missing, Context=context
            };
        }

        public static FrameAttachmentReceipt Save(FrameAttachmentReview review,
            IReadOnlyDictionary<string,string> choices, int version = 1)
        {
            RequireVersion(version);
            if (review == null || choices == null || choices.Count == 0)
                throw new ArgumentException("missing_choices: inspect the project and supply a mode by group ID.");
            var context = review.Context;
            Verify(context);
            var project = context.Project.Snapshot();
            var eligible = review.Rows.ToDictionary(r=>r.Id);
            var components = project.Components.ToDictionary(c=>c.Id);
            var changes = new Dictionary<string,string>();
            foreach (var choice in choices)
            {
                if (string.IsNullOrWhiteSpace(choice.Key) || !eligible.TryGetValue(choice.Key,out var row))
                    throw new InvalidOperationException("wrong_owner: inspect the available groups and choose a saved physical assignment in this configuration.");
                if (choice.Value != null && choice.Value != "fixed" && choice.Value != "welded")
                    throw new InvalidOperationException("invalid_mode: choose fixed, welded or null for a separate component.");
                var owner = components[choice.Key];
                if (owner.Configuration != review.Configuration)
                    throw new InvalidOperationException("wrong_configuration: refresh the physical group in the reviewed configuration.");
                try { ValidateFrameAttachment(project,owner,choice.Value); }
                catch (InvalidOperationException error) when (!error.Message.StartsWith("missing_frame:",StringComparison.Ordinal)) {
                    throw new InvalidOperationException("invalid_attachment: " + row.Name + " - " + error.Message,error);
                }
                if (row.Mode != choice.Value) changes.Add(choice.Key,choice.Value);
            }
            try { ValidateAttachmentSupports(project,changes); }
            catch (InvalidOperationException error) {
                throw new InvalidOperationException("dependent_fastener: " + error.Message,error);
            }
            foreach (var change in changes)
            {
                var owner = components[change.Key];
                owner.FrameAttachment = change.Value;
                if (owner.WeldedToFrame && string.IsNullOrEmpty(owner.WeldReviewFingerprint))
                    owner.WeldReviewFingerprint = ComponentDefinition.WeldReviewRequired;
            }
            var receipt = new FrameAttachmentReceipt {
                ProjectId=review.ProjectId, Configuration=review.Configuration, InputSha256=review.ProjectSha256,
                ChangedIds=changes.Keys.OrderBy(id=>id,StringComparer.Ordinal).ToArray()
            };
            void ReadBack(VehicleProject saved)
            {
                var rows = AttachmentRows(saved,review.Configuration,out var missing);
                if (saved.Identity.Id!=review.ProjectId || changes.Any(pair=>
                    !rows.Any(row=>row.Id==pair.Key && row.Mode==pair.Value) ||
                    saved.Components.Single(c=>c.Id==pair.Key).WeldReviewFingerprint!=components[pair.Key].WeldReviewFingerprint))
                    throw new InvalidDataException("attachment_save_failed: reload the reviewed project and check its frame attachments.");
                receipt.Rows=rows;
                receipt.MissingChildren=missing;
                receipt.WeldReviewIds=rows.Where(row=>row.PendingWeldReview).Select(row=>row.Id)
                    .OrderBy(id=>id,StringComparer.Ordinal).ToArray();
                receipt.SavedSha256=saved.OpenedRevision;
                receipt.Saved=saved;
            }
            Verify(context);
            if (changes.Count==0) { ReadBack(context.Project); return receipt; }
            return VehicleProject.WithProjectLock(project.FilePath,()=>{
                Verify(context);
                var files = new SavedFileBatch(()=>new InvalidDataException(
                    "stale_project: refresh the frame attachment checklist."),"attachment_recovery_required");
                project.PlanSave(files);
                Verify(context);
                receipt.CleanupPending=files.Commit(()=>ReadBack(VehicleProject.Load(project.FilePath)));
                return receipt;
            });
        }

        internal static bool AutoConnectPanel(ComponentDefinition component)=>
            component.Template=="panel"||(component.MvpRole??"").StartsWith("panel",StringComparison.Ordinal);

        internal static bool FrameAttachmentCandidate(ComponentDefinition c) => c.Template!="calibrated_frame"&&c.Representation!="visual_only"&&
            (string.IsNullOrEmpty(c.MvpRole)||c.MvpRole=="accessory"||c.MvpRole=="brake"||c.MvpRole.StartsWith("panel",StringComparison.Ordinal)||
                Driveline.IsHousingRole(c.MvpRole));

        private static ComponentDefinition AssignedFrame(VehicleProject project,string configuration)
        {
            var frames = project.Components.Where(c=>c.Template=="calibrated_frame").ToArray();
            if (frames.Length!=1 || string.IsNullOrWhiteSpace(configuration)) return null;
            var frame = frames[0];
            return frame.Representation!="visual_only" && string.IsNullOrEmpty(frame.FrameAttachment) &&
                frame.Configuration==configuration && ComponentAssignments.State(project,frame,false)=="saved" ? frame : null;
        }

        private static bool OwnsHousing(VehicleProject project,ComponentDefinition c) =>
            !Driveline.IsHousingRole(c.MvpRole) || project.JointWorkspace.Mode=="authored" &&
            project.Driveline?.Version==Driveline.FixedAxisVersion &&
            project.Driveline.Devices.Any(d=>d.Component==c.Id && !string.IsNullOrWhiteSpace(d.Type) && d.Type!="wheel");

        private static bool FixedMass(ComponentDefinition c) =>
            c.MassPolicy!="exclude" && (c.MassPolicy=="custom" ?
                c.CustomMassKg>0 && !double.IsInfinity(c.CustomMassKg) :
                Driveline.IsHousingRole(c.MvpRole) || c.SurfaceMassMode!="ignore");

        private static bool WeldablePanel(ComponentDefinition c) =>
            !Driveline.IsHousingRole(c.MvpRole) && AutoConnectPanel(c) && c.BodyIds?.Count==1 &&
            (string.IsNullOrEmpty(c.MassPolicy) || c.MassPolicy=="cad");

        internal static void ValidateFrameAttachment(VehicleProject project,ComponentDefinition component,string mode)
        {
            if(mode==null)return;
            if(!FrameAttachmentCandidate(component)||mode!="fixed"&&mode!="welded")
                throw new InvalidOperationException("Choose an attachment mode available for this group.");
            if(AssignedFrame(project,component.Configuration)==null)
                throw new InvalidOperationException("missing_frame: assign exactly one physical calibrated frame in this configuration and remove any attachment on the frame itself.");
            if(mode=="welded"&&!WeldablePanel(component))
                throw new InvalidOperationException("Assign one panel body and use CAD material mass before welding.");
            if(mode=="fixed"&&!OwnsHousing(project,component))
                throw new InvalidOperationException("Assign the housing to a non-wheel device in the authored fixed-axis driveline first.");
            if(mode=="fixed"&&!FixedMass(component))
                throw new InvalidOperationException("Fixed frame attachments require CAD mass or a positive custom mass.");
            if(project.JointWorkspace.Members.Any(m=>m.ComponentId==component.Id)||project.JointWorkspace.Joints.Any(j=>
                (j.Parent==component.Id||j.Child==component.Id)&&j.Status=="approved"&&j.Kind!="rigid"))
                throw new InvalidOperationException("Remove moving members or approved motion joints for this component first.");
        }

        internal static void ValidateAttachmentSupports(VehicleProject project,IReadOnlyDictionary<string,string> modes)
        {
            var attached = project.Components.Where(c =>
                modes.TryGetValue(c.Id,out var mode) ? mode=="welded"||mode=="fixed" : c.WeldedToFrame||c.FixedToFrame)
                .ToDictionary(c=>c.Id);
            var owners = project.Anchors.ToLookup(a=>a.Id);
            foreach(var connection in project.Connections)
            {
                var parent = owners[connection.AnchorA].FirstOrDefault()?.ComponentId;
                var child = owners[connection.AnchorB].FirstOrDefault()?.ComponentId;
                if(parent==null||!attached.TryGetValue(parent,out var support))continue;
                if(child!=null&&attached.ContainsKey(child))continue;
                if(!modes.ContainsKey(parent)&&(child==null||!modes.ContainsKey(child)))continue;
                throw new InvalidOperationException(support.Name+" — Reassign "+connection.Name+
                    " to a point on the frame or keep its child fixed or welded.");
            }
        }
        internal static AttachmentRow[] AttachmentRows(VehicleProject project, string configuration, out int missingChild)
        {
            var physical = new HashSet<string>(project.Components.Where(c => c.Representation != "visual_only" &&
                (!string.IsNullOrWhiteSpace(c.Configuration) && c.Configuration == configuration) &&
                ComponentAssignments.State(project, c, false) == "saved").Select(c => c.Id));
            var frame = AssignedFrame(project,configuration);
            var links = SavedFastenerLinks(project, physical, out missingChild);

            var children = links.Where(l => l.Issue == null).ToLookup(l => l.Parent, l => l.Child);
            var reachable = new HashSet<string>();
            if (frame != null)
            {
                var pending = new Queue<string>();
                reachable.Add(frame.Id);
                pending.Enqueue(frame.Id);
                while (pending.Count > 0)
                    foreach (var child in children[pending.Dequeue()])
                        if (reachable.Add(child)) pending.Enqueue(child);
            }

            var workspace = JointWorkspace.ForCurrentAssembly(project);
            var mechanical = new HashSet<string>(workspace.Members.Select(m => m.ComponentId));
            foreach (var joint in workspace.Joints.Where(j => j.Status == "approved" && j.Kind != "rigid"))
            {
                mechanical.Add(joint.Parent);
                mechanical.Add(joint.Child);
            }
            if (project.Driveline != null)
            {
                var housings = new HashSet<string>(project.Components.Where(c => Driveline.IsHousingRole(c.MvpRole)).Select(c => c.Id));
                var drivelineOwners = project.Driveline.Devices.Select(d => d.Component)
                    .Concat(project.Driveline.Endpoints.Select(e => e.Component));
                mechanical.UnionWith(drivelineOwners.Where(id => !housings.Contains(id)));
                mechanical.UnionWith(project.Driveline.Shafts.Select(d => d.Component));
            }

            var incoming = links.ToLookup(l => l.Child);
            return project.Components.Where(c => physical.Contains(c.Id) && FrameAttachmentCandidate(c) && !mechanical.Contains(c.Id))
                .Select(c => DescribeAttachment(c, OwnsHousing(project,c), incoming[c.Id].Select(l => l.Issue).ToArray(), frame != null,
                    incoming[c.Id].Count(l => reachable.Contains(l.Parent))))
                .OrderBy(c => c.Name, StringComparer.CurrentCultureIgnoreCase).ToArray();
        }

        internal static List<(string Parent, string Child, string Issue, double[] Position)> SavedFastenerLinks(
            VehicleProject project, HashSet<string> physical, out int missingChild)
        {
            var owners = project.Components.ToLookup(c => c.Id);
            var anchors = project.Anchors.ToLookup(a => a.Id);
            var links = new List<(string, string, string, double[])>();
            missingChild = 0;
            foreach (var connection in project.Connections)
            {
                var child = anchors[connection.AnchorB].FirstOrDefault();
                var childOwner = child == null ? null : owners[child.ComponentId].FirstOrDefault();
                if (childOwner == null) { missingChild++; continue; }
                if (!physical.Contains(childOwner.Id) || childOwner.FixedToFrame || childOwner.WeldedToFrame) continue;
                var parent = anchors[connection.AnchorA].FirstOrDefault();
                var parentOwner = parent == null ? null : owners[parent.ComponentId].FirstOrDefault();
                var issue = SavedFastenerIssue(connection, parent, child, parentOwner, physical);
                links.Add((parentOwner?.Id, childOwner.Id, issue, child.Position));
            }
            return links;
        }

        private static string SavedFastenerIssue(MountConnection connection, MountAnchor parent, MountAnchor child,
            ComponentDefinition parentOwner, HashSet<string> physical)
        {
            if (parent == null) return connection.Name + ": parent point is missing.";
            if (parentOwner == null || !physical.Contains(parentOwner.Id))
                return connection.Name + ": assign the parent group's physical CAD in this configuration.";
            if (parentOwner.FixedToFrame || parentOwner.WeldedToFrame)
                return connection.Name + ": move the parent point to the frame or another separate component.";
            if (parent.ComponentId == child.ComponentId) return connection.Name + ": both points belong to the same group.";
            if (!SavedFastenerPosition(parent)) return connection.Name + ": repair parent point " + parent.Name + ".";
            if (!SavedFastenerPosition(child)) return connection.Name + ": repair child point " + child.Name + ".";
            if (parent.Position.Zip(child.Position, (a, b) => (a - b) * (a - b)).Sum() > 1e-6)
                return connection.Name + ": bring the saved points within 1 mm of each other.";
            if (connection.Template != "fixed" && connection.Template != "breakable_fastener")
                return connection.Name + ": select a supported fastener type.";
            return null;
        }

        internal static bool SavedFastenerPosition(MountAnchor point) => point?.Status == "resolved" && point.Position?.Length == 3 &&
            point.Position.All(v => !double.IsNaN(v) && !double.IsInfinity(v));

        private static AttachmentRow DescribeAttachment(ComponentDefinition component, bool ownsHousing, string[] issues, bool hasFrame, int connectedParents)
        {
            AttachmentRow Row(string status,string detail,bool attention) =>
                new AttachmentRow(component, status, detail, attention, hasFrame && ownsHousing, hasFrame);
            if (!ownsHousing)
                return Row("Needs repair", "Assign this housing to a non-wheel device in the authored fixed-axis driveline.", true);
            if (string.IsNullOrWhiteSpace(component.MvpRole))
                return Row("Needs role", "Assign a role in Components to identify how this group should be joined.", true);
            if (component.FixedToFrame || component.WeldedToFrame)
            {
                if (!hasFrame) return Row("Needs repair", "Assign one physical calibrated frame in this configuration.", true);
                if (component.WeldedToFrame && component.WeldReviewFingerprint == ComponentDefinition.WeldReviewRequired)
                    return Row("Review welds", "Open Welds to check and approve its frame contact.", true);
                return component.FixedToFrame
                    ? Row("Fixed to frame", "Saved as a fixed frame attachment.", false)
                    : Row("Weld declared", "Open Welds to inspect the matched contact.", false);
            }
            var issue = issues.FirstOrDefault(i => i != null);
            if (issue != null)
            {
                var remaining = issues.Count(i => i != null) - 1;
                if (remaining > 0) issue += $" {remaining} other saved connection{(remaining == 1 ? " needs" : "s need")} repair.";
                return Row("Needs repair", issue, true);
            }
            if (issues.Length == 0)
            {
                if (Driveline.IsHousingRole(component.MvpRole))
                    return Row("Unjoined", "Choose Fixed to frame for a rigid housing without individual mounting sites.", true);
                return Row("Unjoined", "Saved mode is Separate component. This group has no fasteners yet.", true);
            }
            if (connectedParents == 0)
                return Row("Needs repair", hasFrame ? "Saved fasteners have no parent path to the frame." :
                    "Assign one physical calibrated frame in this configuration.", true);
            if (connectedParents < issues.Length)
                return Row("Needs repair", "A saved fastener has a parent with no path to the frame.", true);
            return Row("Saved fasteners", $"{issues.Length} saved fastener{(issues.Length == 1 ? "" : "s")} on a parent path to the frame.", false);
        }

        public sealed class AttachmentRow
        {
            public readonly string Id, Name, Role, Status, Detail, Mode;
            public readonly bool NeedsAttention, HasFixedOwner, CanWeld, CanReviewWeld, PendingWeldReview;

            internal AttachmentRow(ComponentDefinition component, string status, string detail, bool needsAttention, bool canAttach, bool hasFrame)
            {
                Id = component.Id;
                Name = component.Name ?? "Unnamed component";
                Role = component.MvpRole ?? "";
                Status = status;
                Detail = detail;
                NeedsAttention = needsAttention;
                Mode = string.IsNullOrEmpty(component.FrameAttachment) ? null : component.FrameAttachment;
                HasFixedOwner = canAttach;
                CanWeld = hasFrame && WeldablePanel(component);
                CanReviewWeld = CanWeld;
                PendingWeldReview = component.WeldedToFrame && component.WeldReviewFingerprint == ComponentDefinition.WeldReviewRequired;
            }
        }

    }
}
