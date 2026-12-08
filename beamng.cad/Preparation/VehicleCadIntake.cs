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
    internal sealed class VehicleCadIntake
    {
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly FrameSelection selection;
        private readonly VehicleProject project;
        private readonly ExporterSettings settings;
        private readonly CancellationToken token;
        private readonly IProgress<string> progress;
        private readonly Action saved;
        private readonly Func<string,string> captureDirectory;

        internal VehicleCadIntake(ISldWorks app, ModelDoc2 model, FrameSelection selection, VehicleProject project,
            ExporterSettings settings, CancellationToken token, IProgress<string> progress, Action saved = null, Func<string,string> captureDirectory = null)
        {
            this.app = app;
            this.model = model;
            this.selection = selection;
            this.project = project;
            this.settings = settings;
            this.token = token;
            this.progress = progress;
            this.saved = saved;
            this.captureDirectory = captureDirectory;
        }

        private void Report(string value) => progress?.Report(value);
        private void Save()
        {
            var latest = VehicleProject.Load(project.FilePath);
            project.LastBuildReceipt = latest.LastBuildReceipt;
            project.FrameBuildReceipt = latest.FrameBuildReceipt;
            project.Save();
            saved?.Invoke();
        }

        private string NewFolder(string prefix) => captureDirectory?.Invoke(prefix) ?? NewOutputPath(settings, prefix);

        internal static string NewOutputPath(ExporterSettings settings,string prefix)=>Path.Combine(BuildStorage.EnsureDirectory(settings.FrameOutput),prefix+"-"+DateTime.UtcNow.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N").Substring(0,8));

        internal static string Worker=>Path.Combine(Path.GetDirectoryName(typeof(VehicleCadIntake).Assembly.Location),"FramePipeline","component_worker.py");

        internal static async Task ExportComponentGeometryAsync(FrameSelection selection,ComponentDefinition c,
            VehicleProject input,ExporterSettings settings,CancellationToken token,Action<string> report,
            Func<string,string> output = null)
        {
            output = output ?? (prefix => NewOutputPath(settings, prefix));
            var members=input.JointWorkspace.Members.Where(m=>m.ComponentId==c.Id).ToArray();
            if(members.Any(m=>m.BodyIds.Except(c.BodyIds).Any()))
                throw new InvalidOperationException(c.Name+": reclassify moving pieces to match the current CAD assignment before exporting.");
            await AttachmentBuildIntake.ExportGeometryAsync(selection,c,output("component-cad"),token,report);
            foreach(var member in members)
            {
                var memberPath=output("member-cad");
                var memberGeometry=await selection.ExportComponentPhysicalAsync(new FrameAssignment {Id=member.Id,Configuration=c.Configuration,Selections=member.Selections},c,memberPath,token,report);
                if(!memberGeometry.Meshes.Select(m=>m.Id).OrderBy(id=>id).SequenceEqual(member.BodyIds.OrderBy(id=>id)))throw new InvalidOperationException(member.Name+": moving-member ownership changed. Reclassify its bodies.");
                member.GeometryDirectory=memberPath;
            }
        }

        internal static async Task RunWorkerAsync(string action,string output,string component,VehicleProject input,
            string sourceProjectPath,ExporterSettings settings,CancellationToken token,IProgress<string> progress)
        {
            var snapshot=Path.Combine(BuildStorage.EnsureDirectory(settings.FrameOutput),"project-job-"+Guid.NewGuid().ToString("N")+".json");
            try
            {
                JsonFile.Write(snapshot,input);
                await RunWorkerOnSnapshotAsync(action, output, component, snapshot, sourceProjectPath, settings, token, progress);
            }
            finally{File.Delete(snapshot);}
        }

        internal static Task RunWorkerOnSnapshotAsync(string action, string output, string component, string snapshot,
            string sourceProjectPath, ExporterSettings settings, CancellationToken token, IProgress<string> progress, string textureBindings = null)
        {
            return OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,Worker,
                    action+" --project "+OwnedWorker.Quote(snapshot)+" --source-project "+OwnedWorker.Quote(sourceProjectPath)+" --output "+OwnedWorker.Quote(output)+
                    (component==null?"":" --component "+OwnedWorker.Quote(component))+" --cgal "+OwnedWorker.Quote(settings.CgalPythonExecutable)+
                    (textureBindings == null ? "" : " --texture-bindings " + OwnedWorker.Quote(textureBindings))+
                    (settings.SaveBuildReports=="true"?" --save-report":""),progress,token,null,settings.FrameOutput);
        }

        internal static void StoreCoiloverIntake(ComponentDefinition component,ComponentDefinition captured)
        {
            if(!CoiloverAppearance.Active(component)||CoiloverAppearance.IsProcedural(component))return;
            foreach(var piece in CoiloverAppearance.ActivePieces(component))
                piece.GeometryDirectory=captured.AppearanceCoilover.Pieces.Single(p=>p.Kind==piece.Kind).GeometryDirectory;
        }

        private void StoreBuildIntake(VehicleProject snapshot)
        {
            var exported=snapshot.Components.ToDictionary(c=>c.Id);
            foreach(var component in project.Components)
            {
                var captured=exported[component.Id];
                if(captured.GeometryDirectory!=null)component.GeometryDirectory=captured.GeometryDirectory;
                StoreCoiloverIntake(component,captured);
            }
            var members=snapshot.JointWorkspace.Members.ToDictionary(m=>m.Id);
            foreach(var member in project.JointWorkspace.Members)member.GeometryDirectory=members[member.Id].GeometryDirectory;
        }

        internal async Task ExportCoilover(ComponentDefinition component,JointWorkspace workspace)
        {
            CoiloverAppearance.UseCadInWorker(component);
            if(!CoiloverAppearance.Active(component))return;
            CoiloverMeshAssignment[] pieces;
            if(CoiloverAppearance.IsConfigured(component))
            {
                var package=CoiloverSeatGeometry.Package(app,model,component,workspace);
                var directory=NewFolder("coilover-fit");
                JsonFile.Write(Path.Combine(directory,"spring-fit.json"),package.Fit);
                component.AppearanceCoilover.FitGeometryDirectory=directory;
                component.AppearanceCoilover.Pieces=package.Pieces.ToList();
                pieces=package.Pieces;
            }
            else
            {
                foreach(var piece in CoiloverAppearance.ActivePieces(component))
                    CoiloverAppearance.RestoreCaptureContext(component,piece);
                CoiloverAppearance.Validate(component,selection.Document);
                pieces=CoiloverAppearance.ActivePieces(component).ToArray();
            }
            foreach(var piece in pieces)
            {
                token.ThrowIfCancellationRequested();
                var assignment=CoiloverAppearance.Assignment(piece);
                if(!selection.BodyIds(assignment).OrderBy(v=>v).SequenceEqual(piece.BodyIds.OrderBy(v=>v)))throw new InvalidOperationException(component.Name+" / "+piece.Kind+": body ownership changed. Reassign this piece.");
                var path=NewFolder("coilover-"+piece.Kind);
                if (FrameSelection.UsesNativeMomentCapture(piece.GeometryDirectory))
                    await selection.ExportDisplayAsync(assignment, path, token, previousDirectory: piece.GeometryDirectory);
                else
                    await selection.ExportAsync(assignment, path, token);
                piece.GeometryDirectory=path;
            }
        }

        internal async Task CaptureSteeringAppearance(ComponentDefinition wheel,bool reusePhysicalCapture)
        {
            if(wheel.SteeringAppearance?.AxisBinding!=null&&wheel.SteeringAppearance.Enabled)
                wheel.SteeringAppearance=SteeringWheelAxis.Resolve(app,model,wheel,wheel.SteeringAppearance);

            var custom=wheel.AppearanceSelections?.Count>0;
            if(!custom&&reusePhysicalCapture)
            {
                wheel.AppearanceDirectory=null;
                return;
            }
            AssignmentInspection.CheckDocument(wheel,custom,selection.Document);
            var assignment=AssignmentInspection.Capture(wheel,custom);
            var output=NewFolder("steering-wheel-appearance");
            if(custom)await selection.ExportAsync(assignment,output,token);
            else await selection.ExportPhysicalAsync(assignment,output,token,Report);
            wheel.AppearanceDirectory=output;
        }

        internal static bool IsSteeringWheelCandidate(VehicleProject input,ComponentDefinition component)=>
            component?.MvpRole=="accessory"&&component.Representation!="visual_only"&&!component.WeldedToFrame&&
            !input.JointWorkspace.Members.Any(m=>m.ComponentId==component.Id);

        internal static bool SuitableSteeringWheel(VehicleProject input,ComponentDefinition component)=>
            IsSteeringWheelCandidate(input,component)&&(component.FixedToFrame||component.Method=="rigid");

        internal static bool HasSteeringWheelCad(VehicleProject input,ComponentDefinition component,string configuration)=>
            component.Configuration==configuration&&ComponentAssignments.State(input,component,false)=="saved";

        internal static bool CanSetSteeringWheel(VehicleProject input,ComponentDefinition component,string configuration)=>
            SuitableSteeringWheel(input,component)&&HasSteeringWheelCad(input,component,configuration);

        private void ValidateSteeringWheelBuildInputs(VehicleProject input,string configuration)
        {
            foreach(var wheel in input.Components.Where(c=>c.SteeringAppearance?.Enabled==true&&c.SteeringAppearance.AxisBinding!=null))
            {
                token.ThrowIfCancellationRequested();
                if(!CanSetSteeringWheel(input,wheel,configuration))
                    throw new InvalidOperationException(wheel.Name+": assign a rigid or fixed-to-frame accessory in the active configuration, or disable its animation in Steering Wheel setup.");
                try { SteeringWheelAxis.Resolve(app,model,wheel,wheel.SteeringAppearance); }
                catch(Exception error) when(error is InvalidOperationException||error is COMException)
                {
                    throw new InvalidOperationException(wheel.Name+": "+error.Message+
                        " Open Steering Wheel setup and capture a reference axis or two CAD points.",error);
                }
            }
        }

        internal async Task<(VehicleProject Snapshot, int Stamp, List<ComponentDefinition> Steering)> Prepare()
        {
            if (project.JointWorkspace.Mode == "authored")
                await JointReview.Refresh(app,model,project,settings,progress,token);
            var missing=project.Components.Where(c=>!AttachmentBuildIntake.CanUseOptionalIntake(c)&&ComponentAssignments.State(project,c,false)!="saved").ToList();
            if(missing.Count>0)throw new InvalidOperationException("Assign this assembly's physical CAD before building: "+string.Join(", ",missing.Select(c=>c.Name))+". Visual assignments do not define physical ownership.");
            var snapshot=project.Snapshot();
            snapshot.FrameBuildReceipt=VehicleProject.Load(project.FilePath).FrameBuildReceipt;
            var configuration=selection.Configuration;
            ValidateSteeringWheelBuildInputs(snapshot,configuration);
            var stamp=model.GetUpdateStamp();
            var repair=AttachmentBuildIntake.RefreshPoints(app,model,snapshot,token,Report);
            var points=snapshot.Anchors.ToDictionary(a=>a.Id);
            foreach(var point in project.Anchors)point.StoreResolvedGeometry(points[point.Id]);
            if(repair.Count>0)
            {
                Save();
                throw new InvalidOperationException(AttachmentBuildIntake.RepairMessage(repair));
            }
            var steeringAppearances=new List<ComponentDefinition>();
            foreach(var c in snapshot.Components)
            {
                token.ThrowIfCancellationRequested();
                Report("Exporting " + c.Name + " (" + c.BodyIds.Count + " assigned bodies)");
                selection.ValidateDocument();
                var authoredSteering=c.SteeringAppearance?.AxisBinding!=null;
                var enabledSteering=authoredSteering&&c.SteeringAppearance.Enabled;
                if(!enabledSteering&&AttachmentBuildIntake.CanUseOptionalIntake(c))
                    await AttachmentBuildIntake.ExportOptionalAsync(snapshot,c,selection,()=>ExportComponentGeometryAsync(selection,c,snapshot,settings,token,Report),
                        ()=>NewFolder("optional-appearance"),token,Report);
                else await ExportComponentGeometryAsync(selection,c,snapshot,settings,token,Report);
                await ExportCoilover(c,snapshot.JointWorkspace);
                if(authoredSteering&&SuitableSteeringWheel(snapshot,c)&&c.GeometryDirectory!=null)
                {
                    await CaptureSteeringAppearance(c,true);
                    steeringAppearances.Add(c);
                }
            }
            selection.ValidateDocument();
            if(model.GetUpdateStamp()!=stamp||selection.Configuration!=configuration)
                throw new InvalidOperationException("CAD changed between component exports. Regenerate the package.");
            StoreBuildIntake(snapshot);
            Save();
            return (snapshot,stamp,steeringAppearances);
        }

        private void RequireCaptureContext(string document, string configuration)
        {
            selection.ValidateDocument();
            if (!ComponentAssignments.SameDocument(document, selection.Document) ||
                !ComponentAssignments.SameDocument(document, project.SourceDocument))
                throw new InvalidOperationException("wrong_document: activate the assembly bound to this project.");
            if (!String.Equals(selection.Configuration, configuration, StringComparison.Ordinal))
                throw new InvalidOperationException("wrong_configuration: activate the requested assembly configuration.");
        }

        internal async Task<string> Publish(string document,string configuration,string output)
        {
            RequireCaptureContext(document,configuration);
            token.ThrowIfCancellationRequested();
            if (project.Driveline==null && project.JointWorkspace.Mode!="authored" && string.IsNullOrWhiteSpace(project.TemplateDefinitionPath))
                throw new InvalidOperationException("Select a reviewed or CAD-authored vehicle project.");
            if (Directory.Exists(output) || File.Exists(output)) throw new IOException("Choose a fresh capture directory.");
            var (snapshot,stamp,_) = await Prepare();
            var reviewFile = NewFolder("attachment-review") + ".json";
            await RunWorkerAsync("attachment-review",reviewFile,null,snapshot,project.FilePath,settings,token,progress);
            var review = JsonFile.Read<AttachmentBuildReport>(reviewFile);
            if (review.PendingFallbacks?.Count > 0)
                throw new InvalidOperationException("attachment_review_required: review optional attachments in the add-in before capture.");
            var approved = review.AttachmentFallbacks.Where(r=>!string.IsNullOrEmpty(r.ApprovalKey)).Select(r=>r.ApprovalKey).Distinct().ToList();
            if (!new HashSet<string>(project.AttachmentFallbackApprovals??new List<string>()).SetEquals(approved))
            {
                var previous = project.AttachmentFallbackApprovals;
                project.AttachmentFallbackApprovals = approved;
                try { Save(); } catch { project.AttachmentFallbackApprovals = previous; throw; }
                snapshot.AttachmentFallbackApprovals = approved;
            }
            var check = NewFolder("frame-readiness") + ".json";
            await RunWorkerAsync("frame-current",check,null,snapshot,project.FilePath,settings,token,progress);
            var readiness = new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(check));
            if (!(bool)readiness["Current"])
                throw new InvalidOperationException("stale_frame: " + readiness["Reason"] + ". Regenerate the calibrated frame before publishing a capture.");
            return await PublishPreparedVehicleCapture(snapshot,stamp,document,configuration,output);
        }

        private async Task<string> PublishPreparedVehicleCapture(VehicleProject snapshot,int stamp,string document,string configuration,string output)
        {
            RequireCaptureContext(document, configuration);
            var stage = output + ".stage-" + Guid.NewGuid().ToString("N");
            Directory.CreateDirectory(stage);
            try
            {
                var input = Path.Combine(stage, "project.json");
                JsonFile.Write(input, snapshot);
                var bundle = Path.Combine(stage, "bundle");
                var arguments = "capture " + OwnedWorker.Quote(input) + " --configuration " + OwnedWorker.Quote(configuration)
                    + " --project-directory " + OwnedWorker.Quote(Path.GetDirectoryName(project.FilePath))
                    + " --output " + OwnedWorker.Quote(bundle);
                await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,
                    Path.Combine(Path.GetDirectoryName(Worker), "vehicle_capture.py"), arguments,
                    progress, token, null, settings.FrameOutput);
                var manifest = Path.Combine(bundle, "capture.json");
                var verified = await Task.Run(() => CaptureManifest.Open(manifest), token);
                token.ThrowIfCancellationRequested();
                RequireCaptureContext(document, configuration);
                if (model.GetUpdateStamp() != stamp || verified.ProjectId != project.Identity.Id ||
                    !String.Equals(verified.Configuration, configuration, StringComparison.Ordinal))
                    throw new InvalidOperationException("stale_capture: refresh the native inputs and publish again.");
                Directory.Move(bundle, output);
                return verified.Snapshot;
            }
            finally { Directory.Delete(stage, true); }
        }
    }
}
