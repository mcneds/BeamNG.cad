using System;
using System.IO;
using System.Windows.Forms;
using System.Threading;
using System.Threading.Tasks;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        internal IProgress<string> CaptureProgress { get; set; }

        internal async Task<string> CaptureFromAutomation(string document, string configuration, string output,
            CancellationToken cancellation)
        {
            using (cancel = CancellationTokenSource.CreateLinkedTokenSource(cancellation))
            {
                try { return await PublishVehicleCapture(document, configuration, output); }
                finally { cancel = null; }
            }
        }

        private async Task BuildCapturedVariant()
        {
            using var select = new OpenFileDialog
            {
                Title = "Choose a pinned vehicle capture", Filter = "Vehicle capture (capture.json)|capture.json"
            };
            if (select.ShowDialog(this) != DialogResult.OK) return;
            var manifest = select.FileName;
            var captured = await Task.Run(() => CaptureManifest.Open(manifest), cancel.Token);
            using var dialog = new Form { Text = "Build final-drive variant", Width = 620, Height = 245 };
            var fields = new FlowLayoutPanel { Dock = DockStyle.Fill,
                FlowDirection = FlowDirection.TopDown, WrapContents = false, Padding = new Padding(8) };
            fields.Controls.Add(new Label { AutoSize = true, Text = "Capture " + captured.Snapshot });
            fields.Controls.Add(new Label { AutoSize = true, Text = "Reduction device ID" });
            var device = new TextBox { Width = 240 };
            fields.Controls.Add(device);
            fields.Controls.Add(new Label { AutoSize = true, Text = "Final-drive ratio" });
            var ratio = new TextBox { Width = 120 };
            fields.Controls.Add(ratio);
            var build = new Button { Text = "Build", Enabled = false, DialogResult = DialogResult.OK };
            double value = 0;
            EventHandler validate = (sender, args) => build.Enabled = !String.IsNullOrWhiteSpace(device.Text) &&
                double.TryParse(ratio.Text, System.Globalization.NumberStyles.Float, System.Globalization.CultureInfo.CurrentCulture, out value)
                && value > 0 && !double.IsInfinity(value);
            device.TextChanged += validate;
            ratio.TextChanged += validate;
            fields.Controls.Add(build);
            dialog.Controls.Add(fields);
            dialog.AcceptButton = build;
            if (dialog.ShowDialog(this) != DialogResult.OK) return;
            var receipt = await CapturedVariantApi.BuildAsync(settings, manifest, captured.Snapshot, device.Text.Trim(),
                value, NewFolder("vehicle-variant"), new Progress<string>(Report), cancel.Token);
            status.Text = "Built variant receipt: " + receipt;
        }

        private void RequireCaptureContext(string document, string configuration)
        {
            selection.ValidateDocument();
            if (!ComponentAssignments.SameDocument(document, selection.Document) ||
                !ComponentAssignments.SameDocument(document, project.SourceDocument))
                throw new InvalidOperationException("wrong_document: activate the assembly bound to this project.");
            if (!String.Equals(selection.Configuration, configuration, StringComparison.Ordinal))
                throw new InvalidOperationException("wrong_configuration: activate the requested assembly configuration.");
        }

        internal async Task<string> PublishVehicleCapture(string document, string configuration, string output)
        {
            RequireCaptureContext(document, configuration);
            if (project.Driveline==null && project.JointWorkspace.Mode!="authored" && string.IsNullOrWhiteSpace(project.TemplateDefinitionPath)) throw new InvalidOperationException("Select a reviewed or CAD-authored vehicle project.");
            if (Directory.Exists(output) || File.Exists(output)) throw new IOException("Choose a fresh capture directory.");
            return await BuildOrPublishCapture(output,document,configuration);
        }

        private async Task<string> PublishPreparedVehicleCapture(VehicleProject snapshot,int stamp,string document,string configuration,string output)
        {
            RequireCaptureContext(document, configuration);
            var stage = output + ".stage-" + Guid.NewGuid().ToString("N");
            Directory.CreateDirectory(stage);
            try
            {
                var input = Path.Combine(stage, "project.json");
                JsonFile.Write(input, snapshot);
                var bundle = Path.Combine(stage, "bundle");
                var arguments = "capture " + OwnedWorker.Quote(input) + " --configuration " + OwnedWorker.Quote(configuration)
                    + " --project-directory " + OwnedWorker.Quote(Path.GetDirectoryName(project.FilePath))
                    + " --output " + OwnedWorker.Quote(bundle);
                await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,
                    Path.Combine(Path.GetDirectoryName(Worker), "vehicle_capture.py"), arguments,
                    new Progress<string>(Report), cancel.Token, null, settings.FrameOutput);
                var manifest = Path.Combine(bundle, "capture.json");
                var verified = await Task.Run(() => CaptureManifest.Open(manifest), cancel.Token);
                cancel.Token.ThrowIfCancellationRequested();
                RequireCaptureContext(document, configuration);
                if (model.GetUpdateStamp() != stamp || verified.ProjectId != project.Identity.Id ||
                    !String.Equals(verified.Configuration, configuration, StringComparison.Ordinal))
                    throw new InvalidOperationException("stale_capture: refresh the native inputs and publish again.");
                Directory.Move(bundle, output);
                return verified.Snapshot;
            }
            finally { Directory.Delete(stage, true); }
        }
    }
}
