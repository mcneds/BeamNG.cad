using System;
using System.IO;
using System.Threading;
using BeamNG.Cad.Preparation;
using BeamNG.Cad.UI;

namespace BeamNG.Cad.FramePipeline
{
    public sealed class PackageCopyReceipt
    {
        internal PackageCopyReceipt() { }
        public int Version => 1;
        public string Operation => "package.copyProject";
        public PackageProfileReceipt SourceProfile { get; internal set; }
        public SavedProjectOpening Copy { get; internal set; }
        public string CalibrationPath { get; internal set; }
        public string CalibrationSha256 { get; internal set; }
        public string SettingsSha256 { get; internal set; }
        public string ChoicesSha256 { get; internal set; }
        public string[] CleanupPending => SourceProfile.CleanupPending;
    }

    public static class PackageCopy
    {
        private static FileStream OpenCalibration(SavedProjectOpening source, VehicleCalibrationSelection record)
        {
            if (record == null) return null;
            var name = record.File;
            if (string.IsNullOrWhiteSpace(name) || name.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                name == "." || name == ".." || name.TrimEnd(' ', '.') != name)
                throw new InvalidDataException("invalid_calibration: choose a calibration beside the source project in Build.");
            var path = Path.Combine(Path.GetDirectoryName(source.ProjectPath), name);
            if (!File.Exists(path))
                throw new InvalidDataException("missing_calibration: restore the selected calibration beside the source project.");
            return File.OpenRead(path);
        }

        public static PackageCopyReceipt Create(SavedProjectOpening source, PreferenceReview preferences,
            string destination, string name, string brand, string author, string description,
            string configuration, string previewImage, string previewSha256, CancellationToken token, int version = 1)
        {
            if (source == null || preferences == null || version != 1)
                throw new ArgumentException("invalid_review: supply the saved project, settings review and copy version 1.");
            if (string.IsNullOrWhiteSpace(destination) || !Path.IsPathRooted(destination) ||
                Path.GetPathRoot(destination).Length < 3 ||
                !destination.EndsWith(".beamng-project.json", StringComparison.OrdinalIgnoreCase) ||
                !Directory.Exists(Path.GetDirectoryName(destination)))
                throw new ArgumentException("invalid_destination: choose an absolute .beamng-project.json path in an existing folder.");
            destination = Path.GetFullPath(destination);
            if (destination.IndexOf(':', 2) >= 0)
                throw new ArgumentException("invalid_destination: choose a regular project file.");
            token.ThrowIfCancellationRequested();
            try
            {
                return VehicleProject.WithProjectLock(source.ProjectPath, () => {
                    if (File.Exists(destination) || File.Exists(destination + ".profile.json") ||
                        Directory.Exists(destination) || Directory.Exists(destination + ".profile.json"))
                        throw new InvalidDataException("destination_occupied: choose a new project filename and profile location.");
                    using var project = File.OpenRead(source.ProjectPath);
                    if (ModPackage.Hash(project) != source.ProjectSha256)
                        throw new InvalidDataException("stale_project: reopen the source project before creating a copy.");
                    var settings = preferences.Owner;
                    var result = new PackageCopyReceipt();
                    // The worker resolves VehicleCalibration.File beside each project.
                    // Keep the reviewed input open until the entire copy has committed.
                    var record = source.Project.VehicleCalibration;
                    using var input = OpenCalibration(source, record);
                    byte[] calibration = null;
                    if (input != null)
                    {
                        using var buffer = new MemoryStream();
                        input.CopyTo(buffer);
                        buffer.Position = 0;
                        if (ModPackage.Hash(buffer) != record.Sha256)
                            throw new InvalidDataException("stale_calibration: review the changed calibration in Build before copying.");
                        calibration = buffer.ToArray();
                        result.CalibrationSha256 = record.Sha256;
                        result.CalibrationPath = destination + ".calibration-" + record.Sha256 + ".json";
                        if (File.Exists(result.CalibrationPath) || Directory.Exists(result.CalibrationPath))
                            throw new InvalidDataException("calibration_occupied: select a copy name with an unused calibration file.");
                    }
                    VehicleProject copy = null;
                    Action accept = null;
                    result.SourceProfile = PackageProfile.Commit(source, source.ProfilePath, source.ProfileSha256,
                        name, brand, author, description, configuration, previewImage, previewSha256,
                        (files, profile, bytes) => {
                            token.ThrowIfCancellationRequested();
                            copy = source.Project.CreateCopy(destination, profile.Name);
                            files.Plan(copy.ProfilePath, null, bytes);
                            if (calibration != null)
                            {
                                copy.VehicleCalibration.File = Path.GetFileName(result.CalibrationPath);
                                files.Plan(result.CalibrationPath, null, calibration);
                            }
                            copy.PlanCopy(files, source.Project);
                            accept = settings.PlanCopySelection(files, source.Project, copy);
                            token.ThrowIfCancellationRequested();
                        },
                        profile => {
                            result.Copy = SavedProjectOpening.Open(destination, copy.Identity.Id,
                                expectedProfileSha256:profile.ProfileSha256, requiredDocument:source.SourceDocument,
                                expectedNamespace:copy.Identity.Namespace);
                            var selected = result.Copy.Project.VehicleCalibration;
                            if (result.CalibrationPath != null &&
                                (selected?.File != Path.GetFileName(result.CalibrationPath) ||
                                selected.Sha256 != result.CalibrationSha256 ||
                                SavedFileBatch.Pin(result.CalibrationPath) != result.CalibrationSha256))
                                throw new InvalidDataException("stale_calibration: reselect the calibration before copying.");
                            settings.VerifyCopySelection(result.Copy, result);
                            token.ThrowIfCancellationRequested();
                        });
                    accept();
                    return result;
                });
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                throw new IOException("copy_write_failed: check the source, destination, settings and backups, close other editors and retry. " +
                    error.Message, error);
            }
        }
    }
}
