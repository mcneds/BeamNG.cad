using System;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{
    internal sealed class CompanionAssemblyPanel : UserControl
    {
        internal const string CreateButtonText="Create companion copy...";
        private readonly Label status=new Label {Name="CompanionStatus",AutoSize=true,MaximumSize=new System.Drawing.Size(460,0)};
        private readonly Button open=new Button {Name="OpenCompanion",Text="Open companion",AutoSize=true};
        private readonly CheckBox geometry=new CheckBox {Name="RefreshCompanionGeometry",Text="Refresh assigned geometry too",AutoSize=true};
        private readonly CheckBox detailedAppearances=new CheckBox {Name="CopyDetailedAppearances",Text="Copy detailed appearances",Checked=true,AutoSize=true};
        private readonly Button update=new Button {Name="UpdateCompanion",Text="Update companion assembly",AutoSize=true};
        public bool RefreshGeometry=>geometry.Checked;
        public bool CopyDetailedAppearances=>detailedAppearances.Checked;
        public event Action CreateRequested,UpdateRequested,OpenRequested,LocateRequested,AppearanceRefreshRequested;
        public CompanionAssemblyPanel()
        {
            AutoSize=true;AutoSizeMode=AutoSizeMode.GrowAndShrink;
            var body=new FlowLayoutPanel {AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,FlowDirection=FlowDirection.TopDown,WrapContents=false};
            var buttons=new FlowLayoutPanel {AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,WrapContents=false};
            var create=new Button {Name="CreateCompanion",Text=CreateButtonText,AutoSize=true};
            var locate=new Button {Name="LocateCompanion",Text="Locate existing companion...",AutoSize=true};
            locate.Click+=(s,e)=>LocateRequested?.Invoke();
            var appearances=new Button {Name="RefreshCompanionAppearances",Text="Refresh selected appearances from source",AutoSize=true};
            appearances.Click+=(s,e)=>AppearanceRefreshRequested?.Invoke();
            create.Click+=(s,e)=>CreateRequested?.Invoke();update.Click+=(s,e)=>UpdateRequested?.Invoke();open.Click+=(s,e)=>OpenRequested?.Invoke();
            buttons.Controls.Add(create);buttons.Controls.Add(open);body.Controls.Add(detailedAppearances);body.Controls.Add(buttons);body.Controls.Add(locate);body.Controls.Add(appearances);body.Controls.Add(update);body.Controls.Add(geometry);body.Controls.Add(status);Controls.Add(body);
            new ToolTip().SetToolTip(detailedAppearances,"For new copies. Clear this if SolidWorks stops while copying finishes: keep basic face colours, geometry and physical materials, without recreating render finishes or copying textures. Updates and moving-member copies retain this choice.");
            new ToolTip().SetToolTip(appearances,"Restore the selected group's original CAD finishes through its copy history. Keeps existing parts, folders and mates; geometry changes require the separate geometry refresh.");
            new ToolTip().SetToolTip(geometry,"Also recopy unchanged body assignments after CAD shape/material edits. Reviewed donor replacements remain owned by the companion and are retained. Other replaced parts need their mounting references repaired; old part files are retained.");
        }
        public void SetState(bool linked,string message){open.Enabled=linked;update.Enabled=linked;geometry.Enabled=linked;status.Text=message;}
    }
}
