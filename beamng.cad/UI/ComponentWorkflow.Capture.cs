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
        private async Task BuildCapturedVariant()
        {
            using var select = new OpenFileDialog
            {
                Title = "Choose a pinned vehicle capture", Filter = "Vehicle capture (capture.json)|capture.json"
            };
            if (select.ShowDialog(this) != DialogResult.OK) return;
            var manifest = select.FileName;
            var captured = await Task.Run(() => CaptureManifest.Open(manifest), cancel.Token);
            using var dialog = new HandbookForm { Text = "Build final-drive variant", Width = 620, Height = 245 };
            var fields = new FlowLayoutPanel { Dock = DockStyle.Fill,
                FlowDirection = FlowDirection.TopDown, WrapContents = false, Padding = new Padding(8) };
            fields.Controls.Add(new Label { AutoSize = true, Text = "Capture " + captured.Snapshot });
            fields.Controls.Add(new Label { AutoSize = true, Text = "Reduction device ID" });
            var device = new TextBox { Width = 240 };
            fields.Controls.Add(device);
            fields.Controls.Add(new Label { AutoSize = true, Text = "Final-drive ratio" });
            var ratio = new TextBox { Width = 120 };
            fields.Controls.Add(ratio);
            var build = new Button { Name = "BuildCapturedVariant", Text = "Build", Enabled = false, DialogResult = DialogResult.OK };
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

        internal Task<string> PublishVehicleCapture(string document, string configuration, string output)
        {
            if (Selected != null) SaveParameters();
            return CadIntake().Publish(document,configuration,output);
        }
    }
}
