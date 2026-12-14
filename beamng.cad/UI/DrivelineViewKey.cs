using System;
using System.Linq;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    // Reviewed record IDs are unique within each collection. The editor also
    // needs a key that identifies which collection to inspect and lay out.
    internal static class DrivelineViewKey
    {
        internal static string For(Driveline graph, string kind, string id)
        {
            if (graph == null || string.IsNullOrEmpty(id)) return id;
            bool shared = kind != "device" && graph.Devices.Any(d => d.Id == id)
                || kind != "endpoint" && graph.Endpoints.Any(e => e.Id == id)
                || kind != "shaft" && graph.Shafts.Any(s => s.Id == id)
                || kind != "connection" && graph.Connections.Any(c => c.Id == id);
            return shared || id.Contains(":") ? kind + ":" + id : id;
        }

        internal static string Kind(string key)
        {
            int separator = key?.IndexOf(':') ?? -1;
            return separator < 0 ? null : key.Substring(0, separator);
        }

        internal static string Raw(string key)
        {
            int separator = key?.IndexOf(':') ?? -1;
            return separator < 0 ? key : key.Substring(separator + 1);
        }
    }
}
