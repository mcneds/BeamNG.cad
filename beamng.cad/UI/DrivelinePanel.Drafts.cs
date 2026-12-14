using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class DrivelinePanel
    {
        internal DrivelineDraftReceipt LastDraftReceipt { get; private set; }

        private void RequireProject()
        {
            if (project == null || DraftProjectSha256 == null)
                throw new InvalidOperationException("Open a saved vehicle project first.");
        }

        private void StartDraft(string action, string json = null)
        {
            RequireProject();
            DrivelineDraftReceipt Prepare() => DrivelineDraft.Prepare(project.FilePath,
                project.Identity.Id, DraftProjectSha256, action, json,
                action == "sample" ? project.JointWorkspace.Parameters : null);

            // Validate the replacement before offering to discard unsaved work.
            var receipt = Prepare();
            if (HasChanges)
            {
                if (!ResolveChanges()) return;
                receipt = Prepare();
            }
            Adopt(DrivelineEdit.Decode(receipt.GraphJson));
            LastDraftReceipt = receipt;
        }

        private void ImportReviewed()
        {
            RequireProject();
            using var picker = new OpenFileDialog { Filter = "Graph or reviewed definition (*.json)|*.json" };
            if (picker.ShowDialog(this) == DialogResult.OK) StartDraft("import", File.ReadAllText(picker.FileName));
        }

        private void LoadSample() => StartDraft("sample");
        private void NewGraph() => StartDraft("empty");
        private void FillRatios() => Stage("ratios", parameters: project.JointWorkspace.Parameters);

        private void Stage(string action, string key = null, string type = null, string owner = null,
            PointF? location = null, string name = null, IReadOnlyDictionary<string,string> ports = null,
            IReadOnlyDictionary<string,double> parameters = null)
        {
            RequireProject();
            var input = draft ?? new Driveline { Version = Driveline.FixedAxisVersion };
            var receipt = DrivelineDraft.Edit(project.FilePath, project.Identity.Id, DraftProjectSha256,
                DrivelineEdit.Encode(input), action, RecordKind(key), key == null ? null : DrivelineViewKey.Raw(key),
                type, owner, name, ports, parameters);
            var next = DrivelineEdit.Decode(receipt.GraphJson);
            var selection = receipt.SelectionId == null ? null :
                DrivelineViewKey.For(next, receipt.SelectionKind, receipt.SelectionId);
            if (selection != null && location.HasValue)
            {
                positions[selection] = location.Value;
                layoutDirty = true;
            }
            draft = next;
            LastDraftReceipt = receipt;
            graphDirty = true;
            if (action != "ratios") selectedId = selection;
            if (selection != null) inspectorToggle.Checked = true;
            RefreshView();
        }

        private void UseHalfshaft() => Stage("halfshaft", selectedId);
        private void SplitSelected() => SplitEdge(selectedId);

        private void SplitEdge(string key)
        {
            var edge = draft.Shafts.Single(s => s.Id == DrivelineViewKey.Raw(key));
            var a = canvas.PositionOf(RecordKey("endpoint", edge.A));
            var b = canvas.PositionOf(RecordKey("endpoint", edge.B));
            Stage("split", key, location: new PointF((a.X+b.X)/2, (a.Y+b.Y)/2));
        }

        private void RemoveSelected()
        {
            if (selectedId != null) RunEditor(() => Stage("remove", selectedId));
        }

        private void RepairClutch()
        {
            var preview = DrivelineEditing.LaunchClutchPreview(draft, DrivelineViewKey.Raw(selectedId), project);
            if (preview == null) throw new InvalidOperationException("Select an engine that needs a launch clutch.");
            if (MessageBox.Show(this, preview, "Add launch clutch", MessageBoxButtons.OKCancel,
                MessageBoxIcon.Question) == DialogResult.OK) Stage("clutch", selectedId);
        }
    }
}
