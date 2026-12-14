using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ProjectWorkspace
    {
        private MaterialsPage materials;
        private CancellationTokenSource materialTask;
        private bool materialPickerOpen;
        private int? materialsStamp;
        private ModelDoc2 materialsModel;
        private VehicleProject materialAuditProject;
        private IReadOnlyList<MaterialAuditRow> materialAuditRows;
        internal MassEditReceipt LastMassEdit { get; private set; }
        private string materialTaskMessage = "";
        private string materialTaskLog = "";

        private void ShowMaterials()
        {
            if (materials == null)
            {
                materials = new MaterialsPage();
                materials.RefreshRequested += RefreshMaterialAudit;
                materials.ApplyRequested += rows => RunMaterialTask("Inspecting selected material targets…",
                    token => ApplyProjectMaterials(rows, token));
                materials.ApplyCurrentSelectionRequested += () => RunMaterialTask("Inspecting the SolidWorks selection…",
                    token => ApplyProjectMaterials(null, token));
                materials.SelectRequested += ShowMaterialBody;
                materials.CoiloverMassRequested += SaveCoiloverMassMaterials;
                materials.ApplyPropertiesRequested = SaveMaterialProperties;
                materials.SheetThicknessRequested = SaveSheetThickness;
                materials.ReviewVisualMassRequested += id => RunMaterialTask("Reviewing visual mass…",
                    token => ReviewMaterialVisualMass(id, token));
            }
            materials.ShowMaterialAudit();
            materials.SetPhysicalContext(cadContextProblem == null);
            materials.SetPhysicalProject(VehicleProject.Load(session.Project.FilePath));
            content.Controls.Add(materials);
            RunMaterialTask("Reading SolidWorks materials…", ReadProjectMaterials);
        }

        private void OpenMaterials(string groupId, bool issuesOnly)
        {
            if (!Navigate("Materials")) return;
            materials.FocusScope(groupId);
            if (issuesOnly) materials.FocusIssues();
        }

        private void ClearMaterials()
        {
            materials?.Dispose();
            materials = null;
            materialsStamp = null;
            materialsModel = null;
            materialAuditProject = null;
            materialAuditRows = null;
            LastMaterialAudit = null;
            LastMaterialSelection = null;
            LastMassEdit = null;
            materialTaskMessage = materialTaskLog = "";
        }

        private void MarkMaterialsStale(string message)
        {
            materialsStamp = null;
            LastMaterialAudit = null;
            LastMaterialSelection = null;
            materials?.SetStale(message);
        }

        private void UpdateMaterialsContext()
        {
            if (stage != "Materials" || materialTask != null) return;
            materials?.SetPhysicalContext(cadContextProblem == null);
            if (!materialsStamp.HasValue) return;
            if (cadContextProblem != null || !ReferenceEquals(materialsModel, session.Model) ||
                materialsStamp.Value != session.Model.GetUpdateStamp())
                MarkMaterialsStale(cadContextProblem ?? "CAD changed. Refresh to check SolidWorks materials.");
        }

        private (ModelDoc2 Model, VehicleProject Project, FrameAssignment Frame) MaterialContext()
        {
            var problem = session.ContextProblem(app);
            if (problem != null) throw new InvalidOperationException(problem);
            var project = VehicleProject.Load(session.Project.FilePath);
            var assignment = PreparationFile.Load(project.SourceDocument).Frame(session.Configuration);
            return (session.Model, project, assignment);
        }

        private async void RunMaterialTask(string message, Func<CancellationToken, Task> work)
        {
            if (IsBusy || materials == null) return;
            var previousContext = SynchronizationContext.Current;
            materialTask = new CancellationTokenSource();
            materialTaskMessage = message;
            materialTaskLog = "";
            materials.SetBusy(true);
            materials.SetFeedback("");
            UpdateTaskFooter();
            try
            {
                if (!(previousContext is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                await work(materialTask.Token);
            }
            catch (OperationCanceledException)
            {
                materials?.SetFeedback("Material task stopped.");
            }
            catch (Exception error)
            {
                materials?.SetFeedback(error.Message, true);
                AppendMaterialLog(error.ToString());
            }
            finally
            {
                materialTask.Dispose();
                materialTask = null;
                materialTaskMessage = "";
                materials?.SetBusy(false);
                SynchronizationContext.SetSynchronizationContext(previousContext);
                if (!disposingWorkspace) UpdateTaskFooter();
            }
        }

        internal CadMaterialInspection LastMaterialAudit { get; private set; }
        internal CadMaterialSelection LastMaterialSelection { get; private set; }

        private void RefreshMaterialAudit() => RunMaterialTask("Reading SolidWorks materials...", ReadProjectMaterials);

        private async Task ReadProjectMaterials(CancellationToken token)
        {
            MarkMaterialsStale("Checking material assignments in SolidWorks…");
            try
            {
                var problem = session.ContextProblem(app);
                if (problem != null) throw new InvalidOperationException(problem);
                var model = session.Model;
                var project = VehicleProject.Load(session.Project.FilePath);
                var receipt = await CadMaterialAudit.ReadAsync(app, project.FilePath, session.Project.Identity.Id,
                    project.OpenedRevision, session.Project.SourceDocument, session.Configuration, model.GetUpdateStamp(), token);
                if (materials == null) return;
                materials.SetPhysicalProject(receipt.Context.Project);
                materials.ShowRows(receipt.Findings);
                materialAuditProject = receipt.Context.Project;
                materialAuditRows = receipt.Findings;
                materialsModel = model;
                materialsStamp = receipt.UpdateStamp;
                LastMaterialAudit = receipt;
            }
            catch
            {
                MarkMaterialsStale("Refresh materials to check the current CAD.");
                throw;
            }
        }

        private bool SaveMaterialProperties(ComponentPhysicalPropertiesEditor editor, string id)
        {
            if (IsBusy) return false;
            try
            {
                var context = MaterialContext();
                var group = RequireMaterialGroup(context.Project, id);
                editor.WriteTo(group);
                context.Project.Save();
                materials.PhysicalPropertiesSaved(context.Project, refreshAudit: true);
                MarkMaterialsStale("Physical properties changed. Refresh materials to check the current inputs.");
                components?.InvalidatePhysicalProperties(group);
                if (group.WeldedToFrame) frame?.OnWeldedPhysicalPropertiesChanged();
                session.Refresh();
                return true;
            }
            catch (Exception error)
            {
                materials.SetFeedback(error.Message, true);
                return false;
            }
        }

        private string RequireMaterialAudit(IReadOnlyList<MaterialAuditRow> rows)
        {
            var problem = session.ContextProblem(app);
            if (problem != null) throw new InvalidOperationException(problem);
            if (!ReferenceEquals(materialsModel, session.Model) || materialsStamp != session.Model.GetUpdateStamp() ||
                materialAuditProject == null || materialAuditRows == null || rows.Count == 0 ||
                !ComponentAssignments.SameDocument(materialAuditProject.FilePath, session.Project.FilePath) ||
                session.Project.Identity.Id != materialAuditProject.Identity.Id ||
                rows.Any(row => row.ProjectId != materialAuditProject.Identity.Id || !materialAuditRows.Contains(row) ||
                    !ComponentAssignments.SameDocument(row.Document, session.Project.SourceDocument) ||
                    row.AssemblyConfiguration != session.Configuration))
                throw new InvalidOperationException("stale_audit: refresh materials and select the bodies again.");
            return BitConverter.ToString(materialAuditProject.OpenedSha256()).Replace("-", "").ToLowerInvariant();
        }

        private void ShowMassChange(MassEditReceipt result)
        {
            LastMassEdit = result;
            var project = result.SavedProject;
            materials.PhysicalPropertiesSaved(project, refreshAudit:true);
            MarkMaterialsStale("Project mass inputs changed. Refresh materials.");
            var groups = result.Changes.Select(change => change.GroupId).Distinct()
                .Select(id => RequireMaterialGroup(project, id)).ToArray();
            foreach (var group in groups) components?.InvalidatePhysicalProperties(group);
            if (groups.Any(group => group.WeldedToFrame)) frame?.OnWeldedPhysicalPropertiesChanged();
            session.Refresh();
            if(result.CleanupPending.Length!=0)
            {
                var message="Mass inputs saved. Inspect retained files before refreshing: "+string.Join(", ",result.CleanupPending);
                AppendMaterialLog(message);
                materials.SetFeedback(message,true);
            }
        }

        private void SaveCoiloverMassMaterials(IReadOnlyList<MaterialAuditRow> rows,string material,bool resetGroup)
        {
            LastMassEdit=null;
            if(IsBusy || rows.Count==0 || !materials.ResolvePropertiesDraft())return;
            try
            {
                var pin = RequireMaterialAudit(rows);
                var targets = rows.GroupBy(row => row.GroupId).ToDictionary(group => group.Key,
                    group => group.Select(row => row.BodyId).Distinct().ToArray());
                ShowMassChange(ProjectMassEdit.SetCoiloverMaterial(materialAuditProject.FilePath,
                    materialAuditProject.Identity.Id, pin, targets, resetGroup ? "groups" : "bodies", material));
                if(LastMassEdit.CleanupPending.Length==0)
                    RunMaterialTask("Reading coilover mass materials…",ReadProjectMaterials);
            }
            catch(Exception error){materials.SetFeedback(error.Message,true);}
        }

        private bool SaveSheetThickness(IReadOnlyList<MaterialAuditRow> rows,double thickness)
        {
            LastMassEdit=null;
            if(IsBusy)return false;
            try
            {
                var pin = RequireMaterialAudit(rows);
                if (rows.Any(row => !row.IsSurface))
                    throw new InvalidOperationException("Select sheet bodies before applying thickness.");
                var ids = rows.Select(row => row.GroupId).Distinct().ToArray();
                ShowMassChange(ProjectMassEdit.SetSheetThickness(materialAuditProject.FilePath,
                    materialAuditProject.Identity.Id, pin, ids, thickness));
                return true;
            }
            catch(Exception error){materials.SetFeedback(error.Message,true);return false;}
        }

        private async Task ReviewMaterialVisualMass(string id, CancellationToken token)
        {
            var context = MaterialContext();
            var project = context.Project;
            var group = RequireMaterialGroup(project, id);
            var saved = File.ReadAllBytes(project.FilePath);
            await ComponentWorkflow.ReviewVisualMassAsync(app, context.Model, project, group, preferences.Reload(),
                token, new Progress<string>(AppendMaterialLog));
            token.ThrowIfCancellationRequested();
            var current = MaterialContext();
            if (!ReferenceEquals(current.Model, context.Model) || !saved.SequenceEqual(File.ReadAllBytes(project.FilePath)))
                throw new InvalidOperationException("The assembly or project changed during review. Review the visual mass again.");
            project.Save();
            materials.PhysicalPropertiesSaved(project, refreshAudit: false);
            components?.InvalidatePhysicalProperties(group);
            session.Refresh();
            await ReadProjectMaterials(token);
            materials.SetFeedback(group.Name + ": visual only, mass excluded.");
        }

        private static ComponentDefinition RequireMaterialGroup(VehicleProject project, string id)
        {
            return project.Components.FirstOrDefault(group => group.Id == id)
                ?? throw new InvalidOperationException("This group no longer exists. Refresh materials to update the group list.");
        }

        private void ShowMaterialBody(MaterialAuditRow row)
        {
            try
            {
                LastMaterialSelection = null;
                RequireMaterialAudit(new[] { row });
                var audit = LastMaterialAudit;
                var target = audit?.Bodies.SingleOrDefault(body => ReferenceEquals(body.Row, row));
                LastMaterialSelection = CadMaterialAudit.Show(app, audit, target, CancellationToken.None);
            }
            catch (Exception error) { materials.SetFeedback(error.Message, true); }
        }

        private async Task ApplyProjectMaterials(IReadOnlyList<MaterialAuditRow> rows, CancellationToken token)
        {
            var context = MaterialContext();
            EnsureComponents();
            components.ReloadProject();
            var targets = ResolveMaterialTargets(context, rows);
            var selection = new FrameSelection(app, context.Model, true);
            var reviewedIds = new HashSet<string>(targets.Select(pair => selection.BodyId(pair.Item1, pair.Item2)), StringComparer.Ordinal);
            using var reviewed = new BulkMaterialAssignment(app, context.Model, targets, allowSurfaces: true);
            var stamp = context.Model.GetUpdateStamp();
            var scope = reviewed.HasPartTargets
                ? reviewed.ScopePreview.Split(new[] { "\r\n", "\n" }, StringSplitOptions.RemoveEmptyEntries).ToList()
                : null;
            if (scope != null)
            {
                if (rows?.Any(row => row.NeedsThickness) == true)
                    scope.Insert(0, "Some selected sheets also need a thickness. Set their thickness after assigning the material.");
                else if (rows == null)
                    scope.Insert(0, "Set sheet thickness separately for surfaces that contribute CAD mass.");
            }
            NativeMaterialChoice choice;
            materialPickerOpen = true;
            UpdateTaskFooter();
            try { choice = MaterialPicker.Pick(FindForm(), app, reviewed.Count, AppendMaterialLog, scope); }
            finally { materialPickerOpen = false; UpdateTaskFooter(); }
            token.ThrowIfCancellationRequested();
            if (choice == null)
            {
                materials.SetFeedback("Material assignment cancelled.");
                return;
            }

            var current = MaterialContext();
            if (!ReferenceEquals(current.Model, context.Model) || context.Model.GetUpdateStamp() != stamp)
                throw new InvalidOperationException("CAD changed while choosing a material. Refresh and choose the targets again.");
            var currentTargets = ResolveMaterialTargets(current, rows);
            var selected = currentTargets.Select(pair => (Id: selection.BodyId(pair.Item1, pair.Item2),
                Key: FrameSelection.MaterialBodyKey(pair.Item1, pair.Item2))).ToArray();
            if (!reviewedIds.SetEquals(selected.Select(target => target.Id)))
                throw new InvalidOperationException("The selected CAD bodies changed. Choose the material again for the current selection.");

            BulkMaterialResult result;
            using (var assignment = new BulkMaterialAssignment(app, current.Model, currentTargets, allowSurfaces: true))
            {
                reviewed.RequireSameScope(assignment);
                stamp = context.Model.GetUpdateStamp();
                assignment.Status = SetMaterialTaskMessage;
                var units = assignment.HasPartTargets ? "targets" : "bodies";
                result = await assignment.ApplyAsync(choice, (done, count, label) =>
                    SetMaterialTaskMessage("Checking " + choice.Name + " (" + done + " / " + count + " " + units + ")…"), token);
            }
            AppendMaterialLog(choice.Name + ": " + result.Summary);
            foreach (var line in result.Diagnostics) AppendMaterialLog(line);
            foreach (var label in result.Remaining) AppendMaterialLog("Not confirmed: " + label);
            try
            {
                if (result.MayHaveWritten)
                {
                    var ids = new HashSet<string>(selected.Where(target => result.AffectedKeys.Contains(target.Key))
                        .Select(target => target.Id), StringComparer.Ordinal);
                    components.InvalidateProjectMaterialInputs(ids, result.AffectedKeys, stamp);
                }
            }
            finally
            {
                if (result.MayHaveWritten || result.AlreadyAssigned.Count > 0)
                {
                    SetMaterialTaskMessage("Reading the updated SolidWorks assignments…");
                    await ReadProjectMaterials(CancellationToken.None);
                }
            }
            materials.SetFeedback(result.Summary + (result.MayHaveWritten ? " Use SolidWorks Save All to save the affected parts, then Refresh." : ""),
                result.Error != null || result.Warnings.Count > 0);
        }

        private List<Tuple<Component2, Body2>> ResolveMaterialTargets(
            (ModelDoc2 Model, VehicleProject Project, FrameAssignment Frame) context, IReadOnlyList<MaterialAuditRow> rows)
        {
            if (rows != null)
                return ProjectMaterialAudit.ResolveTargets(app, context.Model, context.Frame, context.Project, rows);
            var selection = new FrameSelection(app, context.Model, true);
            return selection.SnapshotBodies(selection.Capture());
        }

        private void SetMaterialTaskMessage(string message)
        {
            materialTaskMessage = message;
            task.Text = message;
        }

        private void AppendMaterialLog(string message) => materialTaskLog += message + System.Environment.NewLine;
    }
}
