using System;
using System.Globalization;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;

namespace BeamNG.Cad.Preparation
{
    /// <summary>Build a final-drive variant from a pinned capture. No native CAD objects are required.</summary>
    public static class CapturedVariantApi
    {
        public static Task<string> BuildAsync(string manifest, string snapshot, string deviceId, double ratio,
            string outputDirectory, IProgress<string> progress, CancellationToken cancellation, string settingsPath = null)
        {
            return BuildAsync(new ExporterSettings(settingsPath), manifest, snapshot, deviceId, ratio,
                outputDirectory, progress, cancellation);
        }

        internal static async Task<string> BuildAsync(ExporterSettings settings, string manifest, string snapshot,
            string deviceId, double ratio, string outputDirectory, IProgress<string> progress, CancellationToken cancellation)
        {
            cancellation.ThrowIfCancellationRequested();
            var output = Path.GetFullPath(outputDirectory);
            var cancelFile = Path.Combine(Path.GetDirectoryName(output), ".cancel-" + Guid.NewGuid().ToString("N"));
            var worker = Path.Combine(Path.GetDirectoryName(typeof(CapturedVariantApi).Assembly.Location),
                "FramePipeline", "vehicle_capture.py");
            var arguments = "build " + OwnedWorker.Quote(Path.GetFullPath(manifest)) +
                " --snapshot " + OwnedWorker.Quote(snapshot) + " --device " + OwnedWorker.Quote(deviceId) +
                " --ratio " + ratio.ToString("R", CultureInfo.InvariantCulture) + " --output " + OwnedWorker.Quote(output) +
                " --cancel-file " + OwnedWorker.Quote(cancelFile);
            if (!string.IsNullOrWhiteSpace(settings.CgalPythonExecutable))
                arguments += " --cgal " + OwnedWorker.Quote(settings.CgalPythonExecutable);
            try
            {
                await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable, worker, arguments, progress,
                    cancellation, cancelFile, Path.GetDirectoryName(output));
                var receipt = Path.Combine(output, "capture-build.json");
                if (!File.Exists(receipt)) throw new IOException("The variant worker did not publish its receipt.");
                return receipt;
            }
            finally { File.Delete(cancelFile); }
        }
    }
}
