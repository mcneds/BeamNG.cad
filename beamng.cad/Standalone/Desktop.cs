using BeamNG.Cad.Engineering;
using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Text;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;

namespace BeamNG.Cad.Standalone
{
    internal sealed class Desktop : Form
    {
        private readonly Button open = new Button { Text = "Open capture...", AutoSize = true };
        private readonly Button view = new Button { Text = "View and edit", AutoSize = true, Enabled = false };
        private readonly Button export = new Button { Text = "Export vehicle...", AutoSize = true, Enabled = false };
        private readonly Button cancel = new Button { Text = "Cancel", AutoSize = true, Enabled = false };
        private readonly TextBox source = new TextBox { ReadOnly = true, Dock = DockStyle.Top, AccessibleName = "Current capture" };
        private readonly Label status = new Label { Dock = DockStyle.Fill, Padding = new Padding(0, 10, 0, 0) };
        private readonly ProgressBar progress = new ProgressBar { Dock = DockStyle.Bottom, Visible = false, Style = ProgressBarStyle.Marquee };
        private string job;
        private string manifest;
        internal VehicleScene Scene { get; private set; }

        internal Desktop()
        {
            Text = "BeamNG.cad";
            Font = SystemFonts.MessageBoxFont;
            ClientSize = new Size(620, 196);
            MinimumSize = new Size(500, 220);
            Padding = new Padding(16);
            StartPosition = FormStartPosition.CenterScreen;
            var actions = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true, Padding = new Padding(0, 8, 0, 0) };
            actions.Controls.AddRange(new Control[] { open, view, export, cancel });
            Controls.AddRange(new Control[] { status, progress, actions, source });
            status.Text = "Open capture.json from a prepared vehicle.";
            open.Click += async (sender, e) =>
            {
                using (var dialog = new OpenFileDialog { Filter = "Vehicle capture|capture.json", RestoreDirectory = true })
                    if (dialog.ShowDialog(this) == DialogResult.OK)
                        await Run("open", dialog.FileName);
            };
            view.Click += async (sender, e) =>
            {
                Dictionary<string, object> edit = null;
                try
                {
                    using (var workspace = new Workspace(Scene, change => edit = change))
                        workspace.ShowDialog(this);
                }
                catch (Exception error)
                {
                    status.Text = error.Message;
                    return;
                }
                if (edit != null) await ChooseDestination("edit", edit);
            };
            export.Click += async (sender, e) => await ChooseDestination("export", null);
            cancel.Click += (sender, e) => Cancel();
            FormClosing += (sender, e) =>
            {
                if (job == null) return;
                e.Cancel = true;
                Cancel();
            };
        }

        private async Task ChooseDestination(string operation, Dictionary<string, object> change)
        {
            using (var dialog = new SaveFileDialog
            {
                Title = operation == "edit" ? "Name a new capture folder" : "Name a new vehicle export folder",
                FileName = operation == "edit" ? "Edited capture" : "Vehicle export",
                InitialDirectory = Directory.GetParent(Path.GetDirectoryName(manifest))?.FullName,
                AddExtension = false, OverwritePrompt = false, RestoreDirectory = true
            })
            {
                if (dialog.ShowDialog(this) == DialogResult.OK)
                    await Run(operation, dialog.FileName, change);
            }
        }

        internal void Cancel()
        {
            if (job == null) return;
            try
            {
                File.WriteAllText(Path.Combine(job, "cancel"), "");
                cancel.Enabled = false;
                status.Text = "Cancelling...";
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                status.Text = error.Message;
            }
        }

        internal string Status => status.Text;

        internal async Task Run(string operation, string path, Dictionary<string, object> change = null)
        {
            if (job != null) throw new InvalidOperationException("A desktop operation is already running.");
            open.Enabled = view.Enabled = export.Enabled = false;
            cancel.Enabled = progress.Visible = true;
            status.Text = operation == "open" ? "Checking capture..." :
                operation == "edit" ? "Validating changes..." : "Building vehicle...";
            job = Path.Combine(Path.GetTempPath(), "bcad-" + Guid.NewGuid().ToString("N"));
            try
            {
                Directory.CreateDirectory(job);
                var request = new
                {
                    operation, change, output = path, manifest = operation == "open" ? path : manifest,
                    snapshot = Scene?.Snapshot, projectId = Scene?.ProjectId, configuration = Scene?.Configuration
                };
                var json = new JavaScriptSerializer { MaxJsonLength = 16 * 1024 * 1024 };
                File.WriteAllText(Path.Combine(job, "request.json"), json.Serialize(request));
                string current = job;
                var updates = new Progress<string>(phase =>
                {
                    if (job == current && cancel.Enabled) status.Text = phase;
                });
                string response = await Task.Run(() => DesktopWorker.Execute(current, updates));
                if (operation == "export")
                {
                    status.Text = "Exported " + json.Deserialize<Dictionary<string, string>>(response)["package"];
                    return;
                }
                var candidate = json.Deserialize<VehicleScene>(response);
                if (candidate.Camera != null)
                {
                    SeatCameraRules.RequireOwner(candidate.Components.Select(c => c.Id), candidate.Camera.ComponentId);
                    SeatCameraRules.ValidateHeight(candidate.Camera.HeightM);
                }
                Scene = candidate;
                manifest = operation == "open" ? path : Path.Combine(path, "capture.json");
                source.Text = manifest;
                Text = "BeamNG.cad | " + Scene.Configuration;
                status.Text = $"{Scene.Components.Length} components, {Scene.Points.Length} named points. " +
                    (operation == "edit" ? "Saved and reopened the edited capture." : "Ready to view.");
            }
            catch (OperationCanceledException) { status.Text = "Cancelled."; }
            catch (Exception error) { status.Text = error.Message; }
            finally
            {
                try { if (Directory.Exists(job)) Directory.Delete(job, true); }
                catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
                {
                    status.Text += " " + error.Message;
                }
                job = null;
                open.Enabled = true;
                export.Enabled = view.Enabled = Scene != null;
                cancel.Enabled = progress.Visible = false;
            }
        }
    }

    internal static class DesktopWorker
    {
        internal static string Execute(string job, IProgress<string> updates)
        {
            string root = Path.GetDirectoryName(typeof(Desktop).Assembly.Location);
            var start = new ProcessStartInfo(Path.Combine(root, @"runtime\python.exe"),
                "-s -P -B -X utf8 -u \"Standalone\\desktop.py\" \"" + job + "\"")
            {
                UseShellExecute = false, CreateNoWindow = true, WorkingDirectory = root,
                RedirectStandardOutput = true, RedirectStandardError = true,
                StandardOutputEncoding = Encoding.UTF8, StandardErrorEncoding = Encoding.UTF8
            };
            foreach (var key in start.EnvironmentVariables.Keys.Cast<string>().Where(
                name => name.StartsWith("PYTHON", StringComparison.OrdinalIgnoreCase)).ToList())
                start.EnvironmentVariables.Remove(key);
            start.EnvironmentVariables["PYTHONHASHSEED"] = "0";
            start.EnvironmentVariables["OPENBLAS_NUM_THREADS"] = "1";
            start.EnvironmentVariables["OPENBLAS_CORETYPE"] = "Haswell";
            start.EnvironmentVariables["MPLBACKEND"] = "Agg";
            using (var worker = Process.Start(start))
            {
                var errors = worker.StandardError.ReadToEndAsync();
                var json = new JavaScriptSerializer();
                string line;
                while ((line = worker.StandardOutput.ReadLine()) != null)
                {
                    const string prefix = "CAD_PROGRESS ";
                    if (line.StartsWith(prefix, StringComparison.Ordinal))
                        updates.Report(json.Deserialize<Dictionary<string, object>>(line.Substring(prefix.Length))["phase"].ToString());
                }
                worker.WaitForExit();
                string error = errors.GetAwaiter().GetResult().Trim();
                if (worker.ExitCode != 0)
                {
                    if (File.Exists(Path.Combine(job, "cancel"))) throw new OperationCanceledException();
                    throw new InvalidOperationException(error.Length > 0 ? error : "The installed vehicle worker failed.");
                }
                return File.ReadAllText(Path.Combine(job, "response.json"));
            }
        }
    }
}
