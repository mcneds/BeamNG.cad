using System;
using System.Linq;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{
    internal sealed partial class MovingMembersPanel
    {
        void IMovingMembersPanelCommands.AssignMovingBodies() => Try(AssignBodies);
        void IMovingMembersPanelCommands.ZoomMovingBodies() => Try(() => ShowBodies(true));
        void IMovingMembersPanelCommands.SaveMovingMembers() => Try(Save);
    }

    internal sealed partial class CoiloverPanel
    {
        void ICoiloverPanelCommands.OpenSpringMembers() => SplitRequested?.Invoke();
    }

    internal sealed partial class RackSetupPanel
    {
        void IRackSetupPanelCommands.OpenRackMembers() => ClassifyRequested?.Invoke();
    }

    internal sealed partial class ComponentWorkflow
    {
        void IComponentWorkflowCommands.OpenMovingMembers() => Run(EditMovingMembers);
        void IComponentWorkflowCommands.OpenFrameAttachments() => ShowAttachmentChecklist();
        void IComponentWorkflowCommands.SaveFrameAttachments() => SaveAttachmentDrafts();
        void IComponentWorkflowCommands.AssignComponentSelection() => Run(() => SetComponentMaterials(true));
        void IComponentWorkflowCommands.AssignComponentMaterial() => Run(() => SetComponentMaterials(false));
        void IComponentWorkflowCommands.RefreshComponentMaterials() => Run(RefreshComponentMaterials);
        void IComponentWorkflowCommands.BrakeComponentSettings() => Run(EditBrakeComponent);
        void IComponentWorkflowCommands.SetCaliperContactFaces() => Run(() => MeasureCaliper(false));
        void IComponentWorkflowCommands.RemeasureCaliperFaces() => Run(() => MeasureCaliper(true));
        void IComponentWorkflowCommands.AddLimitStrap() => Run(() => EditLimitStrap("Add"));
        void IComponentWorkflowCommands.EditLimitStrap() => Run(() => EditLimitStrap("Edit"));
        void IComponentWorkflowCommands.RemoveLimitStrap() => Run(() => EditLimitStrap("Remove"));
        void IComponentWorkflowCommands.SetToSelected() => Run(AddComponent);
        void IComponentWorkflowCommands.AssignWholeComponents() => Run(() => AddAssignment(true));
        void IComponentWorkflowCommands.AddToComponent() => Run(() => AssignGeometry(false, true));
        void IComponentWorkflowCommands.RemoveComponent() => RunRemoval(RemoveComponent, () => new[] { Selected?.Id });
        void IComponentWorkflowCommands.RemoveMountPoints() => RunRemoval(RemoveMountPoints, MountTargets);
        void IComponentWorkflowCommands.RemoveConnection() => RunRemoval(RemoveConnection, ConnectionTarget);
        void IComponentWorkflowCommands.RemoveSelected() => Run(() => RemoveGeometry(false));
        void IComponentWorkflowCommands.ClearBodies() => Run(() => RemoveGeometry(true));
        void IComponentWorkflowCommands.NewComponent() => Run(NewTaggedGroup);
        void IComponentWorkflowCommands.SaveVisualAssignment() => Run(ReplaceAppearance);
        void IComponentWorkflowCommands.PackageSavedAppearances() => Run(PackageAppearances);
        void IComponentWorkflowCommands.AlignAppearance() => Run(AlignAppearance);
        void IComponentWorkflowCommands.GenerateComponentPreview() => Run(Preview);
        void IComponentWorkflowCommands.EstimateFromCad() => Run(Suggest);
        void IComponentWorkflowCommands.RefreshTaggedCad() => Run(RefreshTaggedCad);
        void IComponentWorkflowCommands.BuildFinalDriveVariantFromCapture() => Run(BuildCapturedVariant, false);
        void IComponentWorkflowCommands.PublishVehicleCapture() => Run(PublishCurrentCapture);
        void IComponentWorkflowCommands.ChooseVehicleCalibration() => Run(ChooseVehicleCalibration);
        void IComponentWorkflowCommands.ClearCalibration() => Run(ClearVehicleCalibration);
        void IComponentWorkflowCommands.CheckArchiveSpawn() => Run(CheckArchiveSpawn, false);
        void IComponentWorkflowCommands.VerifyScenarios() => Run(() => RunPackageChecks(attachmentsOnly: false), false);
        void IComponentWorkflowCommands.VerifyPackage() => Run(VerifyAttachments, false);
    }

    internal sealed partial class ProjectWorkspace
    {
        void IProjectWorkspaceCommands.SeatCamera() => WithProjectGuard(EditSeatCamera);
        void IProjectWorkspaceCommands.ProjectLocateCompanion() => LocateProjectCompanion();
        void IProjectWorkspaceCommands.NewFromCad() => WithProjectGuard(NewProject);
        void IProjectWorkspaceCommands.OpenSavedProject() => WithProjectGuard(OpenProject);
        void IProjectWorkspaceCommands.OpenSourceProject() => OpenLinkedPair(true);
        void IProjectWorkspaceCommands.OpenCurrentCompanion() => OpenLinkedPair(false);
        void IProjectWorkspaceCommands.OpenSelectedCompanion() => OpenLinkedPair(false);
        void IProjectWorkspaceCommands.ResumeCurrentAssembly() => WithProjectGuard(() => { if (ResumeActive()) Navigate("Overview"); });
        void IProjectWorkspaceCommands.ResumeProject() => WithProjectGuard(() => { if (ResumeActive()) Navigate("Project"); });
    }

    internal sealed partial class TemplateImportPanel
    {
        void ITemplateImportPanelCommands.ResetToImportedTemplate() => ResetRequested?.Invoke();
        void ITemplateImportPanelCommands.StartFreshFromCad() => FreshRequested?.Invoke();
        void ITemplateImportPanelCommands.OpenSavedProjectFromTemplate() => OpenRequested?.Invoke();
        void ITemplateImportPanelCommands.ImportPhysicsTemplate() => ImportRequested?.Invoke();
        void ITemplateImportPanelCommands.ContinueTemplate() => ContinueRequested?.Invoke();
    }

    internal sealed partial class AssignmentInspectionPanel
    {
        void IAssignmentInspectionPanelCommands.ShowInSolidworks() => ShowCurrent();
    }

    internal sealed partial class CompanionAssemblyPanel
    {
        void ICompanionAssemblyPanelCommands.OpenCompanion() => OpenRequested?.Invoke();
        void ICompanionAssemblyPanelCommands.LocateCompanion() => LocateRequested?.Invoke();
    }

    internal sealed partial class WorkflowNextStep
    {
        void IWorkflowNextStepCommands.CompanionHandoff() => FollowRequested?.Invoke();
        void IWorkflowNextStepCommands.NextStep() => FollowRequested?.Invoke();
    }

    internal sealed partial class JointParametersPanel
    {
        void IJointParametersPanelCommands.SaveJointParameters() => Save();
    }

    internal sealed partial class JointWorkspacePanel
    {
        void IJointWorkspacePanelCommands.HighlightJoint() => HighlightSelectedEntry();
        private void HighlightSelectedEntry()
        {
            if (list.SelectedItem is Entry selected) HighlightRequested?.Invoke(selected.Id);
        }
        void IJointWorkspacePanelCommands.CaptureJointPoint() => WithRequest(CaptureRequested);
        void IJointWorkspacePanelCommands.ApproveJoint() => ApproveSelectedJoint();
        private void ApproveSelectedJoint()
        {
            if (SelectedJoint != null) ApproveRequested?.Invoke(SelectedJoint.Id);
        }
        void IJointWorkspacePanelCommands.BindHardpointJoint() => WithRequest(BindJointRequested);
        void IJointWorkspacePanelCommands.MirrorPoint() => WithRequest(MirrorRequested);
        void IJointWorkspacePanelCommands.RemovePointMirror() => WithRequest(RemoveMirrorRequested);
        void IJointWorkspacePanelCommands.MirrorLeftToRight() => MirrorSideRequested?.Invoke('L');
        void IJointWorkspacePanelCommands.MirrorRightToLeft() => MirrorSideRequested?.Invoke('R');
    }

    internal sealed partial class DrivelinePanel
    {
        void IDrivelinePanelCommands.ShowDrivelineCad() => RunEditor(ShowEndpointOwner);
        void IDrivelinePanelCommands.ClearDrivelineAxis() => RunEditor(ClearOptionalAxis);
        void IDrivelinePanelCommands.CaptureDriveInput() => RunEditor(CaptureInputCentre);
        void IDrivelinePanelCommands.CaptureDriveOutput() => RunEditor(CaptureOutputCentre);
        void IDrivelinePanelCommands.CaptureReactionAxis() => RunEditor(CaptureReactionPoint);
        void IDrivelinePanelCommands.CapturePortCentre() => RunEditor(CaptureSelectedCentre);
        void IDrivelinePanelCommands.CapturePortMidpoint() => RunEditor(CaptureSelectedMidpoint);
        void IDrivelinePanelCommands.CapturePortAxis() => RunEditor(CaptureSelectedAxis);
        void IDrivelinePanelCommands.MeasureDrivelineShaft() => RunEditor(BeginMeasurement);
        void IDrivelinePanelCommands.CaptureShaftAxis() => RunEditor(CaptureCylinder);
        void IDrivelinePanelCommands.CaptureShaftInputCap() => RunEditor(CaptureInputCap);
        void IDrivelinePanelCommands.CaptureShaftOutputCap() => RunEditor(CaptureOutputCap);
        void IDrivelinePanelCommands.SaveShaftMeasurement() => RunEditor(CommitMeasurement);
        void IDrivelinePanelCommands.CancelShaftMeasurement() => RunEditor(CancelMeasurement);
        void IDrivelinePanelCommands.BindPortJoint() => BindEndpoint();
        void IDrivelinePanelCommands.LoadDrivelineSample() => RunEditor(LoadSample);
        void IDrivelinePanelCommands.NewDrivelineGraph() => RunEditor(NewGraph);
        void IDrivelinePanelCommands.ImportDrivelineGraph() => RunEditor(ImportReviewed);
        void IDrivelinePanelCommands.FillSampleRatios() => RunEditor(FillRatios);
        void IDrivelinePanelCommands.AddLaunchClutch() => RunEditor(RepairClutch);
        void IDrivelinePanelCommands.UseWheelHalfshaft() => RunEditor(UseHalfshaft);
        void IDrivelinePanelCommands.SplitDrivelineSection() => RunEditor(SplitSelected);
        void IDrivelinePanelCommands.RemoveDrivelineSelection() => RemoveSelected();
        void IDrivelinePanelCommands.CheckDrivelineGraph() => RunEditor(RequestGraphCheck);
        void IDrivelinePanelCommands.ApplyDrivelineChanges() => RunEditor(Apply);
    }

    internal sealed partial class HullOptionsPanel
    {
        void IHullOptionsPanelCommands.ResetHullDefaults() => ResetHullSettings();
    }

    internal sealed partial class FrameAssignmentPanel
    {
        void IFrameAssignmentPanelCommands.UseSavedFrame() => UseSavedRequested?.Invoke();
    }

    internal sealed partial class SettingsPanel
    {
        void ISettingsPanelCommands.ApplySettings() => ApplyChanges();
    }

    internal sealed partial class FrameWorkflow
    {
        void IFrameWorkflowCommands.ChooseBuildDirectory() => Try(ChooseBuildDirectory);
        void IFrameWorkflowCommands.LoadFrameData() => Try(LoadFrameData);
        void IFrameWorkflowCommands.ShowSavedSelection() => Try(ShowSavedSelection);
        void IFrameWorkflowCommands.CaptureFrameSelection() => Try(CaptureSelection);
        void IFrameWorkflowCommands.RemoveFrameAssignment() => Try(RemoveFrameAssignment);
        void IFrameWorkflowCommands.MoveBodiesToTabs() => Try(() => MoveFrameBodies(true));
        void IFrameWorkflowCommands.MoveBodiesToFrame() => Try(() => MoveFrameBodies(false));
        void IFrameWorkflowCommands.AssignFrameMaterial() => SetMaterials();
        void IFrameWorkflowCommands.RefreshFrameMaterials() => Try(RefreshSavedFrame);
    }

    internal sealed partial class MaterialsPage
    {
        void IMaterialsPageCommands.AssignAuditRows() => ApplyRequested?.Invoke(SelectedRows());
        void IMaterialsPageCommands.AssignCadSelection() => ApplyCurrentSelectionRequested?.Invoke();
        void IMaterialsPageCommands.RefreshProjectMaterials() => RefreshRequested?.Invoke();
        void IMaterialsPageCommands.ShowMaterialBody() => SelectRequested?.Invoke(SelectedRows().Single());
        void IMaterialsPageCommands.SetSheetThickness() => OpenSheetThickness();
        void IMaterialsPageCommands.CoiloverMassMaterial() => ShowMassMenu();
    }

    internal sealed partial class CoiloverMaterialMenu
    {
        void ICoiloverMaterialMenuCommands.ResetCoiloverBodies() => Choose(null,false);
        void ICoiloverMaterialMenuCommands.ResetCoiloverGroups() => Choose(null,true);
        void ICoiloverMaterialMenuCommands.SteelCoiloverBodies() => Choose("steel",false);
        void ICoiloverMaterialMenuCommands.AluminumCoiloverBodies() => Choose("aluminum_6061",false);
    }

    internal sealed partial class ModManager
    {
        void IModManagerCommands.CreateIndependentCopy() => Guard(CreateIndependentCopy);
        void IModManagerCommands.CaptureViewport() => Guard(CaptureViewport);
        void IModManagerCommands.ChooseImage() => Guard(ChooseImage);
        void IModManagerCommands.UseHullImage() => Guard(UseHullImage);
        void IModManagerCommands.SaveModProfile() => Guard(SaveForFutureBuilds);
        void IModManagerCommands.ChooseBuild() => Guard(PickBuild);
        void IModManagerCommands.InstallSelectedBuild() => Run(Install);
        void IModManagerCommands.ApplySelectedBuild() => Run(Apply);
        void IModManagerCommands.FollowLatestPackage() => Guard(() => InspectDelivery(true));
        void IModManagerCommands.RefreshStatus() => Guard(RefreshStatus);
    }

    internal sealed partial class VehicleTestJobsForm
    {
        void IVehicleTestJobsFormCommands.SubmitPackage() => RunJob(Submit);
        void IVehicleTestJobsFormCommands.Status() => RunJob(() => Query("job.status"));
        void IVehicleTestJobsFormCommands.Results() => RunJob(() => Query("test.result"));
        void IVehicleTestJobsFormCommands.CancelJob() => RunJob(() => Query("job.cancel"));
    }

    // Only the generated partial can pair a route with a view. A dialog returns
    // OK to the existing workflow, which still validates and commits the edit.
    internal sealed partial class RegisteredButton : Button
    {
        private readonly Route route;
        private readonly ButtonHandbook.Entry primary, alternate;
        private readonly Action execute, navigate;
        private bool navigating;

        internal ButtonHandbook.Entry Help => navigating ? alternate : primary;
        // A menu item keeps the factory's reviewed identity and callback even
        // if the visible caption changes. Never resolve an operation by text.
        internal sealed class MenuCommand : ToolStripMenuItem
        {
            internal ButtonHandbook.Entry Help { get; }
            private readonly Action run;
            internal MenuCommand(RegisteredButton command)
            {
                if (command.execute == null || command.alternate != null) throw new InvalidOperationException();
                run = command.execute;
                Help = command.Help;
                Text = Help.label;
            }
            protected override void OnClick(EventArgs e) => run();
        }

        internal sealed class StripCommand : ToolStripButton
        {
            internal ButtonHandbook.Entry Help { get; }
            private readonly Action run;
            internal StripCommand(RegisteredButton command)
            {
                if (command.execute == null || command.alternate != null) throw new InvalidOperationException();
                run = command.execute;
                Help = command.Help;
                Name = command.Name;
                Text = Help.label;
            }
            protected override void OnClick(EventArgs e) => run();
        }

        internal StripCommand AsStripButton()
        {
            using (this) return new StripCommand(this);
        }

        internal MenuCommand AsMenuItem()
        {
            using (this) return new MenuCommand(this);
        }
        internal event Action IdentityChanged;

        internal void ShowContinuation(bool imported)
        {
            if (route != Route.ImportPhysicsTemplate) throw new InvalidOperationException();
            SelectAction(imported, null);
        }

        internal void ShowNextStep(bool openCompanion, string caption)
        {
            if (route != Route.CompanionHandoff) throw new InvalidOperationException();
            SelectAction(!openCompanion, caption);
        }

        private void SelectAction(bool navigation, string caption)
        {
            var changed = navigating != navigation;
            navigating = navigation;
            Text = caption ?? Help.label;
            if (changed) IdentityChanged?.Invoke();
        }

        protected override void OnClick(EventArgs e)
        {
            if (execute == null)
            {
                base.OnClick(e);
                return;
            }
            // Button.OnClick would also invoke arbitrary Click subscribers,
            // including those attached through a Button or Control reference.
            if (navigating) navigate();
            else execute();
        }
    }
}
