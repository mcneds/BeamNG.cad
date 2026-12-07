using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading;

namespace BeamNG.Cad.Development {
    // Runs inside the lease-owning process, independently of its blocked COM call.
    public sealed class SolidWorksDialogObserver : IDisposable {
        readonly FileStream lease;
        readonly Func<bool> matchesIdentity;
        readonly Action<Func<bool>> scan;
        readonly ManualResetEvent stop;
        readonly Thread worker;
        int disposed;

        internal SolidWorksDialogObserver(FileStream lease, Func<bool> matchesIdentity, Action<Func<bool>> scan) {
            if (lease == null || !lease.CanWrite) throw new InvalidOperationException("A live SolidWorks lease is required.");
            if (matchesIdentity == null || !matchesIdentity()) throw new InvalidOperationException("The SolidWorks process identity changed.");
            if (scan == null) throw new ArgumentNullException("scan");
            this.lease = lease;
            this.matchesIdentity = matchesIdentity;
            this.scan = scan;
            stop = new ManualResetEvent(false);
            worker = new Thread(Run) { IsBackground = true, Name = "Owned SolidWorks dialog observer" };
            try { worker.Start(); } catch { stop.Dispose(); throw; }
        }

        public static SolidWorksDialogObserver Start(FileStream lease, int processId, DateTime started, bool rearDialogs) {
            return new SolidWorksDialogObserver(lease, () => SameNativeProcess(processId, started),
                allowed => Scan(processId, rearDialogs, allowed));
        }

        internal static bool MatchesIdentity(int actualId, DateTime actualStart, string actualName, int expectedId, DateTime expectedStart) {
            return actualId == expectedId && actualStart.ToUniversalTime() == expectedStart.ToUniversalTime() &&
                string.Equals(actualName, "SLDWORKS", StringComparison.OrdinalIgnoreCase);
        }

        static bool SameNativeProcess(int processId, DateTime started) {
            try {
                using (var process = Process.GetProcessById(processId)) {
                    return !process.HasExited && MatchesIdentity(process.Id, process.StartTime, process.ProcessName, processId, started);
                }
            } catch (ArgumentException) { return false; }
            catch (InvalidOperationException) { return false; }
            catch (System.ComponentModel.Win32Exception) { return false; }
        }

        bool CanAct() { return !stop.WaitOne(0) && lease.CanWrite && matchesIdentity(); }
        void Run() {
            try {
                while (CanAct()) {
                    scan(CanAct);
                    if (stop.WaitOne(500)) break;
                }
            } catch (Exception error) {
                // Keep failures visible while the owner's native call is still blocked.
                Console.Error.WriteLine("SolidWorks dialog observer stopped: " + error.Message);
            }
        }

        internal bool IsStopped { get { return !worker.IsAlive; } }
        public void Dispose() {
            if (Interlocked.Exchange(ref disposed, 1) == 0) {
                stop.Set();
                worker.Join();
                stop.Dispose();
            } else worker.Join();
        }

        internal static string IntendedButton(string title, string body, bool rearDialogs) {
            if (title == "FeatureWorks" && body.IndexOf("Do you want to proceed with feature recognition?", StringComparison.OrdinalIgnoreCase) >= 0) return "No";
            if (rearDialogs && title == "What's Wrong") return "Close";
            if (rearDialogs && title == "SOLIDWORKS" && body.IndexOf("critically low", StringComparison.OrdinalIgnoreCase) >= 0) return "No";
            return null;
        }

        delegate bool WindowCallback(IntPtr window, IntPtr parameter);
        [DllImport("user32.dll")] static extern bool EnumWindows(WindowCallback callback, IntPtr parameter);
        [DllImport("user32.dll")] static extern bool EnumChildWindows(IntPtr parent, WindowCallback callback, IntPtr parameter);
        [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll")] static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] static extern IntPtr SendMessageTimeout(IntPtr window, uint message, UIntPtr count, StringBuilder text, uint flags, uint timeout, out UIntPtr result);
        [DllImport("user32.dll")] static extern IntPtr SendMessage(IntPtr window, uint message, IntPtr w, IntPtr l);
        static string Text(IntPtr window) {
            var text = new StringBuilder(4096);
            UIntPtr result;
            // Bound WM_GETTEXT even for a control whose UI thread stopped pumping.
            return SendMessageTimeout(window, 0x000D, new UIntPtr((uint)text.Capacity), text, 0x0003, 250, out result) == IntPtr.Zero ? "" : text.ToString();
        }
        static bool Owned(IntPtr window, int processId) { uint actual; GetWindowThreadProcessId(window, out actual); return actual == (uint)processId; }

        internal static void Scan(int processId, bool rearDialogs, Func<bool> allowed) {
            EnumWindows((window, ignored) => {
                if (!allowed()) return false;
                if (!Owned(window, processId) || !IsWindowVisible(window)) return true;
                var title = Text(window);
                if (title != "FeatureWorks" && (!rearDialogs || (title != "What's Wrong" && title != "SOLIDWORKS"))) return true;
                var children = new Dictionary<IntPtr, string>();
                EnumChildWindows(window, (child, unused) => {
                    if (!allowed()) return false;
                    if (Owned(child, processId)) children[child] = Text(child);
                    return true;
                }, IntPtr.Zero);
                var button = IntendedButton(title, string.Join(" ", children.Values), rearDialogs);
                if (button == null) return true;
                foreach (var child in children) {
                    if (child.Value.Replace("&", "") != button || !IsWindowVisible(child.Key)) continue;
                    if (!allowed() || !Owned(window, processId) || !Owned(child.Key, processId) ||
                        Text(window) != title || Text(child.Key).Replace("&", "") != button) return false;
                    // Keep the action in flight until the target returns from BM_CLICK.
                    // Dispose joins this worker before the caller releases its lease.
                    SendMessage(child.Key, 0xF5, IntPtr.Zero, IntPtr.Zero);
                    Console.WriteLine("Completed owned SolidWorks dialog dispatch: " + title + " -> " + button);
                    break;
                }
                return true;
            }, IntPtr.Zero);
        }
    }
}
