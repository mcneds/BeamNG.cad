using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class DrivelineCheckReceipt
    {
        public int Version => 1;
        public string Operation => "driveline.checkGraph";
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string GraphSha256 { get; internal set; }
        public string[] RefreshedAnchorIds { get; internal set; }
        public string ReportPath { get; internal set; }
        public string ReportSha256 { get; internal set; }
        public int DeviceCount { get; internal set; }
        public int ShaftCount { get; internal set; }
        public int RouteCount { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        internal VehicleProject SavedProject { get; set; }
    }

    public static class DrivelineCheck
    {
        public static async Task<DrivelineCheckReceipt> RunAsync(ISldWorks app, string projectPath,
            string projectId, string projectSha256, string document, string configuration, int updateStamp,
            CancellationToken token, string settingsPath = null, IProgress<string> progress = null, int version = 1)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: supply request version 1.");
            var context = new PinnedCadProject(app, projectPath, projectSha256, document, configuration, token);
            var project = context.Project;
            if (project.Identity.Id != projectId)
                throw new InvalidOperationException("wrong_identity: select the project that owns the saved graph.");
            if (context.Model.GetUpdateStamp() != updateStamp)
                throw new InvalidOperationException("stale_document: refresh the active assembly before checking the graph.");
            var graph = project.Driveline ?? throw new InvalidOperationException("missing_graph: apply a graph first.");
            var settings = new ExporterSettings(settingsPath);
            if (settings.LoadError != null || string.IsNullOrWhiteSpace(settings.FrameOutput) ||
                !File.Exists(settings.CalibrationPythonExecutable))
                throw new InvalidOperationException("invalid_settings: select a build directory and a working calibration Python executable.");

            var references = new HashSet<string>(graph.Endpoints.SelectMany(e => new[] { e.Anchor, e.AxisAnchor })
                .Concat(graph.Shafts.Where(s => s.Measurement != null).SelectMany(s => s.Measurement.References))
                .Where(id => !string.IsNullOrEmpty(id)));
            var owners = new HashSet<string>(graph.Endpoints.Select(e => e.Component)
                .Concat(graph.Shafts.Select(s => s.Component)).Concat(graph.Devices.Select(d => d.Component)));
            owners.UnionWith(project.Anchors.Where(a => references.Contains(a.Id)).Select(a => a.ComponentId));
            foreach (var group in project.Components.Where(c => owners.Contains(c.Id)))
            {
                var source = ComponentAssignments.Source(group, false);
                if (!string.IsNullOrWhiteSpace(source) && !ComponentAssignments.SameDocument(source, document))
                    throw new InvalidOperationException("wrong_assignment: " + group.Name +
                        " belongs to another assembly. Reassign its physical CAD in the active assembly.");
                if (!string.IsNullOrEmpty(group.Configuration) && group.Configuration != configuration)
                    throw new InvalidOperationException("wrong_configuration: " + group.Name +
                        " belongs to " + group.Configuration + ". Activate that configuration or update the assignment.");
            }
            var resolver = new MountAnchors(app, context.Model);
            foreach (var point in project.Anchors.Where(a => references.Contains(a.Id)))
            {
                context.VerifyContext();
                try
                {
                    var owner = project.Components.Single(c => c.Id == point.ComponentId);
                    var native = string.IsNullOrEmpty(point.GeneratedSource);
                    if (native)
                    {
                        if (point.BodyReferences == null) point.BodyReferences = new List<string>();
                        resolver.ValidateOwner(owner, point);
                    }
                    else if (point.GeneratedSource != "auto_connect" && point.GeneratedSource != "joint_inference")
                        throw new InvalidOperationException("Unsupported generated binding. Capture the point again.");
                    resolver.Update(point);
                    if (native) resolver.ValidateOwner(owner, point);
                }
                catch (Exception e) when (e is COMException || e is InvalidOperationException ||
                    e is FormatException || e is ArgumentException || e is IOException)
                {
                    throw new InvalidOperationException("unresolved_reference: recapture " + point.Id +
                        " in " + configuration + ". " + e.Message, e);
                }
            }
            context.VerifyContext();
            context.VerifyPin();
            DrivelineEdit.Validate(project, graph);
            var report = VehicleCadIntake.NewOutputPath(settings, "driveline-check") + ".json";
            var scratch = report + ".pending";
            var previous = SynchronizationContext.Current;
            try
            {
                if (!(previous is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                try
                {
                    await VehicleCadIntake.RunWorkerAsync("driveline-check", scratch, null, project,
                        project.FilePath, settings, token, progress);
                }
                catch (InvalidOperationException error)
                {
                    throw new InvalidOperationException("graph_check_failed: review the indicated connection. " +
                        error.Message, error);
                }
                context.VerifyContext();
                context.VerifyPin();
                var bytes = File.ReadAllBytes(scratch);
                // Finish scratch cleanup before publishing either file.
                File.Delete(scratch);
                scratch = null;
                var receipt = new DrivelineCheckReceipt {
                    ProjectId = projectId, VehicleNamespace = project.Identity.Namespace, Document = document,
                    Configuration = configuration, UpdateStamp = updateStamp, InputProjectSha256 = projectSha256,
                    GraphSha256 = DrivelineEdit.Digest(graph), ReportPath = report,
                    RefreshedAnchorIds = references.OrderBy(id => id, StringComparer.Ordinal).ToArray(),
                    DeviceCount = graph.Devices.Count, ShaftCount = graph.Shafts.Count,
                    RouteCount = CheckReport(bytes, graph)
                };
                using (var stream = new MemoryStream(bytes)) receipt.ReportSha256 = ModPackage.Hash(stream);
                return VehicleProject.WithProjectLock(project.FilePath, () => {
                    context.VerifyContext();
                    context.VerifyPin();
                    var files = new SavedFileBatch(() => new InvalidDataException(
                        "stale_project: reopen the project and check its graph again."), "graph_check_recovery_required");
                    if (references.Count > 0) project.PlanSave(files);
                    files.Plan(report, null, bytes, false);
                    receipt.CleanupPending = files.Commit(() => {
                        context.VerifyContext();
                        if (references.Count == 0) context.VerifyPin();
                        using var locked = File.OpenRead(project.FilePath);
                        var saved = VehicleProject.Load(project.FilePath);
                        if (saved.Identity.Id != projectId || saved.Identity.Namespace != receipt.VehicleNamespace ||
                            saved.Driveline == null || DrivelineEdit.Digest(saved.Driveline) != receipt.GraphSha256 ||
                            ModPackage.Hash(report) != receipt.ReportSha256)
                            throw new InvalidDataException("check_changed: inspect the saved project and retry the graph check.");
                        receipt.SavedProjectSha256 = ModPackage.Hash(locked);
                        receipt.SavedProject = saved;
                    });
                    return receipt;
                });
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                throw new IOException("check_io: restore access to the project and build directory, then retry the check. " +
                    error.Message, error);
            }
            finally
            {
                SynchronizationContext.SetSynchronizationContext(previous);
                if (scratch != null) File.Delete(scratch);
            }
        }

        private static int CheckReport(byte[] bytes, Driveline graph)
        {
            InvalidDataException Invalid() => new InvalidDataException(
                "invalid_report: rerun Check graph with the matching component worker.");
            var json = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
            if (!(json.DeserializeObject(Encoding.UTF8.GetString(bytes)) is Dictionary<string,object> report) ||
                !report.TryGetValue("status", out var status) || !Equals(status, "passed") ||
                !report.TryGetValue("device_count", out var devices) || !Equals(devices, graph.Devices.Count) ||
                !report.TryGetValue("shaft_count", out var shafts) || !Equals(shafts, graph.Shafts.Count) ||
                !report.TryGetValue("routes", out var routes) || !(routes is object[] rows)) throw Invalid();

            // Verify the reported route against the saved ports and ordered sections.
            // Bearings support a shaft but do not transmit torque.
            var outputs = graph.Devices.SelectMany(d => d.Ports.Where(p => p.Direction == "output")
                .Select(p => (d.Id, p.Index, p.Endpoint))).ToDictionary(p => (p.Id, p.Index), p => p.Endpoint);
            var inputs = graph.Devices.SelectMany(d => d.Ports.Where(p => p.Direction == "input")
                .Select(p => (d.Id, p.Endpoint))).ToDictionary(p => p.Id, p => p.Endpoint);
            var edges = graph.Shafts.Select(s => (s.A, s.B, Section: s.Id))
                .Concat(graph.Connections.Where(c => c.Kind != "bearing").Select(c => (c.A, c.B, Section: (string)null)))
                .ToList();
            foreach (var item in rows)
            {
                if (!(item is Dictionary<string,object> row) ||
                    !row.TryGetValue("source", out var source) || !(source is string fromId) ||
                    !row.TryGetValue("target", out var target) || !(target is string toId) ||
                    !row.TryGetValue("port", out var index) || !(index is int port) ||
                    !row.TryGetValue("shafts", out var path) || !(path is object[] ids) ||
                    !outputs.TryGetValue((fromId, port), out var current) ||
                    !inputs.TryGetValue(toId, out var end)) throw Invalid();
                outputs.Remove((fromId, port));
                inputs.Remove(toId);
                int section = 0;
                while (current != end)
                {
                    int next = edges.FindIndex(e => e.A == current || e.B == current);
                    if (next < 0) throw Invalid();
                    var edge = edges[next];
                    edges.RemoveAt(next);
                    if (edge.Section != null && (section >= ids.Length || !Equals(ids[section++], edge.Section)))
                        throw Invalid();
                    current = edge.A == current ? edge.B : edge.A;
                }
                if (section != ids.Length) throw Invalid();
            }
            if (outputs.Count + inputs.Count + edges.Count != 0) throw Invalid();
            return rows.Length;
        }
    }
}
