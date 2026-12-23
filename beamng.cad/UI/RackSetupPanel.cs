using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class RackSetupPanel : FlowLayoutPanel
    {
        private sealed class SourceChoice
        {
            public string Id;
            public string Label;
            public override string ToString()=>Label;
        }

        private readonly ComboBox source=new ComboBox {Name="RackAxisSource",DropDownStyle=ComboBoxStyle.DropDownList};
        private readonly ComboBox housing=new ComboBox {Name="RackHousingAttachment",DropDownStyle=ComboBoxStyle.DropDownList};
        private readonly TextBox halfTravel=new TextBox {Name="RackHalfTravel",Width=100};
        private readonly TextBox speed=new TextBox {Name="RackSpeed",Width=100};
        private readonly Label setupStatus=new Label {Name="RackSetupStatus",AutoSize=true};
        private readonly Label sourceHelp=new Label {AutoSize=true};
        private readonly Label pointStatus=new Label {Name="RackAxisPointStatus",AutoSize=true};
        private readonly Label housingHelp=new Label {AutoSize=true};
        private readonly Button classify=new Button {Text="Classify steering rack parts",AutoSize=true};
        private readonly Button apply=new Button {Name="SaveRackSetup",Text="Save rack settings",AutoSize=true};
        private readonly Button capture=new Button {Name="CaptureRackAxisPoints",Text="Capture two selected points",AutoSize=true};
        private readonly CheckBox showPoints=Toggle("RackSketchPoints","Sketch points view");
        private readonly CheckBox filterPoints=Toggle("RackSketchFilter","Select sketch points only");
        private readonly CheckBox lineEnds=Toggle("RackSketchLineEndpoints","Include line endpoints");
        private readonly FlowLayoutPanel pointTools=new FlowLayoutPanel {AutoSize=true,WrapContents=true};
        private readonly FlowLayoutPanel fields=new FlowLayoutPanel {AutoSize=true,FlowDirection=FlowDirection.TopDown,WrapContents=false};
        private (string Project, string Configuration, string Source, double HalfTravel, double Speed, string HousingMember)? saved;
        private string availableHousingMember;
        private bool canClassify;

        internal event Action ClassifyRequested,SaveRequested,CaptureRequested,StopPicking;
        internal event Action<bool> ShowRequested,FilterRequested,LineEndpointsRequested;

        internal RackSetupPanel()
        {
            Name="RackSetup";AutoSize=true;FlowDirection=FlowDirection.TopDown;WrapContents=false;Dock=DockStyle.Top;Padding=new Padding(8);
            source.Items.AddRange(new object[]{
                new SourceChoice {Id=RackMotionSettings.TieRodPoints,Label="Inner tie-rod points"},
                new SourceChoice {Id=RackMotionSettings.AxisPoints,Label="Separate axis points"},
                new SourceChoice {Id=RackMotionSettings.NativeMate,Label="Reviewed native mate"}});
            pointTools.Controls.AddRange(new Control[]{showPoints,filterPoints,lineEnds});
            fields.Controls.AddRange(new Control[]{
                new Label {Text="Rack housing attachment",AutoSize=true},housing,housingHelp,
                new Label {Text="Slide direction source",AutoSize=true},source,sourceHelp,pointStatus,pointTools,capture,
                new Label {Text="Rack half travel (m)",AutoSize=true},halfTravel,
                new Label {Text="Rack speed (m/s)",AutoSize=true},speed,apply});
            Controls.AddRange(new Control[]{setupStatus,classify,fields});
            source.SelectedIndexChanged+=(s,e)=>{
                if(SelectedSource!=RackMotionSettings.AxisPoints)StopPicking?.Invoke();
                UpdateSource();
            };
            classify.Click+=(s,e)=>ClassifyRequested?.Invoke();
            apply.Click+=(s,e)=>SaveRequested?.Invoke();
            capture.Click+=(s,e)=>CaptureRequested?.Invoke();
            showPoints.Click+=(s,e)=>ShowRequested?.Invoke(!showPoints.Checked);
            filterPoints.Click+=(s,e)=>FilterRequested?.Invoke(!filterPoints.Checked);
            lineEnds.Click+=(s,e)=>LineEndpointsRequested?.Invoke(!lineEnds.Checked);
            SizeChanged+=(s,e)=>FitWidth();
        }

        private static CheckBox Toggle(string name,string title)=>new CheckBox {
            Name=name,Text=title,Appearance=Appearance.Button,AutoSize=true,AutoCheck=false};

        private string SelectedSource=>(source.SelectedItem as SourceChoice)?.Id;
        private string SelectedHousing=>(housing.SelectedItem as SourceChoice)?.Id;
        private static string SuggestedSource(string value)=>value==RackMotionSettings.Unconfigured?RackMotionSettings.TieRodPoints:value;
        private static string Format(double value)=>value.ToString("R",CultureInfo.InvariantCulture);
        internal bool HasChanges=>fields.Enabled&&saved.HasValue&&
            (SelectedSource!=SuggestedSource(saved.Value.Source)||halfTravel.Text!=Format(saved.Value.HalfTravel)||speed.Text!=Format(saved.Value.Speed)||
             SelectedHousing!=saved.Value.HousingMember);

        internal void Configure(string project,string configuration,JointWorkspace workspace,bool assigned,string issue,string points,
            string fixedHousingMember,string fixedHousingIssue)
        {
            var enabled=workspace.Mode=="authored";
            var state=(project,configuration,workspace.RackAxisSource,
                SavedValue(workspace.Parameters,RackMotionSettings.HalfTravelParameter,RackMotionSettings.DefaultHalfTravel),
                SavedValue(workspace.Parameters,RackMotionSettings.SpeedParameter,RackMotionSettings.DefaultSpeed),
                workspace.RackMotion?.FixedHousingMemberId);
            canClassify=enabled&&assigned;
            classify.Enabled=canClassify;
            fields.Enabled=enabled;
            setupStatus.Text=enabled?issue??"Steering rack setup is ready.":"Select Authored CAD joints in Joints to set up rack motion.";
            pointStatus.Text=points;
            var changed=!saved.HasValue||!saved.Value.Equals(state);
            housingHelp.Text=fixedHousingIssue??"Fixed CAD housing keeps the classified housing on the chassis and allows the rack member to slide.";
            if(changed||availableHousingMember!=fixedHousingMember)
            {
                var selected=changed?state.Item6:SelectedHousing;
                availableHousingMember=fixedHousingMember;
                housing.Items.Clear();
                housing.Items.Add(new SourceChoice {Label="Reviewed mounts"});
                if(fixedHousingMember!=null)housing.Items.Add(new SourceChoice {Id=fixedHousingMember,Label="Fixed CAD housing"});
                if(state.Item6!=null&&state.Item6!=fixedHousingMember)
                    housing.Items.Add(new SourceChoice {Id=state.Item6,Label="Review saved CAD housing"});
                SelectHousing(selected);
            }
            if(changed)
            {
                saved=state;
                Discard();
            }
            UpdateSource();
        }

        private static double SavedValue(Dictionary<string,double> parameters,string key,double fallback)=>
            parameters.TryGetValue(key,out var value)?value:fallback;

        private void SelectHousing(string id)=>housing.SelectedItem=housing.Items.Cast<SourceChoice>().FirstOrDefault(item=>item.Id==id)??housing.Items[0];

        internal void Discard()
        {
            if(!saved.HasValue)return;
            var state=saved.Value;
            source.SelectedItem=source.Items.Cast<SourceChoice>().FirstOrDefault(item=>item.Id==SuggestedSource(state.Source));
            halfTravel.Text=Format(state.HalfTravel);
            speed.Text=Format(state.Speed);
            SelectHousing(state.HousingMember);
        }

        internal (string Source,double HalfTravel,double Speed,string HousingMember) ReadSettings()
        {
            if(SelectedSource==null)throw new InvalidOperationException("Choose a rack slide direction source.");
            if(!double.TryParse(halfTravel.Text,NumberStyles.Float,CultureInfo.InvariantCulture,out var travel)||!RackMotionSettings.IsHalfTravel(travel))
                throw new InvalidOperationException("Rack half travel must be between 0.001 and 0.15 metres.");
            if(!double.TryParse(speed.Text,NumberStyles.Float,CultureInfo.InvariantCulture,out var rate)||!RackMotionSettings.IsSpeed(rate))
                throw new InvalidOperationException("Rack speed must be between 0.005 and 0.5 metres per second.");
            if(SelectedHousing!=null&&SelectedHousing!=availableHousingMember)
                throw new InvalidOperationException(housingHelp.Text);
            return (SelectedSource,travel,rate,SelectedHousing);
        }

        internal void SetSketchTools(bool showing,bool filtering,bool includeLineEndpoints)
        {
            showPoints.Checked=showing;
            filterPoints.Checked=filtering;
            lineEnds.Checked=includeLineEndpoints;
        }

        private void UpdateSource()
        {
            var usePoints=SelectedSource==RackMotionSettings.AxisPoints;
            var canPick=canClassify&&saved?.Source==RackMotionSettings.AxisPoints;
            pointTools.Visible=capture.Visible=pointStatus.Visible=usePoints;
            pointTools.Enabled=capture.Enabled=canPick;
            sourceHelp.Text=SelectedSource switch {
                RackMotionSettings.TieRodPoints=>"Use the captured left and right inner centres when their connecting line follows the rack slide direction.",
                RackMotionSettings.AxisPoints=>saved?.Source==RackMotionSettings.AxisPoints?
                    "Pick two CAD points along the slide direction. Ctrl-click to select both.":"Save this source to enable point capture.",
                RackMotionSettings.NativeMate=>"Scan and approve one translation-only native mate between the housing and rack.",
                _=>"Choose how to define the slide direction."};
        }

        internal void FitWidth(int availableWidth=0)
        {
            var width=Math.Max(160,(availableWidth>0?availableWidth:ClientSize.Width)-Padding.Horizontal-Margin.Horizontal-8);
            fields.MaximumSize=pointTools.MaximumSize=new Size(width,0);
            setupStatus.MaximumSize=sourceHelp.MaximumSize=pointStatus.MaximumSize=housingHelp.MaximumSize=new Size(width,0);
            source.Width=housing.Width=Math.Min(300,width-6);
        }
    }
}
