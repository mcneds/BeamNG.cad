using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Threading;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using ISldWorks = SolidWorks.Interop.sldworks.ISldWorks;

namespace BeamNG.Cad.UI
{
    internal sealed class MaterialPicker : HandbookForm
    {
        private readonly TextBox search = new TextBox
        {
            Name = "MaterialPickerSearch",
            AccessibleName = "Search materials by name, category or library",
            Dock = DockStyle.Fill
        };

        private readonly ListView choices = new ListView
        {
            Name = "MaterialPickerChoices", AccessibleName = "SolidWorks materials",
            View = View.Details, FullRowSelect = true, MultiSelect = false,
            HideSelection = false, ShowItemToolTips = true, Dock = DockStyle.Fill
        };

        private readonly Button apply = new Button
        {
            Name = "MaterialPickerApply", Text = "Apply", AutoSize = true, Enabled = false
        };

        private readonly Label matches = new Label { AutoSize = true, Dock = DockStyle.Fill };
        private readonly List<ListViewItem> rows;

        public NativeMaterialChoice Choice { get; private set; }

        public MaterialPicker(IReadOnlyList<NativeMaterialChoice> available, IReadOnlyList<string> warnings, int targetCount)
            : this(available, warnings, targetCount, null) { }

        public MaterialPicker(IReadOnlyList<NativeMaterialChoice> available, IReadOnlyList<string> warnings, int targetCount,
            IReadOnlyList<string> targetScope)
        {
            var hasTargetScope = targetScope?.Count > 0;
            Name = "MaterialPicker";
            Text = "Set SolidWorks material";
            StartPosition = FormStartPosition.CenterParent;
            ShowInTaskbar = false;
            MinimizeBox = MaximizeBox = false;
            ClientSize = new Size(710, hasTargetScope ? 580 : 465);
            MinimumSize = new Size(510, hasTargetScope ? 465 : 335);

            var layout = new TableLayoutPanel
            {
                Dock = DockStyle.Fill, ColumnCount = 1, RowCount = hasTargetScope ? 8 : 6, Padding = new Padding(12)
            };
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent, 100));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.Controls.Add(new Label
            {
                Text = hasTargetScope ? "Choose a material for the targets below." :
                    "Search materials for " + targetCount + (targetCount == 1 ? " solid body" : " solid bodies"),
                AutoSize = true
            }, 0, 0);
            layout.Controls.Add(search, 0, 1);
            layout.Controls.Add(choices, 0, 2);
            layout.Controls.Add(matches, 0, 3);
            if (warnings.Count > 0)
            {
                layout.Controls.Add(new TextBox
                {
                    Name = "MaterialPickerWarnings", AccessibleName = "Material library issues",
                    Text = string.Join(Environment.NewLine, warnings),
                    Multiline = true, ReadOnly = true, ScrollBars = ScrollBars.Vertical,
                    Height = 60, Dock = DockStyle.Fill
                }, 0, 4);
            }
            if (hasTargetScope)
            {
                layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
                layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
                layout.Controls.Add(new Label { Text = "Material assignment scope", AutoSize = true }, 0, 5);
                layout.Controls.Add(new TextBox
                {
                    Name = "MaterialPickerTargetScope", AccessibleName = "Material assignment scope",
                    Text = string.Join(Environment.NewLine, targetScope), Multiline = true, ReadOnly = true,
                    WordWrap = true, ScrollBars = ScrollBars.Vertical, Height = 112, Dock = DockStyle.Fill
                }, 0, 6);
            }

            var buttons = new FlowLayoutPanel
            {
                Dock = DockStyle.Fill, AutoSize = true, FlowDirection = FlowDirection.RightToLeft
            };
            var cancel = new Button
            {
                Name = "MaterialPickerCancel", Text = "Cancel", AutoSize = true,
                DialogResult = DialogResult.Cancel
            };
            buttons.Controls.Add(cancel);
            buttons.Controls.Add(apply);
            layout.Controls.Add(buttons, 0, layout.RowCount - 1);
            Controls.Add(layout);
            AcceptButton = apply;
            CancelButton = cancel;

            choices.Columns.Add("Material", 240);
            choices.Columns.Add("Category", 220);
            choices.Columns.Add("Library", 185);
            rows = available.OrderBy(choice => choice.Name, StringComparer.CurrentCultureIgnoreCase)
                .ThenBy(choice => choice.Category, StringComparer.CurrentCultureIgnoreCase)
                .ThenBy(choice => choice.Database, StringComparer.OrdinalIgnoreCase)
                .Select(choice => new ListViewItem(new[]
                {
                    choice.Name, choice.Category ?? "", Path.GetFileNameWithoutExtension(choice.Database)
                }) { Tag = choice, ToolTipText = choice.Database })
                .ToList();

            search.TextChanged += (sender, args) => Filter();
            choices.SelectedIndexChanged += (sender, args) => apply.Enabled = choices.SelectedItems.Count == 1;
            if (!hasTargetScope) choices.DoubleClick += (sender, args) => Apply();
            apply.Click += (sender, args) => Apply();
            Shown += (sender, args) =>
            {
                if (choices.Items.Count == 1) choices.Items[0].Selected = true;
                apply.Enabled = choices.SelectedItems.Count == 1;
                search.Focus();
            };
            Filter();
        }

        private void Filter()
        {
            var terms = search.Text.Split((char[])null, StringSplitOptions.RemoveEmptyEntries);
            var visible = terms.Length == 0 ? rows.ToArray() : rows.Where(row => terms.All(term =>
                row.Text.IndexOf(term, StringComparison.CurrentCultureIgnoreCase) >= 0 ||
                row.SubItems[1].Text.IndexOf(term, StringComparison.CurrentCultureIgnoreCase) >= 0 ||
                row.SubItems[2].Text.IndexOf(term, StringComparison.CurrentCultureIgnoreCase) >= 0)).ToArray();

            choices.BeginUpdate();
            try
            {
                choices.Items.Clear();
                choices.Items.AddRange(visible);
                if (visible.Length == 1) visible[0].Selected = true;
            }
            finally { choices.EndUpdate(); }
            apply.Enabled = choices.SelectedItems.Count == 1;
            matches.Text = rows.Count == 0 ? "No assignable materials are available in the registered SolidWorks libraries."
                : visible.Length == 0 ? "No matches. Try another name, category or library."
                : visible.Length + (visible.Length == 1 ? " material" : " materials");
        }

        private void Apply()
        {
            if (choices.SelectedItems.Count != 1) return;
            Choice = (NativeMaterialChoice)choices.SelectedItems[0].Tag;
            DialogResult = DialogResult.OK;
        }

        internal static NativeMaterialChoice Pick(Form owner, ISldWorks app, int targetCount, Action<string> report)
            => Pick(owner, app, targetCount, report, null);

        internal static NativeMaterialChoice Pick(Form owner, ISldWorks app, int targetCount, Action<string> report,
            IReadOnlyList<string> targetScope)
        {
            var elapsed = Stopwatch.StartNew();
            var catalog = MaterialDatabaseCatalog.Capture(app);
            var choices = catalog.GetChoices();
            using (var picker = new MaterialPicker(choices, catalog.CatalogueWarnings, targetCount, targetScope))
            {
                report("Material catalogue and picker setup: " + elapsed.ElapsedMilliseconds + " ms.");
                foreach (var warning in catalog.CatalogueWarnings) report(warning);
                elapsed.Restart();
                var previousContext = SynchronizationContext.Current;
                try { return picker.ShowDialog(owner) == DialogResult.OK ? picker.Choice : null; }
                finally
                {
                    SynchronizationContext.SetSynchronizationContext(previousContext);
                    report("Material picker open: " + elapsed.ElapsedMilliseconds + " ms (including selection time).");
                }
            }
        }
    }
}
