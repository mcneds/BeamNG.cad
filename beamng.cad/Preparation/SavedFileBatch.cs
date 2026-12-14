using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    // Stage beside each destination. Keep the actual displaced files until the caller
    // verifies the whole edit. This handles ordinary failures, not process termination.
    internal sealed class SavedFileBatch
    {
        private readonly List<Change> writes = new List<Change>();
        private readonly Dictionary<string, string> unchanged = new Dictionary<string, string>();
        private readonly HashSet<string> targets = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private readonly Func<InvalidDataException> changed;
        private readonly string recovery;

        internal SavedFileBatch(Func<InvalidDataException> changed, string recovery)
        {
            this.changed = changed;
            this.recovery = recovery;
        }

        internal static string Pin(string path) => File.Exists(path) ? ModPackage.Hash(path) : null;

        internal void Plan(string path, string previous, byte[] bytes, bool backup = true)
        {
            if (!targets.Add(Path.GetFullPath(path)) || Pin(path) != previous) throw changed();
            using var buffer = new MemoryStream(bytes, false);
            if (previous == ModPackage.Hash(buffer))
            {
                unchanged.Add(path, previous);
                return;
            }
            if (backup && previous != null)
            {
                var original = File.ReadAllBytes(path);
                using var input = new MemoryStream(original, false);
                if (ModPackage.Hash(input) != previous) throw changed();
                Plan(path + ".bak", Pin(path + ".bak"), original, false);
            }
            writes.Add(new Change(path, previous, bytes, changed));
        }

        internal string[] Commit(Action verify)
        {
            try
            {
                foreach (var write in writes) write.Stage();
                Publish(verify);
            }
            catch (Exception failure)
            {
                var retained = Cleanup(writes);
                if (retained.Length != 0)
                    throw new AggregateException(recovery + ": inspect retained files " + string.Join(", ", retained), failure);
                throw;
            }
            return Cleanup(writes);
        }

        private void Publish(Action verify)
        {
            try
            {
                foreach (var write in writes) write.Publish();
                foreach (var write in writes) write.Verify();
                foreach (var file in unchanged)
                    if (Pin(file.Key) != file.Value) throw changed();
                verify();
            }
            catch (Exception failure)
            {
                var errors = new List<Exception> { failure };
                foreach (var write in writes.AsEnumerable().Reverse())
                    try { write.Restore(); } catch (Exception error) { errors.Add(error); }
                if (errors.Count > 1)
                    throw new AggregateException(recovery + ": inspect the affected files and retained originals before retrying.", errors);
                throw;
            }
        }

        private static string[] Cleanup(List<Change> writes)
        {
            var retained = new List<string>();
            foreach (var write in writes)
                try { write.Cleanup(); }
                catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
                {
                    retained.Add(write.CleanupPath);
                }
            return retained.ToArray();
        }

        private sealed class Change
        {
            private readonly string path, expected, stage, original, digest;
            private readonly byte[] bytes;
            private readonly Func<InvalidDataException> Changed;
            private bool published, staged, recovering;

            internal Change(string path, string expected, byte[] bytes, Func<InvalidDataException> changed)
            {
                this.path = path;
                Changed = changed;
                this.expected = expected;
                this.bytes = bytes;
                using var buffer = new MemoryStream(bytes, false);
                digest = ModPackage.Hash(buffer);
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
                Replace();
            }

            private void Replace()
            {
                if (expected == null) File.Move(stage, path);
                else File.Replace(stage, path, original);
                published = true;
                staged = false;
                // The displaced file is authoritative if a non-cooperating editor
                // wrote between the last comparison and the operating system swap.
                if (expected != null && Pin(original) != expected) throw Changed();
            }

            internal void Restore()
            {
                if (!published) return;
                recovering = true;
                if (Pin(path) != digest)
                    throw new IOException("Another editor changed " + path + ". Inspect it before restoring " + original);
                // Quarantine first. Neither restoration nor recovery may overwrite
                // an intervening write, even after the ownership check above.
                var displaced = stage + ".undo";
                File.Move(path, displaced);
                try
                {
                    if (Pin(displaced) != digest)
                    {
                        File.Move(displaced, path);
                        throw new IOException("Another editor replaced " + path + " during rollback.");
                    }
                    if (expected != null) File.Move(original, path);
                    File.Delete(displaced);
                }
                catch (Exception error)
                {
                    throw new IOException("Inspect " + path + " and retained files " + displaced + " and " + original, error);
                }
                published = false;
            }

            internal void Verify()
            {
                if (Pin(path) != digest) throw Changed();
            }

            internal string CleanupPath => staged ? stage : original;
            internal void Cleanup()
            {
                if (staged || (published && !recovering && expected != null)) File.Delete(CleanupPath);
            }
        }
    }
}
