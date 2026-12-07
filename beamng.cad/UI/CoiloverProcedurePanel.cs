using System;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class CoiloverProcedurePanel : FlowLayoutPanel
    {
        private static readonly (string Key, string Label, bool DualOnly)[] ReferenceSlots =
        {
            ("housing_seat", "Housing spring seat face", false),
            ("shaft_seat", "Shaft spring seat face", false),
            ("axis", "Shock axis", true),
            ("housing_datum", "Housing separator datum face", true),
            ("separator_datum", "Separator datum face", true),
            ("housing_concentric", "Housing concentric reference", true),
            ("separator_concentric", "Separator concentric reference", true),
            ("separator_housing_seat", "Separator seat toward housing", true),
            ("separator_shaft_seat", "Separator seat toward shaft", true),
            ("main_original", "Original main spring body", false),
            ("tender_original", "Original tender spring body", true),
            ("main_donor", "Main spring appearance donor", false),
            ("tender_donor", "Tender spring appearance donor", true),
        };

        private readonly CheckBox enabled = new CheckBox { Name = "GenerateCoiloverSprings", Text = "Generate spring geometry", AutoSize = true };
        private readonly Label nativeSpring = new Label { Name = "CoiloverSpringAppearanceStatus", AutoSize = true };
        private readonly FlowLayoutPanel editor = Stack();
        private readonly Label note = new Label { AutoSize = true };
        private readonly Label tenderLabel = new Label { Text = "Tender spring location", AutoSize = true };
        private readonly ComboBox tenderSide = new ComboBox { Name = "CoiloverTenderSide", AccessibleName = "Tender spring location", DropDownStyle = ComboBoxStyle.DropDownList };
        private readonly Label spacingLabel = new Label { Text = "Visual separator spacing (mm)", AutoSize = true };
        private readonly NumericUpDown spacing = new NumericUpDown
        {
            Name = "CoiloverSeparatorDatumDistance", AccessibleName = "Visual separator spacing in millimetres",
            Maximum = 5000, DecimalPlaces = 3, Width = 100
        };
        private readonly Label spacingHint = new Label { Text = "Distance between the housing and separator datum faces. Zero keeps the legacy shared crossover value.", AutoSize = true };
        private readonly HelixFields main = new HelixFields("Main spring", "Main"), tender = new HelixFields("Tender spring", "Tender");
        private readonly ComboBox references = new ComboBox { Name = "CoiloverGeometryReference", AccessibleName = "Spring geometry reference", DropDownStyle = ComboBoxStyle.DropDownList, FormattingEnabled = true };
        private readonly Label referenceStatus = new Label { Name = "CoiloverGeometryReferenceStatus", AutoSize = true };
        private readonly FlowLayoutPanel actions = new FlowLayoutPanel { AutoSize = true };
        private readonly Button show, clear;
        private readonly Button save = new Button { Name = "SaveCoiloverGeometry", Text = "Save spring geometry settings", AutoSize = true };
        private ComponentDefinition owner;
        private string previousOwner;
        private string document, configuration;
        private (string Side, double? SeparatorDistance, (double Mean, double Wire, double Turns, string Winding, bool Copy) Main,
            (double Mean, double Wire, double Turns, string Winding, bool Copy) Tender) savedSettings;
        private bool loading;

        internal event Action<bool> EnabledRequested;
        internal event Action SettingsRequested;
        internal event Action<string> CaptureRequested, ShowRequested, ClearRequested;
        internal event Action GuideSelectionChanged;

        internal CoiloverProcedurePanel()
        {
            AutoSize = true;
            FlowDirection = FlowDirection.TopDown;
            WrapContents = false;
            Controls.AddRange(new Control[] { enabled, nativeSpring, editor });
            tenderSide.Items.AddRange(new object[] { "Housing side", "Shaft side" });
            editor.Controls.AddRange(new Control[] { note, tenderLabel, tenderSide, spacingLabel, spacing, spacingHint, main, tender, save, references, referenceStatus, actions });
            AddAction("CaptureCoiloverReference", "Capture selection", () => CaptureRequested?.Invoke(CurrentKey));
            show = AddAction("ShowCoiloverReference", "Show selection", () => ShowRequested?.Invoke(CurrentKey));
            clear = AddAction("ClearCoiloverReference", "Clear selection", () => ClearRequested?.Invoke(CurrentKey));
            enabled.CheckedChanged += (s, e) =>
            {
                if (loading) return;
                var requested = enabled.Checked;
                // The parent may cancel the save while resolving another draft.
                loading = true;
                try { enabled.Checked = CoiloverAppearance.IsProcedural(owner); }
                finally { loading = false; }
                EnabledRequested?.Invoke(requested);
            };
            references.Format += (s, e) =>
            {
                if (e.ListItem is ValueTuple<string, string, bool> slot)
                {
                    var pick = SavedPick(slot.Item1);
                    var status = "";
                    if (pick != null) status = NeedsRecapture(pick) ? " (recapture)" : " (saved)";
                    else if (slot.Item1.EndsWith("_original", StringComparison.Ordinal)) status = " (required)";
                    var optional = slot.Item1 == "housing_datum" || slot.Item1 == "separator_datum" ? " (optional)" : "";
                    e.Value = slot.Item2 + optional + status;
                }
            };
            references.SelectedIndexChanged += (s, e) =>
            {
                if (loading) return;
                UpdateReferenceStatus();
                GuideSelectionChanged?.Invoke();
            };
            tenderSide.SelectedIndexChanged += (s, e) =>
            {
                if (!loading) GuideSelectionChanged?.Invoke();
            };
            save.Click += (s, e) => SettingsRequested?.Invoke();
        }

        private string CurrentKey => references.SelectedItem is ValueTuple<string, string, bool> slot ? slot.Item1 : null;
        internal static string ReferenceLabel(string key) => ReferenceSlots.Single(slot => slot.Key == key).Label;
        internal (string Key, string Label, bool Generated, bool Dual, bool TenderAtShaft) GuideSelection
        {
            get
            {
                var slot = references.SelectedItem is ValueTuple<string, string, bool> selected ? selected : default;
                return (slot.Item1, slot.Item2, enabled.Checked, CoiloverAppearance.IsDual(owner), tenderSide.SelectedIndex == 1);
            }
        }

        internal void ReadSettings(CoiloverProcedure settings)
        {
            settings.TenderSide = tenderSide.SelectedIndex == 1 ? "shaft" : "housing";
            if (CoiloverAppearance.IsDual(owner)) settings.SeparatorDatumDistanceM = spacing.Value == 0 ? (double?)null : (double)spacing.Value / 1000;
            settings.Main = main.Read();
            settings.Tender = tender.Read();
        }

        internal string ReviewMeasurement(IWin32Window parent, string key, CoiloverMeasuredGeometry measurement)
        {
            var appearanceNote = measurement.VariablePitch
                ? "This coil has variable pitch. The generated spring will use even spacing."
                : null;
            string WithAppearanceNote(string message) => appearanceNote == null ? message : message + " " + appearanceNote;
            var isMain = key == "main_original";
            var fields = isMain ? main : tender;
            var stage = isMain ? "main spring" : "tender spring";
            var current = fields.Read();
            var currentValues = DisplayGeometry(current);
            var measuredValues = DisplayGeometry(measurement.Geometry);
            if (!measurement.HasTurns) measuredValues[2] = currentValues[2];
            if (currentValues.SequenceEqual(measuredValues))
                return WithAppearanceNote(measurement.HasTurns
                    ? "The measured " + stage + " matches the current fields."
                    : "The measured " + stage + " diameters and winding match. Review the turn count separately.");

            var hasEnteredDimensions = current.MeanDiameterM != 0 || current.WireDiameterM != 0 ||
                (measurement.HasTurns && current.Turns != 0);
            if (!measurement.HasTurns) measuredValues[2] = "Keep current value";
            else if (measurement.EstimatedTurns) measuredValues[2] += " (estimated)";
            if (hasEnteredDimensions && !ConfirmMeasurement(parent, stage, currentValues, measuredValues, appearanceNote))
                return "Kept the current " + stage + " geometry.";

            fields.ApplyMeasurement(measurement);
            return WithAppearanceNote(measurement.HasTurns
                ? "Review the measured " + stage + " values, then click Save spring geometry settings."
                : "Review the measured " + stage + " diameters and winding. Enter or review the turn count, then save the spring geometry settings.");
        }

        private static string[] DisplayGeometry(CoiloverHelixSpec values) => new[]
        {
            (values.MeanDiameterM * 1000).ToString("0.000"),
            (values.WireDiameterM * 1000).ToString("0.000"),
            values.Turns.ToString("0.000"),
            values.Winding == "left" ? "Left-hand" : "Right-hand"
        };

        private static bool ConfirmMeasurement(IWin32Window parent, string stage, string[] current, string[] measured, string appearanceNote)
        {
            using var dialog = new HandbookForm
            {
                Name = "ReviewCoiloverMeasurement", Text = "Replace " + stage + " geometry?",
                StartPosition = FormStartPosition.CenterParent, FormBorderStyle = FormBorderStyle.FixedDialog,
                MinimizeBox = false, MaximizeBox = false, ShowInTaskbar = false,
                AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, AutoScaleMode = AutoScaleMode.Font
            };
            var table = new TableLayoutPanel
            {
                AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                Padding = new Padding(12), ColumnCount = 3, RowCount = 6
            };
            void AddLabel(string text, int column, int row) => table.Controls.Add(new Label
            {
                Text = text, AutoSize = true, Margin = new Padding(4, 5, 14, 5)
            }, column, row);
            AddLabel("Current", 1, 0);
            AddLabel("Measured", 2, 0);
            var labels = new[] { "Mean coil diameter (mm)", "Wire diameter (mm)", "Turns", "Winding" };
            for (var i = 0; i < labels.Length; i++)
            {
                AddLabel(labels[i], 0, i + 1);
                AddLabel(current[i], 1, i + 1);
                AddLabel(measured[i], 2, i + 1);
            }
            var keep = new Button { Name = "KeepSpringGeometry", Text = "Keep current values", AutoSize = true, DialogResult = DialogResult.No };
            var replace = new Button { Name = "UseMeasuredSpringGeometry", Text = "Use measured values", AutoSize = true, DialogResult = DialogResult.Yes };
            var actions = new FlowLayoutPanel { Anchor = AnchorStyles.Right, AutoSize = true, WrapContents = false, Margin = new Padding(0, 8, 0, 0) };
            actions.Controls.AddRange(new Control[] { keep, replace });
            var actionRow = 5;
            if (appearanceNote != null)
            {
                var note = new Label
                {
                    Name = "CoiloverMeasurementApproximation", Text = appearanceNote, AutoSize = true,
                    Margin = new Padding(4, 5, 4, 5), MaximumSize = new Size(340, 0)
                };
                table.RowCount++;
                table.Controls.Add(note, 0, actionRow++);
                table.SetColumnSpan(note, 3);
            }
            table.Controls.Add(actions, 0, actionRow);
            table.SetColumnSpan(actions, 3);
            dialog.Controls.Add(table);
            dialog.AcceptButton = dialog.CancelButton = keep;
            dialog.ActiveControl = keep;
            return dialog.ShowDialog(parent) == DialogResult.Yes;
        }

        internal void SetSelectionContext(string document, string configuration)
        {
            this.document = document;
            this.configuration = configuration;
        }

        internal void SetComponent(ComponentDefinition component)
        {
            loading = true;
            try
            {
                var key = CurrentKey;
                owner = component;
                var procedure = component?.AppearanceCoilover?.Procedure;
                var settings = (procedure?.TenderSide ?? "housing", procedure?.SeparatorDatumDistanceM,
                    HelixFields.Key(procedure?.Main), HelixFields.Key(procedure?.Tender));
                if (previousOwner != component?.Id || settings != savedSettings)
                {
                    tenderSide.SelectedIndex = settings.Item1 == "shaft" ? 1 : 0;
                    var distance = settings.Item2.GetValueOrDefault() * 1000;
                    spacing.Value = double.IsNaN(distance) ? 0 : (decimal)Math.Max(0, Math.Min((double)spacing.Maximum, distance));
                    main.Load(procedure?.Main);
                    tender.Load(procedure?.Tender);
                    previousOwner = component?.Id;
                    savedSettings = settings;
                }
                var dual = CoiloverAppearance.IsDual(component);
                enabled.Checked = CoiloverAppearance.IsProcedural(component);
                editor.Visible = enabled.Checked;
                nativeSpring.Visible = !CoiloverAppearance.IsConfigured(component);
                nativeSpring.Text = enabled.Checked
                    ? "The modelled springs stay in use until the generated spring setup is complete."
                    : "The modelled springs provide the default appearance.";
                tenderLabel.Visible = tenderSide.Visible = tender.Visible = dual;
                spacingLabel.Visible = spacing.Visible = spacingHint.Visible = dual;
                note.Text = dual
                    ? "Capture both original spring bodies, the spring seats, the shock axis and the concentric references to replace the modelled coils."
                    : "Capture the original spring body and both seat faces to replace the modelled coil.";
                var slots = ReferenceSlots.Where(slot => dual || !slot.DualOnly).ToArray();
                references.Items.Clear();
                foreach (var slot in slots) references.Items.Add(slot);
                references.SelectedIndex = Math.Max(0, Array.FindIndex(slots, slot => slot.Key == key));
                UpdateReferenceStatus();
            }
            finally { loading = false; }
            GuideSelectionChanged?.Invoke();
        }

        internal void FitWidth(int width)
        {
            var available = Math.Max(150, width - Margin.Horizontal - editor.Margin.Horizontal);
            MaximumSize = editor.MaximumSize = actions.MaximumSize = new Size(available, 0);
            nativeSpring.MaximumSize = note.MaximumSize = spacingHint.MaximumSize = referenceStatus.MaximumSize = new Size(available - 6, 0);
            references.Width = tenderSide.Width = Math.Min(360, available - 6);
            main.FitWidth(available);
            tender.FitWidth(available);
        }

        private void UpdateReferenceStatus()
        {
            var key = CurrentKey;
            var picked = SavedPick(key);
            var stale = picked != null && NeedsRecapture(picked);
            referenceStatus.Text = picked == null
                ? (key == "axis" ? CoiloverSeatGeometry.ShockAxisSelectionHint : "No selection saved.")
                : stale
                ? "Capture this reference in the current shock assignment's assembly and configuration."
                : "Saved: " + picked.Name;
            clear.Enabled = picked != null;
            show.Enabled = picked != null && !stale;
        }

        private bool NeedsRecapture(CoiloverReference picked) =>
            (document != null && !ComponentAssignments.SameDocument(document, picked.Document)) ||
            (configuration != null && configuration != picked.Configuration);

        private CoiloverReference SavedPick(string key)
        {
            var picks = owner?.AppearanceCoilover?.Procedure?.Picks;
            return key != null && picks != null && picks.TryGetValue(key, out var value) ? value : null;
        }

        private Button AddAction(string name, string label, Action action)
        {
            var button = new Button { Name = name, Text = label, AutoSize = true };
            button.Click += (s, e) => action();
            actions.Controls.Add(button);
            return button;
        }

        private static FlowLayoutPanel Stack() => new FlowLayoutPanel { AutoSize = true, FlowDirection = FlowDirection.TopDown, WrapContents = false };

        private sealed class HelixFields : FlowLayoutPanel
        {
            private readonly NumericUpDown mean, wire, turns;
            private readonly Label turnsLabel;
            private readonly ComboBox winding;
            private readonly CheckBox copy;

            internal HelixFields(string label, string prefix)
            {
                AutoSize = true;
                FlowDirection = FlowDirection.TopDown;
                WrapContents = false;
                Controls.Add(new Label { Text = label, AutoSize = true, Font = SystemFonts.CaptionFont });
                mean = Number(prefix + "MeanDiameter", new Label { Text = "Mean coil diameter (mm)" });
                wire = Number(prefix + "WireDiameter", new Label { Text = "Wire diameter (mm)" });
                turnsLabel = new Label { Name = prefix + "TurnsLabel", Text = "Turns" };
                turns = Number(prefix + "Turns", turnsLabel, 100);
                turns.ValueChanged += (s, e) => SetTurnsEstimated(false);
                winding = new ComboBox { Name = prefix + "Winding", AccessibleName = "Winding", DropDownStyle = ComboBoxStyle.DropDownList, Width = 105 };
                winding.Items.AddRange(new object[] { "Right-hand", "Left-hand" });
                Controls.Add(winding);
                copy = new CheckBox { Name = prefix + "CopySpringAppearance", Text = "Copy model spring appearance", AutoSize = true };
                Controls.Add(copy);
            }

            private NumericUpDown Number(string name, Label label, decimal maximum = 100000)
            {
                label.AutoSize = true;
                Controls.Add(label);
                var input = new NumericUpDown { Name = name, AccessibleName = label.Text, DecimalPlaces = 3, Maximum = maximum, Increment = 0.1m, Width = 105 };
                Controls.Add(input);
                return input;
            }

            internal static (double Mean, double Wire, double Turns, string Winding, bool Copy) Key(CoiloverHelixSpec spec) =>
                (spec?.MeanDiameterM ?? 0, spec?.WireDiameterM ?? 0, spec?.Turns ?? 0, spec?.Winding ?? "right", spec?.CopyAppearance ?? false);

            internal CoiloverHelixSpec Read() => new CoiloverHelixSpec
            {
                MeanDiameterM = (double)mean.Value / 1000,
                WireDiameterM = (double)wire.Value / 1000,
                Turns = (double)turns.Value,
                Winding = winding.SelectedIndex == 1 ? "left" : "right",
                CopyAppearance = copy.Checked,
            };

            internal void Load(CoiloverHelixSpec spec)
            {
                LoadGeometry(spec);
                copy.Checked = spec?.CopyAppearance == true;
            }

            internal void ApplyMeasurement(CoiloverMeasuredGeometry measurement) =>
                LoadGeometry(measurement.Geometry, measurement.HasTurns, measurement.EstimatedTurns);

            private void LoadGeometry(CoiloverHelixSpec spec, bool updateTurns = true, bool estimatedTurns = false)
            {
                var value = Key(spec);
                SetNumber(mean, value.Mean * 1000);
                SetNumber(wire, value.Wire * 1000);
                if (updateTurns)
                {
                    SetNumber(turns, value.Turns);
                    SetTurnsEstimated(estimatedTurns);
                }
                winding.SelectedIndex = value.Winding == "left" ? 1 : 0;
            }

            private void SetTurnsEstimated(bool estimated) => turns.AccessibleName = turnsLabel.Text = estimated ? "Turns (estimated)" : "Turns";

            private static void SetNumber(NumericUpDown control, double value) =>
                control.Value = double.IsNaN(value) ? 0 : (decimal)Math.Max(0, Math.Min((double)control.Maximum, value));

            internal void FitWidth(int width) => MaximumSize = new Size(Math.Max(0, width - Margin.Horizontal), 0);
        }
    }
}
