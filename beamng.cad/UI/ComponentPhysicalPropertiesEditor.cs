using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentPhysicalPropertiesEditor : UserControl
    {
        private sealed class Choice
        {
            public string Id { get; }
            public string Label { get; }

            public Choice(string id, string label)
            {
                Id = id;
                Label = label;
            }
        }

        private readonly ComboBox surfaceMass = Picker("SurfaceMassMode", "Surface weight", 230);
        private readonly NumericUpDown thickness = Number("SurfaceThickness", "Thickness mm", 1000);
        private readonly ComboBox sheetMaterial = Picker("SurfaceMaterialFallback", "Unassigned sheet material", 270);
        private readonly ComboBox representation = Picker("ComponentRepresentation", "Component physics", 190);
        private readonly ComboBox massPolicy = Picker("ComponentMassPolicy", "Mass contribution", 210);
        private readonly NumericUpDown customMass = Number("CustomMassKg", "Custom mass kg", 100000);
        private readonly ComboBox visualParent = Picker("VisualParent", "Visual parent", 210);
        private readonly ComboBox visualMember = Picker("VisualParentMember", "Moving parent member", 210);
        private VehicleProject project;
        private ComponentDefinition currentGroup;
        private string groupId;
        private string savedMember;
        private bool loading;
        private (string SurfaceMassMode, double Thickness, string SheetMaterial, string Representation, string MassPolicy, double CustomMassKg,
            string ParentId, string MemberId) baseline;

        public event Action Changed;

        public bool HasChanges => !loading && groupId != null && (Values != baseline || WheelRolesChanged);
        internal bool IsPhysical => representation.SelectedIndex != 1;
        internal string DraftIssue => WheelDraftIssue ?? FrameAttachmentIssue(currentGroup);
        internal string StiffPanelIssue
        {
            get
            {
                var values = Values;
                if (values.Thickness <= 0) return "Enter the panel thickness in Physical properties.";
                if (values.MassPolicy == "exclude" || (values.MassPolicy == "cad" && values.SurfaceMassMode == "ignore"))
                    return "Choose CAD sheet mass or a custom panel mass in Physical properties.";
                if (values.MassPolicy == "custom" && values.CustomMassKg <= 0)
                    return "Enter a positive custom panel mass in Physical properties.";
                return null;
            }
        }

        private string FrameAttachmentIssue(ComponentDefinition group)
        {
            if (group == null || (!group.WeldedToFrame && !group.FixedToFrame)) return null;
            var values = Values;
            if (values.Representation == "visual_only") return "Keep this group physical or change its mode in Frame attachments first.";
            if (group.WeldedToFrame && (values.MassPolicy != "cad" || values.SurfaceMassMode == "ignore"))
                return "Welded panels require CAD material mass. Enter thickness for sheet bodies.";
            if (group.FixedToFrame && (values.MassPolicy == "exclude" ||
                values.MassPolicy == "custom" && values.CustomMassKg <= 0 ||
                values.MassPolicy == "cad" && values.SurfaceMassMode == "ignore" && !group.IsFixedDrivelineHousing))
                return "Fixed attachments require CAD mass or a positive custom mass.";
            return null;
        }

        private (string SurfaceMassMode, double Thickness, string SheetMaterial, string Representation, string MassPolicy, double CustomMassKg,
            string ParentId, string MemberId) Values => (
            surfaceMass.SelectedIndex == 1 ? "ignore" : "thickness", (double)thickness.Value / 1000, SelectedId(sheetMaterial),
            representation.SelectedIndex == 1 ? "visual_only" : "physical",
            massPolicy.SelectedIndex == 1 ? "custom" : massPolicy.SelectedIndex == 2 ? "exclude" : "cad",
            (double)customMass.Value, SelectedId(visualParent), SelectedId(visualMember));

        public ComponentPhysicalPropertiesEditor()
        {
            Name = "ComponentPhysicalPropertiesEditor";
            AutoSize = true;
            AutoSizeMode = AutoSizeMode.GrowAndShrink;
            Dock = DockStyle.Top;
            var fields = new TableLayoutPanel
            {
                Dock = DockStyle.Top, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, ColumnCount = 1
            };
            fields.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            var description = new Label
            {
                Text = "Solids use native CAD mass and material. For sheets, supply thickness and material, or exclude their mass.",
                AutoSize = true
            };
            fields.Controls.Add(description, 0, fields.RowCount++);
            AddField(fields, surfaceMass);
            AddField(fields, thickness);
            AddField(fields, sheetMaterial);
            AddField(fields, representation);
            AddField(fields, massPolicy);
            AddField(fields, customMass);
            AddField(fields, visualParent);
            AddField(fields, visualMember);
            var parentDescription = new Label
            {
                Text = "A visual-only group follows its physical parent without independent collision or breakaway. Its parent can carry its mass.",
                AutoSize = true
            };
            fields.Controls.Add(parentDescription, 0, fields.RowCount++);
            AddWheelSection(fields);
            Controls.Add(fields);
            ClientSizeChanged += (sender, args) =>
            {
                var width = Math.Max(1, ClientSize.Width - 8);
                description.MaximumSize = parentDescription.MaximumSize = new Size(width, 0);
            };

            surfaceMass.Items.AddRange(new object[] { "Use thickness + SolidWorks material", "Exclude surface mass" });
            sheetMaterial.Items.Add(new Choice("", "Require SolidWorks material"));
            sheetMaterial.Items.Add(new Choice(ComponentDefinition.Steel4130SheetMaterial, ComponentDefinition.Steel4130SheetMaterialLabel));
            representation.Items.AddRange(new object[] { "Physical component", "Visual only" });
            massPolicy.Items.AddRange(new object[] { "Use CAD / material mass", "Custom mass", "Exclude mass" });
            surfaceMass.SelectedIndexChanged += (sender, args) => NotifyChanged();
            thickness.ValueChanged += (sender, args) => NotifyChanged();
            sheetMaterial.SelectedIndexChanged += (sender, args) => NotifyChanged();
            representation.SelectedIndexChanged += (sender, args) => NotifyChanged();
            massPolicy.SelectedIndexChanged += (sender, args) => NotifyChanged();
            customMass.ValueChanged += (sender, args) => NotifyChanged();
            visualMember.SelectedIndexChanged += (sender, args) => NotifyChanged();
            visualParent.SelectedIndexChanged += (sender, args) =>
            {
                if (loading) return;
                loading = true;
                try { LoadVisualMembers(); }
                finally { loading = false; }
                NotifyChanged();
            };

            LoadGroup(null, null);
        }

        public void LoadGroup(VehicleProject project, ComponentDefinition group)
        {
            this.project = project;
            currentGroup = group;
            groupId = group?.Id;
            savedMember = group?.VisualParentMemberId;
            loading = true;
            try
            {
                var welded=group?.WeldedToFrame==true;
                var fixedToFrame=group?.FixedToFrame==true;
                representation.Enabled=!(welded||fixedToFrame)||group.Representation=="visual_only";
                surfaceMass.Enabled=!welded||group.SurfaceMassMode=="ignore";
                var validMassOptions=welded&&(string.IsNullOrEmpty(group.MassPolicy)||group.MassPolicy=="cad")
                    ?new[]{"Use CAD / material mass"}
                    :fixedToFrame&&group.MassPolicy!="exclude"?new[]{"Use CAD / material mass","Custom mass"}
                    :new[]{"Use CAD / material mass","Custom mass","Exclude mass"};
                massPolicy.Items.Clear();
                massPolicy.Items.AddRange(validMassOptions);
                surfaceMass.SelectedIndex = group?.SurfaceMassMode == "ignore" ? 1 : 0;
                thickness.Value = Clamp(thickness, (group?.Thickness ?? 0) * 1000);
                SelectId(sheetMaterial, group?.SurfaceMaterialFallback);
                representation.SelectedIndex = group?.Representation == "visual_only" ? 1 : 0;
                massPolicy.SelectedIndex = group?.MassPolicy == "custom" ? 1 : group?.MassPolicy == "exclude" ? 2 : 0;
                customMass.Value = Clamp(customMass, group?.CustomMassKg ?? 0);
                UpdateSheetMaterialEnabled();
                visualParent.Items.Clear();
                visualParent.Items.Add(new Choice("", "Choose a physical component"));
                if (group != null)
                    visualParent.Items.AddRange(project.Components.Where(candidate => candidate.Id != group.Id &&
                        (candidate.Representation != "visual_only" || candidate.Id == group.VisualParentId))
                        .Select(candidate => new Choice(candidate.Id, candidate.Name)).ToArray());
                SelectId(visualParent, group?.VisualParentId);
                LoadVisualMembers();
                LoadWheelBodies(group);
                baseline = Values;
                Enabled = group != null;
            }
            finally { loading = false; }
        }

        public void WriteTo(ComponentDefinition group) => WriteTo(group, changedOnly: true);

        internal void WriteAllTo(ComponentDefinition group) => WriteTo(group, changedOnly: false);

        private void WriteTo(ComponentDefinition group, bool changedOnly)
        {
            var attachmentIssue=FrameAttachmentIssue(group);
            if(attachmentIssue!=null)throw new InvalidOperationException(group.Name+": "+attachmentIssue);
            var values = Values;
            if (WheelBodyRole.IsWheel(group.MvpRole))
            {
                var issue = WheelDraftIssue;
                if (issue != null) throw new InvalidOperationException(group.Name + ": " + issue);
                if (WheelRolesChanged)
                {
                    var sameBodies = new HashSet<string>(group.BodyIds ?? Enumerable.Empty<string>())
                        .SetEquals(wheelRoles.Keys);
                    if (!sameBodies && changedOnly)
                        throw new InvalidOperationException(group.Name + ": CAD ownership changed. Reopen its physical properties.");
                    if (sameBodies) group.WheelBodyRoles = WheelRoleValues();
                }
            }
            if (!changedOnly || values.SurfaceMassMode != baseline.SurfaceMassMode) group.SurfaceMassMode = values.SurfaceMassMode;
            if (!changedOnly || values.Thickness != baseline.Thickness) group.Thickness = values.Thickness;
            if (!changedOnly || values.SheetMaterial != baseline.SheetMaterial)
                group.SurfaceMaterialFallback = string.IsNullOrEmpty(values.SheetMaterial) ? null : values.SheetMaterial;
            if (!changedOnly || values.Representation != baseline.Representation) group.Representation = values.Representation;
            if (!changedOnly || values.MassPolicy != baseline.MassPolicy) group.MassPolicy = values.MassPolicy;
            if (!changedOnly || values.CustomMassKg != baseline.CustomMassKg) group.CustomMassKg = values.CustomMassKg;
            if (!changedOnly || values.ParentId != baseline.ParentId) group.VisualParentId = values.ParentId;
            if (!changedOnly || values.ParentId != baseline.ParentId || values.MemberId != baseline.MemberId)
                group.VisualParentMemberId = values.MemberId;
        }

        public void FocusThickness()
        {
            if (thickness.Focus()) thickness.Select(0, thickness.Text.Length);
        }

        private void NotifyChanged()
        {
            if (loading) return;
            UpdateSheetMaterialEnabled();
            UpdateWheelFeedback();
            Changed?.Invoke();
        }

        private void UpdateSheetMaterialEnabled() => sheetMaterial.Enabled =
            currentGroup?.CanUseSheetMaterialFallback == true && surfaceMass.SelectedIndex == 0 && massPolicy.SelectedIndex == 0;

        private void LoadVisualMembers()
        {
            var owner = SelectedId(visualParent);
            visualMember.Items.Clear();
            visualMember.Items.Add(new Choice("", "Whole physical parent"));
            if (!string.IsNullOrEmpty(owner))
                visualMember.Items.AddRange(project.JointWorkspace.Members.Where(member => member.ComponentId == owner)
                    .Select(member => new Choice(member.Id, member.Name + " / " + member.Kind)).ToArray());
            SelectId(visualMember, savedMember);
        }

        private static string SelectedId(ComboBox field) => (field.SelectedItem as Choice)?.Id ?? "";

        private static void SelectId(ComboBox field, string id) =>
            field.SelectedItem = field.Items.Cast<Choice>().FirstOrDefault(item => item.Id == id) ?? field.Items[0];

        private static Label AddField(TableLayoutPanel fields, Control input)
        {
            var label = new Label { Text = input.AccessibleName, AutoSize = true, Margin = new Padding(3, 6, 3, 0) };
            fields.Controls.Add(label, 0, fields.RowCount++);
            fields.Controls.Add(input, 0, fields.RowCount++);
            return label;
        }

        private static ComboBox Picker(string name, string label, int width) => new ComboBox
        {
            Name = name, AccessibleName = label, Width = width, DropDownStyle = ComboBoxStyle.DropDownList,
            DisplayMember = nameof(Choice.Label)
        };

        private static NumericUpDown Number(string name, string label, int maximum) => new NumericUpDown
        {
            Name = name, AccessibleName = label, Maximum = maximum, DecimalPlaces = 2, Width = 100
        };

        private static decimal Clamp(NumericUpDown input, double value) => (decimal)Math.Max((double)input.Minimum,
            Math.Min((double)input.Maximum, value));
    }
}
