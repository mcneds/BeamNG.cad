namespace BeamNG.Cad.Development {
    using System.Windows.Forms;

    public static class SolidWorksDialogObserverCheck {
        static void Check(bool value, string message) { if (!value) throw new Exception(message); }
        static void Refuses(Action action) {
            try { action(); } catch (InvalidOperationException) { return; }
            throw new Exception("Expected observer refusal before scanning.");
        }

        public static void Run(string root) {
            var start = DateTime.UtcNow;
            Check(SolidWorksDialogObserver.MatchesIdentity(17, start, "SLDWORKS", 17, start), "matching identity");
            Check(!SolidWorksDialogObserver.MatchesIdentity(18, start, "SLDWORKS", 17, start), "foreign PID refused");
            Check(!SolidWorksDialogObserver.MatchesIdentity(17, start.AddTicks(1), "SLDWORKS", 17, start), "reused PID refused");
            Check(!SolidWorksDialogObserver.MatchesIdentity(17, start, "Other", 17, start), "non-CAD process refused");
            Check(SolidWorksDialogObserver.IntendedButton("FeatureWorks", "Do you want to proceed with feature recognition?", false) == "No", "expected recognition prompt");
            Check(SolidWorksDialogObserver.IntendedButton("FeatureWorks", "Other feature recognition question", false) == null, "unrecognized question refused");
            Check(SolidWorksDialogObserver.IntendedButton("Other", "Do you want to proceed with feature recognition?", true) == null, "foreign dialog title refused");
            Check(SolidWorksDialogObserver.IntendedButton("What's Wrong", "details", false) == null, "front observer ignores rear dialog");
            Check(SolidWorksDialogObserver.IntendedButton("What's Wrong", "details", true) == "Close", "rear warning close");
            Check(SolidWorksDialogObserver.IntendedButton("SOLIDWORKS", "resources are critically low", true) == "No", "rear low-resource refusal");
            Check(SolidWorksDialogObserver.IntendedButton("SOLIDWORKS", "Save this document?", true) == null, "save prompt untouched");

            using (var lease = File.Open(Path.Combine(root, "lease.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None)) {
                Refuses(() => new SolidWorksDialogObserver(lease, () => false, allowed => { throw new Exception("refused identity scanned"); }));
                using (var current = Process.GetCurrentProcess())
                    Refuses(() => SolidWorksDialogObserver.Start(lease, current.Id, current.StartTime, false));

                using (var entered = new ManualResetEvent(false))
                using (var leave = new ManualResetEvent(false))
                using (var stopping = new ManualResetEvent(false))
                using (var disposed = new ManualResetEvent(false)) {
                    int actions = 0;
                    var observer = new SolidWorksDialogObserver(lease, () => true, allowed => {
                        entered.Set();
                        var deadline = Stopwatch.StartNew();
                        while (!leave.WaitOne(10)) {
                            if (!allowed()) stopping.Set();
                            if (deadline.Elapsed.TotalSeconds > 20) throw new Exception("fixture callback timed out");
                        }
                        if (allowed()) Interlocked.Increment(ref actions);
                    });
                    Thread disposer = null;
                    try {
                        Check(entered.WaitOne(5000), "observer started while owner holds lease");
                        Console.WriteLine("observer-ready");
                        Check(Console.ReadLine() == "continue", "first external contention check");
                        disposer = new Thread(() => { observer.Dispose(); disposed.Set(); });
                        disposer.Start();
                        Check(stopping.WaitOne(5000), "disposal disables new actions before waiting");
                        Check(!disposed.WaitOne(0), "disposal waits for in-flight observation");
                        Check(lease.CanWrite, "lease stays held while stopping");
                        leave.Set();
                        Check(disposed.WaitOne(5000), "observer stop completed");
                        disposer.Join();
                        Check(observer.IsStopped && actions == 0, "no action after disposal requested");
                        Check(lease.CanWrite, "observer does not release its owner's lease");
                        Console.WriteLine("observer-stopped");
                        Check(Console.ReadLine() == "continue", "second external contention check");
                    } finally {
                        leave.Set();
                        observer.Dispose();
                        if (disposer != null) disposer.Join();
                    }
                }

                int identity = 1, scans = 0;
                using (var changed = new ManualResetEvent(false))
                using (var observer = new SolidWorksDialogObserver(lease, () => Volatile.Read(ref identity) == 1, allowed => {
                    Interlocked.Exchange(ref identity, 0);
                    if (allowed()) Interlocked.Increment(ref scans);
                    changed.Set();
                })) {
                    Check(changed.WaitOne(5000), "identity changed during observation");
                    Check(SpinWait.SpinUntil(() => observer.IsStopped, 5000), "changed identity stops observer");
                    Check(scans == 0, "no action after PID identity changes");
                }
                CheckModalUnblocksOwner(lease);
            }

            var closed = File.Open(Path.Combine(root, "closed.lock"), FileMode.OpenOrCreate, FileAccess.ReadWrite, FileShare.None);
            closed.Dispose();
            Refuses(() => new SolidWorksDialogObserver(closed, () => true, allowed => { throw new Exception("closed lease scanned"); }));
            Console.WriteLine("PASS owned observer ordering, identity, matching and isolated modal flow");
        }

        sealed class DelayedClickButton : Button {
            readonly ManualResetEvent entered, release, completed, timedOut;
            internal DelayedClickButton(ManualResetEvent entered, ManualResetEvent release, ManualResetEvent completed, ManualResetEvent timedOut) {
                this.entered = entered; this.release = release; this.completed = completed; this.timedOut = timedOut;
            }
            protected override void WndProc(ref Message message) {
                if (message.Msg != 0xF5) { base.WndProc(ref message); return; }
                entered.Set();
                // Only the synthetic fixture has a deadline, so failed assertions can clean up.
                if (!release.WaitOne(30000)) timedOut.Set();
                try { base.WndProc(ref message); }
                finally { completed.Set(); }
            }
        }

        static void CheckModalUnblocksOwner(FileStream lease) {
            using (var ready = new ManualResetEvent(false))
            using (var entered = new ManualResetEvent(false))
            using (var release = new ManualResetEvent(false))
            using (var completed = new ManualResetEvent(false))
            using (var timedOut = new ManualResetEvent(false))
            using (var disposing = new ManualResetEvent(false))
            using (var disposed = new ManualResetEvent(false)) {
                Exception uiError = null;
                var ui = new Thread(() => {
                    try {
                        using (var form = new Form { Text = "FeatureWorks", Width = 480, Height = 180, ShowInTaskbar = false })
                        using (var timeout = new System.Windows.Forms.Timer { Interval = 10000 }) {
                            var label = new Label { Text = "Do you want to proceed with feature recognition?", Left = 15, Top = 20, Width = 440 };
                            var button = new DelayedClickButton(entered, release, completed, timedOut) { Text = "No", Left = 15, Top = 60, Width = 100 };
                            button.Click += (sender, args) => form.DialogResult = DialogResult.No;
                            timeout.Tick += (sender, args) => form.DialogResult = DialogResult.Cancel;
                            form.Shown += (sender, args) => ready.Set();
                            form.Controls.Add(label); form.Controls.Add(button);
                            timeout.Start();
                            Check(form.ShowDialog() == DialogResult.No, "owned observer releases a blocking synthetic modal");
                            timeout.Stop();
                        }
                    } catch (Exception error) { uiError = error; }
                });
                ui.SetApartmentState(ApartmentState.STA);
                ui.IsBackground = true;
                SolidWorksDialogObserver observer = null;
                Thread disposer = null;
                ui.Start();
                try {
                    Check(ready.WaitOne(5000), "synthetic modal is ready");
                    int processId;
                    using (var process = Process.GetCurrentProcess()) processId = process.Id;
                    observer = new SolidWorksDialogObserver(lease, () => lease.CanWrite,
                        allowed => SolidWorksDialogObserver.Scan(processId, false, allowed));
                    Check(entered.WaitOne(5000), "real scanner enters the delayed BM_CLICK handler");
                    disposer = new Thread(() => { disposing.Set(); observer.Dispose(); disposed.Set(); });
                    disposer.IsBackground = true;
                    disposer.Start();
                    Check(disposing.WaitOne(5000), "disposal requested during real button handling");
                    Check(!disposed.WaitOne(250), "disposal waits for the target BM_CLICK handler");
                    Check(!completed.WaitOne(0) && lease.CanWrite, "handler remains pending under the live lease");
                    Console.WriteLine("dialog-handler-blocked");
                    Check(Console.ReadLine() == "continue", "external contention while button handler is paused");
                    Check(!disposed.WaitOne(0) && !completed.WaitOne(0), "disposal and handler stay pending throughout contention");
                    release.Set();
                    Check(completed.WaitOne(5000), "target button handler completed");
                    Check(disposed.WaitOne(5000), "observer disposal completes after the target handler");
                    disposer.Join();
                    Check(ui.Join(5000), "synthetic modal owner returned");
                    if (uiError != null) throw new Exception("synthetic modal failed", uiError);
                    Check(!timedOut.WaitOne(0), "handler was explicitly released before fixture timeout");
                    Check(observer.IsStopped && lease.CanWrite, "lease remains held through completed observer disposal");
                    Console.WriteLine("dialog-handler-completed");
                    Check(Console.ReadLine() == "continue", "external contention before outer lease release");
                } finally {
                    release.Set();
                    if (observer != null) observer.Dispose();
                    if (disposer != null) disposer.Join();
                    Check(ui.Join(15000), "synthetic UI thread cleaned up");
                }
            }
        }
    }
}
