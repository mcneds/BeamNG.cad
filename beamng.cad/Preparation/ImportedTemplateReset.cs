using System;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;

namespace BeamNG.Cad.Preparation
{
    public abstract class TemplateForkReceipt
    {
        public int Version => 1;
        public abstract string Operation { get; }
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string TemplateReceiptSha256 { get; internal set; }
        public string TemplateSnapshotSha256 { get; internal set; }
        public string BuildReceipt { get; internal set; }
        public string BuildReceiptSha256 { get; internal set; }
        public string ArchiveSha256 { get; internal set; }
        public string PhysicsSha256 { get; internal set; }
        public string DefinitionSha256 { get; internal set; }
    }

    public sealed class TemplateResetReceipt : TemplateForkReceipt
    {
        public override string Operation => "project.resetImportedTemplate";
        public string BackupPath { get; internal set; }
        public string BackupSha256 { get; internal set; }
    }

    public sealed class TemplateImportReceipt : TemplateForkReceipt
    {
        public override string Operation => "project.importPhysicsTemplate";
    }

    public static class PhysicsTemplateImport
    {
        public static Task<TemplateImportReceipt> ApplyAsync(string projectPath, string expectedProjectSha256, string templateReceipt,
            string expectedTemplateReceiptSha256, string expectedTemplateSnapshotSha256, CancellationToken token,
            string settingsPath = null, IProgress<string> progress = null)
            => ApplyAsync(projectPath, expectedProjectSha256, templateReceipt, expectedTemplateReceiptSha256,
                expectedTemplateSnapshotSha256, token, new ExporterSettings(settingsPath), progress);

        internal static Task<TemplateImportReceipt> ApplyAsync(string projectPath, string projectPin, string templateReceipt,
            string templatePin, string snapshotPin, CancellationToken token, ExporterSettings settings, IProgress<string> progress)
        {
            if (string.IsNullOrWhiteSpace(templateReceipt))
                throw new InvalidOperationException("missing_template: select a completed template build receipt.");
            return TemplateForkOperation.RunAsync<TemplateImportReceipt>(projectPath, projectPin, Path.GetFullPath(templateReceipt),
                templatePin, snapshotPin, token, settings, progress);
        }
    }

    public static class ImportedTemplateReset
    {
        public static Task<TemplateResetReceipt> ApplyAsync(string projectPath, string expectedProjectSha256,
            string expectedTemplateReceiptSha256, string expectedTemplateSnapshotSha256, CancellationToken token,
            string settingsPath = null, IProgress<string> progress = null)
            => ApplyAsync(projectPath, expectedProjectSha256, expectedTemplateReceiptSha256, expectedTemplateSnapshotSha256,
                token, new ExporterSettings(settingsPath), progress);

        internal static Task<TemplateResetReceipt> ApplyAsync(string projectPath, string projectPin, string templatePin,
            string snapshotPin, CancellationToken token, ExporterSettings settings, IProgress<string> progress)
            => TemplateForkOperation.RunAsync<TemplateResetReceipt>(projectPath, projectPin, null,
                templatePin, snapshotPin, token, settings, progress);
    }

    internal static class TemplateForkOperation
    {
        internal static async Task<T> RunAsync<T>(string projectPath, string projectPin, string templateToImport,
            string templatePin, string snapshotPin, CancellationToken token, ExporterSettings settings, IProgress<string> progress)
            where T : TemplateForkReceipt, new()
        {
            token.ThrowIfCancellationRequested();
            var path = Path.GetFullPath(projectPath);
            void CheckProject()
            {
                if (ModPackage.Hash(path) != projectPin)
                    throw new InvalidOperationException("stale_project: review the current assignments and submit the updated project hash.");
            }
            CheckProject();
            var template = templateToImport ?? VehicleProject.Load(path).PhysicsTemplateReceipt;
            if (string.IsNullOrWhiteSpace(template) || !File.Exists(template))
                throw new InvalidOperationException("missing_template: restore the imported physics template receipt before resetting.");
            using var receiptLock = File.OpenRead(template);
            if (ModPackage.Hash(template) != templatePin)
                throw new InvalidOperationException("stale_template: review the imported build and submit its receipt hash.");
            var folder = Path.GetDirectoryName(Path.GetFullPath(template));
            var snapshot = Path.Combine(folder, "project.snapshot.json");
            if (!File.Exists(snapshot))
                throw new InvalidOperationException("missing_template_snapshot: restore the component snapshot for the imported build.");
            using var snapshotLock = File.OpenRead(snapshot);
            if (ModPackage.Hash(snapshot) != snapshotPin)
                throw new InvalidOperationException("stale_template_snapshot: review the imported component snapshot and resubmit its hash.");
            var record = JsonFile.Read<ModBuildRecord>(template);
            var baseline = JsonFile.Read<VehicleProject>(snapshot);
            if (record.identity == null || baseline.Identity?.Id != record.identity.Id || baseline.Identity.Namespace != record.identity.Namespace)
                throw new InvalidOperationException("wrong_template_snapshot: restore the component snapshot belonging to the selected template.");
            var reset = VehicleProject.WithProjectLock(path, () => {
                CheckProject();
                return new TemplateProjectReset(path,templateToImport);
            });
            var root = VehicleCadIntake.NewOutputPath(settings, templateToImport == null ? "template-reset" : "template-fork");
            if (Directory.Exists(root)) throw new IOException("Reset output already exists.");
            Directory.CreateDirectory(root);
            var output = Path.Combine(root, "package");
            bool retained = false;
            try
            {
                progress?.Report("Building the imported template in the current project namespace.");
                await VehicleCadIntake.RunWorkerAsync("fork-template", output, null, reset.Candidate, path, settings, token, progress)
                    .ConfigureAwait(false);
                var provenance = Path.Combine(output, "provenance");
                if (ModPackage.Hash(Path.Combine(provenance, "template-receipt.json")) != templatePin ||
                    ModPackage.Hash(Path.Combine(provenance, "template-manifest.json")) != record.component_manifest_sha256)
                    throw new InvalidDataException("wrong_template: the completed fork does not reference the requested physical build.");
                var build = Path.Combine(output, "static_frame_build.json");
                var built = JsonFile.Read<ModBuildRecord>(build);
                var definition = Path.Combine(provenance, "template-definition.json");
                var receipt = new T {
                    ProjectId = reset.Candidate.Identity.Id, InputProjectSha256 = projectPin, TemplateReceiptSha256 = templatePin,
                    TemplateSnapshotSha256 = snapshotPin, BuildReceipt = build, BuildReceiptSha256 = ModPackage.Hash(build),
                    ArchiveSha256 = built.zip_sha256, PhysicsSha256 = built.physics_sha256,
                    DefinitionSha256 = File.Exists(definition) ? ModPackage.Hash(definition) : null
                };
                return VehicleProject.WithProjectLock(path, () => {
                    CheckProject();
                    token.ThrowIfCancellationRequested();
                    reset.Commit(output);
                    retained = true;
                    if (receipt is TemplateResetReceipt recovery)
                    {
                        recovery.BackupPath = reset.BackupPath;
                        recovery.BackupSha256 = ModPackage.Hash(reset.BackupPath);
                    }
                    receipt.SavedProjectSha256 = ModPackage.Hash(path);
                    return receipt;
                });
            }
            finally
            {
                if (!retained) Directory.Delete(root, true);
            }
        }
    }
}
