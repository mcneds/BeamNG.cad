using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class DrivelineDatumReceipt
    {
        internal DrivelineDatumReceipt() { }
        public int Version => 1;
        public string Operation { get; internal set; }
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string GraphSha256 { get; internal set; }
        public string RecordId { get; internal set; }
        public string ComponentId { get; internal set; }
        public string MemberId { get; internal set; }
        public string Action { get; internal set; }
        public string[] AnchorIds { get; internal set; }
        public string[] RemovedAnchorIds { get; internal set; }
        public double[][] PositionsMetres { get; internal set; }
        public double[] Direction { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        internal VehicleProject SavedProject;
    }

    internal sealed class DrivelineCadEdit
    {
        internal readonly PinnedCadProject Context;
        internal readonly ComponentDefinition Owner;
        internal readonly DrivelineDatumReceipt Receipt;
        internal VehicleProject Project => Context.Project;
        internal Driveline Graph => Project.Driveline;

        internal DrivelineCadEdit(ISldWorks app, string path, string projectId, string revision, string document,
            string configuration, int stamp, string recordId, string componentId, bool shaft, CancellationToken token, int version)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: use driveline datum version 1.");
            if (new[] {path, projectId, revision, document, configuration, recordId, componentId}.Any(string.IsNullOrWhiteSpace))
                throw new ArgumentException("missing_owner: specify the saved project and revision, assembly, configuration, record and physical group.");
            Context = new PinnedCadProject(app, path, revision, document, configuration, token);
            if (Project.Identity.Id != projectId || Project.OpenedRevision != revision)
                throw new InvalidOperationException("wrong_project: inspect the saved project again.");
            if (Context.Model.GetUpdateStamp() != stamp)
                throw new InvalidOperationException("stale_document: review the current CAD model and select the datum again.");
            if (Graph == null || Graph.Version < 1 || Graph.Version > Driveline.FixedAxisVersion)
                throw new InvalidOperationException("invalid_graph: apply a supported driveline graph first.");
            Owner = Unique(Project.Components, x=>x.Id, componentId);
            if (Owner.Configuration != configuration || Owner.Representation == "visual_only" ||
                ComponentAssignments.State(Project, Owner, false) != "saved")
                throw new InvalidOperationException("wrong_owner: apply a physical assignment to this group in the current configuration.");
            AssignmentInspection.CheckDocument(Owner, false, document);
            string member;
            if (shaft)
            {
                var part = Unique(Graph.Shafts, x=>x.Id, recordId);
                if (part.Component != Owner.Id || (Graph.Version >= Driveline.FixedAxisVersion && Owner.MvpRole != Driveline.ShaftRole))
                    throw new InvalidOperationException("wrong_shaft: assign the shaft section to its physical Driveshaft group.");
                if (Graph.Shafts.Any(other => other != part && other.Component == part.Component &&
                    (other.Member == null || part.Member == null || other.Member == part.Member)))
                    throw new InvalidOperationException("ambiguous_shaft: assign each section a distinct physical group or moving member.");
                member = part.Member;
            }
            else
            {
                var port = Unique(Graph.Endpoints, x=>x.Id, recordId);
                if (port.Component != Owner.Id || Graph.Version >= Driveline.FixedAxisVersion && Graph.UsesSuspensionDatum(recordId))
                    throw new InvalidOperationException("wrong_port: choose a port on this group without a suspension-supplied datum.");
                member = port.Member;
            }
            DrivelineEdit.RequireMember(Project, recordId, Owner, member);
            Receipt = new DrivelineDatumReceipt {
                Operation=shaft ? "driveline.measureShaft" : "driveline.editDatum",
                ProjectId=projectId, InputProjectSha256=revision, Document=document, Configuration=configuration,
                UpdateStamp=stamp, RecordId=recordId, ComponentId=Owner.Id, MemberId=member
            };
        }

        internal static T Unique<T>(IEnumerable<T> rows, Func<T,string> key, string id)
        {
            var hits = rows.Where(x=>key(x)==id).Take(2).ToArray();
            if (hits.Length != 1 || string.IsNullOrWhiteSpace(id))
                throw new InvalidOperationException("missing_record: choose a uniquely identified record in the saved graph and project.");
            return hits[0];
        }

        internal void Check()
        {
            Context.VerifyContext();
            Context.VerifyPin();
        }

        internal DrivelineDatumReceipt Publish(string action, MountAnchor[] points, IEnumerable<string> old, double[] direction)
        {
            Check();
            var retained = Project.ReferencedMountAnchorIds();
            var removed = new List<string>();
            foreach (var id in old.Where(x=>x!=null).Distinct())
            {
                if (retained.Contains(id)) continue;
                var point = Unique(Project.Anchors, p=>p.Id, id);
                if (point.ComponentId != Owner.Id)
                    throw new InvalidOperationException("foreign_anchor: repair the reference to another component before replacing it.");
                Project.Anchors.Remove(point);
                removed.Add(id);
            }
            Receipt.Action = action;
            Receipt.AnchorIds = points.Select(p=>p.Id).ToArray();
            Receipt.RemovedAnchorIds = removed.ToArray();
            Receipt.PositionsMetres = points.Select(p=>p.Position.ToArray()).ToArray();
            Receipt.Direction = direction;
            Receipt.GraphSha256 = DrivelineEdit.Digest(Graph);
            return VehicleProject.WithProjectLock(Project.FilePath, () => {
                InvalidDataException Stale() => new InvalidDataException("stale_project: reload and review the saved driveline.");
                var files = new SavedFileBatch(Stale, "datum_recovery_required");
                Check();
                Project.PlanSave(files);
                Check();
                Receipt.CleanupPending = files.Commit(() => {
                    var saved = VehicleProject.Load(Project.FilePath);
                    if (saved.Identity.Id != Receipt.ProjectId || DrivelineEdit.Digest(saved.Driveline) != Receipt.GraphSha256 ||
                        removed.Any(id=>saved.Anchors.Any(p=>p.Id==id))) throw Stale();
                    foreach (var point in points)
                    {
                        var read = Unique(saved.Anchors, p=>p.Id, point.Id);
                        if (read.ComponentId != Owner.Id || !read.Position.SequenceEqual(point.Position) ||
                            !read.References.SequenceEqual(point.References)) throw Stale();
                    }
                    Receipt.SavedProject = saved;
                    Receipt.SavedProjectSha256 = saved.OpenedRevision;
                });
                return Receipt;
            });
        }
    }

    public static class DrivelineDatums
    {
        public static DrivelineDatumReceipt Apply(ISldWorks app, string path, string projectId, string projectSha256,
            string document, string configuration, int updateStamp, string endpointId, string componentId,
            string action, CancellationToken token, int version = 1)
        {
            var edit = new DrivelineCadEdit(app, path, projectId, projectSha256, document, configuration,
                updateStamp, endpointId, componentId, false, token, version);
            var graph = edit.Graph;
            var endpoint = graph.Endpoints.Single(e=>e.Id==endpointId);
            var project = edit.Project;
            var oldAxis = endpoint.AxisAnchor;
            if (action == "clearAxis")
            {
                if (graph.Version == 1 || graph.DatumRequirements().TryGetValue(endpointId, out var required) && required == 2)
                    throw new InvalidOperationException("required_axis: capture a replacement point for the required axis.");
                endpoint.AxisAnchor = null;
                endpoint.Axis = null;
                return edit.Publish(action, Array.Empty<MountAnchor>(), new[]{oldAxis}, null);
            }
            var axis = action == "axis";
            if (!axis && action != "centre" && action != "midpoint")
                throw new ArgumentException("invalid_action: choose centre, midpoint, axis or clearAxis.");
            var count = ((SelectionMgr)edit.Context.Model.SelectionManager).GetSelectedObjectCount2(-1);
            var picker = new MountAnchors(app, edit.Context.Model);
            var point = Read(project, configuration, endpoint, picker, action == "midpoint" ? 2 : 1, count, axis, out var direction);
            var previous = axis ? endpoint.AxisAnchor : endpoint.Anchor;
            project.Anchors.Add(point);
            // Snapshots are only meaningful in the absence of native references.
            endpoint.Position = endpoint.Axis = null;
            if (axis) endpoint.AxisAnchor = point.Id;
            else { endpoint.Anchor = point.Id; endpoint.Joint = null; }
            return edit.Publish(action, new[]{point}, new[]{previous}, direction);
        }

        internal static MountAnchor Read(VehicleProject project, string configuration, DriveEndpoint endpoint,
            MountAnchors picker, int expected, int count, bool axis, out double[] direction)
        {
            direction = null;
            if (count != expected)
                throw new InvalidOperationException("wrong_selection: " +
                    (expected == 1 ? "Select one CAD point or circular edge for " : "Select two CAD points on the same occurrence for the midpoint of ") +
                    endpoint.Name + (axis ? " axis point." : " centre."));
            var owner = DrivelineCadEdit.Unique(project.Components, c=>c.Id, endpoint.Component);
            if (owner.Configuration != configuration)
                throw new InvalidOperationException("wrong_configuration: activate the configuration assigned to "+owner.Name+".");
            DrivelineEdit.RequireMember(project, endpoint.Id, owner, endpoint.Member);
            var captured = picker.Capture(owner, endpoint.Name + (axis ? " axis point" : " centre"));
            void Check(MountAnchor point)
            {
                if (point.Status != "resolved" || !Finite(point.Position))
                    throw new InvalidOperationException("unresolved_point: repair or recapture the CAD point.");
                MountAnchors.ValidateSavedOwner(owner, point);
                DrivelineEdit.RequireDatumOwner(project, endpoint.Id, owner, endpoint.Member, point, false);
            }
            Check(captured);
            double[] Point(string id)
            {
                if (string.IsNullOrEmpty(id))
                    throw new InvalidOperationException("missing_centre: capture the port centre or bind an approved joint before capturing the axis.");
                var point = DrivelineCadEdit.Unique(project.Anchors, p=>p.Id, id);
                Check(point);
                var resolved = point.CopyForResolution();
                try
                {
                    picker.Update(resolved);
                    Check(resolved);
                }
                catch (Exception error) when (error is InvalidOperationException || error is FormatException ||
                    error is System.Runtime.InteropServices.COMException)
                {
                    throw new InvalidOperationException("unresolved_point: repair or recapture the retained port point. " + error.Message, error);
                }
                if (!point.Position.SequenceEqual(resolved.Position))
                    throw new InvalidOperationException("stale_point: the retained port point moved. Recapture it before editing the other point.");
                return resolved.Position;
            }
            if (axis)
            {
                double[] centre;
                if (endpoint.Joint != null)
                {
                    var joint = DrivelineCadEdit.Unique(project.JointWorkspace.Joints, j=>j.Id, endpoint.Joint);
                    if (!JointBindings.CanBind(joint) || !project.Driveline.CompatiblePortJoints(project, endpoint).Contains(joint) ||
                        (endpoint.Member != null && !(joint.Parent == owner.Id && joint.ParentMember == endpoint.Member ||
                            joint.Child == owner.Id && joint.ChildMember == endpoint.Member)))
                        throw new InvalidOperationException("invalid_joint: review the joint and the port's moving member.");
                    centre = joint.Center;
                }
                else centre = Point(endpoint.Anchor);
                direction = Unit(centre, captured.Position);
            }
            else if (endpoint.AxisAnchor != null)
                direction = Unit(captured.Position, Point(endpoint.AxisAnchor));
            return captured;
        }

        private static bool Finite(double[] p) =>
            p?.Length == 3 && p.All(v=>!double.IsNaN(v) && !double.IsInfinity(v));

        private static double[] Unit(double[] centre, double[] point)
        {
            if (Finite(centre) && Finite(point))
            {
                var delta = point.Zip(centre, (p,c)=>p-c).ToArray();
                var length = Math.Sqrt(delta.Sum(x=>x*x));
                if (length >= 1e-8 && !double.IsInfinity(length)) return delta.Select(x=>x/length).ToArray();
            }
            throw new InvalidOperationException("invalid_axis: select an axis point distinct from the port centre.");
        }
    }

    public sealed class ShaftMeasurementEdit
    {
        private readonly DrivelineCadEdit edit;
        private readonly DriveShaft shaft;
        private readonly MountAnchors resolver;
        private readonly MountAnchor[] points = new MountAnchor[3];
        private static readonly string[] Steps = {"axis", "input", "output"};
        private bool closed;
        public int Version => 1;
        public string Operation => "driveline.measureShaft";
        public string ShaftId => shaft.Id;
        public string ComponentId => edit.Owner.Id;
        public string InputEndpoint { get; }
        public string OutputEndpoint { get; }
        public string Next => closed ? "closed" : Steps.ElementAtOrDefault(points.Count(p=>p!=null)) ?? "commit";
        public double[][] PositionsMetres => points.Where(p=>p!=null).Select(p=>p.Position.ToArray()).ToArray();
        public string ProjectPath => edit.Project.FilePath;
        public string ProjectId => edit.Receipt.ProjectId;
        public string VehicleNamespace => edit.Project.Identity.Namespace;
        public string InputProjectSha256 => edit.Receipt.InputProjectSha256;
        internal MountAnchor[] Picks => points.ToArray();

        public static ShaftMeasurementEdit Begin(ISldWorks app, string path, string projectId, string projectSha256,
            string document, string configuration, int updateStamp, string shaftId, string componentId,
            CancellationToken token, int version = 1)
        {
            var edit = new DrivelineCadEdit(app, path, projectId, projectSha256, document, configuration, updateStamp,
                shaftId, componentId, true, token, version);
            return new ShaftMeasurementEdit(app, edit);
        }

        private ShaftMeasurementEdit(ISldWorks app, DrivelineCadEdit edit)
        {
            this.edit = edit;
            shaft = edit.Graph.Shafts.Single(s=>s.Id==edit.Receipt.RecordId);
            var ends = DrivelineEditing.ShaftEnds(edit.Graph, shaft);
            if (ends.input == null || ends.output == null || ends.input == ends.output)
                throw new InvalidOperationException("invalid_route: apply a shaft route with distinct torque input and output ports.");
            InputEndpoint = ends.input;
            OutputEndpoint = ends.output;
            DrivelineCadEdit.Unique(edit.Graph.Endpoints, e=>e.Id, InputEndpoint);
            DrivelineCadEdit.Unique(edit.Graph.Endpoints, e=>e.Id, OutputEndpoint);
            resolver = new MountAnchors(app, edit.Context.Model);
            edit.Check();
        }

        private void RequirePoint(MountAnchor point)
        {
            MountAnchors.ValidateSavedOwner(edit.Owner, point);
            DrivelineEdit.RequireDatumOwner(edit.Project, shaft.Id, edit.Owner, shaft.Member, point, true);
            if (point.CircleAxis?.Length != 3)
                throw new InvalidOperationException("invalid_normal: choose measurable cylindrical and circular geometry.");
        }

        private void Check(string step)
        {
            if (closed) throw new InvalidOperationException("expired_measurement: begin another measurement.");
            if (step != Next)
                throw new InvalidOperationException("wrong_step: the next shaft measurement step is " + Next + ".");
            edit.Check();
        }

        private MountAnchor Probe(string step)
        {
            Check(step);
            int index = Array.IndexOf(Steps, step);
            if (index < 0) throw new InvalidOperationException("wrong_step: commit or cancel the completed measurement.");
            var label = new[] {"shaft axis", "input cap", "output cap"}[index];
            var point = resolver.CaptureShaftDatum(edit.Owner, shaft.Name+" "+label, index == 0);
            RequirePoint(point);
            if (index == 1) DriveShaftMeasurement.CheckCap(points[0], point);
            if (index == 2) DriveShaftMeasurement.Direction(points[0], points[1], point);
            edit.Check();
            return point;
        }

        public double[] Preview(string step) => Probe(step).Position.ToArray();

        public double[] Capture(string step)
        {
            var point = Probe(step);
            points[Array.IndexOf(Steps, step)] = point;
            return point.Position.ToArray();
        }

        public void Cancel() => closed = true;

        public DrivelineDatumReceipt Commit()
        {
            Check("commit");
            closed = true;
            foreach (var point in points)
            {
                var position = point.Position.ToArray();
                var axis = point.CircleAxis.ToArray();
                resolver.Update(point);
                RequirePoint(point);
                if (!point.Position.SequenceEqual(position) || !point.CircleAxis.SequenceEqual(axis))
                    throw new InvalidOperationException("stale_measurement: CAD geometry changed. Measure the shaft again.");
            }
            var direction = DriveShaftMeasurement.Direction(points[0], points[1], points[2]);
            var prior = shaft.Measurement;
            edit.Project.Anchors.AddRange(points);
            shaft.Measurement = new DriveShaftMeasurement {
                ShaftAxis=points[0].Id, InputCap=points[1].Id, OutputCap=points[2].Id
            };
            return edit.Publish("measure", points, prior?.References ?? Enumerable.Empty<string>(), direction);
        }
    }
}
