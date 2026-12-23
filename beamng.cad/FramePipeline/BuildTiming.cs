using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Threading;
using System.Web.Script.Serialization;

namespace BeamNG.Cad.FramePipeline
{
    internal static class BuildTiming
    {
        private static readonly string DirectoryPath = Environment.GetEnvironmentVariable("BEAMNG_CAD_PERF_DIR");
        private static readonly int ProcessId = ReadProcessId();
        private static readonly AsyncLocal<string> Component = new AsyncLocal<string>();
        private static readonly List<object> Pending = new List<object>();
        private static long lastFlush;

        internal static bool Enabled
        {
            get
            {
#if BEAMNG_PERFORMANCE_HARNESS
                if (ControlWithoutTiming) return false;
#endif
                return !string.IsNullOrWhiteSpace(DirectoryPath);
            }
        }
#if BEAMNG_PERFORMANCE_HARNESS
        internal static bool ControlWithoutTiming { get; set; }
#endif
        internal static Scope Measure(string phase) => Enabled ? new Scope(phase) : default;
        internal static IDisposable Group(string name) => Enabled ? new ComponentScope(name) : null;

        private static int ReadProcessId()
        {
            if (!Enabled) return 0;
            using var process = Process.GetCurrentProcess();
            return process.Id;
        }

        internal static void Flush()
        {
            if (!Enabled) return;
            lock (Pending)
            {
                if (Pending.Count == 0) return;
                lastFlush = Stopwatch.GetTimestamp();
                try
                {
                    Directory.CreateDirectory(DirectoryPath);
                    var serializer = new JavaScriptSerializer();
                    using var file = File.AppendText(Path.Combine(DirectoryPath, $"cad-{ProcessId}.jsonl"));
                    foreach (var row in Pending) file.WriteLine(serializer.Serialize(row));
                }
                catch (IOException error) { Trace.TraceWarning(error.Message); }
                catch (UnauthorizedAccessException error) { Trace.TraceWarning(error.Message); }
                finally { Pending.Clear(); }
            }
        }

        internal struct Scope : IDisposable
        {
            private readonly string phase;
            private readonly long start;

            internal Scope(string phase)
            {
                this.phase = phase;
                start = Stopwatch.GetTimestamp();
            }

            public void Dispose() => Record();

            internal void Record(long triangles = 0, int childPid = 0, long bufferedWriteTicks = 0)
            {
                if (phase == null) return;
                long end = Stopwatch.GetTimestamp();
                var row = new
                {
                    phase, group = Component.Value, pid = ProcessId, child_pid = childPid,
                    start, end, frequency = Stopwatch.Frequency,
                    elapsed_ms = (end - start) * 1000.0 / Stopwatch.Frequency,
                    triangles, buffered_write_ms = bufferedWriteTicks * 1000.0 / Stopwatch.Frequency
                };
                bool flush;
                lock (Pending)
                {
                    Pending.Add(row);
                    flush = Pending.Count >= 512 || end - lastFlush >= 5 * Stopwatch.Frequency;
                }
                if (flush) Flush();
            }
        }

        private sealed class ComponentScope : IDisposable
        {
            private readonly string previous = Component.Value;
            private Scope timing;

            internal ComponentScope(string name)
            {
                Component.Value = name;
                timing = Measure("component intake");
            }

            public void Dispose()
            {
                timing.Dispose();
                Component.Value = previous;
                Flush();
            }
        }
    }
}
