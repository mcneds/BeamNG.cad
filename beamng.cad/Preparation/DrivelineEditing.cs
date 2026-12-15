using System;
using System.Collections.Generic;
using System.Linq;

namespace BeamNG.Cad.Preparation
{
    // Canvas commands edit the current draft using persistent graph IDs.
    internal static class DrivelineEditing
    {
        private static void RequireCurrent(Driveline graph)
        {
            if (graph?.Version != Driveline.FixedAxisVersion)
                throw new InvalidOperationException("Choose a current driveline graph to edit its topology.");
        }

        internal static string[] ParameterNames(string type)
        {
            switch (type)
            {
                case "engine": return new[] { "inertia", "friction", "dynamicFriction" };
                case "clutch": return new[] { "engageRPMStart", "engageRPMEnd", "lockTorque" };
                case "cvt": return new[] { "minGearRatio", "maxGearRatio", "dynamicFriction", "parkLockTorque" };
                case "splitter": return new[] { "lockTorque", "primaryOutputID", "defaultVirtualInertia" };
                case "differential": return new[] { "gearRatio" };
                case "reduction":
                case "shaft": return new[] { "gearRatio", "direction" };
                case "wheel": return Array.Empty<string>();
                default: throw new InvalidOperationException("Choose a supported device type.");
            }
        }

        private static void CheckType(Driveline graph, string type, DriveDevice changing)
        {
            if (!Driveline.DeviceTypes.Contains(type))
                throw new InvalidOperationException("Choose a supported device type.");
            if ((type == "engine" || type == "cvt") && graph.Devices.Any(d => d != changing && d.Type == type))
                throw new InvalidOperationException("The graph already has a device of this type.");
        }

        internal static string CheckOwner(Driveline graph, DriveDevice device, ComponentDefinition owner)
        {
            if (owner == null) return device.Wheel;
            if (owner.Representation == "visual_only" || owner.Template == "calibrated_frame" ||
                owner.MvpRole == "frame" || owner.MvpRole == Driveline.ShaftRole || Driveline.IsLegacyShaftRole(owner.MvpRole) ||
                graph.Shafts.Any(s => s.Component == owner.Id))
                throw new InvalidOperationException("Choose a physical housing or wheel CAD group.");
            if (device.Type != "wheel") return null;
            var corner = new[] { "FL", "FR", "RL", "RR" }
                .SingleOrDefault(c => owner.MvpRole == c.ToLowerInvariant() + "_wheel");
            if (corner == null || (device.Wheel != null && device.Wheel != corner))
                throw new InvalidOperationException("Choose the CAD group for this suspension wheel.");
            if (graph.Devices.Any(d => d != device && d.Type == "wheel" && d.Wheel == corner))
                throw new InvalidOperationException("This suspension wheel already has a driveline device.");
            return corner;
        }

        private static IEnumerable<(string direction, int index)> Sockets(string type)
        {
            if (type != "engine") yield return ("input", 1);
            if (type != "wheel") yield return ("output", 1);
            if (type == "differential" || type == "splitter") yield return ("output", 2);
        }

        private static void AddPort(Driveline graph, DriveDevice device, string direction, int index)
        {
            var name = direction + " " + index;
            var end = new DriveEndpoint { Name = device.Name + " " + name, Component = device.Component };
            graph.Endpoints.Add(end);
            device.Ports.Add(new DrivePort { Name = name, Direction = direction, Index = index, Endpoint = end.Id });
        }

        internal static DriveDevice AddDevice(Driveline graph, string type, ComponentDefinition owner = null)
        {
            RequireCurrent(graph);
            CheckType(graph, type, null);
            var label = type == "cvt" ? "CVT" : char.ToUpperInvariant(type[0]) + type.Substring(1);
            var device = new DriveDevice { Name = owner?.Name ?? label, Type = type, Component = owner?.Id };
            device.Wheel = CheckOwner(graph, device, owner);
            foreach (var socket in Sockets(type)) AddPort(graph, device, socket.direction, socket.index);
            graph.Devices.Add(device);
            return device;
        }

        private static IEnumerable<string> Neighbours(Driveline graph, string end)
        {
            foreach (var shaft in graph.Shafts)
                if (shaft.A == end || shaft.B == end) yield return shaft.A == end ? shaft.B : shaft.A;
            foreach (var link in graph.Connections)
                if (link.A == end || link.B == end) yield return link.A == end ? link.B : link.A;
        }

        private static DriveDevice DeviceAt(Driveline graph, string end) =>
            graph.Devices.SingleOrDefault(d => d.Ports.Any(p => p.Endpoint == end));

        private static DriveDevice RequirePort(Driveline graph, string end, string direction)
        {
            var device = DeviceAt(graph, end);
            if (device == null || !device.Ports.Any(p => p.Endpoint == end && p.Direction == direction) ||
                !graph.Endpoints.Any(e => e.Id == end))
                throw new InvalidOperationException("Choose an existing " + direction + " port.");
            return device;
        }

        private static bool CanReach(Driveline graph, string fromInput, string toOutput)
        {
            var pending = new Stack<string>();
            var visited = new HashSet<string>();
            pending.Push(fromInput);
            while (pending.Count > 0)
            {
                var end = pending.Pop();
                if (end == toOutput) return true;
                if (end == null || !visited.Add(end)) continue;
                var device = DeviceAt(graph, end);
                if (device != null && device.Ports.Any(p => p.Direction == "input" && p.Endpoint == end))
                {
                    foreach (var output in device.Ports.Where(p => p.Direction == "output")) pending.Push(output.Endpoint);
                }
                else
                {
                    foreach (var next in Neighbours(graph, end)) pending.Push(next);
                }
            }
            return false;
        }

        private static string TorqueKind(DriveDevice a, DriveDevice b) =>
            a?.Component != null && a.Component == b?.Component ? "internal" : "direct";

        internal static string Connect(Driveline graph, string outputEndpoint, string inputEndpoint)
        {
            RequireCurrent(graph);
            var source = RequirePort(graph, outputEndpoint, "output");
            var target = RequirePort(graph, inputEndpoint, "input");
            if (source == target || CanReach(graph, inputEndpoint, outputEndpoint))
                throw new InvalidOperationException("Connecting these ports would create a torque cycle.");
            if (Neighbours(graph, outputEndpoint).Any() || Neighbours(graph, inputEndpoint).Any())
                throw new InvalidOperationException("Choose two free ports, or disconnect the existing wire.");
            if ((target.Type == "clutch") != (source.Type == "engine"))
                throw new InvalidOperationException("Connect the combustion engine directly to a launch clutch, then connect the CVT or shaft after the clutch.");
            if (target.Type == "wheel")
            {
                var shaft = new DriveShaft { Name = target.Name + " halfshaft", Representation = "ideal", A = outputEndpoint, B = inputEndpoint };
                graph.Shafts.Add(shaft);
                return shaft.Id;
            }
            var link = new DriveConnection { Name = "Torque connection", A = outputEndpoint, B = inputEndpoint, Kind = TorqueKind(source, target) };
            graph.Connections.Add(link);
            return link.Id;
        }

        private static (DriveEndpoint output, DriveConnection link, DriveShaft shaft, DriveDevice next) ClutchlessRoute(Driveline graph, string engineId)
        {
            if (graph?.Version != Driveline.FixedAxisVersion || graph.Devices.Any(d => d.Type == "clutch"))
                return default;
            var engine = graph.Devices.FirstOrDefault(d => d.Id == engineId && d.Type == "engine");
            var outputs = engine?.Ports.Where(p => p.Direction == "output").ToArray();
            if (outputs == null || outputs.Length != 1 || string.IsNullOrEmpty(engine.Component)) return default;
            var output = graph.Endpoints.FirstOrDefault(e => e.Id == outputs[0].Endpoint);
            if (output == null) return default;
            var links = graph.Connections.Where(c => c.A == output.Id || c.B == output.Id).ToArray();
            var shafts = graph.Shafts.Where(s => s.A == output.Id || s.B == output.Id).ToArray();
            if (links.Length + shafts.Length != 1) return default;
            var link = links.SingleOrDefault();
            var shaft = shafts.SingleOrDefault();
            if (link != null && link.Kind != "direct" && link.Kind != "internal" || shaft != null && shaft.Representation != "fixed_axis")
                return default;
            var nextId = link == null ? null : link.A == output.Id ? link.B : link.A;
            var next = nextId == null ? null : DeviceAt(graph, nextId);
            if (link != null && (next == null || next == engine || next.Type == "wheel" || string.IsNullOrEmpty(next.Component) ||
                !next.Ports.Any(p => p.Endpoint == nextId && p.Direction == "input"))) return default;
            return (output, link, shaft, next);
        }

        internal static string LaunchClutchPreview(Driveline graph, string engineId, VehicleProject project)
        {
            var (output, _, shaft, next) = ClutchlessRoute(graph, engineId);
            if (output == null) return null;
            var owner = project.Components.FirstOrDefault(c => c.Id == (shaft == null ? next.Component : output.Component));
            if (owner == null) return null;
            try { CheckOwner(graph, new DriveDevice { Type = "clutch" }, owner); }
            catch (InvalidOperationException) { return null; }
            var engine = graph.Devices.Single(d => d.Id == engineId);
            var destination = shaft?.Name ?? LaunchClutchDestination(next);
            return "Add the standard centrifugal launch clutch between " + engine.Name + " and " + destination
                + ". It will use the " + owner.Name + " housing. Apply the draft to save the change.";
        }

        internal static string LaunchClutchDestination(DriveDevice device)
        {
            var name = string.IsNullOrWhiteSpace(device.Name) ? device.Type : device.Name;
            return device.Type == "cvt" && name.IndexOf("CVT", StringComparison.OrdinalIgnoreCase) < 0 ? name + " (CVT)" : name;
        }

        internal static string InsertLaunchClutch(Driveline graph, string engineId, VehicleProject project)
        {
            var (output, link, shaft, next) = ClutchlessRoute(graph, engineId);
            if (output == null) throw new InvalidOperationException("Connect the launch clutch in the existing driveline inspector.");
            var owner = project.Components.Single(c => c.Id == (shaft == null ? next.Component : output.Component));
            var clutch = AddDevice(graph, "clutch", owner);
            clutch.Name = "Centrifugal launch clutch";
            var input = graph.Endpoints.Single(e => e.Id == clutch.Ports[0].Endpoint);
            var downstream = graph.Endpoints.Single(e => e.Id == clutch.Ports[1].Endpoint);
            input.Name = clutch.Name + " input";
            downstream.Name = clutch.Name + " output";
            if (shaft != null)
            {
                // Keep old physical routes on the original housing and retain any port datum used as a shaft centre.
                downstream.Anchor = output.Anchor;
                downstream.AxisAnchor = output.AxisAnchor;
                downstream.Joint = output.Joint;
                downstream.Position = output.Position?.ToArray();
                downstream.Axis = output.Axis?.ToArray();
                downstream.Member = output.Member;
                ReplaceEnd(shaft, output.Id, downstream.Id);
            }
            else
            {
                if (link.A == output.Id) link.A = downstream.Id;
                else link.B = downstream.Id;
                link.Kind = TorqueKind(clutch, next);
            }
            Connect(graph, output.Id, input.Id);
            return clutch.Id;
        }

        private static void ChangeEndpointOwner(DriveEndpoint endpoint, string ownerId)
        {
            if (endpoint.Component == ownerId) return;
            endpoint.Component = ownerId;
            endpoint.Member = null;
            endpoint.Anchor = endpoint.AxisAnchor = endpoint.Joint = null;
            endpoint.Position = endpoint.Axis = null;
        }

        internal static void SetOwner(Driveline graph, VehicleProject project, string deviceId, string componentId)
        {
            RequireCurrent(graph);
            var device = graph.Devices.Single(d => d.Id == deviceId);
            var owner = componentId == null ? null : project.Components.Single(c => c.Id == componentId);
            var corner = CheckOwner(graph, device, owner);
            var ends = new HashSet<string>(device.Ports.Select(p => p.Endpoint));
            var affected = graph.Connections.Where(l => ends.Contains(l.A) || ends.Contains(l.B))
                .Select(l => (link: l, a: DeviceAt(graph, l.A), b: DeviceAt(graph, l.B))).ToList();
            device.Component = componentId;
            device.Wheel = corner;
            foreach (var end in graph.Endpoints.Where(e => ends.Contains(e.Id))) ChangeEndpointOwner(end, componentId);
            foreach (var wire in affected)
                if (wire.link.Kind == "internal" || wire.link.Kind == "direct") wire.link.Kind = TorqueKind(wire.a, wire.b);
        }

        internal static void SetType(Driveline graph, string deviceId, string type)
        {
            RequireCurrent(graph);
            var device = graph.Devices.Single(d => d.Id == deviceId);
            if (device.Type == type) return;
            CheckType(graph, type, device);
            if (device.Ports.Any(p => Neighbours(graph, p.Endpoint).Any()))
                throw new InvalidOperationException("Disconnect this device's wires before changing its type.");
            if ((device.Type == "wheel" || type == "wheel") && device.Component != null)
                throw new InvalidOperationException("Clear the CAD owner before changing between a wheel and a mounted device.");
            var wanted = Sockets(type).ToList();
            var unused = device.Ports.Where(p => !wanted.Contains((p.Direction, p.Index))).ToList();
            device.Ports.RemoveAll(unused.Contains);
            RemoveUnusedEndpoints(graph, new HashSet<string>(unused.Select(p => p.Endpoint)));
            device.Type = type;
            device.Wheel = null;
            var compatible = ParameterNames(type);
            foreach (var key in device.Parameters.Keys.Except(compatible).ToList()) device.Parameters.Remove(key);
            foreach (var socket in wanted)
                if (!device.Ports.Any(p => p.Direction == socket.direction && p.Index == socket.index))
                    AddPort(graph, device, socket.direction, socket.index);
        }

        private static IEnumerable<DriveShaft> AtJunction(Driveline graph, string id) =>
            graph.Shafts.Where(s => s.Representation == "fixed_axis" && (s.A == id || s.B == id));

        private static void RepairJunction(Driveline graph, string id)
        {
            if (DeviceAt(graph, id) != null) return;
            var endpoint = graph.Endpoints.SingleOrDefault(e => e.Id == id);
            if (endpoint == null) return;
            var owners = AtJunction(graph, id).Select(s => s.Component).Where(c => c != null).ToList();
            if (!owners.Contains(endpoint.Component)) ChangeEndpointOwner(endpoint, owners.FirstOrDefault());
        }

        internal static void SetJunctionOwner(Driveline graph, string endpointId, string componentId)
        {
            RequireCurrent(graph);
            if (DeviceAt(graph, endpointId) != null || componentId == null ||
                !AtJunction(graph, endpointId).Any(s => s.Component == componentId))
                throw new InvalidOperationException("Choose one of the adjoining shaft groups for the shared centre.");
            ChangeEndpointOwner(graph.Endpoints.Single(e => e.Id == endpointId), componentId);
        }

        internal static string AssignShaft(Driveline graph, VehicleProject project, string edgeId, bool isShaft, string componentId)
        {
            RequireCurrent(graph);
            var shaft = isShaft ? graph.Shafts.Single(s => s.Id == edgeId) : null;
            var owner = componentId == null ? null : project.Components.Single(c => c.Id == componentId);
            if (owner != null && (owner.MvpRole != Driveline.ShaftRole || owner.Representation == "visual_only" ||
                graph.Devices.Any(d => d.Component == owner.Id) || graph.Shafts.Any(s => s != shaft && s.Component == owner.Id)))
                throw new InvalidOperationException("Choose a separate physical Driveshaft group for each section.");
            if (shaft == null)
            {
                var link = graph.Connections.Single(l => l.Id == edgeId);
                var a = DeviceAt(graph, link.A);
                var b = DeviceAt(graph, link.B);
                if (a == null || b == null || (link.Kind != "direct" && link.Kind != "internal"))
                    throw new InvalidOperationException("Select a torque connection between device ports.");
                bool reversed = a.Ports.Any(port => port.Endpoint == link.A && port.Direction == "input");
                var input = RequirePort(graph, reversed ? link.A : link.B, "input");
                var output = RequirePort(graph, reversed ? link.B : link.A, "output");
                if (output.Type == "wheel")
                    throw new InvalidOperationException("Connect a device output to a wheel input.");
                if (input.Type == "clutch") throw new InvalidOperationException("Connect the clutch directly to the engine.");
                shaft = new DriveShaft { Name = owner?.Name ?? "Shaft section", A = link.A, B = link.B,
                    Representation = input.Type == "wheel" ? "ideal" : "fixed_axis" };
                if (!graph.Shafts.Any(s => s.Id == link.Id)) shaft.Id = link.Id;
                graph.Connections.Remove(link);
                graph.Shafts.Add(shaft);
            }
            if (shaft.Representation != "ideal" && shaft.Representation != "fixed_axis")
                throw new InvalidOperationException("Select a fixed-axis shaft or suspension halfshaft.");
            if(shaft.Component!=componentId)shaft.Measurement=null;
            shaft.Component = componentId;
            RepairJunction(graph, shaft.A);
            RepairJunction(graph, shaft.B);
            return shaft.Id;
        }

        internal static string MakeDirect(Driveline graph, string edgeId)
        {
            RequireCurrent(graph);
            var shaft = graph.Shafts.Single(s => s.Id == edgeId);
            var a = DeviceAt(graph, shaft.A);
            var b = DeviceAt(graph, shaft.B);
            if (a == null || b == null || a.Type == "wheel" || b.Type == "wheel" || shaft.Representation != "fixed_axis")
                throw new InvalidOperationException("Only a single shaft between mounted device ports can become torque-only.");
            var link = new DriveConnection { Name = "Torque connection", A = shaft.A, B = shaft.B, Kind = TorqueKind(a, b) };
            if (!graph.Connections.Any(c => c.Id == shaft.Id)) link.Id = shaft.Id;
            graph.Shafts.Remove(shaft);
            graph.Connections.Add(link);
            return link.Id;
        }

        private static string OtherEnd(DriveShaft shaft, string end) => shaft.A == end ? shaft.B : shaft.A;
        private static void ReplaceEnd(DriveShaft shaft, string oldEnd, string newEnd)
        {
            if (shaft.A == oldEnd) shaft.A = newEnd;
            else shaft.B = newEnd;
        }

        // Imported sections can store their A/B endpoints in either direction.
        internal static (string input, string output) ShaftEnds(Driveline graph, DriveShaft shaft)
        {
            if (graph?.Version != Driveline.FixedAxisVersion || shaft == null ||
                (shaft.Representation != "fixed_axis" && shaft.Representation != "ideal")) return default;

            var portA = ShaftPortDirection(graph, shaft, shaft.A);
            var portB = ShaftPortDirection(graph, shaft, shaft.B);
            if (portA == "output" && portB == "input") return (shaft.A, shaft.B);
            if (portB == "output" && portA == "input") return (shaft.B, shaft.A);
            return default;
        }

        private static string ShaftPortDirection(Driveline graph, DriveShaft shaft, string end)
        {
            var seen = new HashSet<DriveShaft> { shaft };
            var section = shaft;
            while (!string.IsNullOrEmpty(end) && graph.Endpoints.Any(e => e.Id == end))
            {
                var ports = graph.Devices.SelectMany(d => d.Ports).Where(p => p.Endpoint == end).Take(2).ToList();
                if (ports.Count != 0) return ports.Count == 1 ? ports[0].Direction : null;
                if (shaft.Representation != "fixed_axis") break;

                var next = AtJunction(graph, end).Where(s => s != section).Take(2).ToList();
                if (next.Count != 1 || !seen.Add(next[0])) break;
                section = next[0];
                end = OtherEnd(section, end);
            }
            return null;
        }

        internal static string Split(Driveline graph, string shaftId)
        {
            RequireCurrent(graph);
            var shaft = graph.Shafts.Single(s => s.Id == shaftId);
            if (shaft.Representation != "fixed_axis")
                throw new InvalidOperationException("Only fixed-axis shafts can have shared centres.");
            var portA = ShaftPortDirection(graph, shaft, shaft.A);
            if (portA != "output" && portA != "input")
                throw new InvalidOperationException("Repair the shaft route before changing its sections.");
            var downstream = portA == "output" ? shaft.B : shaft.A;
            var centre = new DriveEndpoint { Name = "Shared shaft centre", Component = shaft.Component };
            var extension = new DriveShaft { Name = "Shaft section", Representation = "fixed_axis", A = centre.Id, B = downstream };
            ReplaceEnd(shaft, downstream, centre.Id);
            graph.Endpoints.Add(centre);
            graph.Shafts.Add(extension);
            RepairJunction(graph, downstream);
            return centre.Id;
        }

        private static void RemoveUnusedEndpoints(Driveline graph, HashSet<string> candidates)
        {
            candidates.ExceptWith(graph.Devices.SelectMany(d => d.Ports).Select(p => p.Endpoint));
            candidates.ExceptWith(graph.Shafts.SelectMany(s => new[] { s.A, s.B }));
            candidates.ExceptWith(graph.Connections.SelectMany(l => new[] { l.A, l.B }));
            graph.Endpoints.RemoveAll(e => candidates.Contains(e.Id));
        }

        private static void RemoveDevice(Driveline graph, DriveDevice device)
        {
            var pending = new Stack<string>(device.Ports.Select(p => p.Endpoint));
            var otherPorts = new HashSet<string>(graph.Devices.Where(d => d != device).SelectMany(d => d.Ports).Select(p => p.Endpoint));
            var ends = new HashSet<string>();
            while (pending.Count > 0)
            {
                var end = pending.Pop();
                if (end == null || otherPorts.Contains(end) || !ends.Add(end)) continue;
                foreach (var next in Neighbours(graph, end)) pending.Push(next);
            }
            graph.Connections.RemoveAll(l => ends.Contains(l.A) || ends.Contains(l.B));
            graph.Shafts.RemoveAll(s => ends.Contains(s.A) || ends.Contains(s.B));
            graph.Devices.Remove(device);
            RemoveUnusedEndpoints(graph, ends);
        }

        private static void RemoveSection(Driveline graph, DriveShaft shaft)
        {
            var ends = new[] { shaft.A, shaft.B };
            var junction = ends.FirstOrDefault(e => DeviceAt(graph, e) == null && AtJunction(graph, e).Any(s => s != shaft));
            if (junction != null)
            {
                var adjacent = AtJunction(graph, junction).Single(s => s != shaft);
                var keep = OtherEnd(shaft, junction);
                ReplaceEnd(adjacent, junction, keep);
            }
            graph.Shafts.Remove(shaft);
            RemoveUnusedEndpoints(graph, new HashSet<string>(ends));
            if (junction != null) RepairJunction(graph, OtherEnd(shaft, junction));
        }

        internal static void Remove(Driveline graph, string kind, string selectedId)
        {
            RequireCurrent(graph);
            switch (kind)
            {
                case "device":
                    RemoveDevice(graph, graph.Devices.Single(d => d.Id == selectedId));
                    break;
                case "shaft":
                    RemoveSection(graph, graph.Shafts.Single(s => s.Id == selectedId));
                    break;
                case "connection":
                    graph.Connections.Remove(graph.Connections.Single(l => l.Id == selectedId));
                    break;
                case "endpoint":
                    if (DeviceAt(graph, selectedId) != null || Neighbours(graph, selectedId).Any())
                        throw new InvalidOperationException("Select the device or shaft section to remove.");
                    graph.Endpoints.Remove(graph.Endpoints.Single(e => e.Id == selectedId));
                    break;
                default:
                    throw new InvalidOperationException("Select a graph item to remove.");
            }
        }
    }
}
