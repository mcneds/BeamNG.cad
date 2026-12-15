using System;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;

namespace BeamNG.Cad.Diagnostics
{
    internal sealed class DiagnosticOptions
    {
        public int MaxSessions { get; set; } = 16;
        public int MaxSegmentsPerSession { get; set; } = 4;
        public int MaxSegmentBytes { get; set; } = 1024 * 1024;
        public TimeSpan Retention { get; set; } = TimeSpan.FromDays(14);

        internal DiagnosticOptions ValidatedCopy()
        {
            if (MaxSessions < 1 || MaxSessions > 64 || MaxSegmentsPerSession < 1 || MaxSegmentsPerSession > 8 ||
                MaxSegmentBytes < 4096 || MaxSegmentBytes > 4 * 1024 * 1024 || Retention <= TimeSpan.Zero || Retention > TimeSpan.FromDays(365))
                throw new ArgumentOutOfRangeException(nameof(DiagnosticOptions));
            return new DiagnosticOptions { MaxSessions = MaxSessions, MaxSegmentsPerSession = MaxSegmentsPerSession, MaxSegmentBytes = MaxSegmentBytes, Retention = Retention };
        }
    }

    internal sealed class DiagnosticSession : IDisposable
    {
        private readonly object gate = new object();
        private FileStream lease, stream;
        private DiagnosticOptions options;
        private DiagnosticRecord identity;
        private long sequence;
        private int segment;
        private bool disposed;
        public string Id { get; } = Guid.NewGuid().ToString("N");
        public string DirectoryPath { get; private set; }
        public bool IsEnabled { get { lock (gate) return !disposed && stream != null; } }

        private DiagnosticSession() { }

        // A logging failure must never become a CAD failure. No caller needs a try/catch
        // around this factory, and failed admission never falls back to a CAD directory.
        public static DiagnosticSession Start(string root, DiagnosticOptions options = null)
        {
            var session = new DiagnosticSession();
            try
            {
                session.options = (options ?? new DiagnosticOptions()).ValidatedCopy();
                session.identity = DiagnosticRecord.Identity();
                root = Path.GetFullPath(root);
                if (!DiagnosticStore.SafeCreationPath(root)) return session;
                Directory.CreateDirectory(root);
                if (!DiagnosticStore.SafeDirectory(root)) return session;
                using (var catalog = DiagnosticStore.CatalogLock(root))
                {
                    if (catalog == null || !DiagnosticStore.MakeRoom(root, session.options)) return session;
                    session.DirectoryPath = Path.Combine(root, "session-" + session.Id);
                    Directory.CreateDirectory(session.DirectoryPath);
                    if (!DiagnosticStore.SafeDirectory(session.DirectoryPath)) return session;
                    session.lease = new FileStream(Path.Combine(session.DirectoryPath, ".lease"), FileMode.CreateNew, FileAccess.ReadWrite, FileShare.None);
                    session.OpenSegment("session_start");
                }
            }
            catch (Exception) { session.Disable(); }
            return session;
        }

        public DiagnosticOperation BeginOperation(DiagnosticOperationKind kind, DiagnosticSource source) => new DiagnosticOperation(this, kind, source);

        public void SetHostRevision(string revision)
        {
            try
            {
                lock (gate)
                {
                    if (identity == null) return;
                    identity.HostRevision = DiagnosticRecord.NumericVersion(revision);
                    Write(new DiagnosticRecord { Kind = "host_version", Stage = "HostVersion", HostRevision = identity.HostRevision }, true);
                }
            }
            catch (Exception) { Disable(); }
        }

        private void OpenSegment(string kind)
        {
            stream?.Dispose(); stream = null;
            // Delete before creating the next segment: peak retained bytes and file count
            // stay within the configured budget, including during an unfinished operation.
            var paths = DiagnosticStore.SegmentFiles(DirectoryPath).ToArray();
            foreach (var old in paths.Take(Math.Max(0, paths.Length - options.MaxSegmentsPerSession + 1))) File.Delete(old);
            if (++segment > 99999999) throw new IOException();
            var path = Path.Combine(DirectoryPath, "events-" + segment.ToString("D8", CultureInfo.InvariantCulture) + ".jsonl");
            // Flush(true) already commits each critical boundary before work proceeds.
            // Ordinary returns and progress need visibility to readers without an
            // additional synchronous disk write for every event.
            stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.Read);
            var header = new DiagnosticRecord {
                Kind = kind, Stage = "SessionStart", AssemblyVersion = identity.AssemblyVersion, ModuleId = identity.ModuleId,
                Commit = identity.Commit, OsVersion = identity.OsVersion, RuntimeVersion = identity.RuntimeVersion,
                HostRevision = identity.HostRevision, ProcessBits = identity.ProcessBits
            };
            Stamp(header);
            var bytes = DiagnosticRecord.Encode(header, typeof(DiagnosticRecord));
            stream.Write(bytes, 0, bytes.Length); stream.Flush(true);
        }

        private void Stamp(DiagnosticRecord record)
        {
            record.SessionId = Id; record.Sequence = ++sequence;
            record.Utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture);
        }

        internal void Write(DiagnosticRecord record, bool durable)
        {
            lock (gate)
            {
                if (disposed || stream == null) return;
                try
                {
                    // Stamp after any rotation header so sequence is strictly increasing.
                    record.SessionId = Id; record.Sequence = sequence + 1;
                    record.Utc = DateTimeOffset.UtcNow.ToString("O", CultureInfo.InvariantCulture);
                    var bytes = DiagnosticRecord.Encode(record, typeof(DiagnosticRecord));
                    if (bytes.Length > DiagnosticStore.MaxRecordBytes) throw new IOException();
                    if (stream.Length + bytes.Length > options.MaxSegmentBytes)
                    {
                        OpenSegment("session_resume");
                        record.Sequence = sequence + 1;
                        bytes = DiagnosticRecord.Encode(record, typeof(DiagnosticRecord));
                    }
                    if (stream.Length + bytes.Length > options.MaxSegmentBytes) throw new IOException();
                    sequence++;
                    stream.Write(bytes, 0, bytes.Length);
                    // Flush(true) completes before Native invokes its delegate. StreamWriter
                    // AutoFlush alone cannot make that ordering/durability guarantee.
                    stream.Flush(durable);
                }
                catch (Exception) { Disable(); }
            }
        }

        private void Disable()
        {
            lock (gate)
            {
                try { stream?.Dispose(); } catch (Exception) { }
                stream = null;
                // Keep the lease until disposal so retention cannot remove a live session
                // merely because its disk became unavailable.
            }
        }

        public void Dispose()
        {
            lock (gate)
            {
                if (disposed) return;
                Write(new DiagnosticRecord { Kind = "session_end", Stage = "SessionStop", Outcome = "completed" }, true);
                disposed = true; Disable();
                try { lease?.Dispose(); } catch (Exception) { }
                lease = null;
            }
        }
    }

    internal sealed class DiagnosticOperation : IDisposable
    {
        private readonly DiagnosticSession session;
        private readonly string kind, source;
        private readonly Stopwatch timer = Stopwatch.StartNew();
        private readonly object gate = new object();
        private bool ended;
        public string Id { get; } = Guid.NewGuid().ToString("N");

        internal DiagnosticOperation(DiagnosticSession session, DiagnosticOperationKind kind, DiagnosticSource source)
        {
            this.session = session;
            this.kind = Enum.IsDefined(typeof(DiagnosticOperationKind), kind) ? kind.ToString() : DiagnosticOperationKind.CompanionCreation.ToString();
            this.source = Enum.IsDefined(typeof(DiagnosticSource), source) ? source.ToString() : DiagnosticSource.NativeCaller.ToString();
            Emit(new DiagnosticRecord { Kind = "operation_start" }, true);
        }

        private void Emit(DiagnosticRecord record, bool durable)
        {
            try
            {
                record.OperationId = Id; record.Operation = kind; record.Source = source;
                session.Write(record, durable);
            }
            catch (Exception) { } // Keep instrumentation out of the application's failure path.
        }

        public void Checkpoint(DiagnosticStage stage) =>
            Emit(new DiagnosticRecord { Kind = "stage", Stage = DiagnosticRecord.StageName(stage) }, true);

        public void Stage(DiagnosticStage stage, int? componentIndex = null, int? bodyIndex = null) =>
            Emit(new DiagnosticRecord { Kind = "stage", Stage = DiagnosticRecord.StageName(stage), ComponentIndex = Nonnegative(componentIndex), BodyIndex = Nonnegative(bodyIndex) }, false);

        public T Native<T>(DiagnosticStage stage, Func<T> action, int? componentIndex = null, int? bodyIndex = null,
            int? appearanceIndex = null, int? entityIndex = null, int? propertyIndex = null)
        {
            var call = Guid.NewGuid().ToString("N");
            var name = DiagnosticRecord.StageName(stage);
            Emit(new DiagnosticRecord { Kind = "native_enter", Stage = name, CallId = call,
                ComponentIndex = Nonnegative(componentIndex), BodyIndex = Nonnegative(bodyIndex),
                AppearanceIndex = Nonnegative(appearanceIndex), EntityIndex = Nonnegative(entityIndex), PropertyIndex = Nonnegative(propertyIndex) }, true);
            var elapsed = Stopwatch.StartNew();
            try
            {
                var result = action();
                // Inspect primitives only. Never call ToString on a native/CAD object.
                Emit(new DiagnosticRecord {
                    Kind = "native_return", Stage = name, CallId = call, ElapsedMs = elapsed.ElapsedMilliseconds,
                    ComponentIndex = Nonnegative(componentIndex), BodyIndex = Nonnegative(bodyIndex),
                    AppearanceIndex = Nonnegative(appearanceIndex), EntityIndex = Nonnegative(entityIndex), PropertyIndex = Nonnegative(propertyIndex),
                    Outcome = result is bool boolean ? (boolean ? "true" : "false") : (object)result == null ? "null" : "returned",
                    ErrorCode = result is int code ? (int?)code : null
                }, false);
                return result;
            }
            catch (Exception error)
            {
                var record = new DiagnosticRecord { Kind = "native_error", Stage = name, CallId = call, ElapsedMs = elapsed.ElapsedMilliseconds,
                    ComponentIndex = Nonnegative(componentIndex), BodyIndex = Nonnegative(bodyIndex),
                    AppearanceIndex = Nonnegative(appearanceIndex), EntityIndex = Nonnegative(entityIndex), PropertyIndex = Nonnegative(propertyIndex), Outcome = "failed" };
                try { record.CaptureException(error); } catch (Exception) { }
                Emit(record, true);
                throw;
            }
        }

        public void Native(DiagnosticStage stage, Action action, int? componentIndex = null, int? bodyIndex = null,
            int? appearanceIndex = null, int? entityIndex = null, int? propertyIndex = null) =>
            Native(stage, () => { action(); return true; }, componentIndex, bodyIndex, appearanceIndex, entityIndex, propertyIndex);

        public void ReturnCode(DiagnosticStage stage, int error, int warning = 0) =>
            Emit(new DiagnosticRecord { Kind = "return_code", Stage = DiagnosticRecord.StageName(stage), ErrorCode = error, WarningCode = warning }, true);

        public void Complete() => End("completed", null);
        public void Cancel() => End("cancelled", null);
        public void Fail(Exception error) => End(error is OperationCanceledException ? "cancelled" : "failed", error);
        public void Dispose() => End("abandoned", null);

        private void End(string outcome, Exception error)
        {
            lock (gate)
            {
                if (ended) return;
                ended = true;
                var record = new DiagnosticRecord { Kind = "operation_end", Outcome = outcome, ElapsedMs = timer.ElapsedMilliseconds };
                try { record.CaptureException(error); } catch (Exception) { }
                Emit(record, true);
            }
        }
        private static int? Nonnegative(int? value) => value >= 0 ? value : null;
    }

    // The add-in lifecycle owns the process session. Direct authoring callers get the
    // same default service without requiring a UI or a running native application.
    internal static class DiagnosticLog
    {
        private static readonly object Gate = new object();
        private static DiagnosticSession session;
        private static bool directoryBound;
        private static string directory;
        internal static string LogDirectory => BindDirectory(
            () => Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData));

        // Settings captures this path before starting a session. Bind even a failed
        // selection so the writer, inspection and export share it until Stop.
        internal static string BindDirectory(Func<string> getLocalAppData)
        {
            lock (Gate)
            {
                if (directoryBound) return directory;
                directoryBound = true;
                try
                {
                    var local = getLocalAppData();
                    if (string.IsNullOrEmpty(local)) return null;
                    var application = Path.Combine(local, "BeamNG.cad");
                    var attributes = FileAttributes.Normal;
                    try { attributes = File.GetAttributes(application); }
                    catch (FileNotFoundException) { }
                    catch (DirectoryNotFoundException) { }

                    // A redirected application-data directory may hold settings and
                    // CAD data. Use a separate local store without following it;
                    // DiagnosticSession still checks every selected-path ancestor.
                    var redirected = (attributes & (FileAttributes.Directory | FileAttributes.ReparsePoint)) ==
                                     (FileAttributes.Directory | FileAttributes.ReparsePoint);
                    directory = Path.Combine(local, redirected ? "BeamNG.cad.Diagnostics" : "BeamNG.cad", "Logs");
                }
                catch (Exception) { directory = null; }
                return directory;
            }
        }
        internal static DiagnosticSession Start()
        {
            lock (Gate) return session ?? (session = DiagnosticSession.Start(LogDirectory));
        }
        internal static DiagnosticOperation BeginOperation(DiagnosticOperationKind kind, DiagnosticSource source) => Start().BeginOperation(kind, source);
        // Never create a default session from a background thread or after disconnect.
        // The owner can close the session while work completes. Later writes are no-ops.
        internal static DiagnosticOperation BeginIfRunning(DiagnosticOperationKind kind, DiagnosticStage stage)
        {
            DiagnosticSession active;
            lock (Gate) active = session;
            if (active == null || !active.IsEnabled) return null;
            var operation = active.BeginOperation(kind, DiagnosticSource.AddIn);
            operation.Checkpoint(stage);
            return operation;
        }

        internal static T Observe<T>(DiagnosticOperationKind kind, DiagnosticStage stage, Func<DiagnosticOperation, T> action)
        {
            using var operation = BeginIfRunning(kind, stage);
            try
            {
                var result = action(operation);
                operation?.Complete();
                return result;
            }
            catch (Exception error)
            {
                operation?.Fail(error);
                throw;
            }
        }

        internal static void Stop()
        {
            lock (Gate)
            {
                session?.Dispose();
                session = null;
                directory = null;
                directoryBound = false;
            }
        }
    }
}
