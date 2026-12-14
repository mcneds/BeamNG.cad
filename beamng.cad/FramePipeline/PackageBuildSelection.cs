using System;
using System.IO;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.FramePipeline
{
    public sealed class PackageBuildSelectionReceipt
    {
        public int Version => 1;
        public string Operation => "package.selectBuild";
        public PackageDeliveryInspection Review { get; }
        public string PreviousReceiptPath { get; }
        public string ProjectSha256 { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        internal VehicleProject SavedProject { get; set; }

        internal PackageBuildSelectionReceipt(PackageDeliveryInspection review)
        {
            Review = review;
            PreviousReceiptPath = review.Project?.LastBuildReceipt;
        }
    }

    public static class PackageBuildSelection
    {
        public static PackageBuildSelectionReceipt Commit(PackageDeliveryInspection review, int version = 1) =>
            CommitWithPreferences(review, version, null);

        // The manager alone participates in the user's preferences. Automation only
        // selects a build in the project named in the inspection.
        internal static PackageBuildSelectionReceipt CommitWithPreferences(PackageDeliveryInspection review, int version,
            Action<SavedFileBatch> preferences)
        {
            if (version != 1 || review?.Version != 1 || review.Selection != "explicit")
                throw new ArgumentException("invalid_review: supply a version 1 explicit PackageDeliveryInspection.Open result.");
            if (review.ProjectPath == null && preferences == null)
                throw new ArgumentException("missing_project: inspect the build against a saved project first.");
            if (review.ProjectPath != null && (review.BuildProjectId == null ||
                review.BuildProjectId != review.ProjectId || review.VehicleNamespace != review.Project.Identity.Namespace))
                throw new InvalidDataException("wrong_identity: choose a build generated for this project. Inspect legacy builds separately.");

            var result = new PackageBuildSelectionReceipt(review);
            try
            {
                return review.ProjectPath == null ? Save(result, preferences) :
                    VehicleProject.WithProjectLock(review.ProjectPath, () => Save(result, preferences));
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                throw new IOException("selection_write_failed: check the project, build and settings files, close other editors and review again. " + error.Message, error);
            }
        }

        private static InvalidDataException Changed() =>
            new InvalidDataException("stale_selection: reopen the project and review the selected build and preferences again.");

        private static PackageBuildSelectionReceipt Save(PackageBuildSelectionReceipt result, Action<SavedFileBatch> preferences)
        {
            var review = result.Review;
            using var receipt = File.OpenRead(review.ReceiptPath);
            if (ModPackage.Hash(receipt) != review.ReceiptSha256)
                throw new InvalidDataException("stale_receipt: inspect the changed build receipt again.");
            using var archive = File.OpenRead(review.ArchivePath);
            if (ModPackage.Hash(archive) != review.ArchiveSha256)
                throw new InvalidDataException("changed_archive: choose a completed build with its original ZIP.");

            var files = new SavedFileBatch(Changed, "selection_recovery_required");
            if (review.ProjectPath != null)
            {
                using var pin = File.OpenRead(review.ProjectPath);
                if (ModPackage.Hash(pin) != review.ProjectSha256)
                    throw new InvalidDataException("stale_project: reopen the changed project before choosing a build.");
                // Work on a fresh copy. A failed save must leave the review and the
                // manager's displayed project intact.
                var draft = VehicleProject.Load(review.ProjectPath);
                if (draft.Identity.Id != review.ProjectId || draft.Identity.Namespace != review.VehicleNamespace)
                    throw Changed();
                draft.PlanBuildSelection(files, review.ReceiptPath);
            }
            preferences?.Invoke(files);
            result.CleanupPending = files.Commit(() => {
                if (review.ProjectPath == null) return;
                using var pin = File.OpenRead(review.ProjectPath);
                result.SavedProject = VehicleProject.Load(review.ProjectPath);
                if (result.SavedProject.Identity.Id != review.ProjectId || result.SavedProject.Identity.Namespace != review.VehicleNamespace ||
                    result.SavedProject.LastBuildReceipt != review.ReceiptPath) throw Changed();
                result.ProjectSha256 = ModPackage.Hash(pin);
            });
            return result;
        }
    }
}
