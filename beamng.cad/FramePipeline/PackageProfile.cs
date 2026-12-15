using System;
using System.Drawing;
using System.Drawing.Imaging;
using System.IO;
using System.Linq;
using System.Runtime.Serialization.Json;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.FramePipeline
{
    public sealed class PackageProfileReceipt
    {
        public int Version => 1;
        public string Operation => "package.saveProfile";
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string ProjectSha256 { get; internal set; }
        public string ProfilePath { get; internal set; }
        public string PreviousProfileSha256 { get; internal set; }
        public string ProfileSha256 { get; internal set; }
        public string Name { get; internal set; }
        public string Brand { get; internal set; }
        public string Author { get; internal set; }
        public string Description { get; internal set; }
        public string Configuration { get; internal set; }
        public string PreviewImage { get; internal set; }
        public string PreviewSha256 { get; internal set; }
        public string[] CleanupPending { get; internal set; }
    }

    public static class PackageProfile
    {
        public static PackageProfileReceipt Save(SavedProjectOpening review, string name, string brand, string author,
            string description, string configuration, string previewImage, string previewSha256, int version = 1)
        {
            if (review == null || version != 1)
                throw new ArgumentException("invalid_review: open the saved vehicle project and supply version 1.");
            return VehicleProject.WithProjectLock(review.ProjectPath, () => {
                if (!File.Exists(review.ProjectPath))
                    throw new FileNotFoundException("missing_project: locate the saved vehicle project.", review.ProjectPath);
                using var pin = File.OpenRead(review.ProjectPath);
                if (ModPackage.Hash(pin) != review.ProjectSha256)
                    throw new InvalidDataException("stale_project: reopen the project and review its profile.");
                return Commit(review, review.ProfilePath, review.ProfileSha256, name, brand, author,
                    description, configuration, previewImage, previewSha256);
            });
        }

        // A standalone manager has application defaults but no vehicle project.
        // Its private settings location cannot be supplied by a project client.
        internal static PackageProfileReceipt Commit(SavedProjectOpening review, string path, string previous,
            string name, string brand, string author, string description, string configuration,
            string previewImage, string previewSha256,
            Action<SavedFileBatch, PackageProfileReceipt, byte[]> plan = null, Action<PackageProfileReceipt> verify = null)
        {
            var fields = new[] { name, brand, author, description, configuration };
            if (fields.Any(s => s == null || s.Trim().Length > 2000) ||
                string.IsNullOrWhiteSpace(name) || string.IsNullOrWhiteSpace(configuration))
                throw new ArgumentException("invalid_profile: supply a name and configuration and limit each field to 2000 characters.");
            var profile = new ModProfile {
                Name = name.Trim(), Brand = brand.Trim(), Author = author.Trim(), Description = description.Trim(),
                Configuration = configuration.Trim(), PreviewImage = previewImage ?? ""
            };
            if (profile.PreviewImage.Length == 0 ? previewSha256 != null :
                string.IsNullOrWhiteSpace(previewSha256) || !Path.IsPathRooted(profile.PreviewImage) ||
                !string.Equals(Path.GetFullPath(profile.PreviewImage), profile.PreviewImage.Replace('/', '\\'),
                    StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("invalid_preview: supply an absolute JPEG path and its hash, or clear both.");

            var result = new PackageProfileReceipt {
                ProjectId = review?.ProjectId, VehicleNamespace = review?.VehicleNamespace, ProjectSha256 = review?.ProjectSha256,
                ProfilePath = path, PreviousProfileSha256 = previous, Name = profile.Name, Brand = profile.Brand,
                Author = profile.Author, Description = profile.Description, Configuration = profile.Configuration,
                PreviewImage = profile.PreviewImage, PreviewSha256 = previewSha256
            };
            try
            {
                if (previewSha256 != null && !File.Exists(profile.PreviewImage))
                    throw new InvalidDataException("missing_preview: choose an available image or remove the preview.");
                using var image = previewSha256 == null ? null : File.OpenRead(profile.PreviewImage);
                if (image != null) CheckPreview(image, previewSha256);
                using var bytes = new MemoryStream();
                new DataContractJsonSerializer(typeof(ModProfile)).WriteObject(bytes, profile);
                bytes.Position = 0;
                result.ProfileSha256 = ModPackage.Hash(bytes);
                var files = new SavedFileBatch(Stale, "profile_recovery_required");
                if (review == null) Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(path)));
                var contents = bytes.ToArray();
                files.Plan(path, previous, contents);
                plan?.Invoke(files, result, contents);
                result.CleanupPending = files.Commit(() => {
                    if (SavedFileBatch.Pin(path) != result.ProfileSha256) throw Stale();
                    verify?.Invoke(result);
                });
                return result;
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                throw new IOException("profile_write_failed: check the preview, profile and backup, close other editors and reopen the manager. " +
                    error.Message, error);
            }
        }

        internal static InvalidDataException Stale() =>
            new InvalidDataException("stale_profile: reopen the manager and review the current profile before saving.");

        private static void CheckPreview(FileStream image, string expected)
        {
            if (image.Length > 10 * 1024 * 1024 || ModPackage.Hash(image) != expected)
                throw new InvalidDataException("stale_preview: select the intended JPEG again, up to 10 MB.");
            image.Position = 0;
            if (image.ReadByte() != 255 || image.ReadByte() != 216)
                throw new InvalidDataException("invalid_preview: choose a JPEG preview.");
            image.Position = 0;
            try
            {
                using var decoded = Image.FromStream(image, false, true);
                image.Position = image.Length - 2;
                if (decoded.RawFormat.Guid != ImageFormat.Jpeg.Guid || image.ReadByte() != 255 || image.ReadByte() != 217)
                    throw new InvalidDataException("invalid_preview: choose a complete JPEG preview.");
            }
            catch (ArgumentException error)
            {
                throw new InvalidDataException("invalid_preview: choose a decodable JPEG preview.", error);
            }
        }
    }
}
