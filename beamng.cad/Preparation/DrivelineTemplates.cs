using System.Collections.Generic;
using System.Linq;

namespace BeamNG.Cad.Preparation
{
    internal static class DrivelineTemplates
    {
        private static readonly string[] Corners = { "RR", "RL", "FL", "FR" };
        // Match the operating defaults in vehicle_drivetrain.generate for this sample only.
        private static readonly (string Name, string Type, string[] Outputs, string Key, double Ratio)[] SampleGears = {
            ("Rear gearbox", "reduction", new[] { "Final reduction" }, "rear_reduction", 8),
            ("Gearbox front output", "reduction", new[] { "Propshaft output" }, "front_output_ratio", .125),
            ("Front differential", "differential", new[] { "FL output", "FR output" }, "front_reduction", 8)
        };

        internal static List<(DriveDevice Device, double Ratio)> MissingSampleRatios(
            Driveline graph, IReadOnlyDictionary<string, double> parameters)
        {
            var missing = new List<(DriveDevice, double)>();
            if (graph?.Version != Driveline.FixedAxisVersion) return missing;
            // Old samples carry no preset ID. Require all three original gear/port signatures
            // before offering a repair, which the author can stage explicitly in the graph editor.
            foreach (var gear in SampleGears)
            {
                var matches = graph.Devices.Where(d => d.Name == gear.Name && d.Type == gear.Type &&
                    d.Ports.Count == gear.Outputs.Length + 1 &&
                    d.Ports.Any(p => p.Direction == "input" && p.Index == 1 && p.Name == "Input") &&
                    d.Ports.Where(p => p.Direction == "output").OrderBy(p => p.Index)
                        .Select(p => (p.Index, p.Name)).SequenceEqual(gear.Outputs.Select((name, i) => (i + 1, name))))
                    .Take(2).ToList();
                if (matches.Count != 1) { missing.Clear(); return missing; }
                var device = matches[0];
                if (!device.Parameters.ContainsKey("gearRatio"))
                    missing.Add((device, parameters.TryGetValue(gear.Key, out var ratio) ? ratio : gear.Ratio));
            }
            return missing;
        }

        internal static Driveline CreatePreAuditFourWheelDrive(VehicleProject project)
        {
            var graph = new Driveline { Version = Driveline.FixedAxisVersion };
            var parameters = project.JointWorkspace.Parameters;
            var groups = project.Components.Where(c => c.Representation != "visual_only").ToLookup(c => c.MvpRole);

            string Owner(string role)
            {
                var matches = groups[role].Take(2).ToList();
                return matches.Count == 1 ? matches[0].Id : null;
            }

            string gearboxOwner = Owner("gearbox");
            string rearDiffOwner = Owner("rear_diff");
            // Older projects may have one CAD housing for both devices.
            if (!groups.Contains("gearbox") && !groups.Contains("rear_diff"))
                gearboxOwner = rearDiffOwner = Owner("rear_final_drive");

            DriveEndpoint Endpoint(string name, string owner)
            {
                var endpoint = new DriveEndpoint { Name = name, Component = owner };
                graph.Endpoints.Add(endpoint);
                return endpoint;
            }

            DriveDevice Device(string name, string type, string owner, string corner = null, params string[] outputs)
            {
                var device = new DriveDevice { Name = name, Type = type, Component = owner, Wheel = corner };
                void Port(string label, string direction, int index)
                {
                    var endpoint = Endpoint(name + " " + label, device.Component);
                    device.Ports.Add(new DrivePort { Name = label, Direction = direction, Index = index, Endpoint = endpoint.Id });
                }
                if (type != "engine") Port("Input", "input", 1);
                for (var i = 0; i < outputs.Length; i++) Port(outputs[i], "output", i + 1);
                graph.Devices.Add(device);
                return device;
            }

            void Link(DriveDevice from, int output, DriveDevice to, string name) =>
                graph.Connections.Add(new DriveConnection
                {
                    A = from.Ports[output].Endpoint, B = to.Ports[0].Endpoint,
                    Kind = from.Component != null && from.Component == to.Component ? "internal" : "direct",
                    Name = name
                });

            void Setting(DriveDevice device, string projectKey, string deviceKey)
            {
                if (parameters.TryGetValue(projectKey, out var value)) device.Parameters[deviceKey] = value;
            }

            DriveDevice Gear(string key, string owner)
            {
                var gear = SampleGears.Single(g => g.Key == key);
                var device = Device(gear.Name, gear.Type, owner, null, gear.Outputs);
                device.Parameters["gearRatio"] = parameters.TryGetValue(gear.Key, out var ratio) ? ratio : gear.Ratio;
                return device;
            }

            var engine = Device("Engine", "engine", Owner("engine"), null, "Output");
            var cvtOwner = Owner("cvt");
            var clutch = Device("Centrifugal launch clutch", "clutch", cvtOwner, null, "Output");
            var cvt = Device("CVT", "cvt", cvtOwner, null, "Output");
            var gearbox = Gear("rear_reduction", gearboxOwner);
            var takeoff = Device("Gearbox takeoff", "splitter", gearboxOwner, null, "Rear drive", "Front drive");
            var rearDiff = Device("Rear differential", "differential", rearDiffOwner, null, "RL output", "RR output");
            var frontOutput = Gear("front_output_ratio", gearboxOwner);
            var frontDiff = Gear("front_reduction", Owner("front_diff"));
            Setting(cvt, "cvt_min", "minGearRatio");
            Setting(cvt, "cvt_max", "maxGearRatio");

            Link(engine, 0, clutch, "Engine to launch clutch");
            Link(clutch, 1, cvt, "Launch clutch to CVT");
            Link(cvt, 1, gearbox, "CVT to rear gearbox");
            Link(gearbox, 1, takeoff, "Gearbox to takeoff");
            Link(takeoff, 1, rearDiff, "Rear drive");
            Link(takeoff, 2, frontOutput, "Geared front output");

            var middle = Endpoint("Shared propshaft centre", null);
            graph.Shafts.Add(new DriveShaft { Name="Rear propshaft section",
                A=frontOutput.Ports[1].Endpoint, B=middle.Id, Representation="fixed_axis" });
            graph.Shafts.Add(new DriveShaft { Name="Front propshaft section",
                A=middle.Id, B=frontDiff.Ports[0].Endpoint, Representation="fixed_axis" });

            foreach (var corner in Corners)
            {
                var wheel = Device(corner + " wheel hub", "wheel", Owner(corner.ToLowerInvariant() + "_wheel"), corner);
                var diff = corner[0] == 'R' ? rearDiff : frontDiff;
                var port = diff.Ports[corner[1] == 'L' ? 1 : 2];
                graph.Shafts.Add(new DriveShaft
                {
                    Name = corner + " halfshaft",
                    A = port.Endpoint, B = wheel.Ports[0].Endpoint, Representation = "ideal"
                });
            }
            return graph;
        }
    }
}
