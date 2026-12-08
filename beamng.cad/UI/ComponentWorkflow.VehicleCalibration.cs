using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;
using System;
using System.IO;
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
            var path = project.FilePath;
            var input = ModPackage.Hash(path);
            using (var picker = new OpenFileDialog { Title = "Choose reviewed vehicle calibration", Filter = "Vehicle calibration JSON|*.json" })
            {
                if (picker.ShowDialog(this) != DialogResult.OK) return;
                await VehicleCalibrationApi.SelectAsync(settings, path, input, picker.FileName, ModPackage.Hash(picker.FileName),
                    cancel.Token, new Progress<string>(Report));
            }
            ReloadVehicleCalibration(path);
        }

        private Task ClearVehicleCalibration()
        {
            var path = project.FilePath;
            VehicleCalibrationApi.Clear(path, ModPackage.Hash(path));
            ReloadVehicleCalibration(path);
            return Task.CompletedTask;
        }

        private void ReloadVehicleCalibration(string path)
        {
            if (!String.Equals(project.FilePath, path, StringComparison.OrdinalIgnoreCase)) return;
            project.ReloadVehicleCalibration();
            ProjectChanged?.Invoke();
            RefreshVehicleCalibration();
        }
    }
}
