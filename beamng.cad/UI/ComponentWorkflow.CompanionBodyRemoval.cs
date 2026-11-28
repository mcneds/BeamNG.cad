using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
using Environment = System.Environment;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private readonly HashSet<string> copiedBodyRemovalGroups = new HashSet<string>();

        private bool TrySourceBodyRemoval(ComponentDefinition component, out string path, out AssociationAssembly.Receipt receipt,
            out AssociationAssembly.Receipt recoveringFrom)
        {
            path = CompanionAssemblyLink.Find(project);
            receipt = path == null ? null : CompanionAssemblyLink.ReadIdentity(path);
            recoveringFrom = null;
            if (receipt == null || ComponentAssignments.SameDocument(project.FilePath, receipt.SourceProject)) return false;
            if (!ComponentAssignments.SameDocument(project.FilePath, receipt.Project))
            {
                if (!ComponentAssignments.SameDocument(project.SourceDocument, receipt.PreviousAssembly))
                    throw new InvalidOperationException("Use Open companion to switch to the current working copy.");
                recoveringFrom = receipt;
                var previousPath = Path.Combine(Path.GetDirectoryName(receipt.Assembly), "previous-working-assembly.json");
                receipt = CompanionAssemblyLink.Read(previousPath);
                if (!ComponentAssignments.SameDocument(project.FilePath, receipt.Project))
                    throw new InvalidOperationException("The previous working copy is linked to a different project.");
            }
            var group = receipt.Groups.SingleOrDefault(g => g.Id == component.Id);
            if (AssociationAssembly.KeepsReplacement(group)) return false;
            return receipt.SourceComponents?.Any(c => c.Id == component.Id) ?? (group != null);
        }

        private void RemoveCopiedBodies(ComponentDefinition component, string receiptPath, AssociationAssembly.Receipt receipt,
            AssociationAssembly.Receipt recoveringFrom)
        {
            if (receipt.SourceComponents == null)
                throw new InvalidOperationException("Use Update companion assembly to establish source tracking before removing copied bodies.");
            var receiptBytes = File.ReadAllBytes(receiptPath);
            var working = new AssociationAssembly(app, model);
            var sourceKeys = working.SourceBodyKeysForRemoval(project, receipt, component);
            if (recoveringFrom != null && !new HashSet<string>(sourceKeys).SetEquals(
                AssociationAssembly.RecoveryRemovalKeys(receipt, recoveringFrom, component.Id)))
                throw new InvalidOperationException("Select the bodies omitted by the last companion update to recover them in this working copy.");
            AssociationAssembly.RequireSavedCompanion(model);
            var sourceBytes = File.ReadAllBytes(receipt.SourceProject);
            var workingBytes = File.ReadAllBytes(project.FilePath);
            var sourceProject = VehicleProject.Load(receipt.SourceProject);
            if (!ComponentAssignments.SameDocument(sourceProject.SourceDocument, receipt.SourceDocument))
                throw new InvalidOperationException("The linked source project points to a different assembly. Repair the companion link before removing bodies.");
            var nextWorking = VehicleProject.Load(project.FilePath);
            try
            {
                var sourceModel = OpenCadAssembly(sourceProject.SourceDocument, rebuildOnActivation: false);
                new AssociationAssembly(app, sourceModel).StageSourceBodyRemoval(sourceProject, receipt, component.Id, sourceKeys, recoveringFrom != null);
            }
            finally { ActivateRemovalDocument(model); }
            working.StageWorkingBodyRemoval(nextWorking, receipt, component.Id, sourceKeys);

            if (!ConfirmBodyRemoval(component.Name, sourceKeys.Length, recoveringFrom != null))
            {
                status.Text = "Body removal canceled.";
                return;
            }

            cancel.Token.ThrowIfCancellationRequested();
            selection.ValidateDocument();
            AssociationAssembly.RequireSavedCompanion(model);
            if (!receiptBytes.SequenceEqual(File.ReadAllBytes(receiptPath)) ||
                !sourceBytes.SequenceEqual(File.ReadAllBytes(receipt.SourceProject)) ||
                !workingBytes.SequenceEqual(File.ReadAllBytes(project.FilePath)))
                throw new InvalidOperationException("The source project or companion revision changed during review. Reopen the latest companion and review the removal again.");

            status.Text = "Saving the focused edit to " + component.Name + ".";
            var backup = working.CommitFocusedBodyEdit(nextWorking, sourceProject, receipt, receiptPath,
                component.Id, sourceKeys, recoveringFrom != null);
            InvalidateHullPreview(component);
            ShowCompanion(new AssociationAssembly.Result { Document = model, Project = nextWorking, ReceiptPath = receiptPath },
                "Removed " + BodyCount(sourceKeys.Length) + " from " + component.Name +
                ". The working copy keeps its native references. Recovery backup at " + backup + ".");
        }

        private void ActivateRemovalDocument(ModelDoc2 document)
        {
            int error = 0;
            var active = app.ActivateDoc3(document.GetTitle(), false, (int)swRebuildOnActivation_e.swDontRebuildActiveDoc, ref error);
            if (active == null || app.IsSame(active, document) != (int)swObjectEquality.swObjectSame)
                throw new InvalidOperationException("Could not activate the assembly for this removal (" + error + ").");
        }

        private bool ConfirmBodyRemoval(string group, int count, bool recovery)
        {
            using (var dialog = new Form
            {
                Name = "ConfirmCompanionBodyRemoval", Text = recovery ? "Recover the previous working copy" : "Remove bodies from the working copy",
                StartPosition = FormStartPosition.CenterParent, ShowInTaskbar = false,
                ClientSize = new Size(500, 250), MinimumSize = new Size(400, 220)
            })
            {
                var summary = new TextBox
                {
                    Name = "CompanionBodyRemovalSummary", AccessibleName = "Body removal details",
                    Dock = DockStyle.Fill, Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical,
                    Text = (recovery
                            ? "Recover the previous working copy by applying the saved removal of "
                            : "Remove ") + BodyCount(count) + " from " + group + " in the source and working assignments." +
                        Environment.NewLine + Environment.NewLine +
                        "The selected bodies are hidden in the working copy so sketches and mates can still reference them." +
                        Environment.NewLine + Environment.NewLine + "Use Update companion assembly for other pending source edits."
                };
                var buttons = new FlowLayoutPanel
                {
                    Dock = DockStyle.Bottom, AutoSize = true, FlowDirection = FlowDirection.RightToLeft, Padding = new Padding(6)
                };
                var close = new Button { Text = "Cancel", DialogResult = DialogResult.Cancel, AutoSize = true };
                var apply = new Button { Text = recovery ? "Recover and hide" : "Remove and hide", DialogResult = DialogResult.OK, AutoSize = true };
                buttons.Controls.Add(close);
                buttons.Controls.Add(apply);
                dialog.Controls.Add(summary);
                dialog.Controls.Add(buttons);
                dialog.AcceptButton = apply;
                dialog.CancelButton = close;
                dialog.ActiveControl = close;
                var dispatcher = SynchronizationContext.Current;
                try { return dialog.ShowDialog(this) == DialogResult.OK; }
                finally { SynchronizationContext.SetSynchronizationContext(dispatcher); }
            }
        }

        private static string BodyCount(int count) => count + (count == 1 ? " body" : " bodies");

        private Task<AssociationAssembly.Result> SyncWorkingAssembly(VehicleProject sourceProject, ModelDoc2 sourceModel,
            string path, bool refreshGeometry) =>
            new AssociationAssembly(app, sourceModel).Update(sourceProject, path, refreshGeometry, (value, message) =>
            {
                progress.Style = ProgressBarStyle.Continuous;
                progress.Value = value;
                status.Text = message;
            }, cancel.Token);

        private static string CompanionUpdateMessage(AssociationAssembly.Result result, AssociationAssembly.Receipt previous) =>
            ComponentAssignments.SameDocument(result.Project.SourceDocument, previous.Assembly)
                ? "Companion already up to date."
                : "Companion updated. Review mounting references marked needs_repair before rebuilding. See the receipt at " + result.ReceiptPath;
    }
}
