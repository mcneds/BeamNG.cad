using System;
using System.IO;
using System.IO.Compression;
using System.Runtime.Serialization.Json;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.FramePipeline
{
    public sealed class PackageDeliveryInspection
    {
        public int Version => 1;
        public string Operation => "package.inspectDelivery";
        public string Selection { get; private set; }
        public string ReceiptPath { get; private set; }
        public string ReceiptSha256 { get; private set; }
        public string ArchivePath { get; private set; }
        public string ArchiveSha256 { get; private set; }
        public string BuildProjectId { get; private set; }
        public string VehicleNamespace { get; private set; }
        public string ProjectId { get; private set; }
        public string ProjectPath { get; private set; }
        public string ProjectSha256 { get; private set; }
        public string SelectorTitle { get; private set; }
        public bool HasPreview { get; private set; }
        public string InstalledPath { get; private set; }
        public string InstalledSha256 { get; private set; }
        public string InstallState { get; private set; }
        public string Generation { get; private set; }
        public string Recording { get; private set; }
        public string Qualification { get; private set; }
        public string Description { get; private set; }
        internal VehicleProject Project { get; private set; }

        private PackageDeliveryInspection() { }

        public static PackageDeliveryInspection Open(string receiptPath, string modsDirectory,
            string projectPath = null, string expectedReceiptSha256 = null, string expectedProjectId = null)
            => Read(false, receiptPath, modsDirectory, projectPath, expectedReceiptSha256, expectedProjectId);

        public static PackageDeliveryInspection Latest(string projectPath, string modsDirectory,
            string expectedReceiptSha256 = null, string expectedProjectId = null)
            => Read(true, null, modsDirectory, projectPath, expectedReceiptSha256, expectedProjectId);

        private static PackageDeliveryInspection Read(bool latest, string selected, string mods, string projectPath,
            string expectedReceipt, string expectedProject)
        {
            if (latest && string.IsNullOrWhiteSpace(projectPath))
                throw new ArgumentException("missing_project: select a saved vehicle project.", nameof(projectPath));
            using var projectPin = projectPath == null ? null : File.OpenRead(projectPath);
            var project = projectPin == null ? null : VehicleProject.Load(projectPath);
            if (expectedProject != null && project?.Identity.Id != expectedProject)
                throw new InvalidDataException("wrong_identity: reopen the expected vehicle project.");
            var receipt = latest ? project.LastBuildReceipt : selected;
            if (string.IsNullOrWhiteSpace(receipt) || !File.Exists(receipt))
                throw new FileNotFoundException("missing_build: choose a completed build receipt.", receipt);
            using var receiptPin = File.OpenRead(receipt);
            receipt = PackageDeliveryInputs.Resolve(receiptPin.SafeFileHandle);
            var receiptHash = ModPackage.Hash(receiptPin);
            if (expectedReceipt != null && !string.Equals(expectedReceipt, receiptHash, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("stale_receipt: review the selected build revision again.");
            var record = JsonFile.Read<ModBuildRecord>(receipt);
            var archive = ModPackage.ResolveArchive(receipt, record);
            if (project != null && record.identity != null &&
                (record.identity.Id != project.Identity.Id || record.identity.Namespace != project.Identity.Namespace))
                throw new InvalidDataException("wrong_identity: this build belongs to a different vehicle project.");
            using var archivePin = File.OpenRead(archive);
            var archiveHash = ModPackage.Hash(archivePin);
            if (archiveHash != record.zip_sha256)
                throw new InvalidDataException("changed_archive: selected build ZIP has changed since generation.");
            archivePin.Position = 0;
            using var zip = new ZipArchive(archivePin, ZipArchiveMode.Read, true);
            var model = ModPackage.Model(record);
            var prefix = "vehicles/" + model + "/";
            var entry = zip.GetEntry(prefix + "info.json") ?? throw new InvalidDataException("missing_selector: package lacks vehicle selector metadata.");
            using var stream = entry.Open();
            var info = (ModSelectorInfo)new DataContractJsonSerializer(typeof(ModSelectorInfo)).ReadObject(stream);
            if (string.IsNullOrWhiteSpace(info?.Name))
                throw new InvalidDataException("missing_selector: choose a package with a nonblank vehicle Name in info.json.");
            var result = new PackageDeliveryInspection {
                Selection = latest ? "latest" : "explicit", Project = project, ProjectId = project?.Identity.Id,
                ProjectPath = project?.FilePath, ProjectSha256 = projectPin == null ? null : ModPackage.Hash(projectPin),
                ReceiptPath = Path.GetFullPath(receipt), ReceiptSha256 = receiptHash,
                ArchivePath = archive, ArchiveSha256 = archiveHash, BuildProjectId = record.identity?.Id, VehicleNamespace = model,
                SelectorTitle = ((info.Brand ?? "") + " " + info.Name).Trim(), HasPreview = zip.GetEntry(prefix + "default.jpg") != null,
                Generation = record.generation_status, Recording = record.recording_status, Qualification = record.qualification_status
            };
            if (!string.IsNullOrWhiteSpace(mods))
            {
                var destination = Directory.Exists(mods) ? PackageDeliveryInputs.ResolveDirectory(mods) : Path.GetFullPath(mods);
                result.InstalledPath = Path.Combine(destination, ModPackage.ZipName(record));
                try { result.InstalledSha256 = ModPackage.Hash(result.InstalledPath); }
                catch (FileNotFoundException) { }
                catch (DirectoryNotFoundException) { }
            }
            result.InstallState = result.InstalledPath == null ? "unconfigured" : result.InstalledSha256 == null ? "missing"
                : result.InstalledSha256 == archiveHash ? "matching" : "different";
            var install = result.InstallState == "unconfigured" ? "Choose a BeamNG mods folder" :
                result.InstallState == "missing" ? "Not installed in the configured mods folder" :
                result.InstallState == "matching" ? "Installed ZIP matches this build" : "A different build is installed";
            var quality = record.qualification_status == null ? "Legacy build: no CAD calibration" :
                record.calibration?.MaterialCase + " | Generation: " + result.Generation + " | Recording: " + result.Recording + " | Qualification: " + result.Qualification;
            result.Description = string.Join(Environment.NewLine, "BeamNG vehicle: " + result.SelectorTitle + " | " +
                (result.HasPreview ? "Preview included" : "Missing preview"), "Package: " + ModPackage.ZipName(record),
                "ZIP SHA-256: " + archiveHash, quality, install, result.InstalledPath ?? "");
            return result;
        }
    }
}
