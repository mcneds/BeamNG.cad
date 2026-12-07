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
    public sealed class AppearancePackageReceipt
    {
        public int Version => 1;
        public string Operation => "component.packageAppearances";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public string[] ComponentIds { get; internal set; }
        public string BaselineReceiptSha256 { get; internal set; }
        public string BaselineArchiveSha256 { get; internal set; }
        public string BuildReceipt { get; internal set; }
        public string BuildReceiptSha256 { get; internal set; }
        public string ArchiveSha256 { get; internal set; }
        public string ManifestSha256 { get; internal set; }
        public string PhysicsSha256 { get; internal set; }
    }

    public static class AppearancePackaging
    {
        public static Task<AppearancePackageReceipt> PackageAsync(ISldWorks app,string projectPath,string expectedProjectSha256,
            string expectedBaselineReceiptSha256,string document,string configuration,CancellationToken token,
            string settingsPath=null,IProgress<string> progress=null)
            => PackageAsync(app,projectPath,expectedProjectSha256,expectedBaselineReceiptSha256,document,configuration,token,
                new ExporterSettings(settingsPath),progress);

        internal static async Task<AppearancePackageReceipt> PackageAsync(ISldWorks app,string projectPath,string projectPin,
            string baselinePin,string document,string configuration,CancellationToken token,ExporterSettings settings,IProgress<string> progress)
        {
            var context=new PinnedCadProject(app,projectPath,projectPin,document,configuration,token);
            var project=context.Project;
            var targets=project.Components.Where(c=>c.AppearancePackageState=="pending" || c.AppearancePackageState=="failed").ToArray();
            if(targets.Length==0)
                throw new InvalidOperationException("no_pending_appearances: save a visual assignment or alignment first.");
            var baseline=project.LastBuildReceipt;
            if(File.Exists(baseline) && ModPackage.Hash(baseline)!=baselinePin)
                throw new InvalidOperationException("stale_baseline: review the selected build and resubmit its receipt hash.");
            var previous=SynchronizationContext.Current;
            string root=null;
            bool retained=false;
            try
            {
                if(!File.Exists(baseline))
                    throw new InvalidOperationException("missing_baseline: generate a physical package or import physics before packaging visuals.");
                using var baselineLock=File.OpenRead(baseline);
                if(ModPackage.Hash(baseline)!=baselinePin)
                    throw new InvalidOperationException("stale_baseline: review the selected build and resubmit its receipt hash.");
                var record=JsonFile.Read<ModBuildRecord>(baseline);
                var archive=ModPackage.ArchivePath(baseline);
                using var archiveLock=File.OpenRead(archive);
                var manifest=Path.Combine(Path.GetDirectoryName(Path.GetFullPath(baseline)),"manifest.json");
                using var manifestLock=File.OpenRead(manifest);
                if(ModPackage.Hash(manifest)!=record.component_manifest_sha256 || record.identity?.Id!=project.Identity.Id ||
                    record.identity.Namespace!=project.Identity.Namespace)
                    throw new InvalidOperationException("baseline_mismatch: select a verified component package belonging to this project.");
                if(!(previous is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());

                var candidate=Path.Combine(BuildStorage.EnsureDirectory(settings.FrameOutput),"appearance-"+Guid.NewGuid().ToString("N"));
                if(Directory.Exists(candidate)) throw new IOException("Appearance output already exists.");
                Directory.CreateDirectory(candidate);
                root=candidate;
                string CaptureDirectory(string name) => Path.Combine(candidate,"captures",name+"-"+Guid.NewGuid().ToString("N"));
                var intake=new VehicleCadIntake(app,context.Model,context.Selection,project,settings,token,progress,captureDirectory:CaptureDirectory);
                var snapshot=project.Snapshot();
                var copies=snapshot.Components.ToDictionary(c=>c.Id);
                foreach(var target in targets)
                {
                    context.VerifyContext();
                    progress?.Report("Exporting saved visual: "+target.Name);
                    var copy=copies[target.Id];
                    if(CoiloverAppearance.Active(target))
                    {
                        await intake.ExportCoilover(copy,snapshot.JointWorkspace);
                        VehicleCadIntake.StoreCoiloverIntake(target,copy);
                    }
                    else if(target.SteeringAppearance!=null)
                    {
                        await intake.CaptureSteeringAppearance(copy,false);
                        target.SteeringAppearance=copy.SteeringAppearance;
                        target.AppearanceDirectory=copy.AppearanceDirectory;
                    }
                    else
                    {
                        CoiloverAppearance.UseCadInWorker(copy);
                        bool appearance=!CoiloverAppearance.Supported(target) || target.AppearanceSelections?.Count>0;
                        AssignmentInspection.CheckDocument(target,appearance,document);
                        var assignment=AssignmentInspection.Capture(target,appearance);
                        if(assignment.Configuration!=configuration)
                            throw new InvalidOperationException("wrong_configuration: activate "+assignment.Configuration+" for "+target.Name+".");
                        copy.AppearanceDirectory=CaptureDirectory("appearance-cad");
                        await context.Selection.ExportAsync(assignment,copy.AppearanceDirectory,token);
                        target.AppearanceDirectory=copy.AppearanceDirectory;
                    }
                }
                context.VerifyContext();
                context.VerifyPin();
                var output=Path.Combine(candidate,"package");
                await VehicleCadIntake.RunWorkerAsync("appearance",output,null,snapshot,projectPath,settings,token,progress);
                var build=Path.Combine(output,"static_frame_build.json");
                ModPackage.ArchivePath(build);
                var packaged=JsonFile.Read<ModBuildRecord>(build);
                if(ModPackage.Hash(Path.Combine(output,"provenance","baseline-receipt.json"))!=baselinePin ||
                    ModPackage.Hash(Path.Combine(output,"provenance","baseline-manifest.json"))!=record.component_manifest_sha256 ||
                    ModPackage.Hash(Path.Combine(output,"manifest.json"))!=packaged.component_manifest_sha256 ||
                    String.IsNullOrEmpty(packaged.physics_sha256) ||
                    (!String.IsNullOrEmpty(record.physics_sha256) && record.physics_sha256!=packaged.physics_sha256))
                    throw new InvalidDataException("appearance_provenance: the package differs from the requested physical baseline.");
                var receipt=new AppearancePackageReceipt {
                    ProjectId=project.Identity.Id, InputProjectSha256=projectPin, Document=document, Configuration=configuration,
                    BaselineReceiptSha256=baselinePin, BaselineArchiveSha256=record.zip_sha256, ComponentIds=targets.Select(c=>c.Id).ToArray(),
                    BuildReceipt=build, BuildReceiptSha256=ModPackage.Hash(build), ArchiveSha256=packaged.zip_sha256,
                    ManifestSha256=packaged.component_manifest_sha256, PhysicsSha256=packaged.physics_sha256
                };
                return VehicleProject.WithProjectLock(projectPath,() => {
                    context.VerifyContext();
                    context.VerifyPin();
                    foreach(var target in targets) { target.AppearancePackageState="current"; target.AppearancePackageError=null; }
                    project.LastBuildReceipt=build;
                    project.Save();
                    retained=true;
                    receipt.SavedProjectSha256=ModPackage.Hash(projectPath);
                    return receipt;
                });
            }
            catch(Exception e) when (!(e is OperationCanceledException) && !retained)
            {
                VehicleProject.WithProjectLock(projectPath,() => {
                    context.VerifyContext();
                    context.VerifyPin();
                    if(e.Message.StartsWith("wrong_configuration:") || e.Message.StartsWith("stale_baseline:") ||
                        e.Message.StartsWith("baseline_mismatch:") || e.Message.StartsWith("wrong_document:")) return false;
                    var failed=VehicleProject.Load(projectPath);
                    var ids=targets.Select(c=>c.Id).ToArray();
                    foreach(var target in failed.Components.Where(c=>ids.Contains(c.Id))) {
                        target.AppearancePackageState="failed"; target.AppearancePackageError=e.Message;
                    }
                    failed.Save();
                    return true;
                });
                throw;
            }
            finally
            {
                SynchronizationContext.SetSynchronizationContext(previous);
                if(!retained && root!=null) Directory.Delete(root,true);
            }
        }
    }
}
