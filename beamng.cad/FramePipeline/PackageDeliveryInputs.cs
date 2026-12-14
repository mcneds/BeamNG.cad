using System;
using System.IO;

namespace BeamNG.Cad.FramePipeline
{
    // Keep the reviewed source files open for reading until the worker exits.
    internal sealed class PackageDeliveryInputs : IDisposable
    {
        private readonly FileStream project, receipt, archive;

        internal PackageDeliveryInputs(PackageDeliveryInspection review)
        {
            try
            {
                if (review.ProjectPath != null)
                {
                    if (review.BuildProjectId == null || review.BuildProjectId != review.ProjectId ||
                        review.VehicleNamespace != review.Project.Identity.Namespace)
                        throw new InvalidDataException("wrong_identity: choose a build generated for this project. Inspect legacy builds separately.");
                    project = File.OpenRead(review.ProjectPath);
                    if (ModPackage.Hash(project) != review.ProjectSha256)
                        throw new InvalidDataException("stale_project: reopen the saved vehicle project.");
                }
                receipt = File.OpenRead(review.ReceiptPath);
                if (ModPackage.Hash(receipt) != review.ReceiptSha256)
                    throw new InvalidDataException("stale_receipt: review the changed package revision.");
                archive = File.OpenRead(review.ArchivePath);
                if (ModPackage.Hash(archive) != review.ArchiveSha256)
                    throw new InvalidDataException("changed_archive: restore the original build ZIP or choose another package.");
            }
            catch
            {
                Dispose();
                throw;
            }
        }

        public void Dispose()
        {
            archive?.Dispose();
            receipt?.Dispose();
            project?.Dispose();
        }
    }
}
