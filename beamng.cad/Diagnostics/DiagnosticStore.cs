using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Linq;
using System.Runtime.Serialization;
using System.Text.RegularExpressions;

namespace BeamNG.Cad.Diagnostics
{
    [DataContract]
    internal sealed class DiagnosticSessionSummary
    {
        [DataMember(Name="session_id")] public string SessionId;
        [DataMember(Name="state")] public string StateName;
        [DataMember(Name="last_stage", EmitDefaultValue=false)] public string LastStage;
        [DataMember(Name="last_operation_id", EmitDefaultValue=false)] public string LastOperationId;
        [DataMember(Name="last_native_stage", EmitDefaultValue=false)] public string LastNativeStage;
        [DataMember(Name="unfinished_operations")] public int UnfinishedOperations;
        [DataMember(Name="skipped_records")] public int SkippedRecords;
        [DataMember(Name="truncated")] public bool Truncated;
        public DiagnosticSessionState State { get; internal set; }
    }

    internal sealed class DiagnosticExportResult
    {
        public bool Success { get; internal set; }
        public int SessionCount { get; internal set; }
        public int RecordCount { get; internal set; }
        public int SkippedCount { get; internal set; }
        public string ErrorCode { get; internal set; }
    }

    internal static class DiagnosticStore
    {
        internal const int MaxRecordBytes = 8192;
        private const long MaxReadBytes = 64L * 1024 * 1024;
        private static readonly Regex SessionName = new Regex(@"\Asession-([0-9a-f]{32})\z");
        private static readonly Regex SegmentName = new Regex(@"\Aevents-[0-9]{8}\.jsonl\z");

        internal static bool SafeCreationPath(string path)
        {
            try
            {
                for (var directory = new DirectoryInfo(path); directory != null; directory = directory.Parent)
                {
                    FileAttributes attributes;
                    try { attributes = File.GetAttributes(directory.FullName); }
                    catch (FileNotFoundException) { continue; }
                    catch (DirectoryNotFoundException) { continue; }
                    if ((attributes & FileAttributes.ReparsePoint) != 0 || (attributes & FileAttributes.Directory) == 0) return false;
                }
                return true;
            }
            catch (Exception) { return false; }
        }

        // Refuse reparse points for both export and deletion, including ancestor folders.
        // Logs are a private local store, not a way to browse or copy arbitrary files.
        internal static bool SafeDirectory(string path)
        {
            try
            {
                for (var directory = new DirectoryInfo(path); directory != null; directory = directory.Parent)
                    if (!directory.Exists || (directory.Attributes & FileAttributes.ReparsePoint) != 0) return false;
                return true;
            }
            catch (Exception) { return false; }
        }
        private static bool SafeFile(string path)
        {
            try { return File.Exists(path) && (File.GetAttributes(path) & (FileAttributes.ReparsePoint | FileAttributes.Directory)) == 0; }
            catch (Exception) { return false; }
        }
        internal static FileStream CatalogLock(string root)
        {
            try
            {
                var path = Path.Combine(root, ".catalog.lock");
                if (!SafeDirectory(root) || (File.Exists(path) && !SafeFile(path)) || Directory.Exists(path)) return null;
                return new FileStream(path, FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
            }
            catch (Exception) { return null; }
        }
        internal static IEnumerable<string> SegmentFiles(string directory) => Directory.EnumerateFiles(directory)
            .Where(p => SegmentName.IsMatch(Path.GetFileName(p)) && SafeFile(p)).OrderBy(p => p, StringComparer.Ordinal);

        private static string[] SessionDirectories(string root) => Directory.EnumerateDirectories(root)
            .Where(p => SessionName.IsMatch(Path.GetFileName(p)) && SafeDirectory(p)).Take(128).ToArray();

        private static DateTime LastWrite(string directory)
        {
            try { return SegmentFiles(directory).Select(File.GetLastWriteTimeUtc).DefaultIfEmpty(Directory.GetLastWriteTimeUtc(directory)).Max(); }
            catch (Exception) { return DateTime.MaxValue; }
        }

        private static FileStream Lease(string directory, out DiagnosticSessionState state)
        {
            state = DiagnosticSessionState.Unavailable;
            try
            {
                if (!SafeDirectory(directory)) return null;
                var path = Path.Combine(directory, ".lease");
                if (!SafeFile(path)) return null;
                // Probes may coexist with other probes. The writer holds FileShare.None,
                // so only its lifetime blocks this open; an export must not look alive.
                var lease = new FileStream(path, FileMode.Open, FileAccess.ReadWrite, FileShare.ReadWrite | FileShare.Delete);
                state = DiagnosticSessionState.Interrupted;
                return lease;
            }
            catch (IOException) { state = DiagnosticSessionState.Active; return null; }
            catch (Exception) { return null; }
        }

        internal static bool MakeRoom(string root, DiagnosticOptions options)
        {
            var directories = SessionDirectories(root).OrderBy(LastWrite).ToList();
            foreach (var directory in directories.ToArray())
                if (DateTime.UtcNow - LastWrite(directory) > options.Retention && DeleteSession(directory)) directories.Remove(directory);
            foreach (var directory in directories.ToArray())
            {
                if (directories.Count < options.MaxSessions) break;
                if (DeleteSession(directory)) directories.Remove(directory);
            }
            // When all slots are live or unavailable, disable the new logger. Never grow
            // beyond the quota or evict another SolidWorks instance's active session.
            return directories.Count < options.MaxSessions;
        }

        private static bool DeleteSession(string directory)
        {
            try
            {
                // A process can die between creating its unique directory and opening
                // the lease. Admission holds the catalog lock, so an empty orphan is safe
                // to retire; nonempty directories without a valid lease remain untouched.
                if (SafeDirectory(directory) && !Directory.EnumerateFileSystemEntries(directory).Any())
                { Directory.Delete(directory, false); return true; }
                using (var lease = Lease(directory, out var state))
                {
                    if (lease == null) return false;
                    var entries = Directory.EnumerateFileSystemEntries(directory).ToArray();
                    if (entries.Any(p => !SafeFile(p) || (Path.GetFileName(p) != ".lease" && !SegmentName.IsMatch(Path.GetFileName(p))))) return false;
                    foreach (var path in SegmentFiles(directory)) File.Delete(path);
                }
                File.Delete(Path.Combine(directory, ".lease"));
                Directory.Delete(directory, false);
                return true;
            }
            catch (Exception) { return false; }
        }

        public static List<DiagnosticSessionSummary> ReadSessions(string root)
        {
            var summaries = new List<DiagnosticSessionSummary>();
            try
            {
                if (!SafeDirectory(root)) return summaries;
                long remaining = MaxReadBytes;
                foreach (var directory in SessionDirectories(root).OrderByDescending(LastWrite).Take(64))
                {
                    using (var lease = Lease(directory, out var state))
                        summaries.Add(Read(directory, state, ref remaining).Summary);
                }
            }
            catch (Exception) { }
            return summaries;
        }

        private sealed class Snapshot
        {
            internal DiagnosticSessionSummary Summary;
            internal List<DiagnosticRecord> Records = new List<DiagnosticRecord>();
        }

        private static Snapshot Read(string directory, DiagnosticSessionState state, ref long remaining)
        {
            var id = Path.GetFileName(directory).Substring("session-".Length);
            var snapshot = new Snapshot { Summary = new DiagnosticSessionSummary { SessionId = id, State = state } };
            var summary = snapshot.Summary;
            try
            {
                // Newest bounded segments only; each line has a hard allocation limit.
                var all = SegmentFiles(directory).ToArray();
                summary.Truncated = all.Length > 8 || (all.Length > 0 && !Path.GetFileName(all[0]).Equals("events-00000001.jsonl", StringComparison.Ordinal));
                long previous = 0;
                foreach (var path in all.Skip(Math.Max(0, all.Length - 8)))
                {
                    if (remaining <= 0) { summary.Truncated = true; break; }
                    try
                    {
                        using (var input = new FileStream(path, FileMode.Open, FileAccess.Read, FileShare.ReadWrite | FileShare.Delete))
                        using (var line = new MemoryStream())
                        {
                            bool oversized = false;
                            long read = 0;
                            int next;
                            while (remaining > 0 && read < 4L * 1024 * 1024 && (next = input.ReadByte()) != -1)
                            {
                                remaining--; read++;
                                if (next != '\n')
                                {
                                    if (line.Length < MaxRecordBytes) line.WriteByte((byte)next); else oversized = true;
                                    continue;
                                }
                                if (oversized) summary.SkippedRecords++;
                                else
                                {
                                    try
                                    {
                                        var record = DiagnosticRecord.Sanitize(DiagnosticRecord.Decode(line.ToArray()), id);
                                        if (record == null || record.Sequence <= previous) summary.SkippedRecords++;
                                        else { previous = record.Sequence; snapshot.Records.Add(record); }
                                    }
                                    catch (Exception) { summary.SkippedRecords++; }
                                }
                                line.SetLength(0); oversized = false;
                            }
                            if (line.Length > 0 || oversized || input.Position < input.Length)
                            { summary.SkippedRecords++; summary.Truncated = true; }
                        }
                    }
                    catch (Exception) { summary.SkippedRecords++; summary.Truncated = true; }
                }
                var records = snapshot.Records;
                var pending = new Dictionary<string, DiagnosticRecord>();
                var operations = new HashSet<string>();
                var endedOperations = new HashSet<string>();
                foreach (var record in records)
                {
                    if (record.OperationId != null && !endedOperations.Contains(record.OperationId)) operations.Add(record.OperationId);
                    if (record.Kind == "operation_end") { operations.Remove(record.OperationId); endedOperations.Add(record.OperationId); }
                    if (record.Kind == "native_enter") pending[record.CallId] = record;
                    if (record.Kind == "native_return" || record.Kind == "native_error") pending.Remove(record.CallId);
                }
                var latest = pending.Values.OrderBy(r => r.Sequence).LastOrDefault() ?? records.LastOrDefault(r => r.Stage != null && r.OperationId != null);
                summary.LastStage = latest?.Stage;
                summary.LastOperationId = latest?.OperationId;
                summary.LastNativeStage = records.LastOrDefault(r => r.Kind == "native_enter")?.Stage;
                summary.UnfinishedOperations = operations.Count;
                if (state == DiagnosticSessionState.Interrupted && records.LastOrDefault()?.Kind == "session_end") summary.State = DiagnosticSessionState.Completed;
                if (records.Count == 0 && state != DiagnosticSessionState.Active) summary.State = DiagnosticSessionState.Unavailable;
            }
            catch (Exception) { summary.State = DiagnosticSessionState.Unavailable; summary.Truncated = true; }
            summary.StateName = summary.State.ToString();
            return snapshot;
        }

        [DataContract]
        private sealed class ExportManifest
        {
            [DataMember(Name="format")] public string Format = "beamng-cad-sanitized-diagnostics";
            [DataMember(Name="version")] public int Version = 1;
            [DataMember(Name="sessions")] public List<DiagnosticSessionSummary> Sessions = new List<DiagnosticSessionSummary>();
        }

        // Only this reconstructed ZIP is shareable. Legacy progress logs, worker stdout,
        // project receipts and arbitrary files are intentionally outside the export set.
        public static DiagnosticExportResult Export(string root, string destination)
        {
            var result = new DiagnosticExportResult();
            string temporary = null;
            try
            {
                root = Path.GetFullPath(root);
                destination = Path.GetFullPath(destination);
                if (!SafeDirectory(root) || !SafeDirectory(Path.GetDirectoryName(destination)) ||
                    destination.StartsWith(root.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar) + Path.DirectorySeparatorChar, StringComparison.OrdinalIgnoreCase) ||
                    (File.Exists(destination) && !SafeFile(destination)) || Directory.Exists(destination))
                { result.ErrorCode = "unsafe_destination_or_store"; return result; }
                temporary = Path.Combine(Path.GetDirectoryName(destination), ".beamng-diagnostics-" + Guid.NewGuid().ToString("N") + ".tmp");
                var manifest = new ExportManifest();
                long remaining = MaxReadBytes;
                using (var output = new FileStream(temporary, FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None))
                {
                    using (var archive = new ZipArchive(output, ZipArchiveMode.Create, true))
                    {
                        foreach (var directory in SessionDirectories(root).OrderByDescending(LastWrite).Take(64))
                        {
                            using (var lease = Lease(directory, out var state))
                            {
                                var snapshot = Read(directory, state, ref remaining);
                                if (snapshot.Records.Count == 0) { result.SkippedCount += Math.Max(1, snapshot.Summary.SkippedRecords); continue; }
                                var entry = archive.CreateEntry("sessions/" + snapshot.Summary.SessionId + "/events.jsonl", CompressionLevel.Optimal);
                                using (var content = entry.Open())
                                    foreach (var record in snapshot.Records)
                                    {
                                        var bytes = DiagnosticRecord.Encode(record, typeof(DiagnosticRecord));
                                        content.Write(bytes, 0, bytes.Length); result.RecordCount++;
                                    }
                                manifest.Sessions.Add(snapshot.Summary);
                                result.SkippedCount += snapshot.Summary.SkippedRecords;
                            }
                        }
                        using (var content = archive.CreateEntry("summary.json", CompressionLevel.Optimal).Open())
                        {
                            var bytes = DiagnosticRecord.Encode(manifest, typeof(ExportManifest));
                            content.Write(bytes, 0, bytes.Length);
                        }
                    }
                    output.Flush(true);
                }
                // Publish only a complete archive. A failed export preserves an existing
                // destination; the Save dialog owns the user's overwrite decision.
                if (File.Exists(destination)) File.Replace(temporary, destination, null); else File.Move(temporary, destination);
                temporary = null; result.Success = true; result.SessionCount = manifest.Sessions.Count;
            }
            catch (Exception) { result.ErrorCode = "export_unavailable"; }
            finally { if (temporary != null) try { File.Delete(temporary); } catch (Exception) { } }
            return result;
        }
    }
}
