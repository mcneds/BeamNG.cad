using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private readonly Label savedFastenerPreviewStatus = new Label
        {
            Name="SavedFastenerPreviewStatus", AutoSize=true, Margin=new Padding(3,0,3,4)
        };
        private readonly System.Windows.Forms.Timer savedAttachmentPreviewTimer = new System.Windows.Forms.Timer {Interval=250};
        private FastenerPreviewMarkers savedAttachmentPreview;
        private IntPtr savedAttachmentView;
        private string savedAttachmentConfiguration;
        private string savedFastenerHint;
        private bool refreshingFastenerList,refreshingMountAnchors;
        private Func<bool> savedFastenerTabOpen,cadPointTabOpen;

        private MountAnchor SelectedMountPoint=>anchors.SelectedItems.Count==1?anchors.SelectedItem as MountAnchor:null;

        private static void LayoutAttachmentList(TabPage page, Control actions, ListBox list, string caption, Label detail=null)
        {
            page.AutoScroll=false;
            list.IntegralHeight=false;
            list.HorizontalScrollbar=true;
            list.AccessibleName=caption;
            var layout=new TableLayoutPanel {Dock=DockStyle.Fill,ColumnCount=1,RowCount=detail==null?3:4,Padding=new Padding(3)};
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            layout.Controls.Add(actions,0,0);
            layout.Controls.Add(new Label {Text=caption,AutoSize=true,Margin=new Padding(3,6,3,2)},0,1);
            if(detail!=null)
            {
                layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
                layout.Controls.Add(detail,0,2);
                layout.ClientSizeChanged+=(s,e)=>detail.MaximumSize=new Size(Math.Max(1,layout.ClientSize.Width-layout.Padding.Horizontal-detail.Margin.Horizontal),0);
            }
            layout.RowStyles.Add(new RowStyle(SizeType.Percent,100));
            layout.Controls.Add(list,0,layout.RowCount-1);
            page.Controls.Add(layout);
        }

        private void InitializeSavedAttachmentPreview(TabPage cadPoints,TabPage fasteners,TabControl stages,TabPage joints)
        {
            var inspector=(TabControl)fasteners.Parent;
            savedFastenerTabOpen=()=>inspector.SelectedTab==fasteners&&stages.SelectedTab==joints;
            cadPointTabOpen=()=>inspector.SelectedTab==cadPoints&&stages.SelectedTab==joints;
            inspector.SelectedIndexChanged+=(s,e)=>RefreshSavedAttachmentPreview();
            stages.SelectedIndexChanged+=(s,e)=>RefreshSavedAttachmentPreview();
            connections.VisibleChanged+=(s,e)=>RefreshSavedAttachmentPreview();
            anchors.VisibleChanged+=(s,e)=>RefreshSavedAttachmentPreview();
            savedAttachmentPreviewTimer.Tick+=(s,e)=>RefreshSavedAttachmentPreview(selectionChanged:false);
            Disposed+=(s,e)=>{savedAttachmentPreviewTimer.Dispose();ClearSavedAttachmentMarkers();};
        }

        private void RefreshSavedAttachmentPreview(bool selectionChanged=true)
        {
            if(IsDisposed||Disposing||refreshingFastenerList||refreshingMountAnchors)return;
            if(fastenerEditor!=null)
            {
                savedAttachmentPreviewTimer.Stop();
                ClearSavedAttachmentMarkers();
                savedFastenerPreviewStatus.Text="Fastener editor is open.";
                return;
            }
            var showCadPoints=cadPointTabOpen()&&anchors.Visible&&anchors.SelectedItems.Count>0;
            var connection=savedFastenerTabOpen()&&connections.Visible?connections.SelectedItem as MountConnection:null;
            if(!showCadPoints&&connection==null)
            {
                savedAttachmentPreviewTimer.Stop();
                ClearSavedAttachmentMarkers();
                savedFastenerPreviewStatus.Text="Select a connection to preview its saved points.";
                return;
            }

            savedAttachmentPreviewTimer.Start();
            try
            {
                selection.ValidateDocument();
                var view=model.ActiveView as ModelView;
                var window=new IntPtr(view?.GetViewHWndx64()??0);
                if(window==IntPtr.Zero)throw new InvalidOperationException("No active SolidWorks graphics view.");
                var configuration=selection.Configuration;
                if(selectionChanged||window!=savedAttachmentView||configuration!=savedAttachmentConfiguration)
                {
                    var points=showCadPoints?SelectedCadPointPositions(configuration):SavedFastenerPositions(connection,configuration);
                    if(window!=savedAttachmentView||points.Length==0||savedAttachmentPreview?.GraphicsError!=null)ClearSavedAttachmentMarkers();
                    savedAttachmentView=window;
                    savedAttachmentConfiguration=configuration;
                    if(points.Length>0)
                    {
                        if(savedAttachmentPreview==null)savedAttachmentPreview=new FastenerPreviewMarkers(model,view);
                        savedAttachmentPreview.Show(points);
                    }
                }

                if(showCadPoints)return;
                var error=savedAttachmentPreview?.GraphicsError;
                if(error==null&&!selectionChanged&&savedAttachmentPreview!=null&&!savedAttachmentPreview.HasGraphicsFrame)
                    error="SolidWorks has not supplied a graphics frame.";
                savedFastenerPreviewStatus.Text=savedFastenerHint+(error==null?"":" Preview unavailable. "+error);
            }
            catch(Exception error) when(error is COMException||error is InvalidOperationException||error is NotSupportedException)
            {
                ClearSavedAttachmentMarkers();
                if(!showCadPoints)savedFastenerPreviewStatus.Text="Preview unavailable. "+error.Message;
            }
        }

        private double[][] SelectedCadPointPositions(string configuration)
        {
            var owner=Selected;
            if(owner==null||!string.IsNullOrEmpty(owner.Configuration)&&owner.Configuration!=configuration)
                return Array.Empty<double[]>();
            return anchors.SelectedItems.Cast<MountAnchor>().Where(SavedFastenerPosition)
                .Select(point=>AxisMapping.ToCad(point.Position,AxisMapping.Standard)).ToArray();
        }

        private double[][] SavedFastenerPositions(MountConnection connection,string configuration)
        {
            var hints=new List<string>();
            var points=new List<double[]>(2);
            var parent=FindFastenerPoint(connection.AnchorA);
            var child=FindFastenerPoint(connection.AnchorB);
            var childOwner=project.Components.FirstOrDefault(c=>c.Id==child?.ComponentId);
            if(!string.IsNullOrEmpty(childOwner?.FrameAttachment))hints.Add("Inactive while the component is attached to the frame.");
            AddSavedFastenerPoint(parent,"Parent",configuration,points,hints);
            AddSavedFastenerPoint(child,"Child",configuration,points,hints);
            savedFastenerHint=hints.Count==0?"Showing saved fastener points.":string.Join(" ",hints);
            return points.ToArray();
        }

        private MountAnchor FindFastenerPoint(string id)=>string.IsNullOrEmpty(id)?null:project.Anchors.FirstOrDefault(a=>a.Id==id);

        private void AddSavedFastenerPoint(MountAnchor anchor,string end,string configuration,List<double[]> points,List<string> hints)
        {
            if(anchor==null){hints.Add(end+" point is missing.");return;}
            if(!SavedFastenerPosition(anchor))
            {hints.Add(end+" point needs repair.");return;}
            var owner=project.Components.FirstOrDefault(c=>c.Id==anchor.ComponentId);
            if(owner==null){hints.Add(end+" point has no saved component.");return;}
            if(!string.IsNullOrEmpty(owner.Configuration)&&owner.Configuration!=configuration)
            {hints.Add(end+" point belongs to configuration "+owner.Configuration+".");return;}

            var position=AxisMapping.ToCad(anchor.Position,AxisMapping.Standard);
            // Separate generated endpoints often share a single physical location.
            if(!points.Any(p=>p.Zip(position,(a,b)=>(a-b)*(a-b)).Sum()<=1e-12))points.Add(position);
        }

        private void ClearSavedAttachmentMarkers()
        {
            var markers=savedAttachmentPreview;
            savedAttachmentPreview=null;
            savedAttachmentView=IntPtr.Zero;
            savedAttachmentConfiguration=null;
            try {markers?.Dispose();}
            catch(COMException) { }
        }

        private bool EditAttachmentFields(string title, string action, params (string Label, Control Value)[] fields)
        {
            using(var dialog=new Form {Text=title,Width=540,Height=Math.Min(420,145+fields.Length*32),StartPosition=FormStartPosition.CenterParent,ShowInTaskbar=false})
            {
                var scroll=new Panel {AutoScroll=true,Dock=DockStyle.Fill};
                var table=new TableLayoutPanel {AutoSize=true,Dock=DockStyle.Top,ColumnCount=2,Padding=new Padding(8)};
                table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,44));
                table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,56));
                foreach(var field in fields)
                {
                    var row=table.RowCount++;
                    table.RowStyles.Add(new RowStyle(SizeType.AutoSize));
                    table.Controls.Add(new Label {Text=field.Label,AutoSize=true,Margin=new Padding(3,5,3,3)},0,row);
                    field.Value.Dock=DockStyle.Top;
                    table.Controls.Add(field.Value,1,row);
                }
                scroll.Controls.Add(table);
                var buttons=new FlowLayoutPanel {Dock=DockStyle.Bottom,AutoSize=true,FlowDirection=FlowDirection.RightToLeft,Padding=new Padding(5)};
                var close=new Button {Text="Cancel",DialogResult=DialogResult.Cancel,AutoSize=true};
                var commit=new Button {Text=action,DialogResult=DialogResult.OK,AutoSize=true};
                buttons.Controls.AddRange(new Control[]{close,commit});
                dialog.Controls.Add(scroll);dialog.Controls.Add(buttons);
                dialog.AcceptButton=commit;dialog.CancelButton=close;
                var dispatcher=SynchronizationContext.Current;
                try {return dialog.ShowDialog(this)==DialogResult.OK;}
                finally
                {
                    SynchronizationContext.SetSynchronizationContext(dispatcher);
                    foreach(var field in fields)table.Controls.Remove(field.Value);
                }
            }
        }

        private Task EditMountPoint(bool edit)
        {
            if(!edit)
            {
                CaptureMountPoints();
                return Task.CompletedTask;
            }
            var point=SelectedMountPoint??throw new InvalidOperationException("Select one CAD point to edit.");
            anchorName.Text=point.Name;
            for(var i=0;i<3;i++)offsets[i].Value=Clamp(offsets[i],point.Offset[i]*1000);
            using(var capture=new CheckBox {Text="Use current CAD selection",AutoSize=true})
            {
                if(EditAttachmentFields("Edit CAD point","Save",("Name",anchorName),("Local X offset (mm)",offsets[0]),
                    ("Local Y offset (mm)",offsets[1]),("Local Z offset (mm)",offsets[2]),("Repair CAD reference",capture)))
                {
                    if(capture.Checked)RepairMountPoint();else SaveOffsets();
                }
            }
            return Task.CompletedTask;
        }

        private void RefreshMountAnchorSelection()
        {
            if(refreshingMountAnchors)return;
            editMountPoint.Enabled=anchors.SelectedItems.Count==1;
            removeMountPoints.Enabled=anchors.SelectedItems.Count>0;
            if(cadPointTabOpen())RefreshSavedAttachmentPreview();
        }

        private Task RemoveMountPoints()
        {
            var removed=new HashSet<string>(anchors.SelectedItems.Cast<MountAnchor>().Select(a=>a.Id));
            if(removed.Count==0)return Task.CompletedTask;

            var originalAnchors=project.Anchors;
            var originalConnections=project.Connections;
            project.Anchors=originalAnchors.Where(a=>!removed.Contains(a.Id)).ToList();
            project.Connections=originalConnections.Where(c=>!removed.Contains(c.AnchorA)&&!removed.Contains(c.AnchorB)).ToList();
            try {PersistProject();}
            catch
            {
                project.Anchors=originalAnchors;
                project.Connections=originalConnections;
                throw;
            }

            RefreshLists();
            ProjectChanged?.Invoke();
            status.Text="Removed "+removed.Count+" CAD point"+(removed.Count==1?".":"s.");
            return Task.CompletedTask;
        }

        private void CaptureMountPoints()
        {
            var owner=Required();
            var configuration=selection.Configuration;
            var service=new MountAnchors(app,model);
            // Resolve and retain the picks before opening the naming dialog.
            var points=service.CapturePoints(owner);
            var canUseMidpoint=points.Length==2&&MountAnchors.CanCreateMidpoint(points[0],points[1]);
            anchorName.Text="Mount";
            using(var captureMode=new ComboBox {Name="CadPointCaptureMode",DropDownStyle=ComboBoxStyle.DropDownList})
            {
                var title=points.Length==1?"Capture CAD point":"Capture CAD points";
                if(canUseMidpoint)
                {
                    captureMode.Items.AddRange(new object[]{"Midpoint","Separate points"});
                    captureMode.SelectedIndex=0;
                    if(!EditAttachmentFields(title,"Capture",("Capture as",captureMode),("Name or prefix",anchorName)))return;
                }
                else if(!EditAttachmentFields(title,"Capture",(points.Length==1?"Name":"Name prefix",anchorName)))return;

                selection.ValidateDocument();
                if(selection.Configuration!=configuration)
                    throw new InvalidOperationException("The CAD configuration changed. Select the mounting points again.");
                if(canUseMidpoint&&captureMode.SelectedIndex==0)
                    points=new[]{service.CreateMidpoint(points[0],points[1])};
                else foreach(var point in points)service.Update(point);
            }

            var prefix=anchorName.Text.Trim();
            if(prefix.Length==0)prefix="Mount";
            if(points.Length==1)points[0].Name=prefix;
            else
            {
                var names=new HashSet<string>(project.Anchors.Where(a=>a.ComponentId==owner.Id).Select(a=>a.Name),StringComparer.CurrentCultureIgnoreCase);
                var number=1;
                foreach(var point in points)
                {
                    do {point.Name=prefix+" "+number++;} while(!names.Add(point.Name));
                }
            }
            project.Anchors.AddRange(points);
            try {PersistProject();}
            catch
            {
                foreach(var point in points)project.Anchors.Remove(point);
                throw;
            }
            ProjectChanged?.Invoke();
            RefreshLists();
            anchors.ClearSelected();
            anchors.SelectedItem=points[0];
            status.Text=owner.Name+" · captured "+points.Length+" CAD point"+(points.Length==1?".":"s.");
        }

        private static bool FrameAttachmentCandidate(ComponentDefinition c) => c.Template!="calibrated_frame"&&c.Representation!="visual_only"&&
            (string.IsNullOrEmpty(c.MvpRole)||c.MvpRole=="accessory"||c.MvpRole.StartsWith("panel",StringComparison.Ordinal)||
                Driveline.IsHousingRole(c.MvpRole));

        private void ValidateFrameAttachment(ComponentDefinition component,string mode)
        {
            if(mode==null)return;
            var housing=Driveline.IsHousingRole(component.MvpRole);
            if(!FrameAttachmentCandidate(component)||mode!="fixed"&&(mode!="welded"||housing||!AutoConnectPanel(component)))
                throw new InvalidOperationException("Choose an attachment mode available for this group.");
            if(project.Components.Count(c=>c.Template=="calibrated_frame"&&c.Representation!="visual_only")!=1)
                throw new InvalidOperationException("Assign one physical calibrated frame first.");
            if(mode=="welded"&&!string.IsNullOrEmpty(component.MassPolicy)&&component.MassPolicy!="cad")
                throw new InvalidOperationException("Use CAD material mass for welded panels.");
            if(mode=="fixed"&&(component.MassPolicy=="exclude"||!housing&&component.SurfaceMassMode=="ignore"&&component.MassPolicy!="custom"))
                throw new InvalidOperationException("Fixed frame attachments require CAD mass or a positive custom mass.");
            if(project.JointWorkspace.Members.Any(m=>m.ComponentId==component.Id)||project.JointWorkspace.Joints.Any(j=>
                (j.Parent==component.Id||j.Child==component.Id)&&j.Status=="approved"&&j.Kind!="rigid"))
                throw new InvalidOperationException("Remove moving members or approved motion joints for this component first.");
        }

        private void ValidateAttachmentSupports(IReadOnlyDictionary<string,string> modes)
        {
            var attached = project.Components.Where(c =>
                modes.TryGetValue(c.Id,out var mode) ? mode=="welded"||mode=="fixed" : c.WeldedToFrame||c.FixedToFrame)
                .ToDictionary(c=>c.Id);
            var owners = project.Anchors.ToLookup(a=>a.Id);
            foreach(var connection in project.Connections)
            {
                var parent = owners[connection.AnchorA].FirstOrDefault()?.ComponentId;
                var child = owners[connection.AnchorB].FirstOrDefault()?.ComponentId;
                if(parent==null||!attached.TryGetValue(parent,out var support))continue;
                if(child!=null&&attached.ContainsKey(child))continue;
                if(!modes.ContainsKey(parent)&&(child==null||!modes.ContainsKey(child)))continue;
                throw new InvalidOperationException(support.Name+" — Reassign "+connection.Name+
                    " to a point on the frame or keep its child fixed or welded.");
            }
        }
    }
}
