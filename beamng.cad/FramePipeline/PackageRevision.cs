using System;
using System.IO;
using System.IO.Compression;
using System.Threading;
using System.Threading.Tasks;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.FramePipeline
{
    public sealed class PackageRevisionReceipt
    {
        public int Version => 1;
        public string Operation => "package.applyProfile";
        public PackageDeliveryInspection Parent { get; internal set; }
        public PackageDeliveryInspection Child { get; internal set; }
        public string ProfilePath { get; internal set; }
        public string ProfileSha256 { get; internal set; }
        public string PreviewSha256 { get; internal set; }
        internal PackageRevisionReceipt() { }
    }

    public static class PackageRevision
    {
        public static Task<PackageRevisionReceipt> ApplyAsync(PackageDeliveryInspection review,
            string python, string outputRoot, string profileSha256, string previewSha256,
            IProgress<string> progress = null, CancellationToken cancellation = default, int version = 1)
        {
            if (version != 1 || review?.Version != 1)
                throw new ArgumentException("invalid_review: supply a version 1 delivery inspection.");
            if (review.Project == null)
                throw new ArgumentException("missing_project: inspect the parent package against its saved vehicle project.");
            return CreateAsync(review, python, outputRoot, review.Project.ProfilePath, profileSha256,
                previewSha256, progress, cancellation);
        }

        internal static void ValidateWorker(string python, string outputRoot)
        {
            if (!Path.IsPathRooted(python) || !File.Exists(python))
                throw new ArgumentException("missing_python: select a Python 3.10 or newer executable.");
            if (outputRoot != null && (!Path.IsPathRooted(outputRoot) || File.Exists(outputRoot)))
                throw new ArgumentException("invalid_output: choose an absolute output directory or use the parent build folder.");
        }

        // Only the standalone manager has an application profile instead of a project.
        internal static async Task<PackageRevisionReceipt> CreateAsync(PackageDeliveryInspection review,
            string python, string outputRoot, string profilePath, string profileSha256, string previewSha256,
            IProgress<string> progress, CancellationToken cancellation)
        {
            cancellation.ThrowIfCancellationRequested();
            ValidateWorker(python, outputRoot);
            using var inputs = new PackageDeliveryInputs(review);
            if (!File.Exists(profilePath))
                throw new InvalidDataException("missing_profile: save the project profile before applying it.");
            using var profilePin = File.OpenRead(profilePath);
            if (ModPackage.Hash(profilePin) != profileSha256)
                throw new InvalidDataException("stale_profile: review the current vehicle profile before applying it.");
            var profile = ModProfile.Load(profilePath);
            if (profile == null) throw new InvalidDataException("invalid_profile: save the project profile again.");
            if (!string.IsNullOrEmpty(profile.PreviewImage) &&
                (!Path.IsPathRooted(profile.PreviewImage) || !File.Exists(profile.PreviewImage)))
                throw new InvalidDataException("invalid_preview: save an available JPEG using its absolute path.");
            using var preview = string.IsNullOrEmpty(profile.PreviewImage) ? null : File.OpenRead(profile.PreviewImage);
            if ((preview == null ? null : ModPackage.Hash(preview)) != previewSha256)
                throw new InvalidDataException("stale_preview: review the profile image and its SHA-256 before applying.");

            var path = await ModPackage.CustomizeForProjectAsync(python, review.ReceiptPath, profilePath,
                progress, cancellation, outputRoot, review.ProjectPath).ConfigureAwait(false);
            using var childPin = File.OpenRead(path);
            var mods = review.InstalledPath == null ? null : Path.GetDirectoryName(review.InstalledPath);
            var child = PackageDeliveryInspection.Open(path, mods, review.ProjectPath, ModPackage.Hash(childPin), review.ProjectId);
            var record = JsonFile.Read<ModBuildRecord>(path);
            var applied = record.customization;
            if (!string.Equals(record.parent_receipt, review.ReceiptPath, StringComparison.OrdinalIgnoreCase) ||
                child.ProjectSha256 != review.ProjectSha256 || child.BuildProjectId != review.BuildProjectId ||
                child.VehicleNamespace != review.VehicleNamespace || applied == null ||
                applied.Brand != profile.Brand || applied.Name != profile.Name || applied.Author != profile.Author ||
                applied.Description != profile.Description || applied.Configuration != profile.Configuration ||
                applied.PreviewImage != profile.PreviewImage)
                throw new InvalidDataException("unexpected_revision: inspect the saved profile and child receipt at " + path);
            using var archive = File.OpenRead(child.ArchivePath);
            if (ModPackage.Hash(archive) != child.ArchiveSha256)
                throw new InvalidDataException("changed_archive: inspect the new package at " + path);
            archive.Position = 0;
            using var zip = new ZipArchive(archive, ZipArchiveMode.Read);
            foreach (var file in new[] { "default.jpg", "base.jpg" })
            {
                using var entry = zip.GetEntry("vehicles/" + child.VehicleNamespace + "/" + file)?.Open();
                if ((entry == null ? null : ModPackage.Hash(entry)) != previewSha256)
                    throw new InvalidDataException("unexpected_preview: inspect the new package at " + path);
            }
            return new PackageRevisionReceipt {
                Parent = review, Child = child, ProfilePath = profilePath, ProfileSha256 = profileSha256,
                PreviewSha256 = previewSha256
            };
        }
    }
}
