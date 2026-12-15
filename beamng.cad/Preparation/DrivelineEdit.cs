using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Web.Script.Serialization;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    public sealed class DrivelineEditReceipt
    {
        public int Version => 1;
        public string Operation => "driveline.applyGraph";
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public int GraphVersion { get; internal set; }
        public string GraphSha256 { get; internal set; }
        public string Mode { get; internal set; }
        public string[] RetainedAnchorIds { get; internal set; }
        public string[] RemovedAnchorIds { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        internal VehicleProject SavedProject { get; set; }
    }

    public static class DrivelineEdit
    {
        internal static string Encode(Driveline graph)
        {
            using var stream = new MemoryStream();
            var settings = new DataContractJsonSerializerSettings { UseSimpleDictionaryFormat = true };
            new DataContractJsonSerializer(typeof(Driveline), settings).WriteObject(stream, graph);
            return Encoding.UTF8.GetString(stream.ToArray());
        }

        internal static string Digest(Driveline graph)
        {
            using var bytes = new MemoryStream(Encoding.UTF8.GetBytes(Encode(graph)));
            return ModPackage.Hash(bytes);
        }

        internal static Driveline Decode(string json)
        {
            try
            {
                // Explicit empty arrays distinguish clearing the graph from an incomplete request.
                var serializer = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
                var root = serializer.DeserializeObject(json) as Dictionary<string, object>;
                if (root == null || !(root["version"] is int) ||
                    new[] { "devices", "endpoints", "connections", "shafts" }.Any(key => !(root[key] is object[])))
                    throw new InvalidDataException();
                bool converted = false;
                foreach (var item in (object[])root["devices"])
                {
                    if (!(item is Dictionary<string, object> device)) throw new InvalidDataException();
                    if (!device.TryGetValue("parameters", out var parameters)) continue;
                    // Saved projects serialize dictionaries as Key/Value rows. Reviewed
                    // graph files use a JSON object. Preserve both without losing settings.
                    if (parameters is object[] pairs)
                    {
                        var settings = new Dictionary<string, object>();
                        foreach (var entry in pairs)
                        {
                            if (!(entry is Dictionary<string, object> pair) || pair.Count != 2 ||
                                !(pair["Key"] is string key)) throw new InvalidDataException();
                            settings.Add(key, pair["Value"]);
                        }
                        device["parameters"] = parameters = settings;
                        converted = true;
                    }
                    if (!(parameters is Dictionary<string, object> values) ||
                        values.Values.Any(v => !(v is int || v is long || v is double || v is decimal)))
                        throw new InvalidDataException("Use a numeric parameters object.");
                }
                return Driveline.FromJson(converted ? serializer.Serialize(root) : json);
            }
            catch (Exception e) when (e is ArgumentException || e is InvalidOperationException ||
                e is System.Runtime.Serialization.SerializationException || e is InvalidDataException ||
                e is KeyNotFoundException || e is NullReferenceException || e is FormatException || e is OverflowException)
            {
                throw new ArgumentException("invalid_graph: supply a version 1–3 graph with devices, endpoints, connections and shafts arrays and numeric parameters objects.", e);
            }
        }

        public static DrivelineEditReceipt Apply(string path, string projectId, string projectSha256,
            string graphJson, int version = 1)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: supply request version 1.");
            var graph = Decode(graphJson);
            InvalidDataException Stale() =>
                new InvalidDataException("stale_project: reopen the project and review the graph against the saved revision.");
            try
            {
                return VehicleProject.WithProjectLock(path, () => {
                    var files = new SavedFileBatch(Stale, "driveline_recovery_required");
                    var result = new DrivelineEditReceipt { ProjectId = projectId, InputProjectSha256 = projectSha256,
                        GraphVersion = graph.Version, GraphSha256 = Digest(graph) };
                    using (var input = File.OpenRead(path))
                    {
                        if (ModPackage.Hash(input) != projectSha256) throw Stale();
                        var project = VehicleProject.Load(path);
                        if (project.Identity.Id != projectId)
                            throw new InvalidOperationException("wrong_identity: open the saved project that owns this graph.");
                        result.VehicleNamespace = project.Identity.Namespace;
                        Validate(project, graph);
                        var previous = project.Driveline;
                        project.Driveline = graph;
                        if (string.IsNullOrWhiteSpace(project.TemplateDefinitionPath)) project.JointWorkspace.Mode = "authored";
                        result.RemovedAnchorIds = RemoveUnused(project, previous);
                        result.RetainedAnchorIds = project.Anchors.Select(a => a.Id).OrderBy(id => id, StringComparer.Ordinal).ToArray();
                        project.PlanSave(files);
                        result.Mode = project.JointWorkspace.Mode;
                    }
                    result.CleanupPending = files.Commit(() => {
                        using var saved = File.OpenRead(path);
                        var project = VehicleProject.Load(path);
                        if (project.Identity.Id != projectId || project.Identity.Namespace != result.VehicleNamespace ||
                            project.JointWorkspace.Mode != result.Mode || project.Driveline == null ||
                            Digest(project.Driveline) != result.GraphSha256) throw Stale();
                        result.SavedProject = project;
                        result.SavedProjectSha256 = ModPackage.Hash(saved);
                    });
                    return result;
                });
            }
            catch (Exception e) when (e is IOException || e is UnauthorizedAccessException)
            {
                throw new IOException("driveline_write_failed: check project and migration backup access, then reopen the project. " + e.Message, e);
            }
        }

        private static string[] RemoveUnused(VehicleProject project, Driveline previous)
        {
            if (previous == null) return Array.Empty<string>();
            var retained = project.ReferencedMountAnchorIds();
            var removed = new List<string>();
            foreach (var shaft in previous.Shafts.Where(s => s.Measurement?.HasNativeReferences == true))
            {
                foreach (var id in shaft.Measurement.References)
                {
                    if (string.IsNullOrEmpty(id) || retained.Contains(id)) continue;
                    var anchor = project.Anchors.SingleOrDefault(a => a.Id == id);
                    if (anchor == null || anchor.ComponentId != shaft.Component ||
                        anchor.Kind != (id == shaft.Measurement.ShaftAxis ? "shaft_axis" : "shaft_cap")) continue;
                    project.Anchors.Remove(anchor);
                    removed.Add(id);
                }
            }
            return removed.OrderBy(id => id, StringComparer.Ordinal).ToArray();
        }

        private static InvalidOperationException Invalid(string key, string correction) =>
            new InvalidOperationException("invalid_graph: " + key + " — " + correction);

        internal static void RequireMember(VehicleProject project, string id, ComponentDefinition owner, string member)
        {
            if (member != null && (string.IsNullOrWhiteSpace(member) ||
                project.JointWorkspace.Members.Count(m => m.Id == member) != 1 ||
                !project.JointWorkspace.Members.Any(m => m.Id == member && m.ComponentId == owner.Id)))
                throw Invalid(id, "select a moving member belonging to this group.");
            if (member != null)
            {
                var selected = project.JointWorkspace.Members.Single(m => m.Id == member);
                if (selected.BodyIds == null || owner.BodyIds == null ||
                    selected.BodyIds.Except(owner.BodyIds).Any())
                    throw Invalid(id, "reclassify moving pieces to match the current CAD assignment.");
            }
        }

        internal static void RequireDatumOwner(VehicleProject project, string id, ComponentDefinition owner, string member,
            MountAnchor anchor, bool requireBody)
        {
            var memberBodies = member == null ? null : project.JointWorkspace.Members.Single(m => m.Id == member).BodyIds;
            bool Owns(string reference)
            {
                var body = FrameSelection.BodyIdFromReferenceKey(anchor.ComponentReference + "|" + reference);
                return owner.BodyIds?.Contains(body) == true && (member == null || memberBodies?.Contains(body) == true);
            }
            var references = (anchor.BodyReferences ?? new List<string>()).Where(r => !string.IsNullOrEmpty(r)).ToArray();
            if (requireBody && references.Length == 0 ||
                references.Any(r => !Owns(r)))
                throw Invalid(id, "recapture the datum on an assigned body of the group or member.");
        }

        internal static void Validate(VehicleProject project, Driveline graph)
        {
            void Unique(IEnumerable<string> ids, string kind)
            {
                var used = new HashSet<string>();
                if (ids.Any(id => string.IsNullOrWhiteSpace(id) || !used.Add(id)))
                    throw Invalid(kind, "provide distinct, nonempty IDs within this record type.");
            }
            Unique(graph.Devices.Select(d => d.Id), "devices");
            Unique(graph.Endpoints.Select(e => e.Id), "endpoints");
            Unique(graph.Connections.Select(c => c.Id), "connections");
            Unique(graph.Shafts.Select(s => s.Id), "shafts");
            Unique(project.Anchors.Select(a => a.Id), "saved anchors");
            var endpoints = graph.Endpoints.ToDictionary(e => e.Id);
            var ports = new HashSet<string>();
            bool Finite(double value) => !double.IsInfinity(value) && !double.IsNaN(value);
            bool Vector(double[] v) => v == null || v.Length == 3 && v.All(Finite);
            void Link(string id, string a, string b)
            {
                if (a == null || b == null || a == b || !endpoints.ContainsKey(a) || !endpoints.ContainsKey(b))
                    throw Invalid(id, "connect two different endpoints in this draft.");
            }

            // An unassigned socket is editable. A claimed owner or binding must already exist.
            ComponentDefinition Owner(string id, string component, string member = null)
            {
                if (component == null && member == null) return null;
                var matches = project.Components.Where(c => c.Id == component).ToList();
                if (string.IsNullOrWhiteSpace(component) || matches.Count != 1 || matches[0].Representation == "visual_only")
                    throw Invalid(id, "choose one saved physical CAD group in this project.");
                RequireMember(project, id, matches[0], member);
                return matches[0];
            }

            MountAnchor Anchor(string id, string key, ComponentDefinition owner, string member, string kind = null)
            {
                var anchor = project.Anchors.SingleOrDefault(a => a.Id == key);
                if (owner == null || anchor == null || anchor.ComponentId != owner.Id || anchor.Status != "resolved" ||
                    (kind != null && anchor.Kind != kind))
                    throw Invalid(id, "recapture " + (kind ?? "the datum") + " on the assigned CAD group.");
                RequireDatumOwner(project, id, owner, member, anchor, kind != null);
                return anchor;
            }

            foreach (var d in graph.Devices)
            {
                Unique(d.Ports.Select(p => p.Id), d.Id + " ports");
                var owner = Owner(d.Id, d.Component);
                if (!Driveline.DeviceTypes.Contains(d.Type) || !d.Parameters.Values.All(Finite))
                    throw Invalid(d.Id, "choose a supported device and finite parameter values.");
                if (graph.Version == Driveline.FixedAxisVersion)
                {
                    try { DrivelineEditing.CheckOwner(graph, d, owner); }
                    catch (InvalidOperationException error) { throw Invalid(d.Id, error.Message); }
                }
                foreach (var p in d.Ports)
                    if (p.Endpoint == null || !endpoints.TryGetValue(p.Endpoint, out var endpoint) ||
                        endpoint.Component != d.Component || !ports.Add(p.Endpoint) ||
                        (p.Direction != "input" && p.Direction != "output") || p.Index < 1)
                        throw Invalid(p.Id, "choose a distinct endpoint on this device's housing and a numbered input or output.");
            }
            foreach (var e in graph.Endpoints)
            {
                var owner = Owner(e.Id, e.Component, e.Member);
                if (!Vector(e.Position) || !Vector(e.Axis)) throw Invalid(e.Id, "supply finite three-coordinate vectors.");
                if (e.Anchor != null) Anchor(e.Id, e.Anchor, owner, e.Member);
                if (e.AxisAnchor != null) Anchor(e.Id, e.AxisAnchor, owner, e.Member);
                if (e.Joint != null && (owner == null || string.IsNullOrWhiteSpace(e.Joint) ||
                    project.JointWorkspace.Joints.Count(j => j.Id == e.Joint) != 1 ||
                    !graph.CompatiblePortJoints(project, e).Any(j => j.Id == e.Joint)))
                    throw Invalid(e.Id, "bind a compatible approved joint on this component.");
            }
            foreach (var c in graph.Connections)
            {
                Link(c.Id, c.A, c.B);
                if (!Finite(c.Travel)) throw Invalid(c.Id, "supply finite travel in metres.");
            }
            foreach (var s in graph.Shafts)
            {
                Link(s.Id, s.A, s.B);
                var owner = Owner(s.Id, s.Component, s.Member);
                if (graph.Version == Driveline.FixedAxisVersion && owner != null &&
                    (owner.MvpRole != Driveline.ShaftRole || graph.Shafts.Any(other => other != s &&
                        other.Component == s.Component && (other.Member == null || s.Member == null || other.Member == s.Member))))
                    throw Invalid(s.Id, "select a separate physical Driveshaft group or member.");
                if (!Finite(s.HalfTravel) || !Finite(s.LegacyPlunge))
                    throw Invalid(s.Id, "supply finite shaft travel in metres.");
                var m = s.Measurement;
                if (m == null) continue;
                if (m.HasNativeReferences)
                {
                    // Moving the same capture between a group and a member cannot reverse its cap order.
                    if (project.Driveline?.Shafts.Any(old => old.Measurement?.HasNativeReferences == true &&
                        old.Measurement.References.Intersect(m.References).Any() &&
                        !old.Measurement.References.SequenceEqual(m.References)) == true)
                        throw Invalid(s.Id, "keep the recorded cylinder and cap order together or measure the shaft again.");
                    var axis = Anchor(s.Id, m.ShaftAxis, owner, s.Member, "shaft_axis");
                    var input = Anchor(s.Id, m.InputCap, owner, s.Member, "shaft_cap");
                    var output = Anchor(s.Id, m.OutputCap, owner, s.Member, "shaft_cap");
                    try { DriveShaftMeasurement.Direction(axis, input, output); }
                    catch (InvalidOperationException error) { throw Invalid(s.Id, error.Message); }
                }
                else if (!m.HasReviewedGeometry)
                    throw Invalid(s.Id, "supply reviewed shaft geometry or recapture the cylinder and both caps.");
            }
        }
    }
}
