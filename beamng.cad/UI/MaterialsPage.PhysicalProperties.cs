using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class MaterialsPage
    {
        private readonly TabControl materialTabs = new TabControl { Name = "MaterialTabs", Dock = DockStyle.Fill };
        private readonly TabPage auditTab = new TabPage("Material audit");
        private readonly TabPage physicalTab = new TabPage("Physical properties") { AutoScroll = true };
        private readonly ComboBox physicalGroup = new ComboBox
        {
            Name = "PhysicalPropertiesGroup", AccessibleName = "Group to edit",
            FormattingEnabled = true, DropDownStyle = ComboBoxStyle.DropDownList,
            Width = 210, DropDownWidth = 300
        };
        private readonly ComponentPhysicalPropertiesEditor properties = new ComponentPhysicalPropertiesEditor
        {
            Dock = DockStyle.Top, AutoSize = true
        };
        private readonly Button applyProperties = MakeButton("ApplyPhysicalProperties", "Apply");
        private readonly Button discardProperties = MakeButton("DiscardPhysicalProperties", "Discard");
        private readonly Button reviewMass = MakeButton("AcceptExcludedVisualMass", "Accept visual only with excluded mass");
        private readonly Label physicalState = new Label { Name = "PhysicalPropertiesState", AutoSize = true };
        private VehicleProject physicalProject;
        private ComponentDefinition physicalOwner;
        private bool changingPhysicalGroup, selectingMaterialTab, physicalContextCurrent = true, auditNeedsRefresh;

        public Func<ComponentPhysicalPropertiesEditor, string, bool> ApplyPropertiesRequested { get; set; }
        public Func<IReadOnlyList<string>,double,bool> SheetThicknessRequested { get; set; }
        public event Action<string> ReviewVisualMassRequested;

        private void AddMaterialTabs(Control audit)
        {
            auditTab.Controls.Add(audit);
            var stack = new TableLayoutPanel
            {
                Dock = DockStyle.Top, Padding = new Padding(8), AutoSize = true, ColumnCount = 1, RowCount = 3
            };
            stack.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            for (var row = 0; row < stack.RowCount; row++) stack.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            var picker = Flow();
            picker.Controls.Add(new Label { Text = "&Group", AutoSize = true, Margin = new Padding(3, 7, 0, 3) });
            picker.Controls.Add(physicalGroup);
            var actions = Flow();
            actions.Controls.Add(applyProperties);
            actions.Controls.Add(discardProperties);
            actions.Controls.Add(reviewMass);
            actions.Controls.Add(physicalState);
            stack.Controls.Add(picker, 0, 0);
            stack.Controls.Add(properties, 0, 1);
            stack.Controls.Add(actions, 0, 2);
            physicalTab.Controls.Add(stack);
            stack.ClientSizeChanged += (sender, args) =>
            {
                var width = Math.Max(1, stack.ClientSize.Width - stack.Padding.Horizontal);
                picker.MaximumSize = actions.MaximumSize = physicalState.MaximumSize = new Size(width, 0);
                physicalGroup.Width = Math.Min(230, Math.Max(120, width - 55));
            };
            materialTabs.TabPages.Add(auditTab);
            materialTabs.TabPages.Add(physicalTab);
            Controls.Add(materialTabs);

            materialTabs.Selecting += (sender, args) =>
            {
                if (selectingMaterialTab || args.TabPage != physicalTab) return;
                var selected = SelectedRows();
                var id = selected.Length == 1 ? selected[0].GroupId : ((Scope)scope.SelectedItem)?.GroupId;
                if (FindPhysicalGroup(id) != null && !SelectPhysicalGroup(id)) args.Cancel = true;
            };
            materialTabs.Selected += (sender, args) =>
            {
                if (!selectingMaterialTab && args.TabPage == auditTab && auditNeedsRefresh && !busy)
                    RefreshRequested?.Invoke();
            };
            physicalGroup.SelectedIndexChanged += (sender, args) =>
            {
                if (!changingPhysicalGroup) SelectPhysicalGroup((physicalGroup.SelectedItem as ComponentDefinition)?.Id);
            };
            physicalGroup.Format += (sender, args) => args.Value = ((ComponentDefinition)args.ListItem).Name;
            properties.Changed += UpdatePhysicalActions;
            applyProperties.Click += (sender, args) =>
            {
                if (ApplyPhysicalChanges()) RefreshRequested?.Invoke();
            };
            discardProperties.Click += (sender, args) => LoadPhysicalGroup(physicalOwner);
            reviewMass.Click += (sender, args) =>
            {
                if (physicalOwner != null && ApplyPhysicalChanges()) ReviewVisualMassRequested?.Invoke(physicalOwner.Id);
            };
            UpdatePhysicalActions();
        }

        public void ShowMaterialAudit()
        {
            selectingMaterialTab = true;
            try { materialTabs.SelectedTab = auditTab; }
            finally { selectingMaterialTab = false; }
        }

        internal void FocusPhysicalProperties(string groupId)
        {
            var group = FindPhysicalGroup(groupId);
            if (group == null) return;
            LoadPhysicalGroup(group);
            selectingMaterialTab = true;
            try { materialTabs.SelectedTab = physicalTab; }
            finally { selectingMaterialTab = false; }
        }

        public void SetPhysicalProject(VehicleProject project)
        {
            if (!properties.HasChanges) LoadPhysicalProject(project);
        }

        private void LoadPhysicalProject(VehicleProject project)
        {
            var id = physicalOwner?.Id;
            physicalProject = project;
            var groups = project.Components.OrderBy(group => group.Name, StringComparer.CurrentCultureIgnoreCase).ToArray();
            changingPhysicalGroup = true;
            try
            {
                physicalGroup.Items.Clear();
                physicalGroup.Items.AddRange(groups);
                LoadPhysicalGroup(FindPhysicalGroup(id));
            }
            finally { changingPhysicalGroup = false; }
            ShowSelection();
        }

        public void SetPhysicalContext(bool current)
        {
            if (physicalContextCurrent == current) return;
            physicalContextCurrent = current;
            UpdatePhysicalActions();
        }

        public void PhysicalPropertiesSaved(VehicleProject project, bool refreshAudit)
        {
            LoadPhysicalProject(project);
            auditNeedsRefresh |= refreshAudit;
        }

        public bool ResolvePropertiesDraft()
        {
            if (!properties.HasChanges) return true;
            var answer = MessageBox.Show(this,
                "Apply physical properties for '" + physicalOwner.Name + "' before continuing? Choose No to discard the changes.",
                "Pending physical properties", MessageBoxButtons.YesNoCancel, MessageBoxIcon.Question);
            if (answer == DialogResult.Cancel) return false;
            if (answer == DialogResult.Yes) return ApplyPhysicalChanges();
            LoadPhysicalGroup(physicalOwner);
            return true;
        }

        private bool ApplyPhysicalChanges() => !properties.HasChanges ||
            !busy && physicalContextCurrent && physicalOwner != null &&
            (ApplyPropertiesRequested?.Invoke(properties, physicalOwner.Id) ?? false);

        private ComponentDefinition FindPhysicalGroup(string id) =>
            id == null ? null : physicalProject?.Components.FirstOrDefault(group => group.Id == id);

        private bool SelectPhysicalGroup(string id)
        {
            if (id == physicalOwner?.Id) return true;
            if (busy || !ResolvePropertiesDraft())
            {
                UpdateGroupPicker(physicalOwner);
                return false;
            }
            LoadPhysicalGroup(FindPhysicalGroup(id));
            return true;
        }

        private void LoadPhysicalGroup(ComponentDefinition group)
        {
            physicalOwner = group;
            UpdateGroupPicker(group);
            properties.LoadGroup(physicalProject, group);
            UpdateWheelBodyNames();
            UpdatePhysicalActions();
        }

        private void UpdateWheelBodyNames()
        {
            if (!WheelBodyRole.IsWheel(physicalOwner?.MvpRole)) return;
            foreach (var row in rows.Where(row => row.GroupId == physicalOwner.Id && !string.IsNullOrEmpty(row.Body)))
                properties.SetWheelBodyName(row.BodyId, row.Component + " / " + row.Body);
        }

        private void UpdateGroupPicker(ComponentDefinition group)
        {
            var previous = changingPhysicalGroup;
            changingPhysicalGroup = true;
            try { physicalGroup.SelectedItem = group; }
            finally { changingPhysicalGroup = previous; }
        }

        private void OpenSheetThickness()
        {
            var selected=SelectedRows();
            if(selected.Length==0||!selected.All(CanSetSheetThickness))return;
            var groups=selected.Select(row=>row.GroupId).Distinct().ToArray();
            if(groups.Length>1)
            {
                if(!ResolvePropertiesDraft())return;
                using var dialog=new HandbookForm {Text="Set sheet thickness",StartPosition=FormStartPosition.CenterParent,
                    Width=450,Height=255,ShowInTaskbar=false,MinimizeBox=false,MaximizeBox=false};
                var stack=new FlowLayoutPanel {Dock=DockStyle.Fill,FlowDirection=FlowDirection.TopDown,AutoScroll=true,
                    Padding=new Padding(10),WrapContents=false};
                var label=new Label {Text="Thickness applies to every sheet in the selected groups.",AutoSize=true,MaximumSize=new Size(400,0)};
                var names=new TextBox {Multiline=true,ReadOnly=true,ScrollBars=ScrollBars.Vertical,Width=390,Height=70,
                    Text=string.Join(Environment.NewLine,groups.Select(id=>FindPhysicalGroup(id).Name))};
                var input=new NumericUpDown {Minimum=.01m,Maximum=1000,DecimalPlaces=2,Value=2,AccessibleName="Thickness in millimetres"};
                var apply=new Button {AutoSize=true,Text="Apply thickness",DialogResult=DialogResult.OK};
                stack.Controls.Add(label);stack.Controls.Add(names);stack.Controls.Add(new Label {Text="Thickness (mm)",AutoSize=true});
                stack.Controls.Add(input);stack.Controls.Add(apply);dialog.Controls.Add(stack);dialog.AcceptButton=apply;
                if(dialog.ShowDialog(this)==DialogResult.OK&&SheetThicknessRequested?.Invoke(groups,(double)input.Value/1000)==true)
                    RefreshRequested?.Invoke();
                return;
            }
            if (!SelectPhysicalGroup(groups[0])) return;
            selectingMaterialTab = true;
            try { materialTabs.SelectedTab = physicalTab; }
            finally { selectingMaterialTab = false; }
            properties.FocusThickness();
        }

        private bool CanSetSheetThickness(MaterialAuditRow row)
        {
            var group=FindPhysicalGroup(row.GroupId);
            return row.IsSurface&&group!=null&&group.SurfaceMassMode!="ignore"&&
                (string.IsNullOrEmpty(group.MassPolicy)||group.MassPolicy=="cad");
        }

        private void UpdatePhysicalActions()
        {
            var hasGroup = physicalOwner != null;
            var current = !busy && physicalContextCurrent;
            physicalGroup.Enabled = current && physicalGroup.Items.Count > 0;
            properties.Visible = hasGroup;
            properties.Enabled = current && hasGroup;
            applyProperties.Enabled = current && properties.HasChanges && properties.DraftIssue == null;
            discardProperties.Enabled = !busy && properties.HasChanges;
            reviewMass.Enabled = current && physicalOwner?.Selections?.Count > 0;
            physicalState.Text = properties.DraftIssue ?? (properties.HasChanges ? "Physical properties pending" :
                hasGroup ? "Physical properties saved" : "Choose a group to edit its physical properties.");
        }
    }
}
