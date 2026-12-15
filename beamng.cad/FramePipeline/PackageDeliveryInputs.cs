using System;
using System.IO;
using System.ComponentModel;
using System.Runtime.InteropServices;
using System.Text;
using Microsoft.Win32.SafeHandles;

namespace BeamNG.Cad.FramePipeline
{
    // Keep the reviewed source files open for reading until the worker exits.
    internal sealed class PackageDeliveryInputs : IDisposable
    {
        private readonly FileStream project, receipt, archive;

        // Match the worker's Path.resolve() before publication. GetFullPath alone
        // preserves junction names, including a mods alias with a different parent.
        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern SafeFileHandle CreateFile(string name, uint access, FileShare share,
            IntPtr security, FileMode mode, uint flags, IntPtr template);

        [DllImport("kernel32.dll", CharSet = CharSet.Unicode, SetLastError = true)]
        private static extern uint GetFinalPathNameByHandle(SafeFileHandle handle, StringBuilder name, uint size, uint flags);

        internal static string ResolveDirectory(string path)
        {
            var directory = new DirectoryInfo(path);
            if (!directory.Exists)
                throw new DirectoryNotFoundException("missing_destination: locate the configured folder " + directory.FullName);
            const uint backupSemantics = 0x02000000;
            using var handle = CreateFile(directory.FullName, 0, FileShare.ReadWrite | FileShare.Delete,
                IntPtr.Zero, FileMode.Open, backupSemantics, IntPtr.Zero);
            return Resolve(handle);
        }

        internal static string Resolve(SafeFileHandle handle)
        {
            var buffer = new StringBuilder(32768);
            uint length = handle.IsInvalid ? 0 : GetFinalPathNameByHandle(handle, buffer, (uint)buffer.Capacity, 0);
            if (length == 0 || length >= buffer.Capacity)
                throw new IOException("unresolved_path: verify access to the selected build and destination folders.",
                    new Win32Exception(Marshal.GetLastWin32Error()));
            var path = buffer.ToString();
            if (path.StartsWith(@"\\?\UNC\", StringComparison.OrdinalIgnoreCase)) return @"\\" + path.Substring(8);
            if (path.StartsWith(@"\\?\", StringComparison.Ordinal) && path.Length > 6 && path[5] == ':')
                return path.Substring(4);
            throw new IOException("unresolved_path: choose a Windows drive or network share.");
        }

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
                if (!string.Equals(Resolve(receipt.SafeFileHandle), review.ReceiptPath, StringComparison.OrdinalIgnoreCase)
                    || ModPackage.Hash(receipt) != review.ReceiptSha256)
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
