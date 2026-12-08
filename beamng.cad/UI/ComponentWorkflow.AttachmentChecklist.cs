using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private AttachmentChecklist attachmentChecklist;

        private void ShowAttachmentChecklist()
        {
            if (!TryAttachmentConfiguration(out var configuration))
            {
                attachmentChecklist?.Close();
                status.Text = "Activate the project assembly and its saved configuration to edit frame attachments.";
                return;
            }
            if (attachmentChecklist != null && !AttachmentContextMatches(attachmentChecklist, configuration))
                attachmentChecklist.Close();
            if (attachmentChecklist == null)
            {
                var window = new AttachmentChecklist(project.FilePath, configuration);
                var contextTimer = new Timer { Interval = 250 };
                window.SaveRequested += choices => SaveAttachmentModes(window, choices);
                window.WeldsRequested += id => OpenAttachmentWelds(window, id);
                window.Disposed += (s, e) =>
                {
                    contextTimer.Dispose();
                    if (ReferenceEquals(attachmentChecklist, window)) attachmentChecklist = null;
                };
                contextTimer.Tick += (s, e) =>
                {
                    if (!TryAttachmentConfiguration(out var active) || !AttachmentContextMatches(window, active))
                        window.Close();
                    else window.SetBusy(IsBusy);
                };
                attachmentChecklist = window;
                window.Show(this);
                contextTimer.Start();
                var child = FindFastenerPoint((connections.SelectedItem as MountConnection)?.AnchorB);
                RefreshAttachmentChecklist(child?.ComponentId);
            }
            else RefreshAttachmentChecklist();
            if (attachmentChecklist == null) return;
            if (!attachmentChecklist.Visible) attachmentChecklist.Show(this);
            if (attachmentChecklist.WindowState == FormWindowState.Minimized) attachmentChecklist.WindowState = FormWindowState.Normal;
            attachmentChecklist.Activate();
        }

        private void OpenAttachmentWelds(AttachmentChecklist window, string componentId)
        {
            if (IsBusy || !ReferenceEquals(window, attachmentChecklist) || !ResolveDraft() || window.IsDisposed) return;
            var component = project.Components.FirstOrDefault(c => c.Id == componentId);
            if (component == null) return;
            ShowStage("Joints");
            jointsPanel.ShowWelds();
            if (dockedNavigation) NavigationRequested?.Invoke("Joints");
            if (weldPage?.Visible == true) RefreshWeldEditor(componentId);
            else if (dockedNavigation) BeginInvoke(new Action(() => RefreshWeldEditor(componentId)));
            window.Hide();
        }

        private bool TryAttachmentConfiguration(out string configuration)
        {
            configuration = null;
            try
            {
                selection.ValidateDocument();
                configuration = model.ConfigurationManager?.ActiveConfiguration?.Name;
                return !string.IsNullOrWhiteSpace(configuration) && configuration != "??Config??";
            }
            catch (Exception error) when (error is COMException || error is InvalidOperationException) { return false; }
        }

        private bool AttachmentContextMatches(AttachmentChecklist window, string configuration) =>
            string.Equals(window.ProjectPath, project.FilePath, StringComparison.OrdinalIgnoreCase) && window.Configuration == configuration;

        private void RefreshAttachmentChecklist(string initialId = null)
        {
            var window = attachmentChecklist;
            if (window == null || window.IsDisposed) return;
            if (!TryAttachmentConfiguration(out var configuration) || !AttachmentContextMatches(window, configuration))
            {
                window.Close();
                return;
            }
            window.Configure(AttachmentRows(project, configuration, out var missingChild), missingChild, initialId);
            window.SetBusy(IsBusy);
        }

        private void SaveAttachmentModes(AttachmentChecklist window, IReadOnlyDictionary<string,string> choices)
        {
            if (IsBusy)
            {
                window.SetBusy(true);
                return;
            }
            var savedCount = 0;
            try
            {
                if (window.IsDisposed || !ReferenceEquals(window, attachmentChecklist)) return;
                if (!TryAttachmentConfiguration(out var configuration) || !AttachmentContextMatches(window, configuration))
                {
                    window.Close();
                    status.Text = "The CAD context changed. Open Frame attachments again.";
                    return;
                }
                if (!ResolveDraft() || IsBusy || window.IsDisposed || !ReferenceEquals(window, attachmentChecklist)) return;
                if (!TryAttachmentConfiguration(out configuration) || !AttachmentContextMatches(window, configuration))
                {
                    window.Close();
                    return;
                }
                var eligible = AttachmentRows(project, configuration, out _).ToDictionary(r => r.Id);
                var componentsById = project.Components.ToDictionary(c => c.Id);
                var changes = new Dictionary<string,string>();
                foreach (var choice in choices)
                {
                    if (!eligible.TryGetValue(choice.Key, out var row))
                    {
                        var name = componentsById.TryGetValue(choice.Key, out var owner) ? owner.Name : choice.Key;
                        throw new InvalidOperationException(name + " is unavailable in Frame attachments. Refresh the current CAD assignments.");
                    }
                    if (choice.Value == row.Mode) continue;
                    try { ValidateFrameAttachment(componentsById[choice.Key], choice.Value); }
                    catch (InvalidOperationException error) { throw new InvalidOperationException(row.Name + " — " + error.Message, error); }
                    changes.Add(choice.Key, choice.Value);
                }
                if (changes.Count == 0)
                {
                    window.ClearSavedDrafts(choices);
                    RefreshAttachmentChecklist();
                    return;
                }
                ValidateAttachmentSupports(changes);
                var previous = changes.Keys.ToDictionary(id => id, id => (componentsById[id].FrameAttachment, componentsById[id].WeldReviewFingerprint));
                foreach (var change in changes)
                {
                    var component = componentsById[change.Key];
                    component.FrameAttachment = change.Value;
                    if (component.WeldedToFrame && string.IsNullOrEmpty(component.WeldReviewFingerprint))
                        component.WeldReviewFingerprint = ComponentDefinition.WeldReviewRequired;
                }
                try { PersistProject(); }
                catch
                {
                    foreach (var entry in previous)
                    {
                        var component = componentsById[entry.Key];
                        (component.FrameAttachment, component.WeldReviewFingerprint) = entry.Value;
                    }
                    throw;
                }
                savedCount = changes.Count;
                var message = "Saved " + savedCount + " attachment change" + (savedCount == 1 ? "." : "s.");
                window.ClearSavedDrafts(choices);
                status.Text = message;
                RefreshLists();
                ProjectChanged?.Invoke();
                window.SetFeedback(message);
            }
            catch (Exception error) when (error is InvalidOperationException || error is COMException ||
                error is IOException || error is UnauthorizedAccessException || error is SerializationException)
            {
                var prefix = savedCount > 0 ? "Attachment changes saved. Refresh failed. " : "";
                window.SetFeedback(prefix + error.Message, error: true);
            }
        }

        private static AttachmentRow[] AttachmentRows(VehicleProject project, string configuration, out int missingChild)
        {
            var physical = new HashSet<string>(project.Components.Where(c => c.Representation != "visual_only" &&
                (string.IsNullOrEmpty(configuration) || string.IsNullOrEmpty(c.Configuration) || c.Configuration == configuration) &&
                ComponentAssignments.State(project, c, false) == "saved").Select(c => c.Id));
            var frames = project.Components.Where(c => c.Template == "calibrated_frame").ToArray();
            var frame = frames.Length == 1 && physical.Contains(frames[0].Id) ? frames[0] : null;
            var links = SavedFastenerLinks(project, physical, out missingChild);

            var children = links.Where(l => l.Issue == null).ToLookup(l => l.Parent, l => l.Child);
            var reachable = new HashSet<string>();
            if (frame != null)
            {
                var pending = new Queue<string>();
                reachable.Add(frame.Id);
                pending.Enqueue(frame.Id);
                while (pending.Count > 0)
                    foreach (var child in children[pending.Dequeue()])
                        if (reachable.Add(child)) pending.Enqueue(child);
            }

            var workspace = JointWorkspace.ForCurrentAssembly(project);
            var mechanical = new HashSet<string>(workspace.Members.Select(m => m.ComponentId));
            foreach (var joint in workspace.Joints.Where(j => j.Status == "approved" && j.Kind != "rigid"))
            {
                mechanical.Add(joint.Parent);
                mechanical.Add(joint.Child);
            }
            if (project.Driveline != null)
            {
                var housings = new HashSet<string>(project.Components.Where(c => Driveline.IsHousingRole(c.MvpRole)).Select(c => c.Id));
                var drivelineOwners = project.Driveline.Devices.Select(d => d.Component)
                    .Concat(project.Driveline.Endpoints.Select(e => e.Component));
                mechanical.UnionWith(drivelineOwners.Where(id => !housings.Contains(id)));
                mechanical.UnionWith(project.Driveline.Shafts.Select(d => d.Component));
            }

            var incoming = links.ToLookup(l => l.Child);
            return project.Components.Where(c => physical.Contains(c.Id) && FrameAttachmentCandidate(c) && !mechanical.Contains(c.Id))
                .Select(c => DescribeAttachment(c, incoming[c.Id].Select(l => l.Issue).ToArray(), frame != null,
                    incoming[c.Id].Count(l => reachable.Contains(l.Parent))))
                .OrderBy(c => c.Name, StringComparer.CurrentCultureIgnoreCase).ToArray();
        }

        private static List<(string Parent, string Child, string Issue, double[] Position)> SavedFastenerLinks(
            VehicleProject project, HashSet<string> physical, out int missingChild)
        {
            var owners = project.Components.ToLookup(c => c.Id);
            var anchors = project.Anchors.ToLookup(a => a.Id);
            var links = new List<(string, string, string, double[])>();
            missingChild = 0;
            foreach (var connection in project.Connections)
            {
                var child = anchors[connection.AnchorB].FirstOrDefault();
                var childOwner = child == null ? null : owners[child.ComponentId].FirstOrDefault();
                if (childOwner == null) { missingChild++; continue; }
                if (!physical.Contains(childOwner.Id) || childOwner.FixedToFrame || childOwner.WeldedToFrame) continue;
                var parent = anchors[connection.AnchorA].FirstOrDefault();
                var parentOwner = parent == null ? null : owners[parent.ComponentId].FirstOrDefault();
                var issue = SavedFastenerIssue(connection, parent, child, parentOwner, physical);
                links.Add((parentOwner?.Id, childOwner.Id, issue, child.Position));
            }
            return links;
        }

        private static string SavedFastenerIssue(MountConnection connection, MountAnchor parent, MountAnchor child,
            ComponentDefinition parentOwner, HashSet<string> physical)
        {
            if (parent == null) return connection.Name + ": parent point is missing.";
            if (parentOwner == null || !physical.Contains(parentOwner.Id))
                return connection.Name + ": assign the parent group's physical CAD in this configuration.";
            if (parentOwner.FixedToFrame || parentOwner.WeldedToFrame)
                return connection.Name + ": move the parent point to the frame or another separate component.";
            if (parent.ComponentId == child.ComponentId) return connection.Name + ": both points belong to the same group.";
            if (!SavedFastenerPosition(parent)) return connection.Name + ": repair parent point " + parent.Name + ".";
            if (!SavedFastenerPosition(child)) return connection.Name + ": repair child point " + child.Name + ".";
            if (parent.Position.Zip(child.Position, (a, b) => (a - b) * (a - b)).Sum() > 1e-6)
                return connection.Name + ": bring the saved points within 1 mm of each other.";
            if (connection.Template != "fixed" && connection.Template != "breakable_fastener")
                return connection.Name + ": select a supported fastener type.";
            return null;
        }

        private static bool SavedFastenerPosition(MountAnchor point) => point?.Status == "resolved" && point.Position?.Length == 3 &&
            point.Position.All(v => !double.IsNaN(v) && !double.IsInfinity(v));

        private static AttachmentRow DescribeAttachment(ComponentDefinition component, string[] issues, bool hasFrame, int connectedParents)
        {
            if (string.IsNullOrWhiteSpace(component.MvpRole))
                return new AttachmentRow(component, "Needs role", "Assign a role in Components to identify how this group should be joined.", true);
            if (component.FixedToFrame || component.WeldedToFrame)
            {
                if (!hasFrame) return new AttachmentRow(component, "Needs repair", "Assign one physical calibrated frame in this configuration.", true);
                if (component.WeldedToFrame && component.WeldReviewFingerprint == ComponentDefinition.WeldReviewRequired)
                    return new AttachmentRow(component, "Review welds", "Open Welds to check and approve its frame contact.", true);
                return component.FixedToFrame
                    ? new AttachmentRow(component, "Fixed to frame", "Saved as a fixed frame attachment.", false)
                    : new AttachmentRow(component, "Weld declared", "Open Welds to inspect the matched contact.", false);
            }
            var issue = issues.FirstOrDefault(i => i != null);
            if (issue != null)
            {
                var remaining = issues.Count(i => i != null) - 1;
                if (remaining > 0) issue += $" {remaining} other saved connection{(remaining == 1 ? " needs" : "s need")} repair.";
                return new AttachmentRow(component, "Needs repair", issue, true);
            }
            if (issues.Length == 0)
            {
                if (Driveline.IsHousingRole(component.MvpRole))
                    return new AttachmentRow(component, "Unjoined", "Choose Fixed to frame for a rigid housing without individual mounting sites.", true);
                return new AttachmentRow(component, "Unjoined", "Saved mode is Separate component. This group has no fasteners yet.", true);
            }
            if (connectedParents == 0)
                return new AttachmentRow(component, "Needs repair", hasFrame ? "Saved fasteners have no parent path to the frame." :
                    "Assign one physical calibrated frame in this configuration.", true);
            if (connectedParents < issues.Length)
                return new AttachmentRow(component, "Needs repair", "A saved fastener has a parent with no path to the frame.", true);
            return new AttachmentRow(component, "Saved fasteners", $"{issues.Length} saved fastener{(issues.Length == 1 ? "" : "s")} on a parent path to the frame.", false);
        }

        private sealed class AttachmentRow
        {
            public readonly string Id, Name, Role, Status, Detail, Mode;
            public readonly bool NeedsAttention, CanWeld, CanReviewWeld;

            public AttachmentRow(ComponentDefinition component, string status, string detail, bool needsAttention)
            {
                Id = component.Id;
                Name = component.Name ?? "Unnamed component";
                Role = component.MvpRole ?? "";
                Status = status;
                Detail = detail;
                NeedsAttention = needsAttention;
                Mode = string.IsNullOrEmpty(component.FrameAttachment) ? null : component.FrameAttachment;
                CanWeld = !Driveline.IsHousingRole(component.MvpRole) && AutoConnectPanel(component);
                CanReviewWeld = CanWeld && component.BodyIds?.Count == 1;
            }
        }

        private sealed class AttachmentChecklist : HandbookForm
        {
            private readonly TextBox search = new TextBox { Name = "AttachmentChecklistSearch", AccessibleName = "Find a component", Dock = DockStyle.Fill };
            private readonly ComboBox filter = new ComboBox { Name = "AttachmentChecklistFilter", AccessibleName = "Attachment status filter",
                DropDownStyle = ComboBoxStyle.DropDownList, Width = 140 };
            private readonly ListView list = new ListView { Name = "AttachmentChecklistRows", AccessibleName = "Component attachments",
                Dock = DockStyle.Fill, View = View.Details, FullRowSelect = true, MultiSelect = false, HideSelection = false,
                HeaderStyle = ColumnHeaderStyle.Nonclickable };
            private readonly Label summary = new Label { AutoSize = true };
            private readonly Label detail = new Label { Name = "AttachmentChecklistDetail", AutoSize = true };
            private readonly ComboBox mode = new ComboBox { Name = "FrameAttachmentMode", AccessibleName = "Attachment mode",
                DropDownStyle = ComboBoxStyle.DropDownList, DisplayMember = nameof(AnchorItem.Label), Dock = DockStyle.Fill };
            private readonly Button save = new Button { Name = "FrameAttachmentSave", Text = "Save all", AutoSize = true };
            private readonly Button welds = new Button { Name = "OpenAttachmentWelds", Text = "Open Welds", AutoSize = true, Enabled = false };
            private readonly Label feedback = new Label { Name = "FrameAttachmentFeedback", AutoSize = true, Visible = false };
            private readonly Dictionary<string,string> drafts = new Dictionary<string,string>();
            private AttachmentRow[] rows = Array.Empty<AttachmentRow>();
            private int missingChild;
            private bool rebuildingRows, loadingMode, busy;

            public string ProjectPath { get; }
            public string Configuration { get; }
            public event Action<IReadOnlyDictionary<string,string>> SaveRequested;
            public event Action<string> WeldsRequested;
            private ListViewItem SelectedItem => list.SelectedItems.Count == 0 ? null : list.SelectedItems[0];

            public AttachmentChecklist(string projectPath, string configuration)
            {
                ProjectPath = projectPath;
                Configuration = configuration;
                Text = "Frame attachments";
                ClientSize = new Size(610, 420);
                MinimumSize = new Size(490, 330);
                ShowInTaskbar = false;
                StartPosition = FormStartPosition.CenterParent;

                var table = new TableLayoutPanel { Dock = DockStyle.Fill, Padding = new Padding(9), ColumnCount = 3, RowCount = 7 };
                table.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
                table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
                table.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
                foreach (var style in new[] { SizeType.AutoSize, SizeType.AutoSize, SizeType.Percent, SizeType.AutoSize,
                    SizeType.AutoSize, SizeType.AutoSize, SizeType.AutoSize })
                    table.RowStyles.Add(new RowStyle(style, style == SizeType.Percent ? 100 : 0));
                table.Controls.Add(new Label { Text = "&Search", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 0);
                table.Controls.Add(search, 1, 0);
                table.Controls.Add(filter, 2, 0);
                table.Controls.Add(summary, 0, 1);
                table.SetColumnSpan(summary, 3);
                table.Controls.Add(list, 0, 2);
                table.SetColumnSpan(list, 3);
                table.Controls.Add(detail, 0, 3);
                table.SetColumnSpan(detail, 3);
                table.Controls.Add(new Label { Text = "Attachment &mode", AutoSize = true, Anchor = AnchorStyles.Left }, 0, 4);
                table.Controls.Add(mode, 1, 4);
                table.SetColumnSpan(mode, 2);
                table.Controls.Add(feedback, 0, 5);
                table.SetColumnSpan(feedback, 3);

                var buttons = new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, FlowDirection = FlowDirection.RightToLeft };
                var close = new Button { Text = "Close", AutoSize = true };
                close.Click += (s, e) => Close();
                buttons.Controls.Add(close);
                buttons.Controls.Add(save);
                buttons.Controls.Add(welds);
                table.Controls.Add(buttons, 0, 6);
                table.SetColumnSpan(buttons, 3);
                Controls.Add(table);
                CancelButton = close;

                list.Columns.Add("Component", 420);
                list.Columns.Add("Attachment", 130);
                list.ClientSizeChanged += (s, e) => list.Columns[0].Width = Math.Max(120,
                    list.ClientSize.Width - list.Columns[1].Width - SystemInformation.VerticalScrollBarWidth);
                table.ClientSizeChanged += (s, e) => summary.MaximumSize = detail.MaximumSize = feedback.MaximumSize =
                    new Size(Math.Max(1, table.ClientSize.Width - table.Padding.Horizontal - detail.Margin.Horizontal), 0);

                filter.Items.AddRange(new object[] { "Needs attention", "All" });
                filter.SelectedIndex = 0;
                search.TextChanged += (s, e) => RefreshRows();
                filter.SelectedIndexChanged += (s, e) => RefreshRows();
                list.SelectedIndexChanged += (s, e) => { if (!rebuildingRows) ShowSelected(); };
                mode.SelectedIndexChanged += (s, e) => UpdateDraft();
                save.Click += (s, e) =>
                {
                    if (save.Enabled) SaveRequested?.Invoke(new Dictionary<string,string>(drafts));
                };
                welds.Click += (s, e) =>
                {
                    if (welds.Enabled && SelectedItem?.Tag is AttachmentRow row) WeldsRequested?.Invoke(row.Id);
                };
            }

            public void Configure(AttachmentRow[] value, int missing, string initialId)
            {
                var current = value.ToDictionary(row => row.Id);
                var removed = 0;
                foreach (var id in drafts.Keys.ToArray())
                {
                    if (current.TryGetValue(id, out var row))
                    {
                        if (row.Mode == drafts[id]) drafts.Remove(id);
                    }
                    else
                    {
                        drafts.Remove(id);
                        removed++;
                    }
                }
                rows = value;
                missingChild = missing;
                RefreshRows(keepPosition: true, initialId: initialId);
                if (removed > 0)
                    SetFeedback("Pending choices cleared for groups that are no longer available.");
            }

            public void ClearSavedDrafts(IReadOnlyDictionary<string,string> choices)
            {
                foreach (var choice in choices)
                    if (drafts.TryGetValue(choice.Key, out var pending) && pending == choice.Value) drafts.Remove(choice.Key);
                UpdateSummary();
            }

            public void SetBusy(bool value)
            {
                if (busy == value) return;
                busy = value;
                UpdateSave();
            }

            public void SetFeedback(string text, bool error = false)
            {
                if (IsDisposed) return;
                feedback.Text = text;
                feedback.ForeColor = error ? Color.DarkRed : SystemColors.ControlText;
                feedback.Visible = text.Length != 0;
            }

            private void RefreshRows(bool keepPosition = false, string initialId = null)
            {
                var selected = SelectedItem;
                var selectedId = (selected?.Tag as AttachmentRow)?.Id ?? initialId;
                var top = keepPosition ? list.TopItem : null;
                var topId = (top?.Tag as AttachmentRow)?.Id;
                var topIndex = top?.Index ?? 0;
                var previous = keepPosition && selected != null
                    ? list.Items.Cast<ListViewItem>().Select(item => ((AttachmentRow)item.Tag).Id).ToArray()
                    : Array.Empty<string>();
                var query = search.Text.Trim();
                ListViewItem next = null;
                var visible = new Dictionary<string,ListViewItem>();
                rebuildingRows = true;
                list.BeginUpdate();
                try
                {
                    list.Items.Clear();
                    foreach (var row in rows.Where(c => (filter.SelectedIndex == 1 || c.NeedsAttention) &&
                        (c.Name.IndexOf(query, StringComparison.CurrentCultureIgnoreCase) >= 0 ||
                         c.Role.IndexOf(query, StringComparison.OrdinalIgnoreCase) >= 0)))
                    {
                        var item = list.Items.Add(new ListViewItem(new[] { row.Name, RowStatus(row) }) { Tag = row });
                        visible.Add(row.Id, item);
                    }
                    if (list.Items.Count > 0)
                    {
                        var originalIndex = Array.IndexOf(previous, selectedId);
                        var neighbors = previous.Skip(originalIndex + 1).Concat(previous.Take(originalIndex).Reverse());
                        next = (selectedId == null ? null : VisibleItem(selectedId))
                            ?? neighbors.Select(VisibleItem).FirstOrDefault(item => item != null)
                            ?? list.Items[0];
                        next.Selected = true;
                        next.Focused = true;
                    }
                }
                finally
                {
                    list.EndUpdate();
                    rebuildingRows = false;
                }

                UpdateSummary();
                ShowSelected();
                if (next != null)
                {
                    list.TopItem = (topId == null ? null : VisibleItem(topId)) ?? list.Items[Math.Min(topIndex, list.Items.Count - 1)];
                    next.EnsureVisible();
                }

                ListViewItem VisibleItem(string id) => visible.TryGetValue(id, out var item) ? item : null;
            }

            private void ShowSelected()
            {
                var row = SelectedItem?.Tag as AttachmentRow;
                UpdateSave();
                detail.Text = row?.Detail ?? (rows.Length == 0 ? "Assign CAD to a panel, static accessory or driveline housing in Components." :
                    search.Text.Trim().Length > 0 ? "No matching groups." : "No groups need attention. Switch to All to review saved attachments.");
                loadingMode = true;
                try
                {
                    mode.Items.Clear();
                    mode.Enabled = row != null;
                    if (row == null) return;
                    mode.Items.Add(new AnchorItem { Label = "Separate component" });
                    mode.Items.Add(new AnchorItem { Id = "fixed", Label = "Fixed to frame" });
                    if (row.CanWeld) mode.Items.Add(new AnchorItem { Id = "welded", Label = "Weld to frame" });
                    var choice = drafts.TryGetValue(row.Id, out var pending) ? pending : row.Mode;
                    mode.SelectedItem = mode.Items.Cast<AnchorItem>().FirstOrDefault(item => item.Id == choice) ?? mode.Items[0];
                }
                finally { loadingMode = false; }
            }

            private void UpdateDraft()
            {
                var item = SelectedItem;
                if (loadingMode || !(item?.Tag is AttachmentRow row) || !(mode.SelectedItem is AnchorItem choice)) return;
                if (choice.Id == row.Mode) drafts.Remove(row.Id);
                else drafts[row.Id] = choice.Id;
                item.SubItems[1].Text = RowStatus(row);
                SetFeedback("");
                UpdateSummary();
            }

            private string RowStatus(AttachmentRow row)
            {
                if (!drafts.TryGetValue(row.Id, out var pending)) return row.Status;
                return pending == "welded" ? "Pending weld" : pending == "fixed" ? "Pending fixed" : "Pending separate";
            }

            private void UpdateSummary()
            {
                summary.Text = $"{rows.Count(c => c.NeedsAttention)} of {rows.Length} groups need attention. {list.Items.Count} shown.";
                summary.Text += drafts.Count == 0 ? " No unsaved changes." : $" {drafts.Count} unsaved change{(drafts.Count == 1 ? "" : "s")}.";
                if (missingChild > 0) summary.Text += $" Check {missingChild} fastener{(missingChild == 1 ? "" : "s")} with missing child points in Saved connections.";
                UpdateSave();
            }

            private void UpdateSave()
            {
                save.Enabled = !busy && drafts.Count > 0;
                welds.Enabled = !busy && (SelectedItem?.Tag as AttachmentRow)?.CanReviewWeld == true;
            }
        }
    }
}
