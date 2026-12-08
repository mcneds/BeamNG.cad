using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class TaggedCadReceipt
    {
        public int Version => 1;
        public string Operation => "project.refreshTaggedCad";
        public string ProjectId { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string ResultProjectSha256 { get; internal set; }
        public string Inventory { get; internal set; }
        public string InventorySha256 { get; internal set; }
        public string[] Issues { get; internal set; }
    }

    public static class TaggedCadApi
    {
        private static bool IsReferenceIssue(Exception e) => e is InvalidOperationException || e is COMException ||
            e is FormatException || e is ArgumentException;

        public static Task<TaggedCadReceipt> RefreshAsync(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, CancellationToken cancellation, string settingsPath = null,
            IProgress<string> progress = null)
            => RefreshAsync(app, projectPath, expectedProjectSha256, document, configuration, cancellation,
                new ExporterSettings(settingsPath), progress, null);

        internal static async Task<TaggedCadReceipt> RefreshAsync(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, CancellationToken token, ExporterSettings settings,
            IProgress<string> progress, Action<VehicleProject> applyDraft)
        {
            var context = new PinnedCadProject(app, projectPath, expectedProjectSha256, document, configuration, token);
            var project = context.Project;
            var otherConfiguration = project.Components.FirstOrDefault(c => c.Selections?.Count > 0 &&
                !String.IsNullOrEmpty(c.Configuration) && c.Configuration != configuration);
            if (otherConfiguration != null)
                throw new InvalidOperationException("wrong_configuration: " + otherConfiguration.Name +
                    " is tagged in " + otherConfiguration.Configuration + ". Activate that configuration or update its assignment.");
            applyDraft?.Invoke(project);
            var previous = SynchronizationContext.Current;
            var root = VehicleCadIntake.NewOutputPath(settings, "tagged-cad");
            var inventory = Path.Combine(root, "inventory.json");
            var retained = false;
            try
            {
                if (!(previous is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                Directory.CreateDirectory(root);
                var issues = new List<string>();
                foreach (var component in project.Components)
                {
                    context.VerifyContext();
                    progress?.Report("Refresh tagged CAD: " + component.Name);
                    context.VerifyContext();
                    var group = Path.Combine(root, Guid.NewGuid().ToString("N"));
                    try
                    {
                        await VehicleCadIntake.ExportComponentGeometryAsync(context.Selection, component, project, settings, token,
                            message => progress?.Report(message), prefix => Path.Combine(group, prefix + "-" + Guid.NewGuid().ToString("N")));
                    }
                    catch (Exception e) when (IsReferenceIssue(e) || e is InvalidDataException)
                    {
                        context.VerifyContext();
                        if (Directory.Exists(group)) Directory.Delete(group, true);
                        component.GeometryDirectory = null;
                        foreach (var member in project.JointWorkspace.Members.Where(m => m.ComponentId == component.Id))
                            member.GeometryDirectory = null;
                        issues.Add(component.Name + ": reassign the tagged bodies in " + configuration + ". " + e.Message);
                    }
                }
                var resolver = new MountAnchors(app, context.Model);
                var points = project.Anchors.Where(a => !project.IsRackAxisPoint(a.Id))
                    .Concat(project.ActiveMountAnchors().Where(a => project.IsRackAxisPoint(a.Id)));
                foreach (var point in points)
                {
                    context.VerifyContext();
                    try { resolver.Update(point); }
                    catch (Exception e) when (IsReferenceIssue(e))
                    {
                        point.Status = "needs_repair";
                        issues.Add(point.Name + ": recapture the mount reference in " + configuration + ". " + e.Message);
                    }
                }
                await VehicleCadIntake.RunWorkerAsync("inventory", inventory, null, project, project.FilePath, settings, token, progress);
                var receipt = new TaggedCadReceipt { Document = document, Configuration = configuration, ProjectId = project.Identity.Id,
                    InputProjectSha256 = expectedProjectSha256, Inventory = inventory, InventorySha256 = ModPackage.Hash(inventory),
                    Issues = issues.ToArray() };
                return VehicleProject.WithProjectLock(project.FilePath, () =>
                {
                    context.VerifyContext();
                    context.VerifyPin();
                    // Publish the legacy inventory alongside the project. Roll it back if the project save fails.
                    var alias = project.FilePath + ".inventory.json";
                    var temporary = alias + "." + Guid.NewGuid().ToString("N");
                    var backup = temporary + ".previous";
                    try
                    {
                        File.Copy(inventory, temporary);
                        if (File.Exists(alias)) File.Replace(temporary, alias, backup);
                        else File.Move(temporary, alias);
                        try { project.Save(); retained = true; }
                        catch
                        {
                            if (File.Exists(backup)) File.Replace(backup, alias, null);
                            else File.Delete(alias);
                            throw;
                        }
                        receipt.ResultProjectSha256 = ModPackage.Hash(project.FilePath);
                        return receipt;
                    }
                    finally { File.Delete(temporary); if (retained) File.Delete(backup); }
                });
            }
            finally
            {
                SynchronizationContext.SetSynchronizationContext(previous);
                if (!retained && Directory.Exists(root)) Directory.Delete(root, true);
            }
        }
    }
}
