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

        internal static IEnumerable<(string Key, string Label, string Role)> PreAuditOwners()
        {
            yield return ("engine", "Engine", "engine");
            yield return ("cvt", "CVT", "cvt");
            yield return ("gearbox", "Rear gearbox", "rear_final_drive");
            yield return ("rear_section", "Rear propshaft section", Driveline.ShaftRole);
            yield return ("front_section", "Front propshaft section", Driveline.ShaftRole);
            yield return ("front_diff", "Front differential", "front_diff");
            foreach (var corner in Corners)
            {
                yield return (corner + "_axle", corner + " halfshaft", Driveline.ShaftRole);
                yield return (corner + "_hub", corner + " wheel hub", corner.ToLowerInvariant() + "_wheel");
            }
        }

        internal static Driveline CreatePreAuditFourWheelDrive(
            IReadOnlyDictionary<string, string> owners, IReadOnlyDictionary<string, double> parameters)
        {
            var graph = new Driveline { Version = Driveline.FixedAxisVersion };

            DriveEndpoint Endpoint(string name, string owner)
            {
                var endpoint = new DriveEndpoint { Name = name, Component = owner };
                graph.Endpoints.Add(endpoint);
                return endpoint;
            }

            DriveDevice Device(string name, string type, string ownerKey, string corner = null, params string[] outputs)
            {
                var device = new DriveDevice { Name = name, Type = type, Component = owners[ownerKey], Wheel = corner };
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

            void Link(string a, string b, string kind, string name) =>
                graph.Connections.Add(new DriveConnection { A = a, B = b, Kind = kind, Name = name });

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

            var engine = Device("Engine", "engine", "engine", null, "Output");
            var clutch = Device("Centrifugal launch clutch", "clutch", "cvt", null, "Output");
            var cvt = Device("CVT", "cvt", "cvt", null, "Output");
            var gearbox = Gear("rear_reduction", "gearbox");
            var takeoff = Device("Gearbox takeoff", "splitter", "gearbox", null, "Rear drive", "Front drive");
            var rearDiff = Device("Gearbox rear differential", "differential", "gearbox", null, "RL output", "RR output");
            var frontOutput = Gear("front_output_ratio", "gearbox");
            var frontDiff = Gear("front_reduction", "front_diff");
            Setting(cvt, "cvt_min", "minGearRatio");
            Setting(cvt, "cvt_max", "maxGearRatio");

            Link(engine.Ports[0].Endpoint, clutch.Ports[0].Endpoint, "direct", "Engine to launch clutch");
            Link(clutch.Ports[1].Endpoint, cvt.Ports[0].Endpoint,
                cvt.Component == null ? "direct" : "internal", "Launch clutch to CVT");
            Link(cvt.Ports[1].Endpoint, gearbox.Ports[0].Endpoint, "direct", "CVT to rear gearbox");
            // These ports share the gearbox housing when one is assigned.
            var gearboxLink = gearbox.Component == null ? "direct" : "internal";
            Link(gearbox.Ports[1].Endpoint, takeoff.Ports[0].Endpoint, gearboxLink, "Gearbox to takeoff");
            Link(takeoff.Ports[1].Endpoint, rearDiff.Ports[0].Endpoint, gearboxLink, "Rear drive");
            Link(takeoff.Ports[2].Endpoint, frontOutput.Ports[0].Endpoint, gearboxLink, "Geared front output");

            var middle = Endpoint("Shared propshaft centre", owners["rear_section"] ?? owners["front_section"]);
            graph.Shafts.Add(new DriveShaft { Name="Rear propshaft section", Component=owners["rear_section"],
                A=frontOutput.Ports[1].Endpoint, B=middle.Id, Representation="fixed_axis" });
            graph.Shafts.Add(new DriveShaft { Name="Front propshaft section", Component=owners["front_section"],
                A=middle.Id, B=frontDiff.Ports[0].Endpoint, Representation="fixed_axis" });

            foreach (var corner in Corners)
            {
                var wheel = Device(corner + " wheel hub", "wheel", corner + "_hub", corner);
                var diff = corner[0] == 'R' ? rearDiff : frontDiff;
                var port = diff.Ports[corner[1] == 'L' ? 1 : 2];
                graph.Shafts.Add(new DriveShaft
                {
                    Name = corner + " halfshaft", Component = owners[corner + "_axle"],
                    A = port.Endpoint, B = wheel.Ports[0].Endpoint, Representation = "ideal"
                });
            }
            return graph;
        }
    }
}
