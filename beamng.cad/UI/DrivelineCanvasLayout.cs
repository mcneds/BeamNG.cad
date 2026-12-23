using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Xml;

namespace BeamNG.Cad.UI
{
    internal static class DrivelineCanvasLayout
    {
        [DataContract]
        private sealed class Placement
        {
            [DataMember(Name="id", IsRequired=true)] public string Id;
            [DataMember(Name="x", IsRequired=true)] public float X;
            [DataMember(Name="y", IsRequired=true)] public float Y;
        }

        private static string PathFor(string projectPath) => projectPath + ".driveline-layout.local.json";

        internal static Dictionary<string,PointF> Load(string projectPath,out string warning)
        {
            var positions = new Dictionary<string,PointF>();
            warning = null;
            if (string.IsNullOrEmpty(projectPath) || !File.Exists(PathFor(projectPath))) return positions;
            try
            {
                using (var stream = File.OpenRead(PathFor(projectPath)))
                {
                    var placements = (Placement[])new DataContractJsonSerializer(typeof(Placement[])).ReadObject(stream);
                    foreach (var p in placements ?? Array.Empty<Placement>())
                        if (p!=null && !string.IsNullOrEmpty(p.Id) && IsFinite(p.X) && IsFinite(p.Y))
                            positions[p.Id] = new PointF(p.X,p.Y);
                }
            }
            catch (Exception e) when (e is IOException || e is UnauthorizedAccessException || e is SerializationException || e is XmlException || e is FormatException)
            { warning = "Couldn't read the saved canvas positions. Showing the initial layout."; }
            return positions;
        }

        private static bool IsFinite(float value) => !float.IsNaN(value) && !float.IsInfinity(value);

        internal static void Save(string projectPath,Dictionary<string,PointF> positions,IEnumerable<string> records)
        {
            if (string.IsNullOrEmpty(projectPath)) throw new InvalidOperationException("Save the vehicle project before saving its layout.");
            var active = new HashSet<string>(records);
            var entries = positions.Where(p => active.Contains(p.Key)).OrderBy(p => p.Key,StringComparer.Ordinal)
                .Select(p => new Placement { Id=p.Key,X=p.Value.X,Y=p.Value.Y }).ToArray();
            var path = PathFor(projectPath);
            string temporary = path+"."+Guid.NewGuid().ToString("N")+".tmp";
            try
            {
                using (var stream = File.Create(temporary))
                    new DataContractJsonSerializer(typeof(Placement[])).WriteObject(stream,entries);
                if (File.Exists(path)) File.Replace(temporary,path,null);
                else File.Move(temporary,path);
            }
            finally { if (File.Exists(temporary)) File.Delete(temporary); }
        }
    }
}
