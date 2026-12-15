using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;

namespace BeamNG.Cad.Standalone
{
    internal sealed class PointRequest
    {
        public string Id { get; set; }
        public string Owner { get; set; }
        public string Parent { get; set; }
        public string Mirror { get; set; }
        public string Reuse { get; set; }
        public string Mode { get; set; }
        public string Source { get; set; }
        public string Repair { get; set; }
    }

    internal sealed class PointAssignmentPanel : UserControl
    {
        private readonly ListBox requests = new ListBox { Dock = DockStyle.Fill,
            HorizontalScrollbar = true, AccessibleName = "Required references", Name = "Requests" };
        private readonly Label summary = new Label { Dock = DockStyle.Top, Height = 54 };
        private readonly PointRequest[] rows;
        private readonly HashSet<string> locations;
        private readonly Dictionary<string, (string mode, string source)> assigned =
            new Dictionary<string, (string, string)>();
        private readonly Button finish;
        private readonly Button exact;
        private readonly Button mirror;
        private readonly Button reuse;
        private readonly ToolTip hints = new ToolTip();
        internal event Action<object> Finished;

        internal PointAssignmentPanel(PointRequest[] rows, NamedPoint[] points, Func<NamedPoint> selection,
            Action<string> highlight)
        {
            Dock = DockStyle.Fill;
            this.rows = rows;
            foreach (var row in rows.Where(r => r.Mode != null && r.Repair == null))
                assigned.Add(row.Id, (row.Mode, row.Source));
            locations = new HashSet<string>(points.Select(p => p.Id), StringComparer.Ordinal);
            var actions = new FlowLayoutPanel { Dock = DockStyle.Bottom, AutoSize = true,
                FlowDirection = FlowDirection.TopDown, WrapContents = false };
            Controls.AddRange(new Control[] { requests, summary, actions });

            void Explain(Control control, string help)
            {
                control.AccessibleDescription = help;
                hints.SetToolTip(control, help);
            }

            Button Add(string name, string text, string help, Action action)
            {
                var button = new Button { Name = name, Text = text, AutoSize = true };
                Explain(button, help);
                button.Click += (sender, e) => action();
                actions.Controls.Add(button);
                return button;
            }

            exact = Add("MatchNames", "Accept name matches",
                "Assign the proposed CSV points whose names exactly match the requests.", () => Accept("point"));
            mirror = Add("MirrorPoints", "Mirror across vehicle X = 0",
                "Reflect the proposed points across vehicle X = 0. Supply a separate measurement for an asymmetric corner.",
                () => Accept("mirror"));
            reuse = Add("ReuseHubs", "Reuse hubs for shaft ends",
                "Place each proposed outer shaft joint at its hub. The shaft and hub keep separate owners.",
                () => Accept("reuse"));
            Add("PickPoint", "Use selected point", "Assign the location selected in the tree or viewport to this request.", () =>
            {
                var point = selection();
                if (point == null || requests.SelectedIndex < 0)
                {
                    summary.Text = "Choose a location in the tree or viewport first.";
                    return;
                }
                var target = rows[requests.SelectedIndex];
                var existing = assigned.FirstOrDefault(a => a.Value.mode == "point" && a.Value.source == point.Id);
                if (existing.Key != null && existing.Key != target.Id)
                {
                    summary.Text = $"Already in use by {existing.Key}. Select that request in the reuse list.";
                    return;
                }
                Assign(target, "point", point.Id);
                RefreshRows();
            });
            var sources = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList,
                AccessibleName = "Reuse a resolved reference", Width = 285, Name = "ReuseSource" };
            actions.Controls.Add(sources);
            Explain(sources, "Choose an assigned reference that shares this request's position.");
            Add("ReusePoint", "Reuse chosen reference", "Use the chosen position while keeping this request's owner.", () =>
            {
                if (sources.SelectedItem is string key && requests.SelectedIndex >= 0)
                {
                    Assign(rows[requests.SelectedIndex], "reuse", key);
                    RefreshRows();
                }
            });
            Add("ClearPoint", "Clear selected assignment", "Also clear every mirror or reuse that depends on this assignment.", () =>
            {
                if (requests.SelectedIndex < 0) return;
                var row = rows[requests.SelectedIndex];
                if (!assigned.Remove(row.Id)) return;
                ClearDependents(row.Id);
                RefreshRows();
            });
            finish = Add("SaveAssignments", "Save reviewed assignments", "Validate all assignments and save a new revision.", () =>
            {
                if (rows.Length != assigned.Count) return;
                Finished?.Invoke(rows.Select(row => new { id = row.Id, owner = row.Owner,
                    mode = assigned[row.Id].mode, source = assigned[row.Id].source }).ToArray());
            });
            requests.SelectedIndexChanged += (sender, e) =>
            {
                if (requests.SelectedIndex < 0) return;
                var row = rows[requests.SelectedIndex];
                highlight(row.Owner);
                summary.Text = $"{assigned.Count} of {rows.Length} assigned\r\n{row.Id}  |  {row.Owner}" +
                    (row.Parent == null ? "" : " to " + row.Parent);
                sources.Items.Clear();
                foreach (var item in assigned)
                    if (item.Key != row.Id && item.Value.mode != "reuse"
                        && (item.Value.mode == "point" || item.Value.source != row.Id))
                        sources.Items.Add(item.Key);
            };
            RefreshRows();
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) hints.Dispose();
            base.Dispose(disposing);
        }

        private string Proposal(PointRequest row, string mode)
        {
            if (assigned.ContainsKey(row.Id)) return null;
            if (mode == "point")
                return row.Repair == null && locations.Contains(row.Id)
                    && !assigned.Values.Any(a => a.mode == "point" && a.source == row.Id)
                    ? row.Id : null;
            if (locations.Contains(row.Id)) return null;
            string source = mode == "mirror" ? row.Mirror : row.Reuse;
            if (source == null || !assigned.TryGetValue(source, out var choice)) return null;
            if (mode == "mirror" && (choice.mode != "point" || row.Reuse != null)) return null;
            return choice.mode == "reuse" ? null : source;
        }

        private void Assign(PointRequest row, string mode, string source)
        {
            ClearDependents(row.Id);
            assigned[row.Id] = (mode, source);
            row.Repair = null;
        }

        private void ClearDependents(string id)
        {
            // A revised input needs fresh review of any mirror or reuse based on it.
            var invalid = new Queue<string>();
            invalid.Enqueue(id);
            while (invalid.Count > 0)
            {
                string key = invalid.Dequeue();
                foreach (var pair in assigned.Where(a => a.Value.mode != "point" && a.Value.source == key).ToArray())
                {
                    assigned.Remove(pair.Key);
                    invalid.Enqueue(pair.Key);
                }
            }
        }

        private void Accept(string mode)
        {
            foreach (var row in rows)
            {
                string source = Proposal(row, mode);
                if (source != null) Assign(row, mode, source);
            }
            RefreshRows();
        }

        private void RefreshRows()
        {
            requests.BeginUpdate();
            try
            {
                requests.Items.Clear();
                foreach (var row in rows)
                {
                    string state = row.Repair ?? "unresolved";
                    if (assigned.TryGetValue(row.Id, out var pick))
                        state = pick.mode + " " + pick.source;
                    else
                    {
                        foreach (var mode in new[] { "point", "mirror", "reuse" })
                        {
                            string source = Proposal(row, mode);
                            if (source != null)
                            {
                                state = "proposed " + mode + " " + source +
                                    (row.Repair == null ? "" : "  |  " + row.Repair);
                                break;
                            }
                        }
                    }
                    requests.Items.Add(row.Id + "  |  " + row.Owner + "  |  " + state);
                }
                foreach (var item in new[] { (exact, "point", "Accept name matches"),
                    (mirror, "mirror", "Mirror across vehicle X = 0"), (reuse, "reuse", "Reuse hubs for shaft ends") })
                {
                    int count = rows.Count(r => Proposal(r, item.Item2) != null);
                    item.Item1.Enabled = count > 0;
                    item.Item1.Text = item.Item3 + " (" + count + ")";
                }
                int next = Array.FindIndex(rows, row => !assigned.ContainsKey(row.Id));
                finish.Enabled = next < 0;
                requests.SelectedIndex = next < 0 ? 0 : next;
            }
            finally { requests.EndUpdate(); }
        }
    }
}
