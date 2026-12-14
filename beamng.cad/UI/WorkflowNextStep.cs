using System;
using System.Drawing;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{
    internal sealed partial class WorkflowNextStep : GroupBox
    {
        private readonly FlowLayoutPanel body=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true,FlowDirection=FlowDirection.TopDown,WrapContents=false};
        private readonly Label title=new Label {Name="WorkflowNextTitle",AutoSize=true};
        private readonly Label detail=new Label {Name="WorkflowNextDetail",AutoSize=true};
        private readonly RegisteredButton next;
        internal event Action FollowRequested;
        public WorkflowNextStep()
        {
            next=RegisteredButton.CompanionHandoff(this);
            Name="WorkflowNextStep";Text="Next step";Dock=DockStyle.Top;AutoSize=true;Padding=new Padding(6,16,6,6);
            title.Font=new Font(Font,FontStyle.Bold);body.Controls.Add(title);body.Controls.Add(detail);body.Controls.Add(next);Controls.Add(body);
            next.AutoSizeMode=AutoSizeMode.GrowAndShrink;next.Padding=new Padding(8,4,8,4);
            SizeChanged+=(s,e)=>Fit();
        }
        internal void ShowState(VehicleReadiness state,string previewStatus,bool busy)
        {
            Visible=state!=null;
            if(state==null)return;
            next.ShowNextStep(state.OpenLinkedCompanion, state.ActionText);
            var heading=string.IsNullOrEmpty(previewStatus)?state.Title:previewStatus+". "+state.Title;
            if(title.Text!=heading||detail.Text!=state.Detail||next.AccessibleName!=state.ActionText)
            {
                title.Text=heading;detail.Text=state.Detail;next.AccessibleName=state.ActionText;Fit();
            }
            next.Enabled=!busy;
        }
        private void Fit()
        {
            var width=Math.Max(1,ClientSize.Width-Padding.Horizontal-8);
            body.MaximumSize=new Size(width,0);title.MaximumSize=detail.MaximumSize=new Size(width,0);
        }
    }
}
