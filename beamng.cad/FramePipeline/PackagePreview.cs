using System;
using System.Collections.Generic;
using System.IO;
using System.IO.Compression;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.FramePipeline
{
    public sealed class PackagePreviewReceipt
    {
        public int Version => 1;
        public string Operation => "package.createPreview";
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string ProjectSha256 { get; internal set; }
        public string SourceKind { get; internal set; }
        public string SourcePath { get; internal set; }
        public string SourceSha256 { get; internal set; }
        public string[] ReceiptHashes { get; internal set; }
        public string PreviewImage { get; internal set; }
        public string PreviewSha256 { get; internal set; }
        public int WidthPixels => 1024;
        public int HeightPixels => 576;
    }

    public static class PackagePreview
    {
        public static PackagePreviewReceipt Create(SavedProjectOpening review, string sourcePath,
            string sourceSha256, PackageDeliveryInspection hullBuild = null, int version = 1)
        {
            if (version != 1 || review == null)
                throw new ArgumentException("invalid_review: open a saved vehicle project and supply version 1.");
            if (!File.Exists(review.ProjectPath))
                throw new FileNotFoundException("missing_project: locate the saved vehicle project.", review.ProjectPath);
            using var project = File.OpenRead(review.ProjectPath);
            if (ModPackage.Hash(project) != review.ProjectSha256)
                throw new InvalidDataException("stale_project: reopen the project before creating a preview.");
            if (SavedFileBatch.Pin(review.ProfilePath) != review.ProfileSha256) throw PackageProfile.Stale();
            if (hullBuild != null && (hullBuild.BuildProjectId != review.ProjectId ||
                hullBuild.VehicleNamespace != review.VehicleNamespace ||
                !ComponentAssignments.SameDocument(hullBuild.ProjectPath, review.ProjectPath) ||
                hullBuild.ProjectSha256 != review.ProjectSha256))
                throw new InvalidDataException("wrong_identity: inspect this project's package again.");
            return Render(review, review.ProfilePath, sourcePath, sourceSha256, hullBuild);
        }

        internal static PackagePreviewReceipt Render(SavedProjectOpening review, string profilePath, string source,
            string hash, PackageDeliveryInspection build)
        {
            if (string.IsNullOrWhiteSpace(source) || string.IsNullOrWhiteSpace(hash) ||
                !string.Equals(Path.GetFullPath(source), source.Replace('/', '\\'), StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("invalid_preview: supply the full source path and its SHA-256.");
            using var lineage = new HullLineage();
            if (build != null && !ComponentAssignments.SameDocument(lineage.Resolve(build), source))
                throw new InvalidDataException("wrong_hull: review the hull belonging to the selected build.");
            if (!File.Exists(source))
                throw new FileNotFoundException("missing_preview: choose an available source for the preview.", source);
            using var pin = File.OpenRead(source);
            if (ModPackage.Hash(pin) != hash)
                throw new InvalidDataException("stale_preview: review the changed image or hull before rendering.");
            var result = new PackagePreviewReceipt {
                ProjectId = review?.ProjectId, VehicleNamespace = review?.VehicleNamespace, ProjectSha256 = review?.ProjectSha256,
                SourceKind = build == null ? "image" : "hull", SourcePath = source, SourceSha256 = hash,
                ReceiptHashes = lineage.Hashes.ToArray()
            };
            result.PreviewImage = build == null ? ModPackage.ImportImage(source, profilePath)
                : ModPackage.RenderHull(source, profilePath);
            try { result.PreviewSha256 = ModPackage.Hash(result.PreviewImage); }
            catch (Exception error)
            {
                Discard(result.PreviewImage, null, error);
                throw;
            }
            return result;
        }
        // Rendering allocates a unique path. Never remove an image subsequently replaced by another writer.
        internal static void Discard(string path, string expected, Exception failure)
        {
            try
            {
                if (expected != null && File.Exists(path) && SavedFileBatch.Pin(path) != expected)
                    throw new InvalidDataException("The generated JPEG has changed.");
                File.Delete(path);
            }
            catch (Exception cleanup)
            {
                throw new IOException("cleanup_required: inspect the retained JPEG " + path,
                    new AggregateException(failure, cleanup));
            }
        }
    }

    // Keep the receipts and archives open until rendering completes. Older exports can
    // lead back to an unowned Mochi package. Verify its physical source at that boundary.
    internal sealed class HullLineage : IDisposable
    {
        private readonly List<FileStream> pins = new List<FileStream>();
        internal readonly List<string> Hashes = new List<string>();

        private FileStream Pin(string path)
        {
            var stream = File.OpenRead(path);
            pins.Add(stream);
            return stream;
        }

        internal string Resolve(PackageDeliveryInspection selected)
        {
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            string path = selected.ReceiptPath, original = null, parent = null, hull = null;
            for (int i = 0; i < 32 && !string.IsNullOrWhiteSpace(path); ++i)
            {
                if (!Path.IsPathRooted(path) || !File.Exists(path) || !seen.Add(Path.GetFullPath(path)))
                    throw new InvalidDataException("invalid_lineage: locate the parent receipt or choose an image.");
                var hash = ModPackage.Hash(Pin(path));
                if (i == 0 && hash != selected.ReceiptSha256)
                    throw new InvalidDataException("stale_receipt: refresh the selected package.");
                Hashes.Add(hash);
                var record = JsonFile.Read<ModBuildRecord>(path);
                if (record.identity != null && (record.identity.Id != selected.BuildProjectId ||
                    record.identity.Namespace != selected.VehicleNamespace))
                    throw new InvalidDataException("wrong_identity: the parent build belongs to another project.");
                var archive = Pin(ModPackage.ResolveArchive(path, record));
                if (ModPackage.Hash(archive) != record.zip_sha256 || (i == 0 && record.zip_sha256 != selected.ArchiveSha256))
                    throw new InvalidDataException("changed_archive: refresh the package and check its parents.");
                var inherited = record.component_provenance_sha256?.Parent;
                if (parent != null)
                {
                    // Selector-only revisions copy their parent's provenance unchanged.
                    // A physical revision pins the exact bytes of its baseline or frame receipt.
                    if (hash != parent && (record.identity == null || inherited != parent))
                        throw new InvalidDataException("wrong_hull: restore the frame or baseline receipt pinned by this build.");
                }
                else if (selected.BuildProjectId != null && i != 0)
                {
                    if (record.identity == null)
                    {
                        archive.Position = 0;
                        using var zip = new ZipArchive(archive, ZipArchiveMode.Read, true);
                        var entry = zip.GetEntry("vehicles/mochi/mochi.jbeam");
                        using var physical = entry?.Open();
                        if (physical == null || ModPackage.Hash(physical) != original)
                            throw new InvalidDataException("wrong_hull: the original package differs from this project export.");
                    }
                    else if (original == null || record.identity_export?.source_sha256 != original)
                        throw new InvalidDataException("wrong_hull: review the selected build's source revision.");
                }
                parent = inherited;
                original = original ?? record.identity_export?.source_sha256;
                var digest = record.calibration?.input_sha256?.Hull;
                if (digest != null && hull != null && digest != hull)
                    throw new InvalidDataException("wrong_hull: the parent calibration belongs to a different frame.");
                hull = hull ?? digest;
                var candidate = Path.Combine(Path.GetDirectoryName(path), "work", "mochi_hull.off");
                if (parent == null && File.Exists(candidate))
                {
                    if (hull != null && ModPackage.Hash(Pin(candidate)) != hull)
                        throw new InvalidDataException("wrong_hull: restore the OFF file recorded by frame calibration.");
                    return candidate;
                }
                path = record.parent_receipt;
            }
            throw new FileNotFoundException("missing_hull: choose an image or restore the selected build's hull.");
        }

        public void Dispose()
        {
            foreach (var stream in pins) stream.Dispose();
        }
    }
}
