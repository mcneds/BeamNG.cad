using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Web.Script.Serialization;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    public sealed class DrivelineDraftReceipt
    {
        public int Version => 1;
        public string Operation { get; internal set; }
        public string Action { get; internal set; }
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string ProjectSha256 { get; internal set; }
        public string InputGraphSha256 { get; internal set; }
        public string GraphSha256 { get; internal set; }
        public string GraphJson { get; internal set; }
        public string SelectionKind { get; internal set; }
        public string SelectionId { get; internal set; }
    }

    // A draft is a value. Only DrivelineEdit.Apply can publish it.
    public static class DrivelineDraft
    {
        private static InvalidOperationException Invalid(string message) =>
            new InvalidOperationException("invalid_draft: " + message);

        private static DrivelineDraftReceipt Review(string path, string projectId, string projectSha256,
            int version, string operation, string action, Func<VehicleProject, DrivelineDraftReceipt, Driveline> change)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: supply request version 1.");
            try
            {
                using var input = File.OpenRead(path);
                if (ModPackage.Hash(input) != projectSha256)
                    throw new InvalidDataException("stale_project: reopen the saved project before editing this graph.");
                var project = VehicleProject.Load(path);
                if (string.IsNullOrWhiteSpace(projectId) || project.Identity.Id != projectId)
                    throw new InvalidOperationException("wrong_identity: choose the project that owns this graph.");
                var receipt = new DrivelineDraftReceipt {
                    Operation = operation, Action = action, ProjectId = projectId,
                    VehicleNamespace = project.Identity.Namespace, ProjectSha256 = projectSha256
                };
                var graph = change(project, receipt);
                DrivelineEdit.Validate(project, graph);
                receipt.GraphJson = DrivelineEdit.Encode(graph);
                receipt.GraphSha256 = DrivelineEdit.Digest(graph);
                return receipt;
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                throw new IOException("project_unavailable: open a readable saved project before editing.", error);
            }
        }

        public static DrivelineDraftReceipt Prepare(string path, string projectId, string projectSha256,
            string action, string reviewedJson = null, IReadOnlyDictionary<string, double> sampleParameters = null,
            int version = 1) =>
            Review(path, projectId, projectSha256, version, "driveline.prepareDraft", action, (project, receipt) => {
                if ((action == "import") != (reviewedJson != null) || action != "sample" && sampleParameters != null)
                    throw Invalid("Supply reviewed JSON only for import and sample parameters only for sample.");
                switch (action)
                {
                    case "empty":
                        return new Driveline { Version = Driveline.FixedAxisVersion };
                    case "sample":
                        var owners = new Dictionary<string,string>();
                        foreach (var slot in DrivelineTemplates.PreAuditOwners())
                        {
                            var groups = project.Components.Where(c => c.MvpRole == slot.Role &&
                                c.Representation != "visual_only").Take(2).ToList();
                            // Only auto-assign a unique housing. Each shaft section requires an explicit choice.
                            owners[slot.Key] = slot.Role != Driveline.ShaftRole && groups.Count == 1 ? groups[0].Id : null;
                        }
                        return DrivelineTemplates.CreatePreAuditFourWheelDrive(owners,
                            sampleParameters ?? project.JointWorkspace.Parameters);
                    case "import":
                        var json = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };
                        try
                        {
                            if (json.DeserializeObject(reviewedJson) is Dictionary<string,object> root &&
                                root.TryGetValue("driveline", out var nested))
                                reviewedJson = json.Serialize(nested);
                        }
                        catch (Exception e) when (e is ArgumentException || e is InvalidOperationException)
                        { throw Invalid("Supply JSON for a graph or a reviewed definition containing a driveline."); }
                        var imported = DrivelineEdit.Decode(reviewedJson);
                        receipt.InputGraphSha256 = DrivelineEdit.Digest(imported);
                        return imported;
                    default:
                        throw Invalid("Choose empty, sample or import.");
                }
            });

        public static DrivelineDraftReceipt Edit(string path, string projectId, string projectSha256,
            string graphJson, string action, string kind = null, string id = null, string deviceType = null,
            string componentId = null, string deviceName = null, IReadOnlyDictionary<string,string> portNames = null,
            IReadOnlyDictionary<string,double> parameters = null, int version = 1) =>
            Review(path, projectId, projectSha256, version, "driveline.editDraft", action, (project, receipt) => {
                var graph = DrivelineEdit.Decode(graphJson);
                DrivelineEdit.Validate(project, graph);
                receipt.InputGraphSha256 = DrivelineEdit.Digest(graph);
                if (graph.Version != Driveline.FixedAxisVersion)
                    throw Invalid("Use a current graph to edit its topology or settings.");
                if (action != "add" && (deviceType != null || componentId != null) ||
                    action != "settings" && (deviceName != null || portNames != null) ||
                    action != "settings" && action != "ratios" && parameters != null)
                    throw Invalid("Use type and owner for add, names for settings and parameters for settings or ratios.");
                void Select(string recordKind, string recordId)
                {
                    receipt.SelectionKind = recordKind;
                    receipt.SelectionId = recordId;
                }
                try
                {
                    switch (action)
                    {
                        case "ratios" when kind == null && id == null:
                            var missing = DrivelineTemplates.MissingSampleRatios(graph,
                                parameters ?? project.JointWorkspace.Parameters);
                            if (missing.Count == 0) throw Invalid("Choose the original 4WD sample with unset ratios.");
                            foreach (var gear in missing) gear.Device.Parameters["gearRatio"] = gear.Ratio;
                            break;
                        case "add" when kind == null && id == null:
                            var owner = componentId == null ? null : project.Components.Single(c => c.Id == componentId);
                            Select("device", DrivelineEditing.AddDevice(graph, deviceType, owner).Id);
                            break;
                        case "settings" when kind == "device":
                            SetNamesAndParameters(graph.Devices.Single(d => d.Id == id), deviceName, portNames, parameters);
                            Select(kind, id);
                            break;
                        case "clutch" when kind == "device":
                            if (DrivelineEditing.LaunchClutchPreview(graph, id, project) == null)
                                throw Invalid("Choose a connected engine with an available clutch housing.");
                            Select(kind, DrivelineEditing.InsertLaunchClutch(graph, id, project));
                            break;
                        case "halfshaft" when kind == "connection":
                            var link = graph.Connections.Single(c => c.Id == id);
                            var shaftId = DrivelineEditing.AssignShaft(graph, project, link.Id, false, null);
                            if (graph.Shafts.Single(s => s.Id == shaftId).Representation != "ideal")
                                throw Invalid("Select a direct connection to a wheel input.");
                            Select("shaft", shaftId);
                            break;
                        case "split" when kind == "shaft":
                            Select("endpoint", DrivelineEditing.Split(graph, id));
                            break;
                        case "remove":
                            DrivelineEditing.Remove(graph, kind, id);
                            break;
                        default:
                            throw Invalid("Choose ratios or add without a selection, settings or clutch on a device, " +
                                "halfshaft on a connection, split on a shaft, or remove with a record kind and ID.");
                    }
                }
                catch (InvalidOperationException error) when (!error.Message.StartsWith("invalid_draft:"))
                {
                    throw Invalid("Check the selected " + (kind ?? "CAD group") + " and its ID. " + error.Message);
                }
                return graph;
            });

        private static void SetNamesAndParameters(DriveDevice device, string name,
            IReadOnlyDictionary<string,string> ports, IReadOnlyDictionary<string,double> parameters)
        {
            var labels = ports?.ToDictionary(pair => pair.Key, pair => pair.Value, StringComparer.Ordinal);
            if (string.IsNullOrWhiteSpace(name) || labels == null || labels.Count != device.Ports.Count ||
                device.Ports.Any(port => !labels.TryGetValue(port.Id, out var label) || string.IsNullOrWhiteSpace(label)))
                throw Invalid("Supply the device name and one nonempty name for each current port ID.");
            var editable = DrivelineEditing.ParameterNames(device.Type);
            if (parameters == null || parameters.Keys.Except(editable).Any())
                throw Invalid("Supply the editable settings for " + device.Type + ". Omit keys to clear them.");
            device.Name = name.Trim();
            foreach (var port in device.Ports) port.Name = labels[port.Id].Trim();
            foreach (var key in editable) device.Parameters.Remove(key);
            foreach (var pair in parameters) device.Parameters.Add(pair.Key, pair.Value);
        }
    }
}
