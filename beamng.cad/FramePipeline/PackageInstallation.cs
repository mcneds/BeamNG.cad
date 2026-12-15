using System;
using System.IO;
using System.Runtime.Serialization;
using System.Threading.Tasks;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.FramePipeline
{
    public sealed class PackageInstallationReceipt
    {
        public int Version => 1;
        public string Operation => "package.install";
        public PackageDeliveryInspection Review { get; internal set; }
        public string Action { get; internal set; }
        public bool ReinstallRequested { get; internal set; }
        public string GameDirectory { get; internal set; }
        public string InstalledPath { get; internal set; }
        public string InstalledSha256 { get; internal set; }
        public string BackupPath { get; internal set; }
        public string BackupSha256 { get; internal set; }
        public string ReceiptPath { get; internal set; }
        public string ReceiptSha256 { get; internal set; }
        internal PackageInstallationReceipt() { }
    }

    [DataContract]
    internal sealed class InstallationRecord
    {
        [DataMember(IsRequired=true)] public string format = null;
        [DataMember(IsRequired=true)] public int version = 0;
        [DataMember(IsRequired=true)] public string installed_file = null;
        [DataMember(IsRequired=true)] public string sha256 = null;
        [DataMember(IsRequired=true)] public string backup_file = null;
        [DataMember(IsRequired=true)] public string game_directory = null;
        [DataMember(IsRequired=true)] public string action = null;
        [DataMember(IsRequired=true)] public bool reinstall_requested = false;
    }

    public static class PackageInstallation
    {
        public static async Task<PackageInstallationReceipt> InstallAsync(PackageDeliveryInspection review,
            string python, string gameDirectory, bool reinstall = false, IProgress<string> progress = null, int version = 1)
        {
            if (version != 1 || review?.Version != 1)
                throw new ArgumentException("invalid_review: supply a version 1 package delivery inspection.");
            if (review.InstalledPath == null || string.IsNullOrWhiteSpace(gameDirectory) || !Path.IsPathRooted(gameDirectory))
                throw new ArgumentException("missing_destination: inspect a mods folder and select the game installation directory.");
            var game = PackageDeliveryInputs.ResolveDirectory(gameDirectory);
            using var inputs = new PackageDeliveryInputs(review);
            var mods = Path.GetDirectoryName(review.InstalledPath);
            if (!string.Equals(PackageDeliveryInputs.ResolveDirectory(mods), mods, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("stale_installation: inspect the changed mods folder before installing again.");
            var receiptHash = await StaticFrameBuilder.InstallAsync(python, review.ReceiptPath, game, mods, progress,
                reinstall, review.InstalledSha256 ?? "missing").ConfigureAwait(false);
            try
            {
                return Verify(review, game, reinstall, receiptHash);
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException ||
                error is InvalidDataException || error is SerializationException || error is ArgumentException)
            {
                throw new IOException("installation_unverified: the worker finished. Inspect the installed ZIP, backup and installation.json before retrying. " + error.Message, error);
            }
        }

        private static PackageInstallationReceipt Verify(PackageDeliveryInspection review, string game, bool reinstall, string receiptHash)
        {
            var path = Path.Combine(Path.GetDirectoryName(review.ReceiptPath), "installation.json");
            using var receipt = File.OpenRead(path);
            if (ModPackage.Hash(receipt) != receiptHash)
                throw new InvalidDataException("Installation receipt changed after publication.");
            var record = JsonFile.Read<InstallationRecord>(path);
            var expected = review.InstalledSha256 == null ? "installed" :
                review.InstalledSha256 != review.ArchiveSha256 ? "replaced" :
                reinstall ? "reinstalled" : "unchanged";
            var backup = expected == "replaced" || expected == "reinstalled";
            if (record == null || record.format != "truemesh-static-frame-install" || record.version != 1 ||
                record.action != expected || record.reinstall_requested != reinstall ||
                !string.Equals(record.game_directory, game, StringComparison.OrdinalIgnoreCase) ||
                !string.Equals(record.installed_file, review.InstalledPath, StringComparison.OrdinalIgnoreCase) ||
                record.sha256 != review.ArchiveSha256 || backup != (record.backup_file != null))
                throw new InvalidDataException("Installation receipt differs from the reviewed request.");

            using var installed = File.OpenRead(review.InstalledPath);
            if (ModPackage.Hash(installed) != review.ArchiveSha256)
                throw new InvalidDataException("Installed bytes differ from the selected archive.");
            if (backup)
            {
                var root = Path.Combine(Path.GetDirectoryName(Path.GetDirectoryName(review.InstalledPath)), "TrueMeshExporter-backups");
                if (!string.Equals(Path.GetDirectoryName(record.backup_file), root, StringComparison.OrdinalIgnoreCase) ||
                    ModPackage.Hash(record.backup_file) != review.InstalledSha256)
                    throw new InvalidDataException("Backup differs from the reviewed installation.");
            }
            return new PackageInstallationReceipt {
                Review = review, Action = expected, ReinstallRequested = reinstall, GameDirectory = game,
                InstalledPath = review.InstalledPath, InstalledSha256 = review.ArchiveSha256,
                BackupPath = record.backup_file, BackupSha256 = backup ? review.InstalledSha256 : null,
                ReceiptPath = path, ReceiptSha256 = receiptHash
            };
        }
    }
}
