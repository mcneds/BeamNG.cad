using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using BeamNG.Cad.UI;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class JointDecisionReceipt
    {
        internal JointDecisionReceipt() { }
        public int Version => 1;
        public string Operation { get; internal set; }
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string JointId { get; internal set; }
        public string Kind { get; internal set; }
        public double? MinimumSI { get; internal set; }
        public double? MaximumSI { get; internal set; }
        public string PreviousStatus { get; internal set; }
        public string Status { get; internal set; }
        public string Parent { get; internal set; }
        public string Child { get; internal set; }
        public string ParentMember { get; internal set; }
        public string ChildMember { get; internal set; }
        public string[] MateIds { get; internal set; }
        public string ScanHash { get; internal set; }
        public string SourceHash { get; internal set; }
        public double[] CenterMetres { get; internal set; }
        public double[] Axis { get; internal set; }
        public IReadOnlyDictionary<string,double> ParametersSI { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        internal VehicleProject SavedProject;
    }

    public static partial class JointBindings
    {
        private static PinnedCadProject Current(ISldWorks app, SavedProjectOpening source, string document,
            string configuration, int stamp, CancellationToken token, int version)
        {
            RequireReview(source, version);
            var context = new PinnedCadProject(app, source.ProjectPath, source.ProjectSha256,
                document, configuration, token);
            if (context.Model.GetUpdateStamp() != stamp)
                throw new InvalidOperationException("stale_document: review the current CAD revision and selection.");
            return context;
        }

        private static void RequireReview(SavedProjectOpening source, int version)
        {
            if (source == null || version != 1)
                throw new ArgumentException("invalid_review: open the saved project and use version 1.");
        }

        public static JointBindingReceipt CapturePoint(ISldWorks app, SavedProjectOpening source,
            string document, string configuration, int stamp, string requestId, string componentId,
            CancellationToken token, int version = 1)
        {
            var context = Current(app, source, document, configuration, stamp, token, version);
            return Save(source.ProjectPath, source.ProjectId, source.ProjectSha256, version, "joint.capturePoint",
                (project, workspace, requests) => {
                    var request = Unique(requests, r => r.Id, requestId, "request");
                    var owner = Component(project, componentId);
                    if (VehicleReadiness.SavedRequestOwner(project, request) != owner || owner.MvpRole != request.Role ||
                        owner.Configuration != configuration) throw WrongOwner();
                    var bindings = project.JointWorkspace.Bindings;
                    var old = bindings.Where(b => b.Request == requestId).Take(2).ToArray();
                    if (old.Length > 1)
                        throw new InvalidOperationException("ambiguous_binding: repair duplicate bindings for " + requestId + ".");
                    var prior = old.SingleOrDefault();
                    if (prior != null && prior.ComponentId != owner.Id) throw WrongOwner();
                    if (prior != null) bindings.Remove(prior);
                    var point = new MountAnchors(app, context.Model).Capture(owner, request.Label);
                    MountAnchors.ValidateSavedOwner(owner, point);
                    if (!Finite(point.Position))
                        throw new InvalidOperationException("invalid_position: choose a finite CAD point or midpoint.");
                    if (!string.IsNullOrEmpty(prior?.AnchorId))
                    {
                        var previous = Unique(project.Anchors, a => a.Id, prior.AnchorId, "anchor");
                        if (prior.ComponentId != owner.Id || previous.ComponentId != owner.Id) throw WrongOwner();
                        if (project.ReferencedMountAnchorIds().Contains(previous.Id))
                            throw new InvalidOperationException("shared_datum: release the other uses of this mount before replacing the point.");
                        point.Id = previous.Id;
                        project.Anchors.Remove(previous);
                    }
                    project.Anchors.Add(point);
                    var next = new HardpointBinding {Request=requestId,ComponentId=owner.Id,AnchorId=point.Id,Point="anchor"};
                    bindings.Add(next);
                    project.JointWorkspace.Mode = "authored";
                    context.VerifyContext();
                    return new[] {new JointBindingChange(prior == null ? null : new JointBindingState(prior),
                        new JointBindingState(next), resolvedPoint:point.Position)};
                }, context.VerifyContext);
        }

        public static JointDecisionReceipt Approve(ISldWorks app, SavedProjectOpening source, string document,
            string configuration, int stamp, string jointId, CancellationToken token, int version = 1)
        {
            var context = Current(app, source, document, configuration, stamp, token, version);
            return Decide(source, "joint.approve", context.VerifyContext, (project, receipt) => {
                var workspace = JointWorkspace.ForCurrentAssembly(project);
                var joint = Unique(workspace.Joints, j => j.Id, jointId, "joint");
                bool scanned = joint.Source == "mates" || joint.MateIds.Count != 0;
                if (!Supported(joint) || !(joint.Status == "review" || joint.Status == "approved" ||
                    scanned && joint.Status == "needs_repair"))
                    throw new InvalidOperationException("invalid_joint: resolve the conflicting, unsupported or positioning-only joint before approving.");
                ReviewOwners(project, workspace, joint, document, configuration, stamp, scanned, approving:true);
                if (joint.HasLimits)
                {
                    if (joint.Kind != "prismatic" && joint.Kind != "revolute" ||
                        !(joint.Minimum < joint.Maximum) || double.IsInfinity(joint.Minimum) || double.IsInfinity(joint.Maximum))
                        throw InvalidLimits();
                    receipt.MinimumSI = joint.Minimum;
                    receipt.MaximumSI = joint.Maximum;
                }
                receipt.Kind = joint.Kind;
                receipt.PreviousStatus = joint.Status;
                joint.Status = "approved";
                if (!CanBind(joint))
                    throw new InvalidOperationException("invalid_geometry: review the joint centre and axis before approving.");
                receipt.Status = joint.Status;
                receipt.JointId = joint.Id;
                receipt.Parent = joint.Parent;
                receipt.Child = joint.Child;
                receipt.ParentMember = joint.ParentMember;
                receipt.ChildMember = joint.ChildMember;
                receipt.CenterMetres = joint.Center.ToArray();
                receipt.Axis = joint.Axis?.ToArray();
                receipt.ScanHash = workspace.ScanHash;
                receipt.SourceHash = joint.SourceHash;
                receipt.MateIds = joint.MateIds.ToArray();
            });
        }

        private static InvalidOperationException InvalidLimits() =>
            new InvalidOperationException("invalid_limits: rescan one matching distance limit in metres or angle limit in radians with finite, ordered bounds.");

        private static void ReviewOwners(VehicleProject project, JointWorkspace workspace, JointDefinition joint,
            string document, string configuration, int stamp, bool scanned, bool approving)
        {
            var parent = Component(project, joint.Parent);
            var child = Component(project, joint.Child);
            // joint_authoring.proposals uses the group ID when a mate entity has no member.
            string Member(ComponentDefinition group, string id) => scanned && id == group.Id ? null : id;
            var parentMember = Member(parent, joint.ParentMember);
            var childMember = Member(child, joint.ChildMember);
            if (parent.Configuration != configuration || child.Configuration != configuration ||
                parent == child && (parentMember == null || childMember == null || parentMember == childMember))
                throw WrongOwner();
            DrivelineEdit.RequireMember(project, joint.Id, parent, parentMember);
            DrivelineEdit.RequireMember(project, joint.Id, child, childMember);
            if (scanned)
            {
                if (workspace.ScanStamp != stamp || workspace.ScanConfiguration != configuration ||
                    !ComponentAssignments.SameDocument(workspace.ScanDocument, document) ||
                    string.IsNullOrWhiteSpace(workspace.ScanHash) || string.IsNullOrWhiteSpace(joint.SourceHash) ||
                    joint.MateIds.Count == 0 || joint.MateIds.Distinct().Count() != joint.MateIds.Count)
                    throw new InvalidOperationException("stale_scan: scan native mates again in the active assembly and configuration.");
                bool Parent(NativeMateEntity e) => e.ComponentId == parent.Id && e.MemberId == parentMember;
                bool Child(NativeMateEntity e) => e.ComponentId == child.Id && e.MemberId == childMember;
                bool Limit(NativeMateRecord m) => m.HasLimits || m.Type == "LIMITANGLE" || m.Type == "LIMITDISTANCE";
                int limits = 0;
                foreach (var id in joint.MateIds)
                {
                    var mate = Unique(workspace.Mates, m => m.Id, id, "mate");
                    if (approving && mate.PositioningOnly || mate.Suppressed || !string.IsNullOrEmpty(mate.Issue))
                        throw new InvalidOperationException("inactive_mate: repair and rescan the contributing mates.");
                    foreach (var entity in mate.Entities)
                    {
                        var owner = Component(project, entity.ComponentId);
                        // Match the scanner's occurrence rule even if the group
                        // assignments changed after the last assembly scan.
                        var owners = project.Components.Where(c => c.Selections.Any(s =>
                            s.ComponentReference == entity.ComponentReference ||
                            s.Kind == "component" && s.Reference == entity.ComponentReference)).Take(2).ToArray();
                        if (string.IsNullOrEmpty(entity.ComponentReference) || owners.Length != 1 || owners[0] != owner)
                            throw WrongOwner();
                        var members = workspace.Members.Where(m => m.ComponentReference == entity.ComponentReference).ToArray();
                        if (members.Length > 1 || members.SingleOrDefault()?.Id != entity.MemberId ||
                            members.Length == 1 && (string.IsNullOrWhiteSpace(entity.MemberId) || members[0].ComponentId != owner.Id))
                            throw WrongOwner();
                    }
                    if (!mate.Entities.Any(Parent) || !mate.Entities.Any(Child) ||
                        mate.Entities.Any(e => !Parent(e) && !Child(e))) throw WrongOwner();
                    if (approving && Limit(mate))
                    {
                        ++limits;
                        if (!mate.HasLimits || !joint.HasLimits ||
                            !(joint.Kind == "prismatic" && mate.Type == "LIMITDISTANCE" ||
                              joint.Kind == "revolute" && mate.Type == "LIMITANGLE") ||
                            mate.Minimum != joint.Minimum || mate.Maximum != joint.Maximum)
                            throw InvalidLimits();
                    }
                }
                // The worker groups every active constraint on the same pair of moving owners.
                if (approving && (limits != (joint.HasLimits ? 1 : 0) ||
                    workspace.Mates.Any(m => !m.Suppressed && !m.PositioningOnly && !joint.MateIds.Contains(m.Id) &&
                        Limit(m) && m.Entities.Any(Parent) && m.Entities.Any(Child))))
                    throw InvalidLimits();
            }
        }

        internal static bool IsRackSetting(string key) =>
            key == RackMotionSettings.HalfTravelParameter || key == RackMotionSettings.SpeedParameter;

        public static JointDecisionReceipt SetParameters(SavedProjectOpening review,
            IDictionary<string,double> values, CancellationToken token, int version = 1)
        {
            RequireReview(review, version);
            if (values == null)
                throw new ArgumentException("missing_parameters: supply the complete set of non-rack parameters in SI units.");
            return Decide(review, "joint.setParameters", token.ThrowIfCancellationRequested, (project, receipt) => {
                var parameters = project.JointWorkspace.Parameters.Where(p => IsRackSetting(p.Key))
                    .ToDictionary(p => p.Key, p => p.Value);
                foreach (var value in values)
                {
                    if (string.IsNullOrWhiteSpace(value.Key) || value.Key.Trim() != value.Key ||
                        double.IsNaN(value.Value) || double.IsInfinity(value.Value))
                        throw new ArgumentException("invalid_parameter: supply a trimmed key and a finite SI value.");
                    if (IsRackSetting(value.Key))
                        throw new ArgumentException("rack_parameter: set rack travel and speed in Suspension Setup.");
                    parameters.Add(value.Key, value.Value);
                }
                project.JointWorkspace.Parameters = parameters;
                receipt.ParametersSI = new System.Collections.ObjectModel.ReadOnlyDictionary<string,double>(parameters);
            });
        }

        private static JointDecisionReceipt Decide(SavedProjectOpening source, string operation, Action verify,
            Action<VehicleProject,JointDecisionReceipt> apply)
        {
            verify();
            return VehicleProject.WithProjectLock(source.ProjectPath, () => {
                var project = SavedProjectOpening.Open(source.ProjectPath, source.ProjectId, source.ProjectSha256,
                    requiredDocument:source.SourceDocument, expectedNamespace:source.VehicleNamespace).Project;
                var result = new JointDecisionReceipt {
                    Operation=operation,ProjectId=source.ProjectId,VehicleNamespace=source.VehicleNamespace,
                    InputProjectSha256=source.ProjectSha256
                };
                apply(project, result);
                var files = new SavedFileBatch(
                    () => new InvalidDataException("stale_project: reopen the project and review the current joint settings."),
                    "joint_recovery_required");
                project.PlanSave(files);
                verify();
                result.CleanupPending = files.Commit(() => {
                    verify();
                    result.SavedProject = VehicleProject.Load(project.FilePath);
                    if (result.SavedProject.Identity.Id != result.ProjectId ||
                        result.SavedProject.Identity.Namespace != result.VehicleNamespace)
                        throw new InvalidDataException("wrong_identity: reopen the saved project and review the joint settings.");
                    result.SavedProjectSha256 = result.SavedProject.OpenedRevision;
                });
                return result;
            });
        }
    }

    public sealed class JointSelectionReceipt
    {
        internal JointSelectionReceipt() { }
        public int Version => 1;
        public string Operation => "joint.show";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int Stamp { get; internal set; }
        public string Entry { get; internal set; }
        public string ComponentId { get; internal set; }
        public string JointId { get; internal set; }
        public string AnchorId { get; internal set; }
        public string[] MateIds { get; internal set; }
        public int SelectedCount { get; internal set; }
        public double[] CenterMetres { get; internal set; }
        public AssignmentInspectionReceipt Assignment { get; internal set; }
    }

    public static partial class JointBindings
    {
        public static JointSelectionReceipt Show(ISldWorks app, SavedProjectOpening source, string document,
            string configuration, int stamp, string entry, CancellationToken token, int version = 1)
        {
            var context = Current(app, source, document, configuration, stamp, token, version);
            var project = context.Project;
            var workspace = JointWorkspace.ForCurrentAssembly(project);
            var panel = entry?.StartsWith("panel:", StringComparison.Ordinal) == true;
            var bindings = workspace.Bindings.Where(b => b.Request == entry).ToArray();
            var joints = workspace.Joints.Where(j => j.Id == entry).ToArray();
            if (string.IsNullOrWhiteSpace(entry) || (panel ? 1 : 0) + bindings.Length + joints.Length != 1)
                throw new InvalidOperationException("invalid_entry: select a single bound request, joint or panel group.");
            var binding = bindings.SingleOrDefault();
            var joint = string.IsNullOrEmpty(binding?.JointId) ? joints.SingleOrDefault() :
                Unique(workspace.Joints, j => j.Id, binding.JointId, "joint");
            var owner = Component(project, panel ? entry.Substring(6) : binding?.ComponentId ?? joint.Child);
            if (owner.Configuration != configuration) throw WrongOwner();
            if (binding != null)
            {
                var request = Unique(MvpCatalog.Load().JointRequests(project), r => r.Id, entry, "request");
                if (VehicleReadiness.SavedRequestOwner(project, request) != owner ||
                    !string.IsNullOrEmpty(binding.MirrorRequest) ||
                    joint != null && joint.Parent != owner.Id && joint.Child != owner.Id) throw WrongOwner();
            }
            if (joint != null) ReviewOwners(project, workspace, joint, document, configuration, stamp,
                joint.Source == "mates" || joint.MateIds.Count != 0, approving:false);
            var receipt = new JointSelectionReceipt {
                ProjectId=project.Identity.Id, InputProjectSha256=source.ProjectSha256, Document=document,
                Configuration=configuration, Stamp=stamp, Entry=entry, ComponentId=owner.Id,
                JointId=joint?.Id, MateIds=joint?.MateIds.ToArray() ?? Array.Empty<string>()
            };
            var model = context.Model;
            var previous = new SelectionSnapshot(model);
            try
            {
                var refs = new Dictionary<string,string>();
                if (!string.IsNullOrEmpty(binding?.AnchorId))
                {
                    var anchor = Unique(project.Anchors, a => a.Id, binding.AnchorId, "anchor");
                    MountAnchors.ValidateSavedOwner(owner, anchor);
                    if (string.IsNullOrEmpty(anchor.GeneratedSource))
                    {
                        new MountAnchors(app, model).Update(anchor);
                        MountAnchors.ValidateSavedOwner(owner, anchor);
                        receipt.AnchorId = anchor.Id;
                        receipt.CenterMetres = anchor.Position;
                        foreach (var reference in anchor.References) refs[reference] = anchor.ComponentReference;
                    }
                }
                if (refs.Count == 0 && receipt.MateIds.Length != 0)
                {
                    foreach (var mate in workspace.Mates.Where(m => receipt.MateIds.Contains(m.Id)))
                        foreach (var entity in mate.Entities)
                        {
                            if (string.IsNullOrEmpty(entity.RootReference) ||
                                refs.TryGetValue(entity.RootReference, out var existing) && existing != entity.SelectionComponentReference)
                                throw new InvalidOperationException("missing_geometry: rescan the joint references in the active assembly.");
                            refs[entity.RootReference] = entity.SelectionComponentReference;
                        }
                    if (Finite(joint.Center)) receipt.CenterMetres = joint.Center;
                }
                context.VerifyContext();
                context.VerifyPin();
                if (refs.Count == 0)
                {
                    receipt.Assignment = ComponentAssignmentApi.Show(app, source.ProjectPath, source.ProjectSha256,
                        document, configuration, owner.Id, "physical", true, token);
                    receipt.SelectedCount = ((SelectionMgr)model.SelectionManager).GetSelectedObjectCount2(-1);
                    return receipt;
                }
                var geometry = refs.Keys.Select(reference => {
                    var value = model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference), out int state);
                    if (value == null || state != 0)
                        throw new InvalidOperationException("missing_geometry: rescan the mates or recapture the CAD point.");
                    return value;
                }).ToArray();
                var manager = (SelectionMgr)model.SelectionManager;
                model.ClearSelection2(true);
                foreach (var item in geometry)
                    if (!manager.AddSelectionListObject(item, manager.CreateSelectData()))
                        throw SelectionFailed();
                if (manager.GetSelectedObjectCount2(-1) != geometry.Length) throw SelectionFailed();
                var remaining = new Dictionary<string,string>(refs);
                for (var index = 1; index <= geometry.Length; ++index)
                {
                    var item = manager.GetSelectedObject6(index, -1);
                    var key = model.Extension.GetPersistReference3(item) as byte[];
                    if (key == null || !remaining.TryGetValue(Convert.ToBase64String(key), out var occurrence))
                        throw SelectionFailed();
                    remaining.Remove(Convert.ToBase64String(key));
                    var component = manager.GetSelectedObjectsComponent4(index, -1);
                    var actual = component == null ? null : model.Extension.GetPersistReference3(component) as byte[];
                    if (component != null && (actual == null || actual.Length == 0) ||
                        (actual == null ? null : Convert.ToBase64String(actual)) != occurrence) throw WrongOwner();
                }
                context.VerifyContext();
                context.VerifyPin();
                model.ViewZoomToSelection();
                model.GraphicsRedraw2();
                receipt.SelectedCount = geometry.Length;
                return receipt;
            }
            catch (FormatException error)
            {
                previous.Dispose();
                throw new InvalidOperationException("missing_geometry: repair the saved reference and rescan.", error);
            }
            catch { previous.Dispose(); throw; }
        }

        private static InvalidOperationException SelectionFailed() =>
            new InvalidOperationException("selection_failed: verify the visible entities and repeat Highlight CAD.");
    }
}
