using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;

namespace BeamNG.Cad.Preparation
{
    public sealed class JointBindingState
    {
        internal JointBindingState(HardpointBinding binding)
        {
            TargetId = binding.Request;
            ComponentId = binding.ComponentId;
            JointId = binding.JointId;
            AnchorId = binding.AnchorId;
            MirrorRequest = binding.MirrorRequest;
            Point = binding.Point;
            Status = binding.Status;
        }

        internal JointBindingState(DriveEndpoint endpoint)
        {
            TargetId = endpoint.Id;
            ComponentId = endpoint.Component;
            MemberId = endpoint.Member;
            JointId = endpoint.Joint;
            AnchorId = endpoint.Anchor;
            AxisAnchorId = endpoint.AxisAnchor;
            Point = JointId != null ? "center" : AnchorId != null ? "anchor" : endpoint.Position != null ? "explicit" : null;
        }

        public string TargetId { get; }
        public string ComponentId { get; }
        public string MemberId { get; }
        public string JointId { get; }
        public string AnchorId { get; }
        public string AxisAnchorId { get; }
        public string MirrorRequest { get; }
        public string Point { get; }
        public string Status { get; }
    }

    public sealed class JointBindingChange
    {
        internal JointBindingChange(JointBindingState before, JointBindingState after, JointDefinition joint = null,
            double[] resolvedPoint = null, double[] effectiveAxis = null)
        {
            Previous = before;
            Current = after;
            JointCenterMetres = joint?.Center?.ToArray();
            JointAxis = joint?.Axis?.ToArray();
            JointSourceHash = joint?.SourceHash;
            ResolvedPointMetres = resolvedPoint?.ToArray();
            EffectiveEndpointAxis = effectiveAxis?.ToArray();
        }

        public JointBindingState Previous { get; }
        public JointBindingState Current { get; }
        public double[] JointCenterMetres { get; }
        public double[] JointAxis { get; }
        public string JointSourceHash { get; }
        public double[] ResolvedPointMetres { get; }
        public double[] EffectiveEndpointAxis { get; }
    }

    public sealed class JointBindingReceipt
    {
        public int Version => 1;
        public string Operation { get; internal set; }
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string CatalogSha256 { get; internal set; }
        public string Mode { get; internal set; }
        public JointBindingChange[] Changes { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        internal VehicleProject SavedProject { get; set; }
    }

    public static partial class JointBindings
    {
        public static JointBindingReceipt Bind(string path, string projectId, string projectSha256,
            string requestId, string componentId, string jointId, string point, string referenceId = null, int version = 1)
            => Save(path, projectId, projectSha256, version, "joint.bindReviewed", (project, workspace, requests) =>
            {
                var request = Unique(requests, r => r.Id, requestId, "request");
                var owner = Component(project, componentId);
                var exact = VehicleReadiness.SavedRequestOwner(project, request);
                if (exact != owner || owner.MvpRole != request.Role)
                    throw WrongOwner();
                var joint = Reviewed(workspace, owner, jointId);
                var matches = project.JointWorkspace.Bindings.Where(b => b.Request == requestId).ToArray();
                if (matches.Length > 1)
                    throw new InvalidOperationException("ambiguous_binding: repair duplicate bindings for " + requestId + ".");
                var prior = matches.SingleOrDefault();
                var next = new HardpointBinding { Request=requestId, ComponentId=owner.Id, JointId=jointId, Point=point };
                var resolved = joint.Center;
                if (point == "anchor" || point == "mirror")
                {
                    if (string.IsNullOrWhiteSpace(referenceId) || prior?.ComponentId != owner.Id ||
                        prior.Status != "resolved" || !string.IsNullOrEmpty(prior.GeneratedSource))
                        throw Unresolved();
                    if (point == "anchor")
                    {
                        if (prior.AnchorId != referenceId || !string.IsNullOrEmpty(prior.MirrorRequest))
                            throw Unresolved();
                        resolved = RequirePoint(project, owner, referenceId).Position;
                        next.AnchorId = referenceId;
                    }
                    else
                    {
                        if (prior.MirrorRequest != referenceId || !string.IsNullOrEmpty(prior.AnchorId) ||
                            MirrorSource(project, workspace, requests, request)?.Id != referenceId)
                            throw Unresolved();
                        var source = Unique(workspace.Bindings, b => b.Request, referenceId, "binding");
                        var original = RequirePoint(project, Component(project, source.ComponentId), source.AnchorId).Position;
                        resolved = new[] { -original[0], original[1], original[2] };
                        next.MirrorRequest = referenceId;
                    }
                }
                else if (point != "center" || referenceId != null)
                    throw new ArgumentException("invalid_point: choose center without a reference, or keep the existing anchor or mirror.");
                if (point != "center") RequireGeometry(joint, resolved);
                if (point != "anchor" && workspace.Bindings.Any(b => b.MirrorRequest == requestId))
                    throw new InvalidOperationException("mirror_source: keep the captured point or remove its dependent mirrors before rebinding.");
                if (!VehicleReadiness.BindingReviewed(project, workspace, requests, next)) throw Unresolved();
                if (prior != null) project.JointWorkspace.Bindings.Remove(prior);
                project.JointWorkspace.Bindings.Add(next);
                project.JointWorkspace.Mode = "authored";
                return new[] { new JointBindingChange(prior == null ? null : new JointBindingState(prior),
                    new JointBindingState(next), joint, resolved) };
            });

        public static JointBindingReceipt BindEndpoint(string path, string projectId, string projectSha256,
            string endpointId, string componentId, string jointId, int version = 1)
            => Save(path, projectId, projectSha256, version, "driveline.bindJoint", (project, workspace, requests) =>
            {
                var graph = project.Driveline ?? throw new InvalidOperationException("missing_graph: apply the graph first.");
                var endpoint = Unique(graph.Endpoints, e => e.Id, endpointId, "endpoint");
                var owner = Component(project, componentId);
                if (endpoint.Component != owner.Id || ComponentAssignments.State(project, owner, false) != "saved")
                    throw WrongOwner();
                var joint = Reviewed(workspace, owner, jointId);
                if (!graph.CompatiblePortJoints(project, endpoint).Contains(joint) ||
                    graph.Version >= Driveline.FixedAxisVersion && graph.UsesSuspensionDatum(endpoint.Id))
                    throw new InvalidOperationException("incompatible_joint: review the endpoint's physical owner, moving member and required axis.");
                DrivelineEdit.RequireMember(project, endpoint.Id, owner, endpoint.Member);
                if (endpoint.Member != null)
                {
                    var member = Unique(workspace.Members, m => m.Id, endpoint.Member, "member");
                    if (member.ComponentId != componentId ||
                        !(joint.Parent == componentId && joint.ParentMember == member.Id ||
                          joint.Child == componentId && joint.ChildMember == member.Id)) throw WrongOwner();
                }
                MountAnchor Datum(string id)
                {
                    var anchor = RequirePoint(project, owner, id);
                    DrivelineEdit.RequireDatumOwner(project, endpoint.Id, owner, endpoint.Member, anchor, false);
                    return anchor;
                }
                if (endpoint.Anchor != null) Datum(endpoint.Anchor);
                // driveline.resolve uses the separate point in preference to the joint axis.
                var axis = endpoint.AxisAnchor == null ? joint.Axis : Delta(Datum(endpoint.AxisAnchor).Position, joint.Center);
                if (axis != null || graph.Version == 1)
                {
                    if (!UsableAxis(axis, 1e-8))
                        throw new InvalidOperationException("invalid_axis: choose a point distinct from the new joint centre or repair the axis.");
                    axis = Unit(axis);
                }
                var before = new JointBindingState(endpoint);
                endpoint.Joint = joint.Id;
                return new[] { new JointBindingChange(before, new JointBindingState(endpoint), joint, joint.Center, axis) };
            });

        public static JointBindingReceipt Mirror(string path, string projectId, string projectSha256,
            string action, string targetRequest = null, int version = 1)
            => Save(path, projectId, projectSha256, version, "joint.mirrorPoints", (project, workspace, requests) =>
            {
                var single = action == "add" || action == "remove";
                if ((!single && action != "leftToRight" && action != "rightToLeft") ||
                    (single ? string.IsNullOrWhiteSpace(targetRequest) : targetRequest != null))
                    throw new ArgumentException("invalid_mirror: give one target for add or remove, or choose leftToRight or rightToLeft.");
                if (single) Unique(requests, r => r.Id, targetRequest, "request");
                var bindings = project.JointWorkspace.Bindings;
                if (action == "remove")
                {
                    var prior = Unique(bindings, b => b.Request, targetRequest, "binding");
                    if (string.IsNullOrEmpty(prior.MirrorRequest) || !string.IsNullOrEmpty(prior.AnchorId))
                        throw new InvalidOperationException("not_mirrored: select a linked mirror point.");
                    bindings.Remove(prior);
                    return new[] { new JointBindingChange(new JointBindingState(prior), null) };
                }
                var additions = new List<HardpointBinding>();
                foreach (var target in requests.Where(r => !single || r.Id == targetRequest))
                {
                    if (bindings.Any(b => b.Request == target.Id)) continue;
                    if (!single && (target.Role == null || target.Role.Length < 2 ||
                        target.Role[1] != (action == "leftToRight" ? 'r' : 'l'))) continue;
                    var source = MirrorSource(project, workspace, requests, target);
                    if (source == null) continue;
                    var targetOwner = VehicleReadiness.SavedRequestOwner(project, target);
                    Component(project, targetOwner.Id);
                    additions.Add(new HardpointBinding { Request=target.Id, ComponentId=targetOwner.Id,
                        Point="mirror", MirrorRequest=source.Id });
                }
                if (additions.Count == 0)
                    throw new InvalidOperationException("missing_opposite: capture the opposite CAD point and leave the destination empty.");
                if (additions.Select(a => a.Request).Distinct().Count() != additions.Count)
                    throw new InvalidOperationException("ambiguous_request: repair duplicate hardpoint requests before mirroring.");
                bindings.AddRange(additions);
                project.JointWorkspace.Mode = "authored";
                return additions.Select(a => new JointBindingChange(null, new JointBindingState(a))).ToArray();
            });

        private static JointRequest MirrorSource(VehicleProject project, JointWorkspace workspace,
            IReadOnlyList<JointRequest> requests, JointRequest target)
        {
            var source = VehicleReadiness.MirrorSource(project, workspace, requests, target);
            if (source == null) return null;
            var binding = Unique(workspace.Bindings, b => b.Request, source.Id, "binding");
            var owner = Component(project, binding.ComponentId);
            var anchor = RequirePoint(project, owner, binding.AnchorId);
            if (!string.IsNullOrWhiteSpace(binding.JointId))
            {
                if (binding.Point != "anchor") throw Unresolved();
                RequireGeometry(Reviewed(workspace, owner, binding.JointId), anchor.Position);
            }
            return source;
        }

        private static MountAnchor RequirePoint(VehicleProject project, ComponentDefinition owner, string id)
        {
            var point = Unique(project.Anchors, a => a.Id, id, "point");
            if (point.ComponentId != owner.Id || point.Status != "resolved" || !Finite(point.Position) ||
                !string.IsNullOrEmpty(point.GeneratedSource)) throw Unresolved();
            MountAnchors.ValidateSavedOwner(owner, point);
            return point;
        }

        private static bool Axial(JointDefinition joint) =>
            joint.Kind == "revolute" || joint.Kind == "prismatic" || joint.Kind == "cylindrical";
        private static double[] Delta(double[] point, double[] origin) =>
            new[] { point[0]-origin[0], point[1]-origin[1], point[2]-origin[2] };
        private static double Length(double[] vector) => Math.Sqrt(vector.Sum(v => v*v));
        private static bool UsableAxis(double[] axis, double minimum) =>
            Finite(axis) && Length(axis) >= minimum && !double.IsInfinity(Length(axis));
        private static double[] Unit(double[] vector)
        {
            var length = Length(vector);
            return vector.Select(v => v/length).ToArray();
        }

        // Match joint_authoring._binding_point in assembly metres after reflection.
        private static void RequireGeometry(JointDefinition joint, double[] position)
        {
            var delta = Delta(position, joint.Center);
            if (Axial(joint))
            {
                var axis = Unit(joint.Axis);
                delta = new[] { delta[1]*axis[2]-delta[2]*axis[1], delta[2]*axis[0]-delta[0]*axis[2],
                    delta[0]*axis[1]-delta[1]*axis[0] };
            }
            else if (joint.Kind != "spherical")
                throw new InvalidOperationException("invalid_point: use the centre of a rigid joint or select a spherical or axial joint.");
            if (!Finite(delta) || Length(delta) > 1e-4)
                throw new InvalidOperationException("off_joint: recapture the point within 0.0001 m of the reviewed centre or axis.");
        }

        private static bool Finite(double[] values)
            => values?.Length == 3 && values.All(v => !double.IsNaN(v) && !double.IsInfinity(v));

        private static InvalidOperationException Unresolved() =>
            new InvalidOperationException("unresolved_point: recapture the saved point or review its opposite before keeping it.");
        private static InvalidOperationException WrongOwner() =>
            new InvalidOperationException("wrong_owner: select the physical group that owns this request and joint.");

        private static ComponentDefinition Component(VehicleProject project, string id)
        {
            var component = Unique(project.Components, c => c.Id, id, "component");
            if (component.Representation == "visual_only") throw WrongOwner();
            var source = ComponentAssignments.Source(component, false);
            if (!string.IsNullOrEmpty(source) && !ComponentAssignments.SameDocument(source, project.SourceDocument))
                throw WrongOwner();
            return component;
        }

        internal static bool CanBind(JointDefinition joint) =>
            Supported(joint) && joint.Status == "approved" && Finite(joint.Center) &&
            (!Axial(joint) || UsableAxis(joint.Axis, 1e-10));

        internal static bool Supported(JointDefinition joint) =>
            new[] { "spherical", "revolute", "prismatic", "cylindrical", "rigid" }.Contains(joint.Kind) &&
            string.IsNullOrEmpty(joint.Issue);

        private static JointDefinition Reviewed(JointWorkspace workspace, ComponentDefinition owner, string id)
        {
            var joint = Unique(workspace.Joints, j => j.Id, id, "joint");
            if (joint.Parent != owner.Id && joint.Child != owner.Id) throw WrongOwner();
            if (!CanBind(joint))
                throw new InvalidOperationException("unreviewed_joint: review a supported joint with a finite centre, usable axial direction where required and no open issue.");
            return joint;
        }

        private static T Unique<T>(IEnumerable<T> values, Func<T,string> key, string id, string kind)
        {
            var matches = values.Where(item => key(item) == id).Take(2).ToArray();
            if (string.IsNullOrWhiteSpace(id) || matches.Length != 1)
                throw new InvalidOperationException("invalid_" + kind + ": select one saved " + kind + " by its unique ID.");
            return matches[0];
        }

        private static JointBindingReceipt Save(string path, string projectId, string pin, int version, string operation,
            Func<VehicleProject, JointWorkspace, IReadOnlyList<JointRequest>, JointBindingChange[]> edit, Action verify = null)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: supply version 1.");
            if (string.IsNullOrWhiteSpace(path) || !File.Exists(path))
                throw new ArgumentException("missing_project: specify an existing saved project.");
            InvalidDataException Stale() => new InvalidDataException("stale_project: reload the project and review the binding again.");
            return VehicleProject.WithProjectLock(path, () => {
                var files = new SavedFileBatch(Stale, "joint_binding_recovery_required");
                var receipt = new JointBindingReceipt { Operation=operation, ProjectId=projectId, InputProjectSha256=pin };
                using (var input = File.OpenRead(path))
                {
                    if (ModPackage.Hash(input) != pin) throw Stale();
                    var project = VehicleProject.Load(path);
                    if (string.IsNullOrWhiteSpace(projectId) || project.Identity.Id != projectId)
                        throw new InvalidOperationException("wrong_identity: select the project that owns this joint.");
                    receipt.VehicleNamespace = project.Identity.Namespace;
                    var catalog = MvpCatalog.Load();
                    receipt.CatalogSha256 = catalog.SourceSha256;
                    var workspace = JointWorkspace.ForCurrentAssembly(project);
                    receipt.Changes = edit(project, workspace, catalog.JointRequests(project));
                    receipt.Mode = project.JointWorkspace.Mode;
                    project.PlanSave(files);
                }
                verify?.Invoke();
                receipt.CleanupPending = files.Commit(() => {
                    verify?.Invoke();
                    var saved = VehicleProject.Load(path);
                    if (saved.Identity.Id != projectId || saved.Identity.Namespace != receipt.VehicleNamespace ||
                        saved.JointWorkspace.Mode != receipt.Mode) throw Stale();
                    receipt.SavedProject = saved;
                    receipt.SavedProjectSha256 = saved.OpenedRevision;
                });
                return receipt;
            });
        }
    }
}
