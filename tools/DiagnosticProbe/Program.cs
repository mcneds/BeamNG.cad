using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using BeamNG.Cad.Diagnostics;
using BeamNG.Cad.FramePipeline;
using Stopwatch = System.Diagnostics.Stopwatch;
#if NETFRAMEWORK
using System.Web.Script.Serialization;
#else
using System.Text.Json;
#endif

namespace BeamNG.Cad.DiagnosticProbe
{
    // This executable deliberately runs the production BCL-only diagnostic core in
    // a separate process. The Python harness owns termination and all fixture paths.
    internal static class Program
    {
        private const string SensitiveMessage = "PRIVATE-CAD-DOCUMENT-C:\\Users\\SensitiveCustomer\\secret-part.sldprt";

        private static int Main(string[] args)
        {
            try
            {
                switch (args[0])
                {
                    case "observe": Observe(args[1]); break;
                    case "worker": Worker(args); break;
                    case "receipt": Receipt(args[1]); break;
                    case "write": Write(args); break;
                    case "bound-write": BoundWrite(args[1]); break;
                    case "bound-provider": BoundProvider(args[1], args[2]); break;
                    case "bound-cycle": BoundCycle(args[1], args[2], args[3], args[4]); break;
                    case "hold": Hold(args); break;
                    case "appearance-hold": AppearanceHold(args[1], args[2], args[3]); break;
                    case "appearance-context": AppearanceContext(args[1]); break;
                    case "rotate": Rotate(args[1], args[2], args[3]); break;
                    case "inspection-hold": InspectionHold(args[1], args[2]); break;
                    case "read": Read(args[1]); break;
                    case "export": Export(args[1], args[2]); break;
                    case "disabled": Disabled(args[1]); break;
                    case "write-failure": WriteFailure(args[1]); break;
                    case "errors": Errors(args[1]); break;
                    case "cleanup-outcomes": CleanupOutcomes(args[1]); break;
                    case "return-values": ReturnValues(args[1]); break;
                    case "owner-thread": OwnerThread(args[1]); break;
                    default: throw new ArgumentException("Unknown probe command.");
                }
                return 0;
            }
            catch (Exception error)
            {
                Console.Error.WriteLine(error);
                return 1;
            }
        }

        private sealed class BrokenProgress : IProgress<string>
        {
            public void Report(string line) => throw new IOException(SensitiveMessage);
        }

        private static void Receipt(string folder)
        {
            try { Print(new { receipt = StaticFrameBuilder.RequireReceipt(folder) }); }
            catch (InvalidDataException) { Print(new { receipt = (string)null }); }
        }

        // The console host must never create a default session in the user profile.
        private static System.Reflection.FieldInfo SessionSlot => typeof(DiagnosticLog).GetField("session",
            System.Reflection.BindingFlags.Static | System.Reflection.BindingFlags.NonPublic);

        private static void Observe(string root)
        {
            using var session = DiagnosticSession.Start(root);
            SessionSlot.SetValue(null, session);
            var expected = new InvalidOperationException(SensitiveMessage);
            int thread = Thread.CurrentThread.ManagedThreadId;
            bool original = false;
            try
            {
                DiagnosticLog.Observe<bool>(DiagnosticOperationKind.AddInLifecycle, DiagnosticStage.RegisterCommands,
                    _ => throw expected);
            }
            catch (Exception error) { original = ReferenceEquals(expected, error); }
            int actual = DiagnosticLog.Observe(DiagnosticOperationKind.AddInLifecycle, DiagnosticStage.Disconnect,
                _ => Thread.CurrentThread.ManagedThreadId);
            DiagnosticLog.Stop();
            bool detached = DiagnosticLog.Observe(DiagnosticOperationKind.WorkerProcess, DiagnosticStage.StartWorker,
                operation => operation == null);
            Print(new { original, inline = actual == thread, detached, stopped = SessionSlot.GetValue(null) == null });
        }

        private static void Worker(string[] args)
        {
            using var session = DiagnosticSession.Start(args[1]);
            using var cancel = new CancellationTokenSource();
            SessionSlot.SetValue(null, session);
            string result = "returned";
            try
            {
                if (args[4] == "cancel") cancel.CancelAfter(1500);
                var sink = args[4] == "broken" ? new BrokenProgress() : null;
                string signal = args[4] == "grace" ? args[3] + ".cancel" : null;
                var worker = OwnedWorker.Run(args[2], args[3], "", sink, cancel.Token, signal);
                if (signal != null)
                {
                    if (!SpinWait.SpinUntil(() => File.Exists(args[3] + ".ready") || worker.IsCompleted, 5000))
                        throw new TimeoutException();
                    cancel.Cancel();
                }
                worker.GetAwaiter().GetResult();
            }
            catch (OperationCanceledException) { result = "cancelled"; }
            catch (InvalidOperationException) { result = "failed"; }
            catch (System.ComponentModel.Win32Exception) { result = "launch_error"; }
            finally { DiagnosticLog.Stop(); }
            Print(new { id = session.Id, result });
        }

        private static DiagnosticOptions Options(string[] args, int start)
        {
            return new DiagnosticOptions {
                MaxSessions = int.Parse(args[start], CultureInfo.InvariantCulture),
                MaxSegmentsPerSession = int.Parse(args[start + 1], CultureInfo.InvariantCulture),
                MaxSegmentBytes = int.Parse(args[start + 2], CultureInfo.InvariantCulture),
                Retention = TimeSpan.FromSeconds(double.Parse(args[start + 3], CultureInfo.InvariantCulture))
            };
        }

        private static void Write(string[] args)
        {
            string id, directory, operationId;
            bool enabled;
            int calls = 0;
            using (var session = DiagnosticSession.Start(args[1], Options(args, 2)))
            {
                id = session.Id;
                directory = session.DirectoryPath;
                enabled = session.IsEnabled;
                using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
                {
                    operationId = operation.Id;
                    for (int i = 0; i < int.Parse(args[6], CultureInfo.InvariantCulture); i++)
                    {
                        operation.Native(DiagnosticStage.HostVersion, () => { calls++; return 42; }, componentIndex: 2, bodyIndex: 3);
                    }
                    operation.ReturnCode(DiagnosticStage.HostVersion, 31, 7);
                    operation.Complete();
                }
            }
            Print(new { enabled, id, directory, operation_id = operationId, calls });
        }

        private static object ObserveBoundSession(string selectedDirectory)
        {
            // Settings reads this property before the add-in starts its session. A
            // broken binding must fail here, before a probe could use the real profile.
            var beforeStart = DiagnosticLog.LogDirectory;
            if (!string.Equals(beforeStart, selectedDirectory, StringComparison.Ordinal))
                throw new InvalidOperationException("The selected diagnostic directory changed before Start.");
            var session = DiagnosticLog.Start();
            int calls = 0, result;
            bool sameException = false;
            using (var operation = DiagnosticLog.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
            {
                result = operation.Native(DiagnosticStage.HostVersion, () => { calls++; return 42; });
                var original = new COMException(SensitiveMessage, unchecked((int)0x80004005));
                try { operation.Native(DiagnosticStage.HostVersion, new Action(() => { calls++; throw original; })); }
                catch (COMException caught) { sameException = ReferenceEquals(original, caught); }
                operation.Fail(original);
            }
            return new {
                before_start = beforeStart, after_start = DiagnosticLog.LogDirectory,
                enabled = session.IsEnabled, id = session.Id, directory = session.DirectoryPath,
                calls, result, same_exception = sameException,
                same_session = ReferenceEquals(session, DiagnosticLog.Start())
            };
        }

        private static void BoundWrite(string local)
        {
            try
            {
                int providerCalls = 0;
                var selected = DiagnosticLog.BindDirectory(() => { providerCalls++; return local; });
                var observation = ObserveBoundSession(selected);
                Print(new { selected, provider_calls = providerCalls, session = observation });
            }
            finally { DiagnosticLog.Stop(); }
        }

        private static void BoundProvider(string local, string failure)
        {
            try
            {
                int providerCalls = 0;
                Func<string> provider = () => {
                    if (++providerCalls > 1) return local;
                    switch (failure)
                    {
                        case "null": return null;
                        case "empty": return string.Empty;
                        case "throw": throw new UnauthorizedAccessException(SensitiveMessage);
                        case "invalid": return local + '\0';
                        default: throw new ArgumentException("Unknown provider failure.");
                    }
                };
                var selected = DiagnosticLog.BindDirectory(provider);
                var repeated = DiagnosticLog.BindDirectory(provider);
                var first = ObserveBoundSession(selected);
                var callsBeforeStop = providerCalls;
                DiagnosticLog.Stop();
                var afterStopSelected = DiagnosticLog.BindDirectory(provider);
                var afterStop = ObserveBoundSession(afterStopSelected);
                Print(new {
                    selected, repeated, first, calls_before_stop = callsBeforeStop,
                    after_stop_selected = afterStopSelected, after_stop = afterStop,
                    calls_after_stop = providerCalls
                });
            }
            finally { DiagnosticLog.Stop(); }
        }

        private static void BoundCycle(string local, string readyPath, string continuePath, string phase)
        {
            if (phase != "binding" && phase != "admission") throw new ArgumentException("Unknown binding phase.");
            try
            {
                int providerCalls = 0;
                Func<string> provider = () => { providerCalls++; return local; };
                var selected = DiagnosticLog.BindDirectory(provider);
                var beforeStart = DiagnosticLog.LogDirectory;
                if (!string.Equals(beforeStart, selected, StringComparison.Ordinal))
                    throw new InvalidOperationException("The selected diagnostic directory changed before Start.");
                object initial = null;
                string admittedId = null;
                if (phase == "admission")
                {
                    initial = ObserveBoundSession(selected);
                    admittedId = DiagnosticLog.Start().Id;
                }
                File.WriteAllText(readyPath, Serialize(new { selected, before_start = beforeStart, initial, provider_calls = providerCalls }));
                var timeout = Stopwatch.StartNew();
                while (!File.Exists(continuePath))
                {
                    if (timeout.Elapsed > TimeSpan.FromSeconds(20)) throw new TimeoutException("Binding probe did not receive its continuation marker.");
                    Thread.Sleep(10);
                }
                var pinned = DiagnosticLog.BindDirectory(provider);
                var afterChange = ObserveBoundSession(selected);
                bool? sameAdmittedSession = admittedId == null ? (bool?)null : DiagnosticLog.Start().Id == admittedId;
                var callsBeforeStop = providerCalls;
                DiagnosticLog.Stop();
                var afterStopSelected = DiagnosticLog.BindDirectory(provider);
                var afterStop = ObserveBoundSession(afterStopSelected);
                Print(new {
                    selected, before_start = beforeStart, initial, pinned, after_change = afterChange,
                    same_admitted_session = sameAdmittedSession, calls_before_stop = callsBeforeStop,
                    after_stop_selected = afterStopSelected, after_stop = afterStop,
                    calls_after_stop = providerCalls
                });
            }
            finally { DiagnosticLog.Stop(); }
        }

        private static void Hold(string[] args)
        {
            using (var session = DiagnosticSession.Start(args[1], Options(args, 3)))
            using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
            {
                int count = int.Parse(args[7], CultureInfo.InvariantCulture);
                for (int i = 0; i < count; i++)
                    operation.Native(DiagnosticStage.HostVersion, () => 1, componentIndex: i, bodyIndex: 0);

                // The ready marker is written inside the native delegate. Its presence
                // proves the production Native wrapper has already flushed native_enter.
                operation.Native(DiagnosticStage.HostVersion, () => {
                    File.WriteAllText(args[2], Serialize(new {
                        enabled = session.IsEnabled, id = session.Id,
                        directory = session.DirectoryPath, operation_id = operation.Id
                    }));
                    Thread.Sleep(Timeout.Infinite);
                }, componentIndex: 17, bodyIndex: 23);
            }
        }

        private static void Read(string root)
        {
            Print(DiagnosticStore.ReadSessions(root).Select(session => new {
                id = session.SessionId,
                state = session.State.ToString(),
                last_stage = Convert.ToString(session.LastStage, CultureInfo.InvariantCulture),
                last_operation_id = session.LastOperationId,
                unfinished_operations = session.UnfinishedOperations
            }).ToArray());
        }

        private static void AppearanceHold(string root, string readyPath, string stageName)
        {
            var stage = stageName == "AddAppearanceEntity" ? DiagnosticStage.AddAppearanceEntity :
                stageName == "RegisterRenderMaterial" ? DiagnosticStage.RegisterRenderMaterial :
                throw new ArgumentException("Unknown appearance hold stage.");
            using (var session = DiagnosticSession.Start(root))
            using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
            {
                operation.Native(DiagnosticStage.SetAppearanceProperty, () => { },
                    componentIndex: 17, appearanceIndex: 5, propertyIndex: 7);
                operation.Native(stage, () => {
                    // This marker is reachable only after the actual durable native_enter.
                    File.WriteAllText(readyPath, Serialize(new {
                        enabled = session.IsEnabled, id = session.Id,
                        directory = session.DirectoryPath, operation_id = operation.Id
                    }));
                    Thread.Sleep(Timeout.Infinite);
                }, componentIndex: 17, appearanceIndex: 5,
                    entityIndex: stage == DiagnosticStage.AddAppearanceEntity ? (int?)23 : null);
            }
        }

        private static void AppearanceContext(string root)
        {
            string id, directory;
            bool sameException = false;
            using (var session = DiagnosticSession.Start(root))
            using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
            {
                id = session.Id; directory = session.DirectoryPath;
                operation.Native(DiagnosticStage.SetAppearanceProperty, () => { },
                    componentIndex: 17, appearanceIndex: 5, propertyIndex: 0);
                operation.Native(DiagnosticStage.AddAppearanceEntity, () => true,
                    componentIndex: 17, appearanceIndex: 5, entityIndex: 23);
                operation.Native(DiagnosticStage.RegisterRenderMaterial, () => true,
                    componentIndex: -1, bodyIndex: -1, appearanceIndex: -1, entityIndex: -2, propertyIndex: -3);
                var original = new COMException(SensitiveMessage, unchecked((int)0x80070005));
                try
                {
                    operation.Native(DiagnosticStage.AddAppearanceEntity, new Action(() => Throw(original)),
                        componentIndex: 17, appearanceIndex: 5, entityIndex: 24);
                }
                catch (COMException caught) { sameException = ReferenceEquals(original, caught); operation.Fail(caught); }
            }
            Print(new { id, directory, same_exception = sameException });
        }

        private static int LatestSegment(string directory) => Directory.GetFiles(directory, "events-*.jsonl")
            .Select(path => int.Parse(Path.GetFileNameWithoutExtension(path).Substring(7), CultureInfo.InvariantCulture)).Max();

        private static void Rotate(string root, string readyPath, string stopPath)
        {
            string id, directory;
            int calls = 0, lastSegment;
            bool enabled;
            var timeout = Stopwatch.StartNew();
            var options = new DiagnosticOptions { MaxSegmentsPerSession = 2, MaxSegmentBytes = 4096 };
            using (var session = DiagnosticSession.Start(root, options))
            using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
            {
                id = session.Id; directory = session.DirectoryPath;
                while (!File.Exists(stopPath))
                {
                    if (timeout.Elapsed > TimeSpan.FromSeconds(45)) throw new TimeoutException("Rotation probe did not receive its stop marker.");
                    operation.Native(DiagnosticStage.HostVersion, () => { calls++; return true; });
                    if (!session.IsEnabled) throw new InvalidOperationException("Diagnostics failed while rotating.");
                    if (calls == 32)
                        File.WriteAllText(readyPath, Serialize(new { id, directory, calls, segment = LatestSegment(directory), enabled = session.IsEnabled }));
                    // Keep producing records while independent exporter processes run.
                    // The delay bounds disk traffic without waiting on those readers.
                    Thread.Sleep(1);
                }
                operation.Complete();
                enabled = session.IsEnabled;
                lastSegment = LatestSegment(directory);
            }
            Print(new { id, directory, calls, segment = lastSegment, enabled });
        }

        private sealed class OpaqueResult
        {
            internal int FormatCalls, PropertyReads;
            public string PrivateGeometry { get { PropertyReads++; throw new InvalidOperationException(SensitiveMessage); } }
            public override string ToString() { FormatCalls++; throw new InvalidOperationException(SensitiveMessage); }
        }

        private static void ReturnValues(string root)
        {
            var opaque = new OpaqueResult();
            var secret = SensitiveMessage + " api_key=PRIVATE-PROBE-CREDENTIAL";
            var reference = new byte[] { 207, 183, 199, 157, 241, 223 };
            var coordinates = new[] { 1234567.890123, -9876543.210987, 2468135.791357 };
            var identity = new Guid("dfeacb98-7654-4321-9abc-0123456789ab");
            string id, directory;
            bool[] preserved;
            using (var session = DiagnosticSession.Start(root))
            using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
            {
                id = session.Id; directory = session.DirectoryPath;
                session.SetHostRevision(secret);
                preserved = new[] {
                    ReferenceEquals(opaque, operation.Native(DiagnosticStage.HostVersion, () => opaque, componentIndex: 0)),
                    ReferenceEquals(secret, operation.Native(DiagnosticStage.HostVersion, () => secret, componentIndex: 1)),
                    ReferenceEquals(reference, operation.Native(DiagnosticStage.HostVersion, () => reference, componentIndex: 2)),
                    ReferenceEquals(coordinates, operation.Native(DiagnosticStage.HostVersion, () => coordinates, componentIndex: 3)),
                    identity == operation.Native(DiagnosticStage.HostVersion, () => identity, componentIndex: 4),
                    operation.Native<string>(DiagnosticStage.HostVersion, () => null, componentIndex: 5) == null,
                    operation.Native(DiagnosticStage.HostVersion, () => true, componentIndex: 6),
                    !operation.Native(DiagnosticStage.HostVersion, () => false, componentIndex: 7),
                    operation.Native(DiagnosticStage.HostVersion, () => -31, componentIndex: 8) == -31
                };
                operation.Complete();
            }
            Print(new { id, directory, preserved, format_calls = opaque.FormatCalls, property_reads = opaque.PropertyReads });
        }

        [ThreadStatic] private static object ownerScope;

        private static void OwnerThread(string root)
        {
            Exception failure = null;
            object result = null;
            var owner = new Thread(() => {
                try
                {
                    var token = new object();
                    int ownerId = Thread.CurrentThread.ManagedThreadId, callbackId = 0;
                    bool returnedInline = false, callbackScope = false, sameException = false, failureScope = false;
                    using (var session = DiagnosticSession.Start(root))
                    using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
                    {
                        ownerScope = token;
                        var returned = operation.Native(DiagnosticStage.HostVersion, () => {
                            callbackId = Thread.CurrentThread.ManagedThreadId;
                            callbackScope = ReferenceEquals(ownerScope, token);
                            returnedInline = true;
                            return token;
                        });
                        bool completedBeforeReturn = returnedInline;
                        var original = new InvalidOperationException(SensitiveMessage);
                        try
                        {
                            operation.Native(DiagnosticStage.HostVersion, new Action(() => {
                                failureScope = Thread.CurrentThread.ManagedThreadId == ownerId && ReferenceEquals(ownerScope, token);
                                throw original;
                            }));
                        }
                        catch (InvalidOperationException error) { sameException = ReferenceEquals(original, error); operation.Fail(error); }
                        result = new { owner_id = ownerId, callback_id = callbackId, callback_scope = callbackScope,
                            completed_before_return = completedBeforeReturn, same_result = ReferenceEquals(returned, token),
                            same_exception = sameException, failure_scope = failureScope };
                        ownerScope = null;
                    }
                }
                catch (Exception error) { failure = error; }
            }) { IsBackground = true };
#if NETFRAMEWORK
            if (Environment.OSVersion.Platform == PlatformID.Win32NT) owner.SetApartmentState(ApartmentState.STA);
#else
            if (OperatingSystem.IsWindows()) owner.SetApartmentState(ApartmentState.STA);
#endif
            owner.Start();
            if (!owner.Join(TimeSpan.FromSeconds(10))) throw new TimeoutException("Diagnostic wrapper did not return to its owner thread.");
            if (failure != null) throw failure;
            Print(result);
        }

        private static void InspectionHold(string directory, string readyPath)
        {
            // Hold the inspection access contract in a different process for a
            // deterministic overlap. The actual state reader/exporter runs elsewhere.
            using (var lease = new FileStream(Path.Combine(directory, ".lease"), FileMode.Open,
                FileAccess.ReadWrite, FileShare.ReadWrite | FileShare.Delete))
            {
                File.WriteAllText(readyPath, Serialize(new { directory }));
                Thread.Sleep(Timeout.Infinite);
            }
        }

        private static void Export(string root, string destination)
        {
            var result = DiagnosticStore.Export(root, destination);
            Print(new {
                success = result.Success, session_count = result.SessionCount,
                record_count = result.RecordCount, skipped_count = result.SkippedCount
            });
        }

        private static void Disabled(string root)
        {
            using (var session = DiagnosticSession.Start(root))
            using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
            {
                int calls = 0;
                int result = operation.Native(DiagnosticStage.HostVersion, () => { calls++; return 42; });
                var original = new COMException(SensitiveMessage, unchecked((int)0x80004005));
                bool sameException = false;
                try { operation.Native(DiagnosticStage.HostVersion, new Action(() => { calls++; throw original; })); }
                catch (COMException caught) { sameException = ReferenceEquals(original, caught); }
                operation.Fail(original);
                Print(new { enabled = session.IsEnabled, calls, result, same_exception = sameException });
            }
        }

        private static void WriteFailure(string root)
        {
            var options = new DiagnosticOptions { MaxSegmentsPerSession = 2, MaxSegmentBytes = 4096 };
            using (var session = DiagnosticSession.Start(root, options))
            using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
            {
                bool initiallyEnabled = session.IsEnabled;
                // A directory occupying the next segment pathname creates a genuine
                // filesystem failure on rotation, even when tests run as administrator.
                var current = Directory.GetFiles(session.DirectoryPath, "events-*.jsonl")
                    .Select(path => int.Parse(Path.GetFileNameWithoutExtension(path).Substring(7), CultureInfo.InvariantCulture))
                    .DefaultIfEmpty(0).Max();
                Directory.CreateDirectory(Path.Combine(session.DirectoryPath, "events-" + (current + 1).ToString("D8", CultureInfo.InvariantCulture) + ".jsonl"));
                int calls = 0;
                for (int i = 0; i < 100; i++)
                    operation.Native(DiagnosticStage.HostVersion, () => { calls++; return 42; });

                var original = new COMException(SensitiveMessage, unchecked((int)0x80070005));
                bool sameException = false;
                try { operation.Native(DiagnosticStage.HostVersion, new Action(() => { calls++; throw original; })); }
                catch (COMException caught) { sameException = ReferenceEquals(original, caught); }
                operation.Fail(original);
                Print(new {
                    initially_enabled = initiallyEnabled, enabled_after = session.IsEnabled,
                    calls, same_exception = sameException
                });
            }
        }

        private static void Errors(string root)
        {
            string id, directory;
            bool sameException = false;
            using (var session = DiagnosticSession.Start(root))
            {
                id = session.Id;
                directory = session.DirectoryPath;
                using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
                {
                    var original = new COMException(SensitiveMessage, unchecked((int)0x80070005));
                    original.Data["sensitive-customer"] = SensitiveMessage;
                    try { operation.Native(DiagnosticStage.HostVersion, new Action(() => Throw(original)), componentIndex: 4, bodyIndex: 9); }
                    catch (COMException caught)
                    {
                        sameException = ReferenceEquals(original, caught);
                        operation.Fail(caught);
                    }
                }
                using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.NativeCaller))
                    operation.Cancel();
            }
            Print(new { id, directory, same_exception = sameException });
        }

        private static void CleanupOutcomes(string root)
        {
            var cases = new[] {
                new { Name = "failed", Work = "failed", Cleanup = "returned" },
                new { Name = "cancelled", Work = "cancelled", Cleanup = "returned" },
                new { Name = "cleanup_failed", Work = "returned", Cleanup = "failed" },
                new { Name = "failed_cleanup_failed", Work = "failed", Cleanup = "failed" },
                new { Name = "cancelled_cleanup_failed", Work = "cancelled", Cleanup = "failed" },
                new { Name = "cleanup_cancelled", Work = "returned", Cleanup = "cancelled" }
            };
            var results = new List<object>();
            string id, directory;
            int workCalls = 0, cleanupCalls = 0;
            using (var session = DiagnosticSession.Start(root))
            {
                id = session.Id;
                directory = session.DirectoryPath;
                foreach (var scenario in cases)
                {
                    var cleanupError = ScenarioError(scenario.Cleanup);
                    Exception propagatedError = null;
                    using (var operation = session.BeginOperation(DiagnosticOperationKind.CompanionCreation, DiagnosticSource.CompanionPanel))
                    {
                        try
                        {
                            bool actionCancelled = false;
                            Exception actionError = null;
                            try
                            {
                                operation.Native(DiagnosticStage.HostVersion, () => {
                                    workCalls++;
                                    var error = ScenarioError(scenario.Work);
                                    if (error != null) throw error;
                                });
                            }
                            catch (OperationCanceledException) { actionCancelled = true; }
                            catch (Exception error) { actionError = error; }
                            finally
                            {
                                operation.Native(DiagnosticStage.RestoreWorkflowUi, () => {
                                    cleanupCalls++;
                                    if (cleanupError != null) throw cleanupError;
                                });
                            }
                            if (actionError != null) operation.Fail(actionError);
                            else if (actionCancelled) operation.Cancel();
                            else operation.Complete();
                        }
                        catch (OperationCanceledException error)
                        {
                            operation.Cancel();
                            propagatedError = error;
                        }
                        catch (Exception error)
                        {
                            operation.Fail(error);
                            propagatedError = error;
                        }
                        results.Add(new {
                            name = scenario.Name, operation_id = operation.Id,
                            cleanup_exception_preserved = ReferenceEquals(cleanupError, propagatedError)
                        });
                    }
                }
            }
            Print(new { id, directory, work_calls = workCalls, cleanup_calls = cleanupCalls, operations = results });
        }

        private static Exception ScenarioError(string outcome)
        {
            if (outcome == "cancelled") return new OperationCanceledException(SensitiveMessage);
            if (outcome == "failed") return new COMException(SensitiveMessage, unchecked((int)0x80004005));
            return null;
        }

        private static void Throw(Exception error) { throw error; }
        private static void Print(object value) { Console.WriteLine(Serialize(value)); }

        private static string Serialize(object value)
        {
#if NETFRAMEWORK
            return new JavaScriptSerializer().Serialize(value);
#else
            return JsonSerializer.Serialize(value);
#endif
        }
    }
}
