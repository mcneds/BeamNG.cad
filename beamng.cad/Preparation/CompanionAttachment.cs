using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    public sealed class CompanionAttachmentReceipt
    {
        public int Version => 1;
        public string Operation => "companion.attach";
        public CompanionAttachment Review { get; }
        public string SourceLinkSha256 { get; }
        public string WorkingLinkSha256 { get; }

        internal CompanionAttachmentReceipt(CompanionAttachment review)
        {
            Review = review;
            SourceLinkSha256 = ModPackage.Hash(review.SourceLink);
            WorkingLinkSha256 = ModPackage.Hash(review.WorkingLink);
        }
    }

    public sealed class CompanionAttachment
    {
        public int Version => 1;
        public string RequestProject { get; }
        public string ReceiptPath { get; }
        public string ReceiptSha256 { get; }
        public SavedProjectOpening Source { get; }
        public SavedProjectOpening Working { get; }
        public string SourceLink => CompanionAssemblyLink.LinkPath(Source.ProjectPath);
        public string WorkingLink => CompanionAssemblyLink.LinkPath(Working.ProjectPath);
        public string PreviousSourceSha256 { get; }
        public string PreviousWorkingSha256 { get; }
        public string PreviousAssembly { get; }
        public string PreviousReceipt { get; }
        public string PreviousReceiptSha256 { get; }

        private static string Pin(string path) => File.Exists(path) ? ModPackage.Hash(path) : null;
        private static InvalidDataException Changed() =>
            new InvalidDataException("stale_link: the reviewed files changed. Locate the companion again and confirm the new pair.");

        public static CompanionAttachment Review(string projectPath, string expectedProjectSha256, string receiptPath,
            string expectedProjectId=null, string expectedNamespace=null, int version=1)
        {
            if (version != 1) throw new InvalidDataException("invalid_request: use companion attachment version 1.");
            if (string.IsNullOrWhiteSpace(expectedProjectSha256))
                throw new InvalidDataException("missing_project_pin: supply the reviewed project SHA-256.");
            var request = SavedProjectOpening.Open(projectPath, expectedProjectId, expectedProjectSha256, expectedNamespace:expectedNamespace);
            if (!File.Exists(receiptPath))
                throw new FileNotFoundException("missing_receipt: locate the original working-assembly.json.", receiptPath);
            return new CompanionAttachment(request, Path.GetFullPath(receiptPath));
        }

        private CompanionAttachment(SavedProjectOpening request, string path)
        {
            RequestProject = request.ProjectPath;
            ReceiptPath = path;
            using var pin = File.OpenRead(path);
            ReceiptSha256 = ModPackage.Hash(pin);
            var pair = CompanionAssemblyLink.ReviewAttachment(request.Project, path);
            if (ComponentAssignments.SameDocument(pair.SourceProject, pair.Project) ||
                ComponentAssignments.SameDocument(pair.SourceDocument, pair.Assembly))
                throw new InvalidDataException("invalid_pair: choose distinct source and working documents and projects.");
            Source = SavedProjectOpening.Open(pair.SourceProject, requiredDocument:pair.SourceDocument);
            Working = SavedProjectOpening.Open(pair.Project, requiredDocument:pair.Assembly);
            var selected = ComponentAssignments.SameDocument(RequestProject, Source.ProjectPath) ? Source : Working;
            if (request.ProjectSha256 != selected.ProjectSha256 || request.ProfileSha256 != selected.ProfileSha256) throw Changed();
            PreviousSourceSha256 = Pin(SourceLink);
            PreviousWorkingSha256 = Pin(WorkingLink);
            // Locate also repairs missing or damaged previous selections.
            try
            {
                PreviousReceipt = CompanionAssemblyLink.SelectedReceipt(Source.ProjectPath);
                if (PreviousReceipt != null)
                {
                    PreviousReceiptSha256 = Pin(PreviousReceipt);
                    PreviousAssembly = CompanionAssemblyLink.ReadIdentity(PreviousReceipt).Assembly;
                }
            }
            catch (Exception e) when (e is IOException || e is InvalidDataException || e is SerializationException ||
                e is UnauthorizedAccessException || e is ArgumentException)
            {
                PreviousAssembly = null;
            }
            if (Pin(SourceLink) != PreviousSourceSha256 || Pin(PreviousReceipt) != PreviousReceiptSha256) throw Changed();
        }

        public CompanionAttachmentReceipt Commit()
        {
            var projects = new[] { Source.ProjectPath, Working.ProjectPath }.OrderBy(p => p, StringComparer.OrdinalIgnoreCase).ToArray();
            try
            {
                return VehicleProject.WithProjectLock(projects[0], () => VehicleProject.WithProjectLock(projects[1], Save));
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                throw new IOException("link_write_failed: check the companion files and folder permissions, close other editors and review again. " + error.Message, error);
            }
        }

        private static void Require(List<FileStream> locks, string path, string expected)
        {
            if (File.Exists(path)) locks.Add(File.OpenRead(path));
            if (Pin(path) != expected) throw Changed();
        }

        private static void Plan(List<Change> writes, string file, string previous, byte[] bytes, string digest)
        {
            if (Pin(file) != previous) throw Changed();
            if (previous == digest) return;
            if (previous != null)
            {
                var backup = file + ".bak";
                writes.Add(new Change(backup, Pin(backup), File.ReadAllBytes(file)));
            }
            writes.Add(new Change(file, previous, bytes));
        }

        private CompanionAttachmentReceipt Save()
        {
            var locks = new List<FileStream>();
            try
            {
                Require(locks, ReceiptPath, ReceiptSha256);
                Require(locks, PreviousReceipt, PreviousReceiptSha256);
                foreach (var project in new[] { Source, Working })
                {
                    Require(locks, project.ProjectPath, project.ProjectSha256);
                    Require(locks, project.ProfilePath, project.ProfileSha256);
                }
                CompanionAssemblyLink.ReviewAttachment(Source.Project, ReceiptPath);
                var bytes = CompanionAssemblyLink.LinkBytes(ReceiptPath, Source.ProjectPath);
                using var buffer = new MemoryStream(bytes, false);
                var digest = ModPackage.Hash(buffer);
                var writes = new List<Change>();
                Plan(writes, WorkingLink, PreviousWorkingSha256, bytes, digest);
                Plan(writes, SourceLink, PreviousSourceSha256, bytes, digest);
                try
                {
                    foreach (var write in writes) write.Stage();
                    if (Pin(WorkingLink) != PreviousWorkingSha256 || Pin(SourceLink) != PreviousSourceSha256) throw Changed();
                    return Publish(writes, digest);
                }
                finally { foreach (var write in writes) write.Cleanup(); }
            }
            finally { foreach (var stream in locks) stream.Dispose(); }
        }

        private CompanionAttachmentReceipt Publish(List<Change> writes, string digest)
        {
            try
            {
                foreach (var write in writes) write.Publish();
                var result = new CompanionAttachmentReceipt(this);
                if (result.SourceLinkSha256 != digest || result.WorkingLinkSha256 != digest) throw Changed();
                return result;
            }
            catch (Exception failure)
            {
                var errors = new List<Exception> { failure };
                foreach (var write in writes.AsEnumerable().Reverse())
                    try { write.Restore(); } catch (Exception error) { errors.Add(error); }
                if (errors.Count > 1)
                    throw new AggregateException("link_recovery_required: inspect the companion links and retained originals before retrying.", errors);
                throw;
            }
        }

        // Stage beside each destination. Keep each replaced file until both links verify.
        private sealed class Change
        {
            private readonly string path, expected, stage, original;
            private readonly byte[] bytes;
            private bool published, staged, recovering;

            internal Change(string path, string expected, byte[] bytes)
            {
                this.path = path;
                this.expected = expected;
                this.bytes = bytes;
                stage = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
                original = stage + ".old";
            }

            internal void Stage()
            {
                if (Directory.Exists(path)) throw new IOException("A directory occupies " + path);
                if (expected != null)
                {
                    using var check = File.Open(path, FileMode.Open, FileAccess.ReadWrite, FileShare.None);
                    if (ModPackage.Hash(check) != expected) throw Changed();
                }
                using var file = File.Open(stage, FileMode.CreateNew, FileAccess.Write, FileShare.None);
                staged = true;
                file.Write(bytes, 0, bytes.Length);
            }

            internal void Publish()
            {
                if (Pin(path) != expected) throw Changed();
                if (expected == null) File.Move(stage, path);
                else File.Replace(stage, path, original);
                published = true;
                staged = false;
            }

            internal void Restore()
            {
                if (!published) return;
                recovering = true;
                if (expected == null) File.Delete(path);
                else File.Replace(original, path, null);
                published = false;
            }

            internal void Cleanup()
            {
                if (staged) File.Delete(stage);
                if (published && !recovering && expected != null) File.Delete(original);
            }
        }
    }
}
