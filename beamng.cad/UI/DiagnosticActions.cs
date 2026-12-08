using System;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Diagnostics;

namespace BeamNG.Cad.UI
{
    internal static class DiagnosticActions
    {
        // Managed host fixtures replace this only on their UI thread and restore it
        // when they finish. Every Settings view then uses the fixture's owned store.
        [ThreadStatic] internal static Func<Control> CreateOverride = null;

        internal static Control Create() => CreateOverride == null ? CreateDefault() : CreateOverride();

        private static Control CreateDefault() => Create(DiagnosticLog.LogDirectory,
            () => DiagnosticLog.Start().IsEnabled,
            path => Process.Start(new ProcessStartInfo(path) { UseShellExecute = true }),
            ChooseExport, DiagnosticStore.Export);

        private static string ChooseExport(IWin32Window owner)
        {
            using (var dialog = new SaveFileDialog { Filter = "Diagnostic archive (*.zip)|*.zip", Title = "Export sanitized diagnostics", FileName = "BeamNG.cad-diagnostics-" + DateTime.UtcNow.ToString("yyyyMMdd-HHmmss") + ".zip", AddExtension = true, DefaultExt = "zip", OverwritePrompt = true })
                return dialog.ShowDialog(owner) == DialogResult.OK ? dialog.FileName : null;
        }

        internal static Control Create(string logDirectory, Func<bool> ensureSession,
            Action<string> openFolder, Func<IWin32Window, string> chooseExport,
            Func<string, string, DiagnosticExportResult> exportLogs)
        {
            var group = new GroupBox { Text = "Diagnostics", Name = "Diagnostics", AutoSize = true, Dock = DockStyle.Top };
            var body = new FlowLayoutPanel { AutoSize = true, Dock = DockStyle.Top, FlowDirection = FlowDirection.TopDown, WrapContents = false };
            var description = new Label { AutoSize = true, MaximumSize = new System.Drawing.Size(440, 0), Text = "Diagnostic sessions are saved locally. Nothing is uploaded. Export includes stages and error codes; CAD data and exception messages are excluded." };
            var status = new Label { Name = "DiagnosticsStatus", AutoSize = true, MaximumSize = new System.Drawing.Size(440, 0) };
            var buttons = new FlowLayoutPanel { AutoSize = true, WrapContents = true };
            var open = new Button { Name = "OpenLogsFolder", Text = "Open Logs Folder", AutoSize = true };
            var export = new Button { Name = "ExportDiagnostics", Text = "Export Diagnostics...", AutoSize = true };
            var refresh = new Button { Name = "RefreshDiagnostics", Text = "Refresh status", AutoSize = true };
            var refreshing = false;
            async Task Refresh()
            {
                if (refreshing) return;
                refreshing = true; refresh.Enabled = false;
                var previous = SynchronizationContext.Current;
                if (!(previous is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                try
                {
                    var enabled = ensureSession();
                    var sessions = await Task.Run(() => DiagnosticStore.ReadSessions(logDirectory));
                    if (status.IsDisposed) return;
                    var interrupted = sessions.Count(s => s.State == DiagnosticSessionState.Interrupted);
                    var latest = sessions.FirstOrDefault(s => s.State == DiagnosticSessionState.Interrupted);
                    status.Text = (enabled ? "Local diagnostics are available." : "Local diagnostics are unavailable; authoring can continue.") +
                        (interrupted == 0 ? " No interrupted sessions found." : " " + interrupted + " potentially interrupted session(s)." +
                            (latest?.LastStage == null ? "" : " Last recorded stage: " + latest.LastStage + ".") + " An interruption alone does not confirm a crash.");
                }
                catch (Exception) { if (!status.IsDisposed) status.Text = "Diagnostic status is unavailable; authoring can continue."; }
                finally
                {
                    refreshing = false; if (!refresh.IsDisposed) refresh.Enabled = true;
                    SynchronizationContext.SetSynchronizationContext(previous);
                }
            }
            open.Click += (sender, args) =>
            {
                try
                {
                    ensureSession();
                    if (!Directory.Exists(logDirectory)) { status.Text = "No diagnostic folder is available."; return; }
                    openFolder(logDirectory);
                }
                catch (Exception) { status.Text = "The diagnostic folder could not be opened."; }
            };
            export.Click += async (sender, args) =>
            {
                string destination;
                try { destination = chooseExport(group); }
                catch (Exception) { if (!status.IsDisposed) status.Text = "Diagnostics could not be exported."; return; }
                if (string.IsNullOrEmpty(destination)) return;
                // A native host or the last modal dialog can leave a generic context.
                // Capture the owning WinForms thread before the background export.
                var previous = SynchronizationContext.Current;
                if (!(previous is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                export.Enabled = false;
                try
                {
                    var result = await Task.Run(() => exportLogs(logDirectory, destination));
                    if (status.IsDisposed) return;
                    status.Text = result.Success ? "Exported " + result.SessionCount + " session(s), " + result.RecordCount + " records." +
                        (result.SkippedCount == 0 ? "" : " Invalid or incomplete records were omitted.") : "Diagnostics could not be exported. Choose a writable location outside the logs folder.";
                }
                catch (Exception) { if (!status.IsDisposed) status.Text = "Diagnostics could not be exported."; }
                finally
                {
                    if (!export.IsDisposed) export.Enabled = true;
                    SynchronizationContext.SetSynchronizationContext(previous);
                }
            };
            refresh.Click += async (sender, args) => await Refresh();
            group.HandleCreated += async (sender, args) => await Refresh();
            buttons.Controls.Add(open); buttons.Controls.Add(export); buttons.Controls.Add(refresh);
            body.Controls.Add(description); body.Controls.Add(buttons); body.Controls.Add(status); group.Controls.Add(body);
            return group;
        }
    }
}
