using System;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class ComponentEstimateReceipt
    {
        public int Version => 1;
        public string Operation => "component.estimateFromCad";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string ReceiptPath { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public string ComponentId { get; internal set; }
        public string[] BodyIds { get; internal set; }
        public string GeometrySha256 { get; internal set; }
        public string Estimate { get; internal set; }
        public string EstimateSha256 { get; internal set; }
    }

    public static class ComponentEstimateApi
    {
        public static Task<ComponentEstimateReceipt> EstimateAsync(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, string componentId, CancellationToken token, string settingsPath = null,
            IProgress<string> progress = null)
            => EstimateAsync(app, projectPath, expectedProjectSha256, document, configuration, componentId, token,
                new ExporterSettings(settingsPath), progress, null);

        internal static async Task<ComponentEstimateReceipt> EstimateAsync(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, string componentId, CancellationToken token, ExporterSettings settings,
            IProgress<string> progress, Action<ComponentDefinition> applyDraft)
        {
            var context = new PinnedCadProject(app, projectPath, expectedProjectSha256, document, configuration, token);
            var project = context.Project;
            return await context.CaptureComponentAsync(componentId, settings, "component-estimate", progress, applyDraft, async (component, root) =>
            {
                progress?.Report("Estimate component: " + component.Name);
                context.VerifyContext();
                var estimate = Path.Combine(root, "estimate.json");
                await VehicleCadIntake.RunWorkerAsync("suggest", estimate, componentId, project, project.FilePath, settings, token, progress);
                var receipt = new ComponentEstimateReceipt { ProjectId = project.Identity.Id, InputProjectSha256 = expectedProjectSha256,
                    ComponentId = componentId, Document = document, Configuration = configuration, BodyIds = component.BodyIds.ToArray(),
                    GeometrySha256 = ModPackage.Hash(Path.Combine(component.GeometryDirectory, "geometry.json")),
                    Estimate = estimate, EstimateSha256 = ModPackage.Hash(estimate), ReceiptPath = Path.Combine(root, "receipt.json") };
                File.WriteAllText(receipt.ReceiptPath, new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(receipt));
                return receipt;
            });
        }
    }
}
