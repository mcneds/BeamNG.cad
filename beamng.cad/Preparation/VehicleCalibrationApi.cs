using System;
using System.IO;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;

namespace BeamNG.Cad.Preparation
{
    public sealed class VehicleCalibrationReceipt
    {
        public int Version => 1;
        public string Operation { get; internal set; }
        public string ResultProjectSha256 { get; internal set; }
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string Name { get; internal set; }
        public string File { get; internal set; }
        public string Sha256 { get; internal set; }
    }

    public static class VehicleCalibrationApi
    {
        public static Task<VehicleCalibrationReceipt> SelectAsync(string projectPath, string expectedProjectSha256,
            string record, string expectedRecordSha256, CancellationToken cancellation, string settingsPath = null)
        {
            return SelectAsync(new ExporterSettings(settingsPath), projectPath, expectedProjectSha256, record,
                expectedRecordSha256, cancellation, null);
        }

        internal static async Task<VehicleCalibrationReceipt> SelectAsync(ExporterSettings settings, string projectPath,
            string expectedProjectSha256, string record, string expectedRecordSha256, CancellationToken cancellation,
            IProgress<string> progress)
        {
            var project = ReadPinnedProject(projectPath, expectedProjectSha256);
            var bytes = File.ReadAllBytes(record);
            using var sha = SHA256.Create();
            var hash = BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
            if (hash != expectedRecordSha256)
                throw new InvalidDataException("wrong_calibration: select the reviewed calibration file again.");
            var scratch = BuildStorage.EnsureDirectory(settings.FrameOutput);
            var review = Path.Combine(scratch, "vehicle-calibration-review-" + Guid.NewGuid().ToString("N") + ".json");
            var staging = project.FilePath + ".calibration-" + hash + "." + Guid.NewGuid().ToString("N") + ".tmp";
            try
            {
                cancellation.ThrowIfCancellationRequested();
                File.WriteAllBytes(staging, bytes);
                var arguments = "vehicle-calibration-info --calibration-record " + OwnedWorker.Quote(staging) +
                    " --output " + OwnedWorker.Quote(review);
                await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable, VehicleCadIntake.Worker,
                    arguments, progress, cancellation, null, scratch).ConfigureAwait(false);
                var selection = JsonFile.Read<VehicleCalibrationSelection>(review);
                if (selection.Sha256 != hash)
                    throw new InvalidDataException("wrong_calibration: the reviewed bytes differ from the selected record.");
                cancellation.ThrowIfCancellationRequested();
                selection.File = Path.GetFileName(project.FilePath) + ".calibration-" + hash + ".json";
                return Save(projectPath, expectedProjectSha256, selection, staging);
            }
            finally
            {
                try { File.Delete(review); }
                finally { File.Delete(staging); }
            }
        }

        public static VehicleCalibrationReceipt Clear(string projectPath, string expectedProjectSha256)
            => Save(projectPath, expectedProjectSha256, null, null);

        private static VehicleProject ReadPinnedProject(string path, string expectedHash)
        {
            if (ModPackage.Hash(path) != expectedHash)
                throw new InvalidDataException("stale_project: reload the saved project before changing its calibration.");
            return VehicleProject.Load(path);
        }

        private static VehicleCalibrationReceipt Save(string projectPath, string inputHash, VehicleCalibrationSelection selection, string staging)
        {
            return VehicleProject.WithProjectLock(projectPath, () =>
            {
                var project = ReadPinnedProject(projectPath, inputHash);
                string created = null;
                if (selection != null)
                {
                    var destination = Path.Combine(Path.GetDirectoryName(project.FilePath), selection.File);
                    if (File.Exists(destination))
                    {
                        if (ModPackage.Hash(destination) != selection.Sha256)
                            throw new InvalidDataException("wrong_calibration: the stored calibration copy has changed.");
                    }
                    else { File.Move(staging, destination); created = destination; }
                }
                project.VehicleCalibration = selection;
                try { project.Save(); }
                catch
                {
                    if (created != null && VehicleProject.Load(project.FilePath).VehicleCalibration?.File != selection.File)
                        File.Delete(created);
                    throw;
                }
                return new VehicleCalibrationReceipt { Operation = selection == null ? "project.clearVehicleCalibration" : "project.selectVehicleCalibration",
                    ResultProjectSha256 = ModPackage.Hash(project.FilePath), ProjectId = project.Identity.Id, InputProjectSha256 = inputHash,
                    Name = selection?.Name, File = selection?.File, Sha256 = selection?.Sha256 };
            });
        }
    }
}
