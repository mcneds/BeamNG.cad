using System;
using System.Collections.Generic;
using System.IO;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Web.Script.Serialization;

namespace BeamNG.Cad.Preparation
{
    // The returned paths refer to bytes verified in the capture's own directory.
    internal sealed class CaptureManifest
    {
        public string Snapshot { get; private set; }
        public string ProjectId { get; private set; }
        public string Configuration { get; private set; }
        public IReadOnlyDictionary<string, string> Artifacts { get; private set; }

        private static string Text(IDictionary<string, object> record, string key) =>
            record.TryGetValue(key, out var value) ? value as string : null;

        private static string Hash(Stream stream)
        {
            using (var sha = SHA256.Create())
                return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-", "").ToLowerInvariant();
        }

        private static void Require(bool condition, string code, string target)
        {
            if (!condition) throw new InvalidDataException(code + ": " + target);
        }

        public static CaptureManifest Open(string manifestPath, string expectedSnapshot = null)
        {
            Require(File.Exists(manifestPath), "missing_manifest", "capture.json");
            var bytes = File.ReadAllBytes(manifestPath);
            string identity;
            using (var stream = new MemoryStream(bytes)) identity = Hash(stream);
            Require(expectedSnapshot == null || identity == expectedSnapshot, "snapshot_mismatch", "capture.json");
            var json = new UTF8Encoding(false, true).GetString(bytes).TrimStart('\ufeff');
            var data = new JavaScriptSerializer().DeserializeObject(json) as IDictionary<string, object>;
            Require(data != null && Text(data, "format") == "beamng.cad.capture", "invalid_manifest", "capture.json");
            Require(data.TryGetValue("version", out var version) && Equals(version, 1), "unsupported_version", "capture.json");
            var project = Text(data, "projectId");
            var config = Text(data, "configuration");
            Require(Regex.IsMatch(project ?? "", @"\A[a-f0-9]{32}\z"), "invalid_project", "capture.json");
            Require(!String.IsNullOrWhiteSpace(config), "missing_configuration", "capture.json");
            data.TryGetValue("files", out var entries);
            var files = entries as object[];
            Require(files != null && files.Length > 0, "missing_inputs", "capture.json");
            var result = new Dictionary<string, string>(StringComparer.Ordinal);
            var paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            var root = Path.GetDirectoryName(Path.GetFullPath(manifestPath));
            foreach (var value in files)
            {
                var entry = value as IDictionary<string, object>;
                Require(entry != null, "invalid_artifact", "capture.json");
                var id = Text(entry, "id");
                var relative = Text(entry, "path");
                Require(Regex.IsMatch(id ?? "", @"\A[A-Za-z0-9_-]+\z") &&
                    Regex.IsMatch(Text(entry, "kind") ?? "", @"\A[A-Za-z0-9_-]+\z"), "invalid_artifact", id);
                Require(relative != null && !String.Equals(relative, "capture.json", StringComparison.OrdinalIgnoreCase),
                    "invalid_path", relative);
                Require(!result.ContainsKey(id) && paths.Add(relative), "duplicate_artifact", id);
                var digest = Text(entry, "sha256");
                Require(Regex.IsMatch(digest ?? "", @"\A[a-f0-9]{64}\z"), "invalid_digest", id);
                var path = root;
                foreach (var part in relative.Split('/'))
                {
                    Require(Regex.IsMatch(part, @"\A[A-Za-z0-9_-][A-Za-z0-9_.-]*\z") && !part.EndsWith(".")
                        && !Regex.IsMatch(part, @"\A(con|prn|aux|nul|com[1-9]|lpt[1-9])(\..*)?\z", RegexOptions.IgnoreCase | RegexOptions.CultureInvariant),
                        "invalid_path", relative);
                    path = Path.Combine(path, part);
                    Require(File.Exists(path) || Directory.Exists(path), "missing_artifact", relative);
                    Require((File.GetAttributes(path) & FileAttributes.ReparsePoint) == 0, "invalid_path", relative);
                }
                Require(File.Exists(path), "missing_artifact", relative);
                using (var stream = File.OpenRead(path)) Require(Hash(stream) == digest, "changed_artifact", id);
                result.Add(id, path);
            }
            return new CaptureManifest { Snapshot = identity, ProjectId = project, Configuration = config, Artifacts = result };
        }
    }
}
