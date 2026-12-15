using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using AttachmentRow = BeamNG.Cad.Preparation.AttachmentModes.AttachmentRow;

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
                var window = new AttachmentChecklist(project.FilePath, configuration, RegisteredButton.SaveFrameAttachments(this));
                var contextTimer = new Timer { Interval = 250 };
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
            try
            {
                if (window.HasDrafts && (window.Review?.ProjectSha256 != project.OpenedRevision ||
                    window.Review.UpdateStamp != model.GetUpdateStamp()))
                {
                    window.SetFeedback("The project or assembly changed. Close Frame attachments and review the groups again.", true);
                    return;
                }
                var review = AttachmentModes.Inspect(app, project.FilePath, project.Identity.Id, project.OpenedRevision,
                    model.GetPathName(), configuration, model.GetUpdateStamp(), System.Threading.CancellationToken.None);
                window.Review = review;
                window.Configure(review.Rows.ToArray(), review.MissingChildren, initialId);
                window.SetBusy(IsBusy);
            }
            catch (Exception error) when (error is InvalidOperationException || error is COMException ||
                error is IOException || error is UnauthorizedAccessException || error is SerializationException ||
                error is ArgumentException)
            {
                window.SetFeedback(error.Message, true);
            }
        }

        internal FrameAttachmentReceipt LastAttachmentSave { get; private set; }

        private void SaveAttachmentDrafts()
        {
            LastAttachmentSave = null;
            var window = attachmentChecklist;
            if (window != null && !window.IsDisposed && window.HasDrafts)
                SaveAttachmentModes(window, window.DraftChoices());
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
                var review = window.Review;
                if (!ResolveDraft() || IsBusy || window.IsDisposed || !ReferenceEquals(window, attachmentChecklist)) return;
                if (!TryAttachmentConfiguration(out configuration) || !AttachmentContextMatches(window, configuration))
                {
                    window.Close();
                    return;
                }
                if (review == null || project.OpenedRevision != review.ProjectSha256 || project.Identity.Id != review.ProjectId)
                    throw new InvalidOperationException("stale_project: reopen Frame attachments and review the current groups.");
                LastAttachmentSave = AttachmentModes.Save(review, choices);
                project.AcceptFrameAttachments(LastAttachmentSave);
                savedCount = LastAttachmentSave.ChangedIds.Length;
                log.AppendText(new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(LastAttachmentSave) +
                    System.Environment.NewLine);
                var message = "Saved " + savedCount + " attachment change" + (savedCount == 1 ? "." : "s.");
                window.ClearSavedDrafts(choices);
                status.Text = message;
                RefreshLists();
                ProjectChanged?.Invoke();
                window.SetFeedback(message);
            }
            catch (Exception error) when (error is InvalidOperationException || error is COMException ||
                error is IOException || error is UnauthorizedAccessException || error is SerializationException ||
                error is ArgumentException)
            {
                var prefix = savedCount > 0 ? "Attachment changes saved. Refresh failed. " : "";
                window.SetFeedback(prefix + error.Message, error: true);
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
            private readonly Button save;
            private readonly Button welds = new Button { Name = "OpenAttachmentWelds", Text = "Open Welds", AutoSize = true, Enabled = false };
            private readonly Label feedback = new Label { Name = "FrameAttachmentFeedback", AutoSize = true, Visible = false };
            private readonly Dictionary<string,string> drafts = new Dictionary<string,string>();
            private AttachmentRow[] rows = Array.Empty<AttachmentRow>();
            private int missingChild;
            private bool rebuildingRows, loadingMode, busy;

            public string ProjectPath { get; }
            public string Configuration { get; }
            public FrameAttachmentReview Review { get; set; }
            public bool HasDrafts => drafts.Count > 0;
            public IReadOnlyDictionary<string,string> DraftChoices() => new Dictionary<string,string>(drafts);
            public event Action<string> WeldsRequested;
            private ListViewItem SelectedItem => list.SelectedItems.Count == 0 ? null : list.SelectedItems[0];

            public AttachmentChecklist(string projectPath, string configuration, Button save)
            {
                this.save = save;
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
                    if (row.HasFixedOwner) mode.Items.Add(new AnchorItem { Id = "fixed", Label = "Fixed to frame" });
                    if (row.CanWeld) mode.Items.Add(new AnchorItem { Id = "welded", Label = "Weld to frame" });
                    var choice = drafts.TryGetValue(row.Id, out var pending) ? pending : row.Mode;
                    mode.SelectedItem = mode.Items.Cast<AnchorItem>().FirstOrDefault(item => item.Id == choice);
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
