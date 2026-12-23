using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        [DataContract] private sealed class PatternSite
        {
            [DataMember] public string Id, ReleaseSet;
            [DataMember] public bool Keep;
        }

        [DataContract] private sealed class PanelPattern
        {
            [DataMember] public List<PatternSite> Sites = new List<PatternSite>();
            [DataMember] public bool Protected;
        }

        private async Task ReviewPanelPattern()
        {
            var selected = connections.SelectedItem as MountConnection;
            var ends = project.Anchors.ToDictionary(a => a.Id);
            var mounted = new HashSet<string>(project.Connections.Where(c => c.Template == "breakable_fastener")
                .Select(c => ends[c.AnchorB].ComponentId));
            var panels = project.Components.Where(c => AutoConnectPanel(c) && c.Representation != "visual_only" &&
                string.IsNullOrEmpty(c.FrameAttachment) && (c.FastenerPatternReviewed || mounted.Contains(c.Id))).ToArray();
            if (panels.Length == 0)
                throw new InvalidOperationException("Add a breakable fastener to a separately mounted panel first.");
            var panel = panels.FirstOrDefault(c => selected != null && ends[selected.AnchorB].ComponentId == c.Id)
                ?? panels.FirstOrDefault(c => c == Selected) ?? panels[0];
            if (panels.Length > 1)
            {
                using var picker = new Form { Text = "Choose a panel to review", Width = 420, Height = 130,
                    StartPosition = FormStartPosition.CenterParent };
                var names = new ComboBox { Dock = DockStyle.Top, DropDownStyle = ComboBoxStyle.DropDownList,
                    AccessibleName = "Panel to review" };
                names.Items.AddRange(panels.Select(c => c.Name).ToArray());
                names.SelectedIndex = Array.IndexOf(panels, panel);
                var next = new Button { Dock = DockStyle.Bottom, Text = "Review sites", DialogResult = DialogResult.OK };
                picker.Controls.Add(names); picker.Controls.Add(next); picker.AcceptButton = next;
                if (picker.ShowDialog(this) != DialogResult.OK) return;
                panel = panels[names.SelectedIndex];
            }
            var bolts = project.Connections.Where(c => c.Template == "breakable_fastener" &&
                ends[c.AnchorB].ComponentId == panel.Id).ToList();
            var review = new PanelPattern();
            var stamp = model.GetUpdateStamp();
            var configuration = selection.Configuration;
            var original = File.ReadAllBytes(project.FilePath);
            using (var markers = new FastenerPreviewMarkers(model))
            using (var dialog = new Form { Text = panel.Name + " — fastener pattern", Width = 850, Height = 480,
                StartPosition = FormStartPosition.CenterParent })
            {
                var grid = new DataGridView { Dock = DockStyle.Fill, AllowUserToAddRows = false,
                    AllowUserToDeleteRows = false, RowHeadersVisible = false, MultiSelect = false,
                    SelectionMode = DataGridViewSelectionMode.FullRowSelect, AccessibleName = "Saved panel sites" };
                grid.Columns.Add(new DataGridViewCheckBoxColumn { Name = "Keep", Width = 48 });
                grid.Columns.Add("Site", "Site");
                grid.Columns.Add("Source", "Site source");
                grid.Columns.Add("Point", "Vehicle X, Y, Z (mm)");
                grid.Columns.Add("ReleaseSet", "Release set");
                foreach (DataGridViewColumn column in grid.Columns)
                {
                    column.SortMode = DataGridViewColumnSortMode.NotSortable;
                    if (column.Name != "Keep") column.AutoSizeMode = DataGridViewAutoSizeColumnMode.Fill;
                    column.ReadOnly = column.Name != "Keep" && column.Name != "ReleaseSet";
                }
                foreach (var bolt in bolts)
                {
                    var point = ends[bolt.AnchorB].Position;
                    var source = bolt.GeneratedSource == "auto_connect" ?
                        (bolt.SupportPosition == null ? "Corner, no support hit" : "Corner, support hit") : "Authored";
                    var xyz = point?.Length == 3 ? string.Join(", ", point.Select(v => (1000*v).ToString("0.##"))) : "Unresolved";
                    grid.Rows[grid.Rows.Add(true, bolt.Name, source, xyz, bolt.ReleaseSet)].Tag = bolt;
                }
                var help = new Label { Dock = DockStyle.Top, Height = 42, Text =
                    "Uncheck a site to remove its fastener. A shared release set makes sites on this panel break together. Leave it empty for independent release." };
                void Preview()
                {
                    var current = grid.CurrentRow?.Tag as MountConnection;
                    var point = current == null ? null : ends[current.AnchorB].Position;
                    try
                    {
                        var points = point?.Length == 3 ? new[] { AxisMapping.ToCad(point, AxisMapping.Standard) } : Array.Empty<double[]>();
                        markers.Show(points, new bool[points.Length]);
                        if (markers.GraphicsError != null) help.Text = "CAD point preview unavailable. " + markers.GraphicsError;
                    }
                    catch (Exception error) { help.Text = "CAD point preview unavailable. " + error.Message; }
                }
                grid.SelectionChanged += (s,e) => Preview();
                dialog.Shown += (s,e) => Preview();
                var protect = new CheckBox { Text = "Keep this pattern when running Auto-connect", Checked = true, AutoSize = true };
                var save = new Button { Text = "Save pattern", AutoSize = true, DialogResult = DialogResult.OK };
                var buttons = new FlowLayoutPanel { Dock = DockStyle.Bottom, AutoSize = true };
                var close = new Button { Text = "Cancel", AutoSize = true, DialogResult = DialogResult.Cancel };
                buttons.Controls.AddRange(new Control[] { save, close, protect });
                dialog.Controls.Add(grid); dialog.Controls.Add(help); dialog.Controls.Add(buttons); dialog.CancelButton = close;
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                grid.EndEdit();
                review.Protected = protect.Checked;
                foreach (DataGridViewRow row in grid.Rows)
                    review.Sites.Add(new PatternSite { Id = ((MountConnection)row.Tag).Id,
                        Keep = (bool)row.Cells["Keep"].Value, ReleaseSet = Convert.ToString(row.Cells["ReleaseSet"].Value) ?? "" });
            }
            if (!(SynchronizationContext.Current is WindowsFormsSynchronizationContext))
                SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
            var output = NewFolder("panel-pattern") + ".json";
            var snapshot = output + ".input.json";
            var choices = output + ".choices.json";
            JsonFile.Write(snapshot, project);
            JsonFile.Write(choices, review);
            var args = "review-fastener-pattern --project " + OwnedWorker.Quote(snapshot) + " --component " +
                OwnedWorker.Quote(panel.Id) + " --pattern " + OwnedWorker.Quote(choices) + " --output " + OwnedWorker.Quote(output);
            await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable, Worker, args,
                new Progress<string>(Report), cancel.Token, null, settings.FrameOutput);
            selection.ValidateDocument();
            if (stamp != model.GetUpdateStamp() || configuration != selection.Configuration ||
                !original.SequenceEqual(File.ReadAllBytes(project.FilePath)))
                throw new InvalidOperationException("The CAD or saved project changed. Review the panel again.");
            var updated = JsonFile.Read<VehicleProject>(output);
            var previous = project.Connections;
            var wasReviewed = panel.FastenerPatternReviewed;
            project.Connections = updated.Connections;
            panel.FastenerPatternReviewed = review.Protected;
            try { Save(); }
            catch { project.Connections = previous; panel.FastenerPatternReviewed = wasReviewed; throw; }
            RefreshLists();
            status.Text = panel.Name + " — saved " + review.Sites.Count(s => s.Keep) + " of " + bolts.Count + " breakable sites.";
        }
    }
}
