// Test-only Win32 driver for the real MSI full UI. No external-UI callback, global
// input, foreground-window change or production test property is used here.
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Runtime.InteropServices;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

namespace BeamngInstallerTests {
    public sealed class WizardControl {
        public long Handle;
        public string ClassName;
        public string Text;
        public bool Enabled;
        public int CheckState;
    }

    public sealed class WizardWindow {
        public string Stage;
        public long ElapsedMilliseconds;
        public long Handle;
        public string Title;
        public bool Enabled;
        public WizardControl[] Controls;
    }

    public sealed class InstallerWizardDriver : IDisposable {
        private delegate bool EnumWindowProc(IntPtr window, IntPtr parameter);
        [DllImport("user32.dll")] private static extern bool EnumWindows(EnumWindowProc callback, IntPtr parameter);
        [DllImport("user32.dll")] private static extern bool EnumChildWindows(IntPtr parent, EnumWindowProc callback, IntPtr parameter);
        [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr window, out uint processId);
        [DllImport("user32.dll")] private static extern bool IsWindowVisible(IntPtr window);
        [DllImport("user32.dll")] private static extern bool IsWindowEnabled(IntPtr window);
        [DllImport("user32.dll")] private static extern IntPtr GetAncestor(IntPtr window, uint flags);
        [DllImport("user32.dll", CharSet = CharSet.Unicode)] private static extern int GetClassName(IntPtr window, StringBuilder text, int count);
        [DllImport("user32.dll", CharSet = CharSet.Unicode, EntryPoint = "SendMessageTimeoutW")]
        private static extern IntPtr ReadText(IntPtr window, uint message, UIntPtr count, StringBuilder text, uint flags, uint timeout, out UIntPtr result);
        [DllImport("user32.dll", EntryPoint = "SendMessageTimeoutW")]
        private static extern IntPtr ReadState(IntPtr window, uint message, UIntPtr wparam, IntPtr lparam, uint flags, uint timeout, out UIntPtr result);
        [DllImport("user32.dll", SetLastError = true)] private static extern bool PostMessage(IntPtr window, uint message, IntPtr wparam, IntPtr lparam);

        private readonly Process process;
        private readonly Stopwatch clock = Stopwatch.StartNew();
        private readonly long maximumMilliseconds;
        private bool disposed;
        public readonly int ProcessId;
        public readonly int SessionId;
        public readonly string StartedUtc;
        public readonly List<WizardWindow> Observations = new List<WizardWindow>();
        public readonly List<string> Actions = new List<string>();
        public int? ExitCode;
        public bool Completed;
        public bool ForcedTermination;
        public string CleanupError;

        public InstallerWizardDriver(string package, string log, int timeoutSeconds, string operation) {
            if (operation != "/i" && operation != "/f" && operation != "/x")
                throw new ArgumentException("Unknown wizard operation.", "operation");
            if (Environment.OSVersion.Platform != PlatformID.Win32NT || !Environment.Is64BitProcess)
                throw new InvalidOperationException("Full-wizard checks require 64-bit Windows.");
            if (!Environment.UserInteractive || Process.GetCurrentProcess().SessionId == 0)
                throw new InvalidOperationException("Full-wizard checks require an interactive Windows runner session.");
            if (timeoutSeconds < 30 || timeoutSeconds > 600) throw new ArgumentOutOfRangeException("timeoutSeconds");
            maximumMilliseconds = timeoutSeconds * 1000L;
            var start = new ProcessStartInfo(Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.System), "msiexec.exe"));
            start.Arguments = operation + " " + Quote(package) + " /qf /norestart /l*v " + Quote(log);
            start.UseShellExecute = false;
            process = Process.Start(start);
            ProcessId = process.Id;
            SessionId = process.SessionId;
            StartedUtc = process.StartTime.ToUniversalTime().ToString("o");
            if (SessionId != Process.GetCurrentProcess().SessionId) {
                Dispose();
                throw new InvalidOperationException("The test MSI did not start in the runner's desktop session.");
            }
        }

        private static string Quote(string value) {
            if (String.IsNullOrEmpty(value) || value.IndexOfAny(new char[] { '"', '\r', '\n' }) >= 0)
                throw new ArgumentException("Expected a literal MSI/log path.");
            return "\"" + Path.GetFullPath(value) + "\"";
        }

        private static string Normalize(string text) {
            return Regex.Replace(text ?? "", @"\{\\[^}]+\}", "").Replace("&", "").Trim();
        }

        private bool Owns(IntPtr window) {
            uint owner;
            GetWindowThreadProcessId(window, out owner);
            return owner == (uint)ProcessId;
        }

        private static string TextOf(IntPtr window) {
            var text = new StringBuilder(4096);
            UIntPtr result;
            // GetWindowText cannot read another process's control text. WM_GETTEXT
            // is system-marshalled, and each read is bounded even for a stuck UI.
            if (ReadText(window, 0x000d, (UIntPtr)text.Capacity, text, 2, 200, out result) == IntPtr.Zero)
                return "";
            return Normalize(text.ToString());
        }

        private List<WizardWindow> ReadWindows(string stage) {
            var windows = new List<WizardWindow>();
            if (process.HasExited) return windows;
            if (process.SessionId != SessionId || process.StartTime.ToUniversalTime().ToString("o") != StartedUtc)
                throw new InvalidOperationException("The test MSI process identity changed.");
            EnumWindows(delegate(IntPtr window, IntPtr parameter) {
                if (!Owns(window) || !IsWindowVisible(window)) return true;
                var controls = new List<WizardControl>();
                EnumChildWindows(window, delegate(IntPtr child, IntPtr ignored) {
                    if (!Owns(child) || !IsWindowVisible(child)) return true;
                    var className = new StringBuilder(128);
                    GetClassName(child, className, className.Capacity);
                    int check = -1;
                    UIntPtr value;
                    if (className.ToString() == "Button" && ReadState(child, 0x00f0, UIntPtr.Zero, IntPtr.Zero, 2, 200, out value) != IntPtr.Zero)
                        check = (int)value.ToUInt64(); // BM_GETCHECK, never BM_SETCHECK.
                    controls.Add(new WizardControl { Handle = child.ToInt64(), ClassName = className.ToString(),
                        Text = TextOf(child), Enabled = IsWindowEnabled(child), CheckState = check });
                    return true;
                }, IntPtr.Zero);
                windows.Add(new WizardWindow { Stage = stage, ElapsedMilliseconds = clock.ElapsedMilliseconds,
                    Handle = window.ToInt64(), Title = TextOf(window), Enabled = IsWindowEnabled(window), Controls = controls.ToArray() });
                return true;
            }, IntPtr.Zero);
            return windows;
        }

        private static bool Contains(WizardWindow window, string marker) {
            foreach (var control in window.Controls)
                if (control.Text.IndexOf(marker, StringComparison.OrdinalIgnoreCase) >= 0) return true;
            return false;
        }

        private static WizardControl Button(WizardWindow window, string caption) {
            WizardControl match = null;
            foreach (var control in window.Controls) {
                if (control.Enabled && control.ClassName == "Button" &&
                    String.Equals(control.Text, Normalize(caption), StringComparison.OrdinalIgnoreCase)) {
                    if (match != null) throw new InvalidOperationException("Ambiguous button: " + caption);
                    match = control;
                }
            }
            return match;
        }

        private WizardWindow Wait(string stage, string marker, string button, int seconds) {
            long deadline = Math.Min(maximumMilliseconds, clock.ElapsedMilliseconds + seconds * 1000L);
            while (clock.ElapsedMilliseconds < deadline) {
                if (process.HasExited) throw new InvalidOperationException("The MSI exited before " + stage + ": " + process.ExitCode);
                foreach (var window in ReadWindows(stage)) {
                    if (window.Enabled && (marker == null || Contains(window, marker)) &&
                        (button == null || Button(window, button) != null)) {
                        Observations.Add(window);
                        return window;
                    }
                }
                Thread.Sleep(100);
            }
            Observations.AddRange(ReadWindows(stage + " (timeout)"));
            throw new TimeoutException("The owned MSI did not reach " + stage + ". See the wizard JSON and MSI log.");
        }

        public void WaitForPage(string stage, string marker) { Wait(stage, marker, null, 30); }

        private void Click(WizardWindow window, WizardControl button) {
            var handle = new IntPtr(button.Handle);
            // Revalidate the exact handle immediately before posting; stale windows
            // or an unrelated desktop application can never receive an action.
            if (process.HasExited || !Owns(handle) || !Owns(new IntPtr(window.Handle)) || !IsWindowVisible(handle) || !IsWindowEnabled(handle) ||
                !IsWindowEnabled(new IntPtr(window.Handle)) || GetAncestor(handle, 2).ToInt64() != window.Handle || TextOf(handle) != button.Text)
                throw new InvalidOperationException("The owned MSI button changed before it could be clicked.");
            if (!PostMessage(handle, 0x00f5, IntPtr.Zero, IntPtr.Zero)) // BM_CLICK; asynchronous for modal dialogs.
                throw new System.ComponentModel.Win32Exception(Marshal.GetLastWin32Error());
            Actions.Add(clock.ElapsedMilliseconds + "ms: " + window.Stage + " -> " + button.Text);
        }

        public void ClickButton(string stage, string caption) {
            var window = Wait(stage, null, caption, 30);
            Click(window, Button(window, caption));
        }

        public void AssertChecked(string stage, string caption, bool expected) {
            var window = Wait(stage, null, caption, 30);
            int actual = Button(window, caption).CheckState;
            if (actual != (expected ? 1 : 0))
                throw new InvalidOperationException(stage + ": unexpected selection for '" + caption + "': " + actual);
        }

        public void Select(string stage, string caption) {
            ClickButton(stage, caption);
            long deadline = Math.Min(maximumMilliseconds, clock.ElapsedMilliseconds + 10000);
            while (clock.ElapsedMilliseconds < deadline) {
                foreach (var window in ReadWindows(stage)) {
                    var button = window.Enabled ? Button(window, caption) : null;
                    if (button != null && button.CheckState == 1) { Observations.Add(window); return; }
                }
                Thread.Sleep(100);
            }
            throw new TimeoutException("The MSI did not select '" + caption + "'.");
        }

        public void Cancel() {
            ClickButton("cancel", "Cancel");
            WaitForPage("cancel confirmation", "Are you sure you want to cancel");
            ClickButton("confirm cancel", "Yes");
        }

        public void Finish(int expectedExit) {
            long deadline = Math.Min(maximumMilliseconds, clock.ElapsedMilliseconds + 180000);
            bool clickedFinish = false;
            while (!process.HasExited && clock.ElapsedMilliseconds < deadline) {
                if (!clickedFinish) {
                    foreach (var window in ReadWindows("exit dialog")) {
                        var button = window.Enabled ? Button(window, "Finish") : null;
                        if (button != null) { Observations.Add(window); Click(window, button); clickedFinish = true; break; }
                    }
                }
                Thread.Sleep(100);
            }
            if (!process.HasExited) {
                Observations.AddRange(ReadWindows("completion timeout"));
                throw new TimeoutException("The owned MSI did not finish within the wizard timeout.");
            }
            ExitCode = process.ExitCode;
            if (!clickedFinish || ExitCode != expectedExit)
                throw new InvalidOperationException("Expected full-wizard Finish and MSI exit " + expectedExit + "; observed Finish=" + clickedFinish + ", exit=" + ExitCode);
            Completed = true;
        }

        public void Dispose() {
            if (disposed) return;
            disposed = true;
            try {
                if (!process.HasExited) {
                    Observations.AddRange(ReadWindows("failure cleanup"));
                    var cleanup = Stopwatch.StartNew();
                    while (!process.HasExited && cleanup.ElapsedMilliseconds < 10000) {
                        foreach (var window in ReadWindows("failure cleanup")) {
                            if (!window.Enabled) continue;
                            var button = Contains(window, "Are you sure you want to cancel") ? Button(window, "Yes") :
                                (Button(window, "Finish") ?? Button(window, "Cancel") ?? Button(window, "OK"));
                            if (button != null) { Click(window, button); break; }
                        }
                        Thread.Sleep(250);
                    }
                }
            } catch (Exception error) { CleanupError = error.ToString(); }
            finally {
                try {
                    if (!process.HasExited) {
                        // Process.Kill uses this retained process handle, including
                        // when a window vanished during graceful cleanup. Never kill
                        // by name, enumerate other msiexec processes, or stop services.
                        ForcedTermination = true;
                        process.Kill();
                        if (!process.WaitForExit(5000)) CleanupError = "The owned MSI process did not exit after termination.";
                    }
                    if (process.HasExited) ExitCode = process.ExitCode;
                } catch (Exception error) { CleanupError = (CleanupError ?? "") + Environment.NewLine + error; }
                finally { process.Dispose(); }
            }
        }
    }
}
