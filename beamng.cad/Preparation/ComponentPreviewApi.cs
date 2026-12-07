using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class ComponentPreviewReceipt
    {
        public int Version => 1;
        public string Operation => "component.preview";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string ComponentId { get; internal set; }
        public string[] BodyIds { get; internal set; }
        public string[] ResolvedAnchorIds { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public string GeometryDirectory { get; internal set; }
        public string GeometrySha256 { get; internal set; }
        public string WorkerInput { get; internal set; }
        public string WorkerInputSha256 { get; internal set; }
        public Dictionary<string,string> InputHashes { get; internal set; }
        public string OutputDirectory { get; internal set; }
        public Dictionary<string,string> OutputHashes { get; internal set; }
        public string ReceiptPath { get; internal set; }
    }

    public static class ComponentPreviewApi
    {
        private static void StageVisualParent(VehicleProject input, ComponentDefinition visual, string root, CancellationToken token)
        {
            var parent = input.Components.SingleOrDefault(c => c.Id == visual.VisualParentId);
            if (parent == null || parent == visual || parent.Representation == "visual_only" || string.IsNullOrEmpty(parent.GeometryDirectory))
                throw new InvalidOperationException("missing_parent: choose a physical parent with exported geometry for " + visual.Name + ".");
            if (parent.Configuration != visual.Configuration)
                throw new InvalidOperationException("wrong_configuration: refresh the physical parent " + parent.Name + " in " + visual.Configuration + ".");
            var sourceIndex = Path.Combine(parent.GeometryDirectory, "geometry.json");
            if (!File.Exists(sourceIndex))
                throw new InvalidOperationException("missing_parent: refresh the physical parent " + parent.Name + " before previewing " + visual.Name + ".");
            var folder = Path.Combine(root, "visual-parent");
            Directory.CreateDirectory(folder);
            var index = Path.Combine(folder, "geometry.json");
            File.Copy(sourceIndex, index);
            foreach (var mesh in JsonFile.Read<GeometryPackage>(index).Meshes)
            {
                token.ThrowIfCancellationRequested();
                if (string.IsNullOrWhiteSpace(mesh.File) || Path.GetFileName(mesh.File) != mesh.File)
                    throw new InvalidDataException("wrong_geometry: refresh the physical parent " + parent.Name + ".");
                File.Copy(Path.Combine(parent.GeometryDirectory, mesh.File), Path.Combine(folder, mesh.File));
            }
            parent.GeometryDirectory = folder;
        }

        private static string StageTextures(ComponentDefinition owner, string root, CancellationToken token)
        {
            var index = JsonFile.Read<GeometryPackage>(Path.Combine(owner.GeometryDirectory, "geometry.json"));
            var textures = index.Meshes.Where(mesh => mesh.AppearanceGroups != null)
                .SelectMany(mesh => mesh.AppearanceGroups).Select(group => group.Appearance?.TextureFile)
                .Where(file => !string.IsNullOrEmpty(file)).Distinct(StringComparer.Ordinal);
            var bindings = new Dictionary<string, string>(StringComparer.Ordinal);
            foreach (var source in textures)
            {
                token.ThrowIfCancellationRequested();
                if (!File.Exists(source))
                    throw new InvalidOperationException("missing_texture: restore the CAD appearance texture " + source + " and recapture " + owner.Name + ".");
                var name = "textures/" + bindings.Count.ToString(System.Globalization.CultureInfo.InvariantCulture);
                var target = Path.Combine(root, name);
                Directory.CreateDirectory(Path.GetDirectoryName(target));
                File.Copy(source, target);
                bindings.Add(source, name);
            }
            var manifest = Path.Combine(root, "texture-bindings.json");
            File.WriteAllText(manifest, new JavaScriptSerializer().Serialize(bindings));
            return manifest;
        }

        public static Task<ComponentPreviewReceipt> GenerateAsync(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, string componentId, CancellationToken token, string settingsPath = null,
            IProgress<string> progress = null)
            => GenerateAsync(app, projectPath, expectedProjectSha256, document, configuration, componentId, token,
                new ExporterSettings(settingsPath), progress, null);

        internal static async Task<ComponentPreviewReceipt> GenerateAsync(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, string componentId, CancellationToken token, ExporterSettings settings,
            IProgress<string> progress, Action<ComponentDefinition> applyDraft)
        {
            var context = new PinnedCadProject(app, projectPath, expectedProjectSha256, document, configuration, token);
            var project = context.Project;
            return await context.CaptureComponentAsync(componentId, settings, "component-preview", progress, applyDraft, async (component, root) =>
            {
                var mounts = new MountAnchors(app, context.Model);
                var points = project.Anchors.Where(a => !project.IsRackAxisPoint(a.Id))
                    .Concat(project.ActiveMountAnchors().Where(a => project.IsRackAxisPoint(a.Id))).ToArray();
                foreach (var point in points)
                {
                    context.VerifyContext();
                    try { mounts.Update(point); }
                    catch (Exception e) when (e is InvalidOperationException || e is COMException || e is FormatException || e is ArgumentException)
                    {
                        throw new InvalidOperationException("stale_mount: recapture " + point.Name + " in " + configuration + ". " + e.Message, e);
                    }
                }
                var input = project.Snapshot();
                var owner = input.Components.Single(c => c.Id == componentId);
                if (component.SteeringAppearance?.AxisBinding != null || component.IsFixedDrivelineHousing)
                    owner.SteeringAppearance = null;
                if (component.IsFixedDrivelineHousing) { owner.Template = "bulk"; owner.Method = "rigid"; }
                if (owner.Representation == "visual_only")
                    StageVisualParent(input, owner, root, token);
                var inputPath = Path.Combine(root, "preview-input.json");
                JsonFile.Write(inputPath, input);
                var textureBindings = StageTextures(owner, root, token);
                var inputs = Directory.GetFiles(root, "*", SearchOption.AllDirectories).ToDictionary(
                    file => file.Substring(root.Length + 1).Replace(Path.DirectorySeparatorChar, '/'), file => ModPackage.Hash(file));
                var output = Path.Combine(root, "preview");
                progress?.Report("Generate component preview: " + component.Name);
                context.VerifyContext();
                await VehicleCadIntake.RunWorkerOnSnapshotAsync("preview", output, componentId, inputPath, project.FilePath, settings, token, progress, textureBindings);
                var hashes = Directory.GetFiles(output).ToDictionary(file => Path.GetFileName(file), file => ModPackage.Hash(file));
                foreach (var name in new[] { "preview.off", "component.jbeam", "report.json" })
                    if (!hashes.ContainsKey(name)) throw new InvalidDataException("incomplete_preview: regenerate the missing " + name + ".");
                var receipt = new ComponentPreviewReceipt { ProjectId = project.Identity.Id, InputProjectSha256 = expectedProjectSha256,
                    ComponentId = componentId, BodyIds = component.BodyIds.ToArray(), Document = document, Configuration = configuration,
                    UpdateStamp = context.Model.GetUpdateStamp(), GeometryDirectory = component.GeometryDirectory,
                    GeometrySha256 = ModPackage.Hash(Path.Combine(component.GeometryDirectory, "geometry.json")),
                    ResolvedAnchorIds = points.Where(a => a.ComponentId == componentId).Select(a => a.Id).ToArray(),
                    WorkerInput = inputPath, WorkerInputSha256 = inputs["preview-input.json"], InputHashes = inputs, OutputDirectory = output,
                    OutputHashes = hashes, ReceiptPath = Path.Combine(root, "receipt.json") };
                File.WriteAllText(receipt.ReceiptPath, new JavaScriptSerializer().Serialize(receipt));
                return receipt;
            });
        }
    }
}
