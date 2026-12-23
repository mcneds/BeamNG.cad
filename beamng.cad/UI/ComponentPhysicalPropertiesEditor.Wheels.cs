using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentPhysicalPropertiesEditor
    {
        private readonly TableLayoutPanel wheelFields = new TableLayoutPanel
        {
            Dock = DockStyle.Top, AutoSize = true, ColumnCount = 1
        };
        private readonly TableLayoutPanel wheelPickers = new TableLayoutPanel
        {
            Dock = DockStyle.Top, AutoSize = true, ColumnCount = 1
        };
        private readonly CheckBox wheelUseRoles = new CheckBox
        {
            Name = "UseWheelBodyRoles", Text = "Use CAD wheel body roles", AutoSize = true
        };
        private readonly Label wheelFeedback = new Label { Name = "WheelBodyRolesStatus", AutoSize = true };
        private readonly Dictionary<string, ComboBox> wheelRoles = new Dictionary<string, ComboBox>();
        private readonly Dictionary<string, Label> wheelLabels = new Dictionary<string, Label>();
        private bool savedWheelEnabled, wheelOwnershipChanged;
        private string[] savedWheelChoices = Array.Empty<string>();
        private bool WheelRolesChanged => wheelUseRoles.Checked != savedWheelEnabled ||
            wheelUseRoles.Checked && !wheelRoles.Values.Select(SelectedId).SequenceEqual(savedWheelChoices);
        public string WheelDraftIssue => !WheelRolesChanged && Values.Representation == baseline.Representation &&
            Values.MassPolicy == baseline.MassPolicy ? null : WheelBodyRole.Issue(WheelRoleValues(), wheelRoles.Keys,
                Values.Representation, Values.MassPolicy);

        private void AddWheelSection(TableLayoutPanel parent)
        {
            wheelFields.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            wheelPickers.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            wheelFields.Controls.Add(wheelUseRoles, 0, wheelFields.RowCount++);
            wheelFields.Controls.Add(wheelPickers, 0, wheelFields.RowCount++);
            wheelFields.Controls.Add(wheelFeedback, 0, wheelFields.RowCount++);
            parent.Controls.Add(wheelFields, 0, parent.RowCount++);
            wheelUseRoles.CheckedChanged += (sender, args) => NotifyChanged();
            ClientSizeChanged += (sender, args) => wheelFeedback.MaximumSize = new Size(Math.Max(1, ClientSize.Width - 12), 0);
        }

        private const string AlignedTireChoice = "aligned_tire_mesh";

        private List<WheelBodyRole> WheelRoleValues() => !wheelUseRoles.Checked ? null : wheelRoles
            .Select(pair =>
            {
                var choice = SelectedId(pair.Value);
                return new WheelBodyRole { BodyId = pair.Key, Role = choice == AlignedTireChoice ? "tire" : choice,
                    AlignTireMeshToAxle = choice == AlignedTireChoice };
            }).ToList();

        private void LoadWheelBodies(ComponentDefinition group)
        {
            var isWheel = WheelBodyRole.IsWheel(group?.MvpRole);
            wheelFields.Visible = isWheel;
            wheelRoles.Clear();
            wheelLabels.Clear();
            while (wheelPickers.Controls.Count > 0) wheelPickers.Controls[0].Dispose();
            wheelPickers.RowStyles.Clear();
            wheelPickers.RowCount = 0;
            var bodies = isWheel ? group.BodyIds ?? new List<string>() : new List<string>();
            var saved = isWheel ? group.WheelBodyRoles : null;
            savedWheelEnabled = saved != null;
            wheelUseRoles.Checked = savedWheelEnabled;
            wheelUseRoles.Enabled = bodies.Count > 0 || savedWheelEnabled;
            wheelOwnershipChanged = savedWheelEnabled && (saved.Count != bodies.Count ||
                !new HashSet<string>(bodies).SetEquals(saved.Select(role => role?.BodyId)));
            var names = WheelBodyNames(group, bodies);
            foreach (var body in bodies.Distinct())
            {
                var label = names.TryGetValue(body, out var name) ? name : body;
                var picker = Picker("WheelBodyRole_" + body, label, 185);
                picker.Items.Add(new Choice("", "Choose a wheel role"));
                picker.Items.AddRange(WheelBodyRole.Choices.Select(choice => new Choice(choice.Id, choice.Label)).ToArray());
                picker.Items.Insert(2, new Choice(AlignedTireChoice, "Tire (align mesh to axle)"));
                var existing = wheelOwnershipChanged ? null : saved?.FirstOrDefault(role => role?.BodyId == body);
                SelectId(picker, existing?.AlignTireMeshToAxle == true && existing.Role == "tire" ? AlignedTireChoice : existing?.Role);
                picker.SelectedIndexChanged += (sender, args) => NotifyChanged();
                wheelRoles.Add(body, picker);
                wheelLabels.Add(body, AddField(wheelPickers, picker));
            }
            savedWheelChoices = wheelRoles.Values.Select(SelectedId).ToArray();
            UpdateWheelFeedback();
        }

        private static Dictionary<string, string> WheelBodyNames(ComponentDefinition group, List<string> bodies)
        {
            var names = new Dictionary<string, string>();
            if (bodies.Count == 0 || string.IsNullOrEmpty(group.GeometryDirectory)) return names;
            try
            {
                var geometry = JsonFile.Read<GeometryPackage>(Path.Combine(group.GeometryDirectory, "geometry.json"));
                foreach (var mesh in geometry.Meshes.Where(mesh => bodies.Contains(mesh.Id)))
                    names[mesh.Id] = mesh.Component + " / " + mesh.Body;
            }
            catch (IOException) { }
            catch (UnauthorizedAccessException) { }
            catch (System.Runtime.Serialization.SerializationException) { }
            return names;
        }

        internal void SetWheelBodyName(string bodyId, string name)
        {
            if (!wheelRoles.TryGetValue(bodyId ?? "", out var picker)) return;
            picker.AccessibleName = name;
            wheelLabels[bodyId].Text = name;
        }

        private void UpdateWheelFeedback()
        {
            wheelPickers.Visible = wheelUseRoles.Checked;
            wheelFeedback.Text = wheelRoles.Count == 0 ? "Assign the CAD wheel bodies first." :
                !wheelUseRoles.Checked ? "Legacy wheel mass model. Enable body roles to use separate CAD tire and rotating metal masses." :
                wheelOwnershipChanged && !WheelRolesChanged ? "CAD ownership changed. Review the role of each wheel body." :
                WheelBodyRole.Issue(WheelRoleValues(), wheelRoles.Keys, Values.Representation, Values.MassPolicy) ??
                (wheelRoles.Values.Any(picker => SelectedId(picker) == AlignedTireChoice)
                    ? "The aligned tire mesh rotates around the wheel axle. It keeps its CAD width, axial offset and mass."
                    : "Assign stationary brake and wheel hardware to the upright or other physical wheel carrier.");
        }
    }
}
