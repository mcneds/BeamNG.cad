using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;
using System.Text.RegularExpressions;

namespace BeamNG.Cad.Diagnostics
{
    internal enum DiagnosticOperationKind { AddInLifecycle, CompanionCreation, WorkerProcess, SavedFileWrite }
    internal enum DiagnosticSource { AddIn, CompanionPanel, ProjectWorkspace, NativeCaller }
    internal enum DiagnosticSessionState { Active, Completed, Interrupted, Unavailable }

    // This is a closed record vocabulary, not a general purpose text logger.
    // Never add arbitrary messages, names, file paths or serialised native objects.
    [DataContract]
    internal sealed class DiagnosticRecord
    {
        [DataMember(Name="schema", Order=0)] public int Schema = 1;
        [DataMember(Name="session_id", Order=1)] public string SessionId;
        [DataMember(Name="sequence", Order=2)] public long Sequence;
        [DataMember(Name="utc", Order=3)] public string Utc;
        [DataMember(Name="kind", Order=4)] public string Kind;
        [DataMember(Name="operation_id", EmitDefaultValue=false)] public string OperationId;
        [DataMember(Name="operation", EmitDefaultValue=false)] public string Operation;
        [DataMember(Name="source", EmitDefaultValue=false)] public string Source;
        [DataMember(Name="stage", EmitDefaultValue=false)] public string Stage;
        [DataMember(Name="call_id", EmitDefaultValue=false)] public string CallId;
        [DataMember(Name="elapsed_ms", EmitDefaultValue=false)] public long? ElapsedMs;
        [DataMember(Name="component_index", EmitDefaultValue=false)] public int? ComponentIndex;
        [DataMember(Name="body_index", EmitDefaultValue=false)] public int? BodyIndex;
        [DataMember(Name="appearance_index", EmitDefaultValue=false)] public int? AppearanceIndex;
        [DataMember(Name="entity_index", EmitDefaultValue=false)] public int? EntityIndex;
        [DataMember(Name="property_index", EmitDefaultValue=false)] public int? PropertyIndex;
        [DataMember(Name="error_code", EmitDefaultValue=false)] public int? ErrorCode;
        [DataMember(Name="warning_code", EmitDefaultValue=false)] public int? WarningCode;
        [DataMember(Name="outcome", EmitDefaultValue=false)] public string Outcome;
        [DataMember(Name="exception_kind", EmitDefaultValue=false)] public string ExceptionKind;
        [DataMember(Name="hresult", EmitDefaultValue=false)] public int? HResult;
        [DataMember(Name="frames", EmitDefaultValue=false)] public DiagnosticFrame[] Frames;
        [DataMember(Name="assembly_version", EmitDefaultValue=false)] public string AssemblyVersion;
        [DataMember(Name="module_id", EmitDefaultValue=false)] public string ModuleId;
        [DataMember(Name="commit", EmitDefaultValue=false)] public string Commit;
        [DataMember(Name="os_version", EmitDefaultValue=false)] public string OsVersion;
        [DataMember(Name="runtime_version", EmitDefaultValue=false)] public string RuntimeVersion;
        [DataMember(Name="host_revision", EmitDefaultValue=false)] public string HostRevision;
        [DataMember(Name="process_bits", EmitDefaultValue=false)] public int? ProcessBits;

        internal static DiagnosticRecord Identity()
        {
            var assembly = typeof(DiagnosticRecord).Assembly;
            var information = assembly.GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
            var commit = information == null ? null : Regex.Match(information, @"\+([0-9a-fA-F]{40}|[0-9a-fA-F]{64})$");
            return new DiagnosticRecord {
                AssemblyVersion = NumericVersion(assembly.GetName().Version?.ToString()),
                ModuleId = assembly.ManifestModule.ModuleVersionId.ToString("N"),
                Commit = commit != null && commit.Success ? commit.Groups[1].Value.ToLowerInvariant() : null,
                OsVersion = NumericVersion(Environment.OSVersion.Version.ToString()),
                RuntimeVersion = NumericVersion(Environment.Version.ToString()), ProcessBits = IntPtr.Size * 8
            };
        }

        internal static string NumericVersion(string value)
        {
            // Version getters can return arbitrary host text; never persist it verbatim.
            if (value == null || value.Length > 40 || !Regex.IsMatch(value, @"^[0-9]{1,9}(\.[0-9]{1,9}){1,3}$")) return null;
            return string.Join(".", value.Split('.').Select(p => int.Parse(p, CultureInfo.InvariantCulture).ToString(CultureInfo.InvariantCulture)));
        }

        internal void CaptureException(Exception error)
        {
            if (error == null) return;
            ExceptionKind = error is OperationCanceledException ? "cancelled" : error is COMException ? "com" :
                error is UnauthorizedAccessException ? "access" : error is IOException ? "io" :
                error is ArgumentException ? "argument" : error is InvalidOperationException ? "invalid_operation" : "other";
            HResult = error.HResult;
            // Resolve these tokens against this exact module when investigating. File names,
            // method/type strings, exception messages and Exception.Data are never collected.
            var frames = new List<DiagnosticFrame>();
            foreach (var frame in new StackTrace(error, false).GetFrames() ?? Array.Empty<StackFrame>())
            {
                if (frames.Count == 8) break;
                var method = frame.GetMethod();
                if (method == null || method.Module.Assembly != typeof(DiagnosticRecord).Assembly) continue;
                try { frames.Add(new DiagnosticFrame { ModuleId = method.Module.ModuleVersionId.ToString("N"), Token = method.MetadataToken, IlOffset = frame.GetILOffset() }); }
                catch (InvalidOperationException) { }
            }
            if (frames.Count > 0) Frames = frames.ToArray();
        }

        // Export distrusts even our own local files. Reconstruct only fields with a closed
        // vocabulary or numeric/UUID grammar, and never copy unknown JSON properties.
        internal static DiagnosticRecord Sanitize(DiagnosticRecord raw, string sessionId)
        {
            if (raw == null || raw.Schema != 1 || raw.SessionId != sessionId || !IsId(raw.SessionId) || raw.Sequence <= 0) return null;
            if (!Kinds.Contains(raw.Kind)) return null;
            if (!DateTimeOffset.TryParseExact(raw.Utc, "O", CultureInfo.InvariantCulture, DateTimeStyles.None, out var time) || time.Offset != TimeSpan.Zero) return null;
            var result = new DiagnosticRecord {
                SessionId = sessionId, Sequence = raw.Sequence, Utc = time.ToUniversalTime().ToString("O", CultureInfo.InvariantCulture), Kind = raw.Kind,
                OperationId = IsId(raw.OperationId) ? raw.OperationId : null,
                Operation = EnumName<DiagnosticOperationKind>(raw.Operation), Source = EnumName<DiagnosticSource>(raw.Source),
                Stage = EnumName<DiagnosticStage>(raw.Stage), CallId = IsId(raw.CallId) ? raw.CallId : null,
                ElapsedMs = raw.ElapsedMs >= 0 ? raw.ElapsedMs : null,
                ComponentIndex = raw.ComponentIndex >= 0 ? raw.ComponentIndex : null, BodyIndex = raw.BodyIndex >= 0 ? raw.BodyIndex : null,
                AppearanceIndex = raw.AppearanceIndex >= 0 ? raw.AppearanceIndex : null,
                EntityIndex = raw.EntityIndex >= 0 ? raw.EntityIndex : null, PropertyIndex = raw.PropertyIndex >= 0 ? raw.PropertyIndex : null,
                ErrorCode = raw.ErrorCode, WarningCode = raw.WarningCode,
                Outcome = Outcomes.Contains(raw.Outcome ?? "") ? raw.Outcome : null,
                ExceptionKind = Exceptions.Contains(raw.ExceptionKind ?? "") ? raw.ExceptionKind : null, HResult = raw.HResult,
                AssemblyVersion = NumericVersion(raw.AssemblyVersion), ModuleId = IsId(raw.ModuleId) ? raw.ModuleId : null,
                Commit = raw.Commit != null && Regex.IsMatch(raw.Commit, @"\A(?:[0-9a-f]{40}|[0-9a-f]{64})\z") ? raw.Commit : null,
                OsVersion = NumericVersion(raw.OsVersion), RuntimeVersion = NumericVersion(raw.RuntimeVersion), HostRevision = NumericVersion(raw.HostRevision),
                ProcessBits = raw.ProcessBits == 32 || raw.ProcessBits == 64 ? raw.ProcessBits : null
            };
            if (raw.Frames != null)
                result.Frames = raw.Frames.Where(f => f != null && IsId(f.ModuleId) && f.Token > 0 && f.IlOffset >= -1).Take(8)
                    .Select(f => new DiagnosticFrame { ModuleId = f.ModuleId, Token = f.Token, IlOffset = f.IlOffset }).ToArray();
            // Malformed terminal/native records must not hide an interrupted operation.
            if (raw.Kind == "session_end" && (result.Stage != "SessionStop" || result.Outcome != "completed" ||
                raw.OperationId != null || raw.CallId != null)) return null;
            if (raw.Kind.StartsWith("operation_", StringComparison.Ordinal) && (result.OperationId == null || result.Operation == null || result.Source == null)) return null;
            if (raw.Kind == "operation_end" && !new[] { "completed", "failed", "cancelled", "abandoned" }.Contains(result.Outcome)) return null;
            if (raw.Kind.StartsWith("native_", StringComparison.Ordinal) && (result.OperationId == null || result.CallId == null || result.Stage == null)) return null;
            if (raw.Kind == "stage" && (result.OperationId == null || result.Stage == null)) return null;
            return result;
        }

        internal static bool IsId(string value) => value != null && Regex.IsMatch(value, @"\A[0-9a-f]{32}\z");
        internal static string EnumName<T>(string value) where T : struct => value != null && Enum.TryParse<T>(value, false, out var parsed) && Enum.IsDefined(typeof(T), parsed) && parsed.ToString() == value ? value : null;
        internal static string StageName(DiagnosticStage stage) => Enum.IsDefined(typeof(DiagnosticStage), stage) ? stage.ToString() : "Unknown";
        private static readonly HashSet<string> Kinds = new HashSet<string> { "session_start", "session_resume", "session_end", "host_version", "operation_start", "operation_end", "stage", "native_enter", "native_return", "native_error", "return_code" };
        private static readonly HashSet<string> Outcomes = new HashSet<string> { "completed", "failed", "cancelled", "abandoned", "returned", "null", "true", "false" };
        private static readonly HashSet<string> Exceptions = new HashSet<string> { "cancelled", "com", "access", "io", "argument", "invalid_operation", "other" };

        internal static byte[] Encode(object value, Type type)
        {
            using (var buffer = new MemoryStream())
            {
                new DataContractJsonSerializer(type).WriteObject(buffer, value);
                buffer.WriteByte((byte)'\n');
                return buffer.ToArray();
            }
        }
        internal static DiagnosticRecord Decode(byte[] bytes)
        {
            using (var buffer = new MemoryStream(bytes, false))
                return (DiagnosticRecord)new DataContractJsonSerializer(typeof(DiagnosticRecord), new DataContractJsonSerializerSettings { MaxItemsInObjectGraph = 256 }).ReadObject(buffer);
        }
    }

    [DataContract]
    internal sealed class DiagnosticFrame
    {
        [DataMember(Name="module_id")] public string ModuleId;
        [DataMember(Name="token")] public int Token;
        [DataMember(Name="il_offset")] public int IlOffset;
    }
}
