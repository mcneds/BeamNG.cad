using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class JointWorkspacePanel : UserControl
    {
        private sealed class Entry
        {
            public string Id,Label,Role,Component;
            public JointRequest Request;
            public JointRequest MirrorSource;
            public HardpointBinding Binding;
            public JointDefinition Joint;
            public override string ToString()=>Label;
        }
        private readonly TextBox search=new TextBox {Name="JointSearch",AccessibleName="Search joints and hardpoints",Dock=DockStyle.Top};
        private readonly ListBox list=new ListBox {Name="JointRequests",AccessibleName="Joints and hardpoints",Dock=DockStyle.Top,Height=112,IntegralHeight=false,HorizontalScrollbar=true};
        private readonly Label summary=new Label {Name="JointReadiness",AutoSize=true};
        private readonly Label detail=new Label {Name="JointDetail",AutoSize=true};
        private readonly Button mirrorLeft=new Button {Name="MirrorHardpointsLeftToRight",Text="Mirror left → right",AccessibleName="Mirror left hardpoints to right",AutoSize=true};
        private readonly Button mirrorRight=new Button {Name="MirrorHardpointsRightToLeft",Text="Mirror right → left",AccessibleName="Mirror right hardpoints to left",AutoSize=true};
        private readonly TabPage editor=new TabPage("Joints");
        private readonly TabPage definitionPage=new TabPage("Definition");
        private readonly TabPage welds;
        private readonly ComboBox definitionMode=new ComboBox {Name="JointDefinitionMode",AccessibleName="Definition mode",
            DropDownStyle=ComboBoxStyle.DropDownList,Width=204};
        private readonly TabControl inspector=new TabControl {Name="JointInspector",Dock=DockStyle.Fill,Multiline=true};
        private TabPage suspensionSetup;
        private readonly FlowLayoutPanel actions=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true,Margin=Padding.Empty};
        private readonly CheckBox sketchPoints=new CheckBox {Name="ShowSketchPoints",Text="Sketch points view",Appearance=Appearance.Button,AutoSize=true,AutoCheck=false};
        private readonly CheckBox pointFilter=new CheckBox {Name="SelectSketchPointsOnly",Text="Select sketch points only",Appearance=Appearance.Button,AutoSize=true,AutoCheck=false};
        private readonly CheckBox lineEndpoints=new CheckBox {Name="IncludeLineEndpoints",Text="Include line endpoints",AutoSize=true,AutoCheck=false};
        private readonly SplitContainer split=new SplitContainer {Name="JointPreviewSplit",Dock=DockStyle.Fill,
            Orientation=Orientation.Horizontal,SplitterWidth=6,Size=new Size(400,650)};
        private readonly List<Entry> entries=new List<Entry>();
        private readonly ReferenceSkeleton reference;
        private VehicleProject project;
        private JointWorkspace workspace;
        private bool arranging,initialized,populating;
        private Button captureAction,bindAction,approveAction,positionAction,highlightAction,mirrorAction,removeMirrorAction;
        private readonly ToolTip requirements=new ToolTip();
        public event Action ScanRequested,NativeMateRequested,ValidateRequested,ParametersRequested,TemplateHardpointsRequested;
        public event Action<string> ModeChanged,ApproveRequested,PositioningRequested,HighlightRequested,OwnerSelected;
        public event Action<JointRequest> CaptureRequested,BindJointRequested,MirrorRequested,RemoveMirrorRequested;
        public event Action<char> MirrorSideRequested;
        public event Action<bool> SketchViewRequested,SketchFilterRequested,SketchLineEndpointsRequested;
        public JointRequest SelectedRequest=>(list.SelectedItem as Entry)?.Request;
        public JointDefinition SelectedJoint=>(list.SelectedItem as Entry)?.Joint;
        public JointWorkspacePanel(ReferenceSkeleton reference,TabPage points,TabPage fasteners,TabPage welds)
        {
            this.reference=reference;this.welds=welds;reference.CompactGuide();Name="JointWorkspace";Dock=DockStyle.Fill;
            split.Panel1.Controls.Add(reference);split.Panel2.Controls.Add(inspector);Controls.Add(split);
            split.SizeChanged+=(s,e)=>ArrangePreview();
            var scroll=new Panel {Dock=DockStyle.Fill,AutoScroll=true};editor.Controls.Add(scroll);
            var stack=new TableLayoutPanel {Dock=DockStyle.Top,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,ColumnCount=1,Padding=new Padding(3)};
            stack.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));scroll.Controls.Add(stack);
            inspector.TabPages.Add(editor);
            points.Text="CAD points";fasteners.Text="Fasteners";inspector.TabPages.Add(points);inspector.TabPages.Add(fasteners);
            inspector.TabPages.Add(welds);
            inspector.TabPages.Add(definitionPage);
            BuildDefinitionPage();
            inspector.SelectedIndexChanged+=(s,e)=>{
                split.Panel1Collapsed=inspector.SelectedTab!=editor;
                if(!split.Panel1Collapsed)ArrangePreview();
            };
            var toolbar=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true,Margin=Padding.Empty};
            Add(toolbar,"Scan native mates",()=>ScanRequested?.Invoke());Add(toolbar,"Native Mate command",()=>NativeMateRequested?.Invoke());
            var sketchTools=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true,Margin=Padding.Empty};
            sketchTools.Controls.AddRange(new Control[]{sketchPoints,pointFilter,lineEndpoints});
            sketchPoints.Click+=(s,e)=>SketchViewRequested?.Invoke(!sketchPoints.Checked);
            pointFilter.Click+=(s,e)=>SketchFilterRequested?.Invoke(!pointFilter.Checked);
            lineEndpoints.Click+=(s,e)=>SketchLineEndpointsRequested?.Invoke(!lineEndpoints.Checked);
            requirements.SetToolTip(sketchPoints,"Show points and circle centres from visible 3D sketches. Enable View > Hide/Show > Sketches in SolidWorks first.");
            requirements.SetToolTip(pointFilter,"Restrict CAD picking to sketch points and circle centres. Ctrl-click to add a second point.");
            requirements.SetToolTip(lineEndpoints,"Show and pick the ends of straight lines, including construction lines, in Sketch points view.");
            var mirrorTools=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true,Margin=Padding.Empty};
            mirrorTools.Controls.AddRange(new Control[]{mirrorLeft,mirrorRight});
            mirrorLeft.Click+=(s,e)=>MirrorSideRequested?.Invoke('L');
            mirrorRight.Click+=(s,e)=>MirrorSideRequested?.Invoke('R');
            const string mirrorHint="Fill empty hardpoints across BeamNG X = 0. Use for symmetric CAD.";
            requirements.SetToolTip(mirrorLeft,mirrorHint);
            requirements.SetToolTip(mirrorRight,mirrorHint);
            var searchLabel=new Label {AutoSize=true,Text="Search joints and hardpoints",Margin=new Padding(3,5,3,0)};
            foreach(var control in new Control[]{toolbar,sketchTools,summary,searchLabel,search,mirrorTools,list,detail,actions})
            {
                var row=stack.RowCount++;
                stack.RowStyles.Add(new RowStyle(SizeType.AutoSize));stack.Controls.Add(control,0,row);
            }
            scroll.ClientSizeChanged+=(s,e)=>{
                var width=Math.Max(80,scroll.ClientSize.Width-SystemInformation.VerticalScrollBarWidth-12);
                summary.MaximumSize=detail.MaximumSize=new Size(width,0);
            };
            captureAction=ActionButton("Capture selected CAD point",()=>{if(SelectedRequest!=null)CaptureRequested?.Invoke(SelectedRequest);});
            requirements.SetToolTip(captureAction,"Capture stores a point. Two selections on the same CAD component or two assembly datum points give their midpoint. Use reference axes when authoring native mates.");
            bindAction=ActionButton("Bind reviewed joint",()=>{if(SelectedRequest!=null)BindJointRequested?.Invoke(SelectedRequest);});
            mirrorAction=ActionButton("Mirror from opposite side",()=>{if(SelectedRequest!=null)MirrorRequested?.Invoke(SelectedRequest);});
            removeMirrorAction=ActionButton("Remove mirrored point",()=>{if(SelectedRequest!=null)RemoveMirrorRequested?.Invoke(SelectedRequest);});
            approveAction=ActionButton("Approve joint",()=>{if(SelectedJoint!=null)ApproveRequested?.Invoke(SelectedJoint.Id);});
            positionAction=ActionButton("Positioning only",()=>{if(SelectedJoint!=null)PositioningRequested?.Invoke(SelectedJoint.Id);});
            highlightAction=ActionButton("Highlight CAD",()=>{var e=list.SelectedItem as Entry;if(e!=null)HighlightRequested?.Invoke(e.Id);});
            search.TextChanged+=(s,e)=>Filter(notifyOwner:true);
            list.SelectedIndexChanged+=(s,e)=>{if(!populating)Selected(true);};
            VisibleChanged+=(s,e)=>{if(Visible)ArrangePreview();};
        }
        private void BuildDefinitionPage()
        {
            definitionPage.AutoScroll=true;
            var controls=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,
                FlowDirection=FlowDirection.TopDown,WrapContents=false,Padding=new Padding(3)};
            controls.Controls.Add(new Label {Text="Definition mode",AutoSize=true,Margin=new Padding(3,5,3,0)});
            definitionMode.Items.AddRange(new object[]{"Authored CAD joints","Reviewed template definition"});
            definitionMode.SelectionChangeCommitted+=(s,e)=>
            {
                if(workspace==null)return;
                var requested=definitionMode.SelectedIndex;
                var saved=workspace.Mode=="authored"?0:1;
                if(requested<0||requested==saved)return;
                definitionMode.SelectedIndex=saved;
                ModeChanged?.Invoke(requested==0?"authored":"legacy");
            };
            controls.Controls.Add(definitionMode);
            Add(controls,"Load template hardpoints",()=>TemplateHardpointsRequested?.Invoke());
            Add(controls,"Physical parameters",()=>ParametersRequested?.Invoke());
            Add(controls,"Check definition",()=>ValidateRequested?.Invoke());
            definitionPage.Controls.Add(controls);
        }
        public void ShowHardpoints()=>inspector.SelectedTab=editor;
        public void ShowDefinition()=>inspector.SelectedTab=definitionPage;
        internal void ShowWelds()=>inspector.SelectedTab=welds;

        internal bool ShowingSuspensionSetup=>suspensionSetup!=null&&inspector.SelectedTab==suspensionSetup;

        internal void AddSuspensionSetup(TabPage page,Func<bool> resolveChanges,Action onLeft)
        {
            suspensionSetup=page;
            inspector.TabPages.Remove(definitionPage);
            inspector.TabPages.Add(page);
            inspector.TabPages.Add(definitionPage);
            inspector.Deselecting+=(s,e)=>{
                if(e.TabPage==page&&!resolveChanges())e.Cancel=true;
            };
            inspector.Deselected+=(s,e)=>{
                if(e.TabPage==page)onLeft();
            };
        }

        internal void ShowSuspensionSetup()
        {
            inspector.SelectedTab=suspensionSetup;
        }

        public void SetSketchTools(bool showing,bool filtering,bool includeLineEndpoints)
        {
            sketchPoints.Checked=showing;
            pointFilter.Checked=filtering;
            lineEndpoints.Checked=includeLineEndpoints;
        }
        private void ArrangePreview()
        {
            if(arranging||split.Panel1Collapsed||split.Width==0||split.Height==0)return;
            arranging=true;
            try
            {
                var orientation=split.Width>=760?Orientation.Vertical:Orientation.Horizontal;
                var changed=!initialized||split.Orientation!=orientation;
                split.Panel1MinSize=split.Panel2MinSize=0;split.Orientation=orientation;
                var available=(orientation==Orientation.Vertical?split.Width:split.Height)-split.SplitterWidth;
                if(available<2)return;
                var editorMin=Math.Min(orientation==Orientation.Vertical?280:100,available/2);
                var previewMin=Math.Min(orientation==Orientation.Vertical?280:230,available-editorMin);
                var desired=changed?available/2:split.SplitterDistance;
                split.SplitterDistance=Math.Max(previewMin,Math.Min(available-editorMin,desired));
                split.Panel1MinSize=previewMin;split.Panel2MinSize=editorMin;initialized=true;
            }
            finally{arranging=false;}
        }
        private static void Add(Control parent,string title,Action action)
        {var button=new Button {Text=title,AutoSize=true};button.Click+=(s,e)=>action();parent.Controls.Add(button);}
        private Button ActionButton(string title,Action action)
        {var button=new Button {Text=title,AutoSize=true,AccessibleName=title};button.Click+=(s,e)=>action();actions.Controls.Add(button);return button;}
        public void Configure(MvpCatalog catalog,VehicleProject value)
        {
            project=value;workspace=JointWorkspace.ForCurrentAssembly(value);
            definitionMode.SelectedIndex=workspace.Mode=="authored"?0:1;
            entries.Clear();var ready=0;var requests=catalog.JointRequests(value);
            foreach(var r in requests)
            {
                var bindings=workspace.Bindings.Where(b=>b.Request==r.Id).Take(2).ToArray();
                var owner=VehicleReadiness.SavedRequestOwner(value,r);
                var binding=bindings.FirstOrDefault();
                var bound=bindings.Length==1&&owner!=null&&binding.ComponentId==owner.Id&&VehicleReadiness.BindingReviewed(value,workspace,requests,binding);
                var state=bindings.Length==0?"needs CAD":bound?(string.IsNullOrEmpty(binding.MirrorRequest)?"bound":"mirrored"):"needs repair";
                if(bound)ready++;
                var source=value.JointWorkspace.Bindings.Any(b=>b.Request==r.Id)?null:VehicleReadiness.MirrorSource(value,workspace,requests,r);
                entries.Add(new Entry {Id=r.Id,Role=r.Role,Request=r,Label=r.Label+" | "+state,Component=owner?.Id??binding?.ComponentId,
                    MirrorSource=source,Binding=binding});
            }
            mirrorLeft.Enabled=entries.Any(e=>e.MirrorSource?.Role[1]=='l');
            mirrorRight.Enabled=entries.Any(e=>e.MirrorSource?.Role[1]=='r');
            foreach(var joint in workspace.Joints)entries.Add(new Entry {Id=joint.Id,Joint=joint,Label=joint.Label,Component=joint.Child,
                Role=value.Components.FirstOrDefault(c=>c.Id==joint.Child)?.MvpRole});
            foreach(var c in value.Components.Where(c=>c.Template=="panel"||c.MvpRole=="accessory"||c.Template=="bulk"||c.IsFixedDrivelineHousing))
            {
                var anchors=new HashSet<string>(value.Anchors.Where(a=>a.ComponentId==c.Id).Select(a=>a.Id));
                var mounts=value.Connections.Where(m=>anchors.Contains(m.AnchorB)).ToArray();
                entries.Add(new Entry {Id="panel:"+c.Id,Role=c.MvpRole,Component=c.Id,
                    Label=c.Name+(c.WeldedToFrame?" | welded to frame":c.FixedToFrame?" | fixed to frame":" | "+mounts.Length+" fasteners"+(mounts.Any(m=>!string.IsNullOrEmpty(m.ReleaseSet))?" | linked release":""))});
            }
            var pending=workspace.Joints.Count(VehicleReadiness.JointNeedsReview);
            summary.Text=ready+" / "+requests.Count+" hardpoints bound\r\n"+(pending>0?pending+" joints need review":
                workspace.Mates.Count==0?"No native mates scanned.":"No joints awaiting review.");
            Filter(preserveScroll:true);
        }
        private void Filter(bool notifyOwner=false,bool preserveScroll=false)
        {
            var selected=(list.SelectedItem as Entry)?.Id;
            var top=preserveScroll&&list.Items.Count>0?((Entry)list.Items[list.TopIndex]).Id:null;
            var terms=search.Text.Trim().Split(new[]{' '},StringSplitOptions.RemoveEmptyEntries);
            var shown=entries.Where(e=>terms.All(t=>(e.Label+" "+e.Role+" "+e.Id).IndexOf(t,StringComparison.OrdinalIgnoreCase)>=0)).ToArray();
            populating=true;list.BeginUpdate();
            try
            {
                list.Items.Clear();
                list.Items.AddRange(shown);
                var retained=shown.FirstOrDefault(e=>e.Id==selected);
                list.SelectedItem=retained??shown.FirstOrDefault();
                if(top!=null&&retained!=null)
                {
                    var topIndex=Array.FindIndex(shown,e=>e.Id==top);
                    if(topIndex>=0)list.TopIndex=topIndex;
                }
            }
            finally{list.EndUpdate();populating=false;}
            Selected(notifyOwner);
        }
        private void Selected(bool notifyOwner)
        {
            var entry=list.SelectedItem as Entry;
            if(entry==null){detail.Text="No matching joint or hardpoint request.";foreach(Button b in actions.Controls)b.Visible=false;return;}
            var mirroredFrom=entry.Binding?.MirrorRequest;
            if(notifyOwner&&Visible&&entry.Component!=null)OwnerSelected?.Invoke(entry.Component);
            if(entry.Role!=null)reference.SelectMarker(entry.Role,entry.Request?.Marker);
            if(entry.Id.StartsWith("panel:"))
            {
                var welded=project.Components.Any(c=>c.Id==entry.Component&&c.WeldedToFrame);
                detail.Text=entry.Label+(welded?"\r\nOpen Welds to capture or review the weld path.":
                    "\r\nUse CAD points to capture both sides, then connect them in Fasteners.");
            }
            else if(entry.Joint!=null)
            {
                var j=entry.Joint;detail.Text=j.Label+"\r\n"+(j.Issue??(j.Center?.Length==3?"Centre (BeamNG m): "+string.Join(", ",j.Center.Select(p=>p.ToString("G5"))):""));
            }
            else
            {
                var instruction=ReferenceSkeleton.HardpointLocationInstruction(entry.Role,entry.Request?.Marker);
                detail.Text=entry.Label+"\r\n"+(instruction??"Capture one point at the actual joint or mount centre.")+
                    "\r\nSelect a reference point, 3D sketch point, vertex or a circular edge centred there.";
                if(!string.IsNullOrEmpty(mirroredFrom))
                {
                    var source=entries.FirstOrDefault(e=>e.Id==mirroredFrom)?.Request?.Label??mirroredFrom;
                    detail.Text+="\r\nMirrored from "+source+" across BeamNG X = 0. Capture CAD here to replace it.";
                }
                else if(entry.MirrorSource!=null)
                    detail.Text+="\r\nYou can mirror "+entry.MirrorSource.Label+" across BeamNG X = 0 for symmetric CAD.";
            }
            captureAction.Visible=bindAction.Visible=entry.Request!=null;
            mirrorAction.Visible=entry.MirrorSource!=null;
            removeMirrorAction.Visible=!string.IsNullOrEmpty(mirroredFrom);
            var owners=project.Components.Where(c=>entry.Request!=null&&(entry.Request.Id.StartsWith(c.Id+".",StringComparison.Ordinal)||c.MvpRole==entry.Request.Role)).ToArray();
            bindAction.Enabled=entry.Request!=null&&workspace.Joints.Any(j=>j.Status=="approved"&&string.IsNullOrEmpty(j.Issue)&&j.Center?.Length==3&&owners.Any(c=>j.Parent==c.Id||j.Child==c.Id));
            approveAction.Visible=entry.Joint!=null;
            positionAction.Visible=entry.Joint?.MateIds.Count>0;
            approveAction.Enabled=entry.Joint!=null&&string.IsNullOrEmpty(entry.Joint.Issue);
            positionAction.Text=entry.Joint?.Status=="positioning_only"?"Use for physics":"Positioning only";
            highlightAction.Visible=string.IsNullOrEmpty(mirroredFrom)&&!string.IsNullOrEmpty(entry.Component)&&project.Components.Any(c=>c.Id==entry.Component)&&
                (entry.Request==null||workspace.Bindings.Any(b=>b.Request==entry.Id&&b.ComponentId==entry.Component));
            requirements.SetToolTip(bindAction,bindAction.Enabled?"Bind an approved joint to this requested hardpoint.":"Select a hardpoint request and scan/approve a joint belonging to its component first.");
        }
        protected override void Dispose(bool disposing){if(disposing)requirements.Dispose();base.Dispose(disposing);}
    }
}
