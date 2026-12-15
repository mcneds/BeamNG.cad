using System;
using System.Collections.Generic;
using System.Diagnostics;
using BeamNG.Cad.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.UI
{
    // Independent modeless window. No operation reads SolidWorks' active document.
    internal sealed partial class VehicleTestJobsForm : HandbookForm
    {
        private readonly ExporterSettings settings;
        private readonly string store;
        private readonly TextBox job = new TextBox { Width = 480 };
        private readonly TextBox result = new TextBox { Multiline = true, Dock = DockStyle.Fill, ReadOnly = true,
            ScrollBars = ScrollBars.Both, WordWrap = false };
        private readonly ComboBox scenario = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList };
        private readonly NumericUpDown repeats = new NumericUpDown { Minimum = 1, Maximum = 10000, Value = 1, Width = 65 };
        private readonly FlowLayoutPanel controls = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true };
        private readonly JavaScriptSerializer json = new JavaScriptSerializer { MaxJsonLength = int.MaxValue };

        internal VehicleTestJobsForm(ExporterSettings settings)
        {
            this.settings = settings;
            store = Path.Combine(BuildStorage.EnsureDirectory(settings.FrameOutput), "automation-jobs");
            Text = "Vehicle test jobs"; Width = 800; Height = 470;
            scenario.Items.AddRange(new object[] {"acceleration", "settle"}); scenario.SelectedIndex = 0;
            controls.Controls.Add(scenario);
            controls.Controls.Add(new Label { Text = "Repeats", AutoSize = true });
            controls.Controls.Add(repeats);
            controls.Controls.Add(RegisteredButton.SubmitPackage(this));
            controls.Controls.Add(new Label { Text = "Job ID", AutoSize = true });
            controls.Controls.Add(job);
            controls.Controls.Add(RegisteredButton.Status(this));
            controls.Controls.Add(RegisteredButton.Results(this));
            controls.Controls.Add(RegisteredButton.CancelJob(this));
            Controls.Add(result); Controls.Add(controls);
            result.Text = "Job store: " + store;
        }

        private async void RunJob(Func<Task> action)
        {
            controls.Enabled = false;
            try { await action(); }
            catch (Exception ex) { if (!IsDisposed) result.Text = ex.Message; }
            finally { if (!IsDisposed) controls.Enabled = true; }
        }

        private async Task<string> Call(params string[] args)
        {
            var cli = Path.Combine(Path.GetDirectoryName(typeof(VehicleTestJobsForm).Assembly.Location), "FramePipeline", "harness_jobs.py");
            var start = new ProcessStartInfo(settings.CalibrationPythonExecutable,
                "-B " + string.Join(" ", new[]{cli}.Concat(args).Select(OwnedWorker.Quote))) {
                UseShellExecute = false, CreateNoWindow = true, RedirectStandardOutput = true, RedirectStandardError = true
            };
            BuildStorage.ConfigureScratch(start, store);
            using var operation = DiagnosticLog.BeginIfRunning(DiagnosticOperationKind.WorkerProcess, DiagnosticStage.JobCommand);
            try
            {
                using var process = Process.Start(start);
                var stdout = process.StandardOutput.ReadToEndAsync();
                var stderr = process.StandardError.ReadToEndAsync();
                await Task.WhenAll(stdout, stderr, Task.Run(() => process.WaitForExit()));
                operation?.ReturnCode(DiagnosticStage.WorkerExit, process.ExitCode);
                if (string.IsNullOrWhiteSpace(stdout.Result)) throw new IOException(stderr.Result);
                // The CLI also returns structured job state on a nonzero exit.
                if (process.ExitCode == 0) operation?.Complete();
                else operation?.Fail(null);
                return stdout.Result.Trim();
            }
            catch (Exception error)
            {
                operation?.Fail(error);
                throw;
            }
        }

        private async Task Submit()
        {
            using var select = new OpenFileDialog { Filter = "Built revision (capture-build.json)|capture-build.json" };
            if (select.ShowDialog(this) != DialogResult.OK) return;
            await SubmitPackage(select.FileName);
        }

        internal async Task SubmitPackage(string receiptFile)
        {
            var package = Path.GetDirectoryName(receiptFile);
            var receipt = json.Deserialize<Dictionary<string,object>>(File.ReadAllText(receiptFile));
            Directory.CreateDirectory(store);
            string id = Guid.NewGuid().ToString("N");
            var pin = await Call("test.plan", package, "--revision", (string)receipt["revision"], "--scenario",
                (string)scenario.SelectedItem, "--repeats", repeats.Value.ToString());
            if (!json.Deserialize<Dictionary<string,object>>(pin).ContainsKey("protocol")) throw new IOException(pin);
            string plan = Path.Combine(store, id + ".json");
            try
            {
                File.WriteAllText(plan, pin);
                var response = await Call("test.run", "--plan", plan, "--package", package, "--store", store,
                    "--game", settings.GameDirectory, "--profile", Path.Combine(store, "profile"),
                    "--startup-timeout", "420", "--request-id", id);
                var state = json.Deserialize<Dictionary<string,object>>(response);
                if (!IsDisposed && state.TryGetValue("jobId", out var value)) job.Text = (string)value;
                if (!IsDisposed) result.Text = response;
            }
            finally { File.Delete(plan); }
        }

        private async Task Query(string operation)
        {
            var reply = await Call(operation, job.Text.Trim(), "--store", store);
            if (!IsDisposed) result.Text = reply;
        }
    }
}
