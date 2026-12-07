using System;
using System.Collections.Generic;
using System.Drawing;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;
using Environment = System.Environment;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private readonly HashSet<string> copiedBodyRemovalGroups = new HashSet<string>();

        private void RemoveCopiedBodies(ComponentDefinition component, string receiptPath)
        {
            selection.ValidateDocument();
            var edit = CompanionBodyExclusion.Begin(app, project.FilePath, FramePipeline.ModPackage.Hash(project.FilePath),
                selection.Document, selection.Configuration, component.Id, cancel.Token);
            int count = edit.SelectedSourceBodyIds.Length;
            if (!ConfirmBodyRemoval(component.Name, count, edit.IsRecovery))
            {
                status.Text = "Body removal canceled.";
                return;
            }
            var result = edit.Commit();
            log.AppendText(new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(result) + Environment.NewLine);
            InvalidateHullPreview(component);
            ShowCompanion(new AssociationAssembly.Result { Document = model, Project = VehicleProject.Load(project.FilePath), ReceiptPath = receiptPath },
                "Removed " + BodyCount(count) + " from " + component.Name +
                ". The working copy keeps its native references. Recovery backup at " + result.BackupDirectory + ".");
        }

        private bool ConfirmBodyRemoval(string group, int count, bool recovery)
        {
            using (var dialog = new HandbookForm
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
