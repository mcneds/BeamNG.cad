using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;
using System;
using System.IO;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private readonly Label vehicleCalibrationState = new Label { AutoSize = true, Margin = new Padding(4, 8, 4, 4) };

        private void RefreshVehicleCalibration(bool verified = false)
        {
            var active = project.VehicleCalibration;
            vehicleCalibrationState.Text = active == null
                ? "Vehicle calibration · Default settings"
                : "Vehicle calibration · " + active.Name + (verified ? " · Matched on the last build" : " · Checked during build");
        }

        private async Task ChooseVehicleCalibration()
        {
            using (var picker = new OpenFileDialog { Title = "Choose reviewed vehicle calibration", Filter = "Vehicle calibration JSON|*.json" })
            {
                if (picker.ShowDialog(this) != DialogResult.OK) return;
                var bytes = File.ReadAllBytes(picker.FileName);
                string hash;
                using (var sha = SHA256.Create())
                    hash = BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
                var output = NewFolder("vehicle-calibration-review") + ".json";
                await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable, Worker,
                    "vehicle-calibration-info --calibration-record " + OwnedWorker.Quote(picker.FileName) +
                    " --output " + OwnedWorker.Quote(output), new Progress<string>(Report), cancel.Token, null, settings.FrameOutput);
                var selection = JsonFile.Read<VehicleCalibrationSelection>(output);
                if (selection.Sha256 != hash)
                    throw new InvalidOperationException("Vehicle calibration changed while it was being reviewed. Choose it again.");
                selection.File = Path.GetFileName(project.FilePath) + ".calibration-" + hash + ".json";
                var destination = Path.Combine(Path.GetDirectoryName(project.FilePath), selection.File);
                if (!File.Exists(destination))
                {
                    var staging = destination + "." + Guid.NewGuid().ToString("N") + ".tmp";
                    try { File.WriteAllBytes(staging, bytes); File.Move(staging, destination); }
                    finally { if (File.Exists(staging)) File.Delete(staging); }
                }
                else if (!System.Linq.Enumerable.SequenceEqual(bytes, File.ReadAllBytes(destination)))
                    throw new InvalidOperationException("The stored calibration copy has changed. Review it before choosing this calibration.");
                var previous = project.VehicleCalibration;
                project.VehicleCalibration = selection;
                try { Save(); }
                catch { project.VehicleCalibration = previous; throw; }
                RefreshVehicleCalibration();
            }
        }

        private Task ClearVehicleCalibration()
        {
            var previous = project.VehicleCalibration;
            project.VehicleCalibration = null;
            try { Save(); }
            catch { project.VehicleCalibration = previous; throw; }
            RefreshVehicleCalibration();
            return Task.CompletedTask;
        }

        private async Task BuildPickupRevision()
        {
            using var record = new OpenFileDialog { Title = "Choose the reviewed pickup calibration", Filter = "Pickup revision JSON|*.json" };
            if (record.ShowDialog(this) != DialogResult.OK) return;
            using var archive = new OpenFileDialog { Title = "Choose the original vehicle ZIP for this calibration", Filter = "BeamNG vehicle ZIP|*.zip" };
            if (archive.ShowDialog(this) != DialogResult.OK) return;
            var output = NewFolder("pickup-revision");
            var args = "pickup-revision --archive " + OwnedWorker.Quote(archive.FileName)
                + " --calibration-record " + OwnedWorker.Quote(record.FileName) + " --output " + OwnedWorker.Quote(output);
            await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable, Worker, args,
                new Progress<string>(Report), cancel.Token, null, settings.FrameOutput);
            status.Text = "Calibrated vehicle ZIP saved in " + output;
        }
    }
}
