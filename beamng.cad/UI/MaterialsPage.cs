using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class CoiloverMaterialMenu : ContextMenuStrip
    {
        private readonly MaterialsPage page;
        private readonly MaterialAuditRow[] targets;
        internal CoiloverMaterialMenu(MaterialsPage page, MaterialAuditRow[] targets)
        {
            this.page = page;
            this.targets = targets;
            Name = "CoiloverMaterialChoices";
            Items.Add(RegisteredButton.ResetCoiloverBodies(this).AsMenuItem());
            Items.Add(RegisteredButton.SteelCoiloverBodies(this).AsMenuItem());
            Items.Add(RegisteredButton.AluminumCoiloverBodies(this).AsMenuItem());
            Items.Add(new ToolStripSeparator());
            Items.Add(RegisteredButton.ResetCoiloverGroups(this).AsMenuItem());
            // WinForms still reparents the drop-down after Closed and dispatches
            // the selected item's command. Release it on the next UI turn.
            Closed += (s,e) => BeginInvoke(new Action(Dispose));
            ButtonHandbook.BindStrip(this);
        }

        private void Choose(string material, bool resetGroup) => page.ApplyMassChoice(targets, material, resetGroup);
    }

    internal sealed partial class MaterialsPage : UserControl
    {
        private sealed class Scope
        {
            public string GroupId;
            public string Label { get; set; }
            public bool FrameOnly;

            public bool Includes(MaterialAuditRow row) => FrameOnly ? row.IsRequiredForFrame :
                GroupId == null || row.GroupId == GroupId;
        }

        private readonly Scope frameScope = new Scope { Label = "Frame and welded panels", FrameOnly = true };
        private readonly Scope allScope = new Scope { Label = "All groups" };
        private readonly ComboBox scope = new ComboBox
        {
            Name = "MaterialsScope", AccessibleName = "Material inspection scope", DisplayMember = nameof(Scope.Label),
            DropDownStyle = ComboBoxStyle.DropDownList, Width = 200, DropDownWidth = 310
        };
        private readonly ComboBox filter = new ComboBox
        {
            Name = "MaterialsStatusFilter", AccessibleName = "Material status filter",
            DropDownStyle = ComboBoxStyle.DropDownList, Width = 128
        };
        private readonly TextBox search = new TextBox
        {
            Name = "MaterialsSearch", AccessibleName = "Search groups, bodies and materials", Width = 170
        };
        private readonly ListView list = new ListView
        {
            Name = "MaterialsRows", AccessibleName = "SolidWorks material status by CAD body", Dock = DockStyle.Fill,
            View = View.Details, FullRowSelect = true, MultiSelect = true, HideSelection = false,
            ShowItemToolTips = true, HeaderStyle = ColumnHeaderStyle.Nonclickable
        };
        private readonly Label summary = new Label { Name = "MaterialsSummary", AutoSize = true };
        private readonly Label feedback = new Label
        {
            Name = "MaterialsFeedback", AutoSize = true, Dock = DockStyle.Bottom, Padding = new Padding(8, 3, 8, 3),
            Visible = false
        };
        private readonly TextBox details = new TextBox
        {
            Name = "MaterialsDetails", AccessibleName = "Selected body material details", ReadOnly = true,
            Multiline = true, Height = 95, ScrollBars = ScrollBars.Vertical, Dock = DockStyle.Fill
        };
        private readonly Button refresh = MakeButton("RefreshMaterials", "Refresh materials");
        private readonly Button assignCurrent = MakeButton("AssignMaterialToCadSelection", "Assign to CAD selection…");
        private readonly Button selectMissing = MakeButton("SelectMissingMaterials", "Select shown missing materials");
        private readonly Button assign = MakeButton("AssignMaterialToSelectedRows", "Assign material…");
        private readonly Button select = MakeButton("ShowMaterialBodyInSolidWorks", "Show in SolidWorks");
        private readonly Button thickness;
        private readonly Button massMaterial;

        private IReadOnlyList<MaterialAuditRow> rows = Array.Empty<MaterialAuditRow>();
        private string stale = "Refresh materials to inspect the current CAD.";
        private string requestedGroup;
        private bool hasRead, updating, busy, hasMissingMaterials;

        public event Action RefreshRequested;
        public event Action ApplyCurrentSelectionRequested;
        public event Action<IReadOnlyList<MaterialAuditRow>> ApplyRequested;
        public event Action<MaterialAuditRow> SelectRequested;
        public event Action<IReadOnlyList<MaterialAuditRow>,string,bool> CoiloverMassRequested;
        public MaterialsPage()
        {
            thickness = RegisteredButton.SetSheetThickness(this);
            massMaterial = RegisteredButton.CoiloverMassMaterial(this);
            Name = "MaterialsPage";
            Dock = DockStyle.Fill;
            var layout = new TableLayoutPanel { Dock = DockStyle.Fill, Padding = new Padding(8), ColumnCount = 1, RowCount = 6 };
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            for (var index = 0; index < layout.RowCount; index++)
                layout.RowStyles.Add(index == 3 ? new RowStyle(SizeType.Percent, 100) : new RowStyle(SizeType.AutoSize));

            var filters = Flow();
            filters.Controls.Add(new Label { Text = "&Scope", AutoSize = true, Margin = new Padding(3, 7, 0, 3) });
            filters.Controls.Add(scope);
            filters.Controls.Add(filter);
            filters.Controls.Add(new Label { Text = "Searc&h", AutoSize = true, Margin = new Padding(8, 7, 0, 3) });
            filters.Controls.Add(search);
            var inspection = Flow();
            inspection.Controls.Add(refresh);
            inspection.Controls.Add(assignCurrent);
            var actions = Flow();
            actions.Controls.Add(selectMissing);
            actions.Controls.Add(assign);
            actions.Controls.Add(select);
            actions.Controls.Add(thickness);
            actions.Controls.Add(massMaterial);

            layout.Controls.Add(filters, 0, 0);
            layout.Controls.Add(inspection, 0, 1);
            layout.Controls.Add(summary, 0, 2);
            layout.Controls.Add(list, 0, 3);
            layout.Controls.Add(actions, 0, 4);
            layout.Controls.Add(details, 0, 5);
            AddMaterialTabs(layout);
            Controls.Add(feedback);
            ClientSizeChanged += (sender, args) => feedback.MaximumSize = new Size(Math.Max(1, ClientSize.Width), 0);

            list.Columns.Add("Group", 160);
            list.Columns.Add("Body", 123);
            list.Columns.Add("Status", 105);
            list.Columns.Add("Material", 170);
            list.Columns.Add("Source", 75);
            list.ClientSizeChanged += (sender, args) => FitColumns();
            layout.ClientSizeChanged += (sender, args) =>
            {
                var width = Math.Max(1, layout.ClientSize.Width - layout.Padding.Horizontal - filters.Margin.Horizontal);
                filters.MaximumSize = inspection.MaximumSize = actions.MaximumSize =
                    summary.MaximumSize = new Size(width, 0);
            };

            scope.Items.AddRange(new object[] { frameScope, allScope });
            scope.SelectedItem = frameScope;
            filter.Items.AddRange(new object[] { "Needs attention", "All" });
            filter.SelectedIndex = 0;
            scope.SelectedIndexChanged += (sender, args) =>
            {
                if (updating) return;
                requestedGroup = ((Scope)scope.SelectedItem)?.GroupId;
                RebuildRows();
            };
            filter.SelectedIndexChanged += (sender, args) => { if (!updating) RebuildRows(); };
            search.TextChanged += (sender, args) => { if (!updating) RebuildRows(); };
            list.SelectedIndexChanged += (sender, args) => { if (!updating) ShowSelection(); };
            refresh.Click += (sender, args) => RefreshRequested?.Invoke();
            assignCurrent.Click += (sender, args) => ApplyCurrentSelectionRequested?.Invoke();
            assign.Click += (sender, args) => ApplyRequested?.Invoke(SelectedRows());
            select.Click += (sender, args) => SelectRequested?.Invoke(SelectedRows().Single());
            selectMissing.Click += (sender, args) => SelectMissingMaterials();
            RebuildRows();
        }

        private void ShowMassMenu()
        {
            var menu = new CoiloverMaterialMenu(this, SelectedRows());
            menu.Show(massMaterial, 0, massMaterial.Height);
        }

        internal void ApplyMassChoice(MaterialAuditRow[] rows, string material, bool resetGroup) =>
            CoiloverMassRequested?.Invoke(rows, material, resetGroup);

        public void ShowRows(IReadOnlyList<MaterialAuditRow> value)
        {
            rows = value;
            UpdateWheelBodyNames();
            stale = null;
            auditNeedsRefresh = false;
            var chosen = (Scope)scope.SelectedItem;
            var groups = rows.Where(row => !string.IsNullOrEmpty(row.GroupId)).GroupBy(row => row.GroupId)
                .Select(group => new Scope { GroupId = group.Key, Label = group.First().GroupName })
                .OrderBy(group => group.Label, StringComparer.CurrentCultureIgnoreCase).ToArray();
            updating = true;
            try
            {
                scope.Items.Clear();
                scope.Items.AddRange(new object[] { frameScope, allScope });
                scope.Items.AddRange(groups);
                scope.SelectedItem = groups.FirstOrDefault(group => group.GroupId == requestedGroup)
                    ?? (chosen == allScope ? allScope : frameScope);
                if (!hasRead && !rows.Any(row => ((Scope)scope.SelectedItem).Includes(row) && NeedsAttention(row)))
                    filter.SelectedIndex = 1;
                hasRead = true;
            }
            finally { updating = false; }
            RebuildRows();
        }

        public void FocusScope(string componentId)
        {
            updating = true;
            try
            {
                requestedGroup = componentId;
                scope.SelectedItem = scope.Items.Cast<Scope>().FirstOrDefault(entry => entry.GroupId != null && entry.GroupId == componentId)
                    ?? frameScope;
                search.Clear();
                filter.SelectedIndex = componentId == null ? 0 : 1;
            }
            finally { updating = false; }
            RebuildRows();
        }

        public void FocusIssues()
        {
            updating = true;
            try
            {
                search.Clear();
                filter.SelectedIndex = 0;
            }
            finally { updating = false; }
            RebuildRows();
        }

        public void SetBusy(bool value)
        {
            if (busy == value) return;
            busy = value;
            ShowSelection();
            UpdateSummary();
            UpdatePhysicalActions();
        }

        public void SetStale(string message)
        {
            if (stale == message) return;
            stale = message;
            ShowSelection();
            UpdateSummary();
        }

        public void SetFeedback(string message, bool error = false)
        {
            feedback.Text = message;
            feedback.Visible = !string.IsNullOrEmpty(message);
            feedback.ForeColor = error ? Color.DarkRed : SystemColors.ControlText;
        }

        private void RebuildRows()
        {
            var previous = new HashSet<(string Group, string Body)>(SelectedRows().Select(Key));
            var terms = search.Text.Split((char[])null, StringSplitOptions.RemoveEmptyEntries);
            var visible = ScopeRows().Where(row => (filter.SelectedIndex == 1 || NeedsAttention(row)) && Matches(row, terms))
                .OrderByDescending(NeedsAttention).ThenBy(row => row.GroupName, StringComparer.CurrentCultureIgnoreCase)
                .ThenBy(row => row.Component, StringComparer.CurrentCultureIgnoreCase)
                .ThenBy(row => row.Body, StringComparer.CurrentCultureIgnoreCase);
            updating = true;
            list.BeginUpdate();
            try
            {
                list.Items.Clear();
                hasMissingMaterials = false;
                foreach (var row in visible)
                {
                    var item = new ListViewItem(new[] { row.GroupName, row.Body ?? "", Status(row), row.ProjectMassMaterial ?? row.MaterialName ?? "", Source(row) })
                    {
                        Tag = row,
                        ToolTipText = string.Join(" · ", new[] { row.GroupName, row.Component, row.Body, row.MaterialName, Source(row), row.Issue }
                            .Where(value => !string.IsNullOrWhiteSpace(value)))
                    };
                    list.Items.Add(item);
                    item.Selected = previous.Contains(Key(row));
                    hasMissingMaterials |= IsMissingMaterial(row);
                }
            }
            finally
            {
                list.EndUpdate();
                updating = false;
            }
            UpdateSummary();
            ShowSelection();
        }

        private void SelectMissingMaterials()
        {
            updating = true;
            list.BeginUpdate();
            try
            {
                foreach (ListViewItem item in list.Items) item.Selected = IsMissingMaterial((MaterialAuditRow)item.Tag);
            }
            finally
            {
                list.EndUpdate();
                updating = false;
            }
            ShowSelection();
        }

        private void UpdateSummary()
        {
            if (busy)
            {
                summary.Text = "Working with SolidWorks materials…";
                return;
            }
            if (stale != null)
            {
                summary.Text = stale;
                return;
            }
            var scoped = ScopeRows().ToArray();
            var issues = scoped.Count(NeedsAttention);
            summary.Text = $"{list.Items.Count} of {scoped.Length} rows shown · {issues} need attention";
            var missing = scoped.Count(row => row.State == MaterialAuditState.Missing && !row.MaterialOptional);
            var invalid = scoped.Count(row => row.State == MaterialAuditState.Invalid && !row.MaterialOptional);
            var unavailable = scoped.Count(row => row.State == MaterialAuditState.Unavailable && !row.MaterialOptional);
            var missingThickness = scoped.Count(row => row.NeedsThickness);
            if (missing > 0) summary.Text += $" · {missing} missing material";
            if (invalid > 0) summary.Text += $" · {invalid} invalid material";
            if (unavailable > 0) summary.Text += $" · {unavailable} unavailable";
            if (missingThickness > 0) summary.Text += $" · {missingThickness} need thickness";
        }

        private void ShowSelection()
        {
            var selected = SelectedRows();
            var row = selected.Length == 1 ? selected[0] : null;
            var current = !busy && stale == null;
            var assignable = selected.Count(CanAssign);
            refresh.Enabled = assignCurrent.Enabled = !busy;
            selectMissing.Enabled = current && hasMissingMaterials;
            assign.Enabled = current && selected.Length > 0 && assignable == selected.Length;
            select.Enabled = current && row != null && !string.IsNullOrEmpty(row.BodyId);
            thickness.Enabled = current && selected.Length>0 && selected.All(CanSetSheetThickness);
            massMaterial.Visible = selected.Length>0 && selected.All(r=>CoiloverMassMaterial.IsCoilover(FindPhysicalGroup(r.GroupId)?.MvpRole));
            massMaterial.Enabled = current && massMaterial.Visible && selected.All(r=>!string.IsNullOrEmpty(r.BodyId) &&
                FindPhysicalGroup(r.GroupId)?.MassPolicy=="cad");
            details.Text = row != null ? Detail(row) : SelectionDetail(selected, assignable);
        }

        private static string SelectionDetail(MaterialAuditRow[] selected, int assignable)
        {
            if (selected.Length == 0) return "Select one or more rows to assign a material.";
            var message = $"{selected.Length} rows selected.";
            if (assignable != selected.Length) message += " Select resolved CAD bodies to assign a material.";
            if (selected.Any(row => row.IsSurface)) message += " Each sheet uses its owning part configuration’s material.";
            if (selected.Any(row => row.NeedsThickness)) message += " Enter thickness for the sheets flagged in the audit.";
            return message;
        }

        private IEnumerable<MaterialAuditRow> ScopeRows() => rows.Where(((Scope)scope.SelectedItem ?? frameScope).Includes);
        private MaterialAuditRow[] SelectedRows() => list.SelectedItems.Cast<ListViewItem>().Select(item => (MaterialAuditRow)item.Tag).ToArray();
        private static (string Group, string Body) Key(MaterialAuditRow row) => (row.GroupId, row.BodyId);
        private static bool NeedsAttention(MaterialAuditRow row) => row.NeedsThickness || !row.MaterialOptional &&
            (row.State != MaterialAuditState.Ready || row.OwningPartSaved == false);
        private static bool CanAssign(MaterialAuditRow row) => !string.IsNullOrWhiteSpace(row.BodyId) && row.State != MaterialAuditState.Unavailable;
        private static bool IsMissingMaterial(MaterialAuditRow row) => CanAssign(row) && row.State == MaterialAuditState.Missing && !row.MaterialOptional;

        private static string Status(MaterialAuditRow row)
        {
            if(row.ProjectMassMaterial!=null)return row.NeedsThickness?"Needs thickness":"Project mass";
            if (row.MaterialOptional) return "Optional";
            switch (row.State)
            {
                case MaterialAuditState.Missing: return row.NeedsThickness ? "Missing inputs" : "Missing material";
                case MaterialAuditState.Invalid: return "Invalid material";
                case MaterialAuditState.Unavailable: return "Unavailable";
                default: return row.NeedsThickness ? "Needs thickness" : row.OwningPartSaved == false ? "Live / save part" : "Ready";
            }
        }

        private static string Source(MaterialAuditRow row)
        {
            if(row.ProjectMassMaterial!=null)return "Project mass";
            if (string.IsNullOrEmpty(row.MaterialName)) return "";
            if (row.Assignment == "inherited part") return "Part";
            return row.Assignment == "body" ? "Body" : "";
        }

        private static string Detail(MaterialAuditRow row)
        {
            var lines = new List<string> { string.Join(" / ", new[] { row.GroupName, row.Component, row.Body }
                .Where(value => !string.IsNullOrWhiteSpace(value))) };
            if(row.ProjectMassMaterial!=null)lines.Add("Project mass material: "+row.ProjectMassMaterial);
            if (!string.IsNullOrWhiteSpace(row.Configuration)) lines.Add("Configuration " + row.Configuration);
            if (!string.IsNullOrWhiteSpace(row.MaterialName))
            {
                var source = row.ProjectMassMaterial==null ? Source(row) : "SolidWorks " + row.Assignment;
                var database = Path.GetFileNameWithoutExtension(row.Database);
                lines.Add(string.Join(" · ", new[] { row.MaterialName, source, database }.Where(value => !string.IsNullOrWhiteSpace(value))));
            }
            if (!string.IsNullOrWhiteSpace(row.MaterialUse)) lines.Add(row.MaterialUse);
            if (!string.IsNullOrWhiteSpace(row.Issue)) lines.Add(row.Issue);
            if (row.OwningPartSaved == false && row.MaterialName != null)
                lines.Add("The owning part has unsaved changes. Use SolidWorks Save All, then Refresh to confirm this assignment is saved.");
            if (row.IsSurface) lines.Add("Assign material changes the owning SolidWorks part configuration. Other bodies in that configuration can inherit it.");
            if (row.Material?.Density != null && row.Material.Young != null && row.Material.Poisson != null)
            {
                lines.Add(string.Format(CultureInfo.CurrentCulture, "Density {0:G6} kg/m³ · E {1:G6} GPa · Poisson ratio {2:G6}",
                    row.Material.Density.Value, row.Material.Young.Value / 1e9, row.Material.Poisson.Value));
            }
            if (row.Material?.Shear != null && row.Material.Yield != null && row.Material.Ultimate != null)
            {
                lines.Add(string.Format(CultureInfo.CurrentCulture, "G {0:G6} GPa · Yield {1:G6} MPa · Tensile {2:G6} MPa",
                    row.Material.Shear.Value / 1e9, row.Material.Yield.Value / 1e6, row.Material.Ultimate.Value / 1e6));
            }
            return string.Join(Environment.NewLine, lines);
        }

        private static bool Matches(MaterialAuditRow row, string[] terms)
        {
            if (terms.Length == 0) return true;
            var text = string.Join(" ", row.GroupName, row.Component, row.Body, row.Configuration, row.MaterialName, row.ProjectMassMaterial, Source(row), Status(row), row.Issue);
            return terms.All(term => text.IndexOf(term, StringComparison.CurrentCultureIgnoreCase) >= 0);
        }

        private void FitColumns()
        {
            if (list.Columns.Count == 0) return;
            var available = list.ClientSize.Width - SystemInformation.VerticalScrollBarWidth;
            if (available < 633)
            {
                var width = Math.Max(220, available);
                list.Columns[0].Width = width * 26 / 100;
                list.Columns[1].Width = width * 17 / 100;
                list.Columns[2].Width = Math.Min(105, Math.Max(84, width * 27 / 100));
                list.Columns[3].Width = width - list.Columns[0].Width - list.Columns[1].Width - list.Columns[2].Width;
                list.Columns[4].Width = 0;
                return;
            }
            var shared = (available - 633) / 3;
            list.Columns[0].Width = 160 + shared;
            list.Columns[1].Width = 123 + shared;
            list.Columns[2].Width = 105;
            list.Columns[3].Width = 170 + shared;
            list.Columns[4].Width = 75;
        }

        private static Button MakeButton(string name, string text) => new Button { Name = name, Text = text, AutoSize = true };
        private static FlowLayoutPanel Flow() => new FlowLayoutPanel { Dock = DockStyle.Fill, AutoSize = true, WrapContents = true };
    }
}
