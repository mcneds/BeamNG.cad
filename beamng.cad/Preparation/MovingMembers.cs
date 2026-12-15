using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class MovingBodyRow
    {
        internal MovingBodyRow(string id, string label, string kind, string memberId)
        {
            BodyId = id;
            Label = label;
            Kind = kind;
            MemberId = memberId;
        }

        public string BodyId { get; }
        public string Label { get; }
        public string Kind { get; }
        public string MemberId { get; }
    }

    public sealed class MovingMemberReview
    {
        internal MovingMemberReview() { }
        public int Version => 1;
        public string Operation => "member.inspect";
        public string ProjectPath { get; internal set; }
        public string ProjectId { get; internal set; }
        public string ProjectSha256 { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public string ComponentId { get; internal set; }
        public IReadOnlyList<string> Choices { get; internal set; }
        public IReadOnlyList<MovingBodyRow> Bodies { get; internal set; }
        internal Dictionary<string, SelectionReference> References;
        internal PinnedCadProject Context;
        internal ComponentDefinition Owner;
    }

    public sealed class MovingMemberReceipt
    {
        public int Version => 1;
        public string Operation { get; internal set; }
        public string ProjectId { get; internal set; }
        public string ComponentId { get; internal set; }
        public string InputSha256 { get; internal set; }
        public string SavedSha256 { get; internal set; }
        public string[] SelectedBodyIds { get; internal set; } = Array.Empty<string>();
        public MovingBodyRow[] Bodies { get; internal set; }
        public bool ZoomRequested { get; internal set; }
        public bool MembershipChanged { get; internal set; }
        public bool ScanInvalidated { get; internal set; }
        public bool AppearancePending { get; internal set; }
        public string[] JointIdsForRepair { get; internal set; } = Array.Empty<string>();
        public string[] BindingsForRepair { get; internal set; } = Array.Empty<string>();
        public string[] CleanupPending { get; internal set; } = Array.Empty<string>();
        internal VehicleProject Saved;
    }

    public static class MovingMembers
    {
        public static MovingMemberReview Inspect(ISldWorks app, string projectPath, string projectId, string projectSha256,
            string document, string configuration, int updateStamp, string componentId, CancellationToken token, int version = 1)
        {
            RequireVersion(version);
            if (new[] { projectPath, projectId, projectSha256, document, configuration, componentId }.Any(string.IsNullOrWhiteSpace))
                throw new ArgumentException("missing_owner: supply the saved project, its revision, source document, configuration and component ID.");
            var context = new PinnedCadProject(app, projectPath, projectSha256, document, configuration, token);
            var project = context.Project;
            if (project.Identity.Id != projectId || project.OpenedRevision != projectSha256)
                throw new InvalidOperationException("wrong_project: reopen the reviewed project.");
            if (context.Model.GetUpdateStamp() != updateStamp)
                throw new InvalidOperationException("stale_document: review the current assembly before classifying bodies.");
            var matches = project.Components.Where(c => c.Id == componentId).ToArray();
            if (matches.Length != 1 || matches[0].Representation == "visual_only" || matches[0].Configuration != configuration ||
                !ComponentAssignments.SameDocument(ComponentAssignments.Source(matches[0], false), document))
                throw new InvalidOperationException("wrong_owner: choose a physical component assigned in this assembly and configuration.");
            var owner = matches[0];
            var members = project.JointWorkspace.Members.Where(m => m.ComponentId == componentId).ToArray();
            if (members.Any(m => string.IsNullOrWhiteSpace(m.Kind) || string.IsNullOrWhiteSpace(m.Id) ||
                project.JointWorkspace.Members.Count(other => other.Id == m.Id) != 1) ||
                members.GroupBy(m => m.Kind).Any(group => group.Count() > 1) ||
                members.SelectMany(m => m.BodyIds).GroupBy(id => id).Any(group => group.Count() > 1))
                throw new InvalidOperationException("ambiguous_member: repair duplicate body or member ownership before classification.");
            var available = CoiloverAppearance.Supported(owner) ? new[] { "housing", "shaft", "spring", "separator" } :
                owner.MvpRole == "steering_rack" ? new[] { "housing", "rack" } :
                new[] { "rigid", "housing", "shaft", "slider", "rotor", "spring" };
            var choices = available.Concat(members.Select(m => m.Kind)).Distinct().ToList();
            var assignment = AssignmentInspection.Capture(owner, false);
            var selector = context.Selection;
            var ids = ComponentAssignments.PhysicalBodyIds(project, selector, assignment);
            var references = selector.BodyReferences(assignment);
            selector.RequireBodyOwners(selector.SnapshotBodies(assignment));
            if (owner.BodyIds == null || !Sorted(owner.BodyIds).SequenceEqual(Sorted(ids)) ||
                !Sorted(references.Keys).SequenceEqual(Sorted(ids)) ||
                members.Any(m => m.BodyIds.Any(id => string.IsNullOrEmpty(id) || !references.ContainsKey(id))) ||
                project.JointWorkspace.Members.Any(m => m.ComponentId != componentId && m.BodyIds.Intersect(ids).Any()) ||
                project.Components.Any(c => c != owner && (c.BodyIds ?? new List<string>()).Intersect(ids).Any()))
                throw new InvalidOperationException("stale_assignment: refresh the physical assignment and repair mismatched member body owners.");
            CheckMemberSelections(context, configuration, members);
            var rows = new List<MovingBodyRow>();
            foreach (var pair in references)
            {
                var member = members.SingleOrDefault(m => m.BodyIds.Contains(pair.Key));
                // A coilover appearance can use the same CAD body without assigning physical membership.
                rows.Add(new MovingBodyRow(pair.Key, pair.Value.Name, member?.Kind ?? "", member?.Id));
            }
            context.VerifyContext();
            context.VerifyPin();
            return new MovingMemberReview {
                ProjectPath = projectPath, ProjectId = projectId, ProjectSha256 = projectSha256,
                Document = document, Configuration = configuration, UpdateStamp = updateStamp, ComponentId = componentId,
                Choices = choices.AsReadOnly(), Bodies = rows.AsReadOnly(), References = references, Context = context, Owner = owner
            };
        }

        private static void RequireVersion(int version)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: use moving member version 1.");
        }

        private static string[] Sorted(IEnumerable<string> ids) => ids.OrderBy(id => id, StringComparer.Ordinal).ToArray();

        private static void Verify(MovingMemberReview review, int version)
        {
            RequireVersion(version);
            if (review == null) throw new ArgumentNullException(nameof(review), "Inspect the physical group first.");
            var context = review.Context;
            context.VerifyContext();
            context.VerifyPin();
        }

        private static string[] Selected(MovingMemberReview review, string[] ids)
        {
            if (ids == null || ids.Length == 0 || ids.Any(string.IsNullOrWhiteSpace) ||
                ids.Distinct().Count() != ids.Length || ids.Any(id => !review.References.ContainsKey(id)))
                throw new ArgumentException("wrong_body: select distinct body IDs from this reviewed group.");
            return ids.ToArray();
        }

        private static MovingMemberReceipt Receipt(MovingMemberReview review, string operation) =>
            new MovingMemberReceipt {
                Operation = operation, ProjectId = review.ProjectId, ComponentId = review.ComponentId,
                InputSha256 = review.ProjectSha256, Bodies = review.Bodies.ToArray()
            };

        private static MovingBodyRow[] Rows(MovingMemberReview review, IDictionary<string, string> assignments)
        {
            if (assignments == null || !Sorted(assignments.Keys).SequenceEqual(Sorted(review.References.Keys)))
                throw new ArgumentException("incomplete_draft: include each reviewed body ID exactly once. Use an empty kind for an unassigned body.");
            return review.Bodies.Select(body => {
                var kind = assignments[body.BodyId];
                if (kind != "" && !review.Choices.Contains(kind))
                    throw new ArgumentException("unknown_kind: choose a moving piece offered for this component.");
                var existing = review.Context.Project.JointWorkspace.Members.SingleOrDefault(m =>
                    m.ComponentId == review.ComponentId && m.Kind == kind);
                return new MovingBodyRow(body.BodyId, body.Label, kind, existing?.Id);
            }).ToArray();
        }

        public static MovingMemberReceipt Assign(MovingMemberReview review, IDictionary<string,string> draft,
            string[] selectedBodyIds, string kind, int version = 1)
        {
            Verify(review, version);
            var result = Receipt(review, "member.assignDraft");
            result.SelectedBodyIds = Selected(review, selectedBodyIds);
            if (kind != "" && !review.Choices.Contains(kind))
                throw new ArgumentException("unknown_kind: choose a moving piece offered for this component.");
            var assignments = Rows(review, draft).ToDictionary(row => row.BodyId, row => row.Kind);
            foreach (var id in result.SelectedBodyIds) assignments[id] = kind;
            result.Bodies = Rows(review, assignments);
            return result;
        }

        private static void CheckMemberSelections(PinnedCadProject context, string configuration,
            IEnumerable<MovingMember> members)
        {
            var selector = context.Selection;
            foreach (var member in members)
            {
                try
                {
                    var bodies = selector.SnapshotBodies(new FrameAssignment {
                        Id=member.Id, Configuration=configuration, Selections=member.Selections
                    });
                    selector.RequireBodyOwners(bodies);
                    var resolved = bodies.Select(pair => selector.BodyId(pair.Item1, pair.Item2));
                    if (!Sorted(resolved).SequenceEqual(Sorted(member.BodyIds)))
                        throw new InvalidDataException("The resolved body IDs differ from the saved member.");
                }
                catch (Exception error) when (!(error is OperationCanceledException))
                {
                    throw new InvalidOperationException("stale_member: repair the saved selections for " +
                        member.Name + " in this occurrence before classifying bodies. " + error.Message, error);
                }
            }
        }

        private static void CheckDependencies(VehicleProject project, ComponentDefinition owner, MovingMember[] previous)
        {
            var workspace = project.JointWorkspace;
            var removed = new HashSet<string>(previous.Select(m => m.Id));
            removed.ExceptWith(workspace.Members.Select(m => m.Id));
            var retained = new HashSet<string>(workspace.Members.Where(m => m.ComponentId == owner.Id).Select(m => m.Id));
            foreach (var visual in project.Components.Where(c => c.Representation == "visual_only" && c.VisualParentId == owner.Id))
            {
                if (retained.Count == 0 ? string.IsNullOrEmpty(visual.VisualParentMemberId)
                    : retained.Contains(visual.VisualParentMemberId)) continue;
                throw new InvalidOperationException("member_in_use: assign " + visual.Name +
                    " to another physical parent before changing these members. Select its intended member after saving.");
            }
            if (removed.Contains(workspace.RackMotion?.FixedHousingMemberId))
                throw new InvalidOperationException("member_in_use: release the fixed rack housing before removing its moving member.");

            if (project.Driveline == null) return;
            void Check(string id, string component, string member, IEnumerable<string> references, bool shaft)
            {
                if (member == null) return;
                if (component != owner.Id)
                {
                    if (removed.Contains(member))
                        throw new InvalidOperationException("invalid_graph: fix the moving member owner on " + id + ".");
                    return;
                }
                DrivelineEdit.RequireMember(project, id, owner, member);
                foreach (var key in references.Where(k => k != null))
                {
                    var matches = project.Anchors.Where(a => a.Id == key).ToArray();
                    if (matches.Length != 1 || matches[0].ComponentId != owner.Id)
                        throw new InvalidOperationException("invalid_graph: recapture the datum for " + id + " on its owning group.");
                    DrivelineEdit.RequireDatumOwner(project, id, owner, member, matches[0], shaft);
                }
            }
            foreach (var port in project.Driveline.Endpoints)
                Check(port.Id, port.Component, port.Member, new[] {port.Anchor, port.AxisAnchor}, false);
            foreach (var shaft in project.Driveline.Shafts)
                Check(shaft.Id, shaft.Component, shaft.Member, shaft.Measurement?.References ?? Array.Empty<string>(), true);
        }

        private static void CheckCurrentOwnership(MovingMemberReview review)
        {
            var selector = review.Context.Selection;
            var assignment = AssignmentInspection.Capture(review.Owner, false);
            var ids = ComponentAssignments.PhysicalBodyIds(review.Context.Project, selector, assignment);
            selector.RequireBodyOwners(selector.SnapshotBodies(assignment));
            CheckMemberSelections(review.Context, review.Configuration,
                review.Context.Project.JointWorkspace.Members.Where(m => m.ComponentId == review.ComponentId));
            if (!Sorted(ids).SequenceEqual(Sorted(review.References.Keys)))
                throw new InvalidOperationException("stale_assignment: inspect the updated physical assignment again.");
        }

        public static MovingMemberReceipt Show(MovingMemberReview review, string[] bodyIds, bool zoom, int version = 1)
        {
            Verify(review, version);
            var result = Receipt(review, "member.show");
            result.SelectedBodyIds = Selected(review, bodyIds);
            var selected = new FrameAssignment {
                Configuration = review.Configuration,
                Selections = result.SelectedBodyIds.Select(id => review.References[id]).ToList()
            };
            var model = review.Context.Model;
            var previous = new SelectionSnapshot(model);
            try
            {
                CheckCurrentOwnership(review);
                Verify(review, version);
                review.Context.Selection.Show(selected);
                review.Context.Selection.CheckHighlightedFrame(selected);
                Verify(review, version);
                if (zoom) model.ViewZoomToSelection();
                model.GraphicsRedraw2();
                result.ZoomRequested = zoom;
                return result;
            }
            catch { previous.Dispose(); throw; }
        }

        public static MovingMemberReceipt Save(MovingMemberReview review, IDictionary<string,string> assignments, int version = 1)
        {
            Verify(review, version);
            var draft = Rows(review, assignments);
            CheckCurrentOwnership(review);
            var project = review.Context.Project.Snapshot();
            var owner = project.Components.Single(c => c.Id == review.ComponentId);
            var workspace = project.JointWorkspace;
            var old = workspace.Members.Where(m => m.ComponentId == owner.Id).ToArray();
            var next = new List<MovingMember>();
            foreach (var group in draft.Where(row => row.Kind != "").GroupBy(row => row.Kind))
            {
                var prior = old.SingleOrDefault(m => m.Kind == group.Key);
                next.Add(new MovingMember {
                    Id = prior?.Id ?? Guid.NewGuid().ToString("N"), ComponentId = owner.Id, Kind = group.Key,
                    Name = owner.Name + " / " + group.Key, BodyIds = group.Select(row => row.BodyId).ToList(),
                    Selections = group.Select(row => review.References[row.BodyId]).ToList(), Part = prior?.Part,
                    ComponentReference = prior?.ComponentReference, GeometryDirectory = prior?.GeometryDirectory,
                    PlacementFixed = prior?.PlacementFixed ?? true
                });
            }
            var receipt = Receipt(review, "member.save");
            receipt.MembershipChanged = old.Length != next.Count || old.Any(m =>
                !next.Any(n => n.Id == m.Id && Sorted(n.BodyIds).SequenceEqual(Sorted(m.BodyIds))));
            if (receipt.MembershipChanged)
            {
                workspace.Members.RemoveAll(m => m.ComponentId == owner.Id);
                workspace.Members.AddRange(next);
                CheckDependencies(project, owner, old);
                var repair = workspace.Invalidate(new[] { owner.Id },
                    "Moving member ownership changed. Split or update the companion and rescan native mates.");
                if (CoiloverAppearance.IsProcedural(owner)) CoiloverAppearance.Pending(owner);
                receipt.ScanInvalidated = true;
                receipt.JointIdsForRepair = Sorted(repair.JointIds);
                receipt.BindingsForRepair = Sorted(repair.Requests);
            }

            return VehicleProject.WithProjectLock(project.FilePath, () => {
                Verify(review, version);
                var files = new SavedFileBatch(() => new InvalidDataException(
                    "stale_project: review the saved moving members again."), "member_recovery_required");
                project.PlanSave(files);
                Verify(review, version);
                receipt.CleanupPending = files.Commit(() => {
                    var saved = VehicleProject.Load(project.FilePath);
                    var members = saved.JointWorkspace.Members.Where(m => m.ComponentId == owner.Id).ToArray();
                    if (saved.Identity.Id != review.ProjectId || members.Length != next.Count ||
                        next.Any(n => !members.Any(m => m.Id == n.Id && m.Kind == n.Kind &&
                            Sorted(m.BodyIds).SequenceEqual(Sorted(n.BodyIds)))))
                        throw new InvalidDataException("member_save_failed: reopen the project and inspect the moving bodies.");
                    CheckMemberSelections(review.Context, review.Configuration, members);
                    review.Context.VerifyContext();
                    receipt.Bodies = draft.Select(row => new MovingBodyRow(row.BodyId, row.Label, row.Kind,
                        members.SingleOrDefault(m => m.Kind == row.Kind)?.Id)).ToArray();
                    receipt.AppearancePending = saved.Components.Single(c => c.Id == owner.Id).AppearancePackageState == "pending";
                    receipt.Saved = saved;
                    receipt.SavedSha256 = saved.OpenedRevision;
                });
                return receipt;
            });
        }
    }
}
