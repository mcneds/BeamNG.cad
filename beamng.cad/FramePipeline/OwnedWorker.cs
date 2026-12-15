using System;
using System.ComponentModel;
using BeamNG.Cad.Diagnostics;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
namespace BeamNG.Cad.FramePipeline
{
    // Gate the Python worker on stdin until it belongs to our kill-on-close job.
    // This prevents Blender/CGAL children escaping cancellation during process startup.
    internal static class OwnedWorker
    {
        public static Task Run(string python, string script, string arguments, IProgress<string> log, CancellationToken token, string cancelFile = null)
            => RunWithScratch(python,script,arguments,log,token,cancelFile,null);
        public static Task RunWithScratch(string python, string script, string arguments, IProgress<string> log, CancellationToken token, string cancelFile, string scratchRoot)
        {
            return Task.Run(() => DiagnosticLog.Observe(DiagnosticOperationKind.WorkerProcess, WorkerStage(script), operation => {
                token.ThrowIfCancellationRequested();
                // run_path on a file does not add its directory to sys.path as
                // direct script execution does. Workers import sibling modules.
                // Framework can prefix the redirected GO line with a UTF-8 BOM on CP65001.
                var bootstrap = "import sys,runpy,os;sys.stdin.buffer.readline().decode('utf-8-sig').strip()=='GO' or sys.exit(1);sys.argv=sys.argv[1:];sys.path.insert(0,os.path.dirname(os.path.abspath(sys.argv[0])));runpy.run_path(sys.argv[0],run_name='__main__')";
                var start = new ProcessStartInfo(python, "-X utf8 -u -c " + Quote(bootstrap) + " " + Quote(script) + " " + arguments)
                { UseShellExecute = false, CreateNoWindow = true, RedirectStandardInput = true, RedirectStandardOutput = true, RedirectStandardError = true };
                if(scratchRoot!=null)BuildStorage.ConfigureScratch(start,scratchRoot);
                using (var job = new ProcessJob())
                using (var process = new Process { StartInfo = start })
                {
                    string errorDetail = null;
                    var report = new WorkerProgress(log, operation);
                    process.OutputDataReceived += (s,e) => { if (e.Data != null) report.Report(e.Data); };
                    process.ErrorDataReceived += (s,e) => { if (e.Data != null) {
                        report.Report(e.Data);
                        if(e.Data.StartsWith("RuntimeError:") || e.Data.StartsWith("ValueError:") || e.Data.StartsWith("FileNotFoundError:") || e.Data.StartsWith("ImportError:") || e.Data.StartsWith("ModuleNotFoundError:")) errorDetail=e.Data;
                    } };
                    process.Start();
                    try { job.Assign(process.Handle); }
                    catch
                    {
                        // A worker can exit before assignment. Keep the assignment failure.
                        try { process.Kill(); }
                        catch (InvalidOperationException) { }
                        catch (Win32Exception) { }
                        throw;
                    }
                    process.BeginOutputReadLine(); process.BeginErrorReadLine();
                    // The parent may exit while descendants still hold redirected pipes.
                    // Bound the entire drain, including that case, by the same grace period.
                    using (var deadline = new Timer(_ => job.Terminate(), null, Timeout.Infinite, Timeout.Infinite))
                    using (token.Register(() => {
                        if(cancelFile==null){job.Terminate();return;}
                        try{File.WriteAllText(cancelFile,"cancel");}catch{job.Terminate();return;}
                        // Let the harness close its owned Drive process and save cancellation evidence.
                        deadline.Change(15000, Timeout.Infinite);
                    }))
                    {
                        token.ThrowIfCancellationRequested();
                        operation?.Checkpoint(DiagnosticStage.WorkerRunning);
                        process.StandardInput.WriteLine("GO"); process.StandardInput.Close();
                        process.WaitForExit();
                    }
                    operation?.ReturnCode(DiagnosticStage.WorkerExit, process.ExitCode);
                    token.ThrowIfCancellationRequested();
                    if (process.ExitCode != 0) throw new InvalidOperationException(errorDetail ?? ("Worker failed (exit " + process.ExitCode + "). See the generation log for details."));
                }
                return true;
            }), token);
        }
        // No script paths, arguments, stdout or stderr enter the shareable log.
        private static DiagnosticStage WorkerStage(string script)
        {
            switch (script?.Substring(Math.Max(script.LastIndexOf('/'), script.LastIndexOf('\\')) + 1))
            {
                case "prepare_frame.py": return DiagnosticStage.PrepareFrameWorker;
                case "calibration_worker.py": return DiagnosticStage.CalibrationWorker;
                case "component_worker.py": return DiagnosticStage.ComponentWorker;
                case "preview_search_worker.py": return DiagnosticStage.PreviewSearchWorker;
                case "vehicle_capture.py": return DiagnosticStage.CaptureWorker;
                case "verification_receipts.py": return DiagnosticStage.VerificationWorker;
                default: return DiagnosticStage.StartWorker;
            }
        }

        internal static string Quote(string value) => StaticFrameBuilder.Quote(value);
        private sealed class ProcessJob : IDisposable
        {
            // A timer callback may already be queued when the worker unwinds.
            private readonly object gate = new object();
            private IntPtr handle;
            public ProcessJob()
            {
                handle = CreateJobObject(IntPtr.Zero, null);
                if (handle == IntPtr.Zero) throw new Win32Exception();
                var limits = new Extended { Basic = new Basic { Flags = 0x2000 } };
                if (!SetInformationJobObject(handle, 9, ref limits, (uint)Marshal.SizeOf(limits)))
                { Dispose(); throw new Win32Exception(); }
            }
            public void Assign(IntPtr process) { if (!AssignProcessToJobObject(handle, process)) throw new Win32Exception(); }
            public void Terminate()
            {
                lock (gate) if (handle != IntPtr.Zero) TerminateJobObject(handle, 1);
            }
            public void Dispose()
            {
                lock (gate)
                {
                    if (handle == IntPtr.Zero) return;
                    CloseHandle(handle);
                    handle = IntPtr.Zero;
                }
            }
            [StructLayout(LayoutKind.Sequential)] private struct Basic { public long ProcessTime, JobTime; public uint Flags; public UIntPtr Min, Max; public uint Active; public UIntPtr Affinity; public uint Priority, Scheduling; }
            [StructLayout(LayoutKind.Sequential)] private struct Io { public ulong Read, Write, Other, ReadBytes, WriteBytes, OtherBytes; }
            [StructLayout(LayoutKind.Sequential)] private struct Extended { public Basic Basic; public Io Io; public UIntPtr ProcessMemory, JobMemory, PeakProcess, PeakJob; }
            [DllImport("kernel32.dll", CharSet=CharSet.Unicode, SetLastError=true)] private static extern IntPtr CreateJobObject(IntPtr attrs, string name);
            [DllImport("kernel32.dll", SetLastError=true)] private static extern bool SetInformationJobObject(IntPtr job, int kind, ref Extended value, uint size);
            [DllImport("kernel32.dll", SetLastError=true)] private static extern bool AssignProcessToJobObject(IntPtr job, IntPtr process);
            [DllImport("kernel32.dll")] private static extern bool TerminateJobObject(IntPtr job, uint exit);
            [DllImport("kernel32.dll")] private static extern bool CloseHandle(IntPtr value);
        }
    }
}
