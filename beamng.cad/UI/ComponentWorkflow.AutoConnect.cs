using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using BeamNG.Cad.FramePipeline;
using ISldWorks = SolidWorks.Interop.sldworks.ISldWorks;
using ModelDoc2 = SolidWorks.Interop.sldworks.ModelDoc2;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        [DataContract] private sealed class AutoConnectReport
        {
            [DataMember] public List<AutoConnectRow> Rows=new List<AutoConnectRow>();
        }
        [DataContract] private sealed class AutoConnectRow
        {
            [DataMember] public string Id,ComponentId,Name,Status,Issue;
            [DataMember] public List<MountAnchor> Anchors;
            [DataMember] public List<MountConnection> Connections;
            public bool HasVerifiedSupport=>Connections?.Count>0&&Connections.All(c=>c.SupportPosition?.Length==3);
            public override string ToString()=>Name+" | "+Status+(string.IsNullOrEmpty(Issue)?"":" | "+Issue);
        }
        private async Task AcknowledgeVisualMass()
        {
            SaveParameters();var component=Required();
            await ReviewVisualMassAsync(app,model,project,component,settings,cancel.Token,new Progress<string>(Report));
            Save();RefreshLists();
            status.Text=component.Name+": visual only, mass excluded. The label remains visible; changed geometry requires review again.";
        }

        internal static async Task ReviewVisualMassAsync(ISldWorks app,ModelDoc2 model,VehicleProject project,
            ComponentDefinition component,ExporterSettings settings,CancellationToken token,IProgress<string> progress)
        {
            if(component.Representation!="visual_only")
                throw new InvalidOperationException("Select Visual only first. This means no independent collision or breakaway.");

            var selection=new FrameSelection(app,model,true);
            selection.ValidateDocument();
            await ExportComponentGeometryAsync(selection,component,project,settings,token,progress.Report);
            var output=NewOutputPath(settings,"visual-mass-review")+".json";
            await RunWorkerAsync("acknowledge-mass",output,component.Id,project,project.FilePath,settings,token,progress);
            var data=new System.Web.Script.Serialization.JavaScriptSerializer().Deserialize<Dictionary<string,string>>(File.ReadAllText(output));
            component.MassAcknowledgement=data["Hash"];
        }
        private async Task EnsureCurrentFrame(VehicleProject snapshot)
        {
            var check=NewFolder("frame-readiness")+".json";await WorkerRun("frame-current",check,input:snapshot);
            var result=new System.Web.Script.Serialization.JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(check));if((bool)result["Current"])return;
            using var frameTiming=BuildTiming.Measure("regenerate calibrated frame");
            Report("Regenerating frame: "+result["Reason"]);var frame=snapshot.Components.Single(c=>c.Template=="calibrated_frame");var output=NewFolder("automatic-frame");
            var weldProject="";
            if(snapshot.Components.Any(c=>c.WeldedToFrame))
            {
                weldProject=output+".input.json";
                JsonFile.Write(weldProject,snapshot);
            }
            try
            {
                using var hullTiming=BuildTiming.Measure("prepare frame hull");
                await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,
                    Path.Combine(Path.GetDirectoryName(Worker),"prepare_frame.py"),"--geometry "+OwnedWorker.Quote(Path.Combine(frame.GeometryDirectory,"geometry.json"))+
                    " --materials "+OwnedWorker.Quote(settings.FrameSource)+" --output "+OwnedWorker.Quote(output)+" --blender "+OwnedWorker.Quote(settings.BlenderExecutable)+" --cgal "+OwnedWorker.Quote(settings.CgalPythonExecutable)+" --validate-sections"+
                    (weldProject.Length==0?"":" --project "+OwnedWorker.Quote(weldProject)),new Progress<string>(Report),cancel.Token,null,settings.FrameOutput);
            }
            finally{if(weldProject.Length>0)File.Delete(weldProject);}
            string generation;
            using(BuildTiming.Measure("prepare frame fixtures"))
            {
                await WorkerRun("mount-plan",Path.Combine(output,"frame-mounts.json"),input:snapshot);
                generation=await CalibrationBuilder.PrepareAsync(settings,output,new Progress<string>(Report),cancel.Token);
            }
            using(var review=new FixtureReview(Path.Combine(generation,"review.json")))if(review.ShowDialog(this)!=DialogResult.OK)throw new OperationCanceledException("Frame fixtures need review; prepared generation retained.");
            const string material="solidworks-assigned";
            using(BuildTiming.Measure("calibrate frame"))await CalibrationBuilder.CalibrateSelectedAsync(settings,generation,material,new Progress<string>(Report),cancel.Token);
            var receipt=await CalibrationBuilder.PackageProjectAsync(settings,generation,material,project,new Progress<string>(Report),cancel.Token);project.SelectFrameBuild(receipt);snapshot.FrameBuildReceipt=receipt;settings.LastCalibrationGeneration=generation;settings.Save();Save();
        }
        private static bool AutoConnectPanel(ComponentDefinition component)=>
            component.Template=="panel"||(component.MvpRole??"").StartsWith("panel",StringComparison.Ordinal);

        private async Task AutoConnect()
        {
            if(Selected!=null)SaveParameters();
            var panels = project.Components.Where(c => AutoConnectPanel(c) && c.Representation != "visual_only" &&
                string.IsNullOrEmpty(c.FrameAttachment)).ToList();
            if (panels.Count > 0 && panels.All(c => c.FastenerPatternReviewed))
            {
                status.Text = "Auto-connect kept every reviewed panel pattern. Use Review panel pattern to edit its sites.";
                return;
            }
            decimal inset=10,range=50;
            bool allowMissingSupport;
            string strengthBasis;
            double? releaseExtensionMetres;
            using(var options=new Form {Text="Auto-connect — starting settings",Width=580,Height=420,StartPosition=FormStartPosition.CenterParent})
            {
                var controls=new FlowLayoutPanel {Dock=DockStyle.Fill,FlowDirection=FlowDirection.TopDown,WrapContents=false,AutoScroll=true};var corner=Number(0,100,10);var distance=Number(1,1000,50);
                controls.Controls.Add(new Label {AutoSize=true,Text="Corner inset (mm)"});controls.Controls.Add(corner);controls.Controls.Add(new Label {AutoSize=true,Text="Maximum inward support distance (mm)"});controls.Controls.Add(distance);
                var useFrame=new CheckBox {Text="Use frame where no support is found",AutoSize=true};
                controls.Controls.Add(useFrame);
                var basis = new ComboBox { Width=350, DropDownStyle=ComboBoxStyle.DropDownList, AccessibleName="Failure force applies to" };
                basis.Items.Add("Keep saved choices (each beam for new fasteners)");
                if (NativeFasteners) basis.Items.AddRange(new object[] { "Each connector beam", FastenerEditor.WholeFastenerChoice });
                basis.SelectedIndex=0;
                basis.Enabled=NativeFasteners;
                controls.Controls.Add(new Label {AutoSize=true,Text="Failure force applies to"});
                controls.Controls.Add(basis);
                var travelMode=new ComboBox {Name="AutoFastenerReleaseExtensionMode",Width=350,DropDownStyle=ComboBoxStyle.DropDownList,AccessibleName="Release after stretch"};
                travelMode.Items.AddRange(new object[]{"Keep saved choices (off for new fasteners)","Off (force only)"});
                if(NativeFasteners || !string.IsNullOrWhiteSpace(project.TemplateDefinitionPath))
                    travelMode.Items.Add("Set for short breakable links");
                travelMode.SelectedIndex=0;
                var travel=Number(0,1000000000M,0);travel.DecimalPlaces=3;travel.Name="AutoFastenerReleaseExtension";travel.Enabled=false;
                var next=new Button {Text="Generate preview",AutoSize=true,DialogResult=DialogResult.OK};
                void UpdateTravel()
                {
                    travelMode.Enabled=basis.SelectedIndex!=2;
                    travel.Enabled=travelMode.Enabled && travelMode.SelectedIndex==2;
                    next.Enabled=!travel.Enabled || travel.Value>0;
                }
                travelMode.SelectedIndexChanged+=(sender,args)=>UpdateTravel();
                travel.ValueChanged+=(sender,args)=>UpdateTravel();
                basis.SelectedIndexChanged+=(sender,args)=>UpdateTravel();
                controls.Controls.Add(new Label {AutoSize=true,Text="Release after stretch (mm beyond the resting link length)"});
                controls.Controls.Add(travelMode);controls.Controls.Add(travel);
                controls.Controls.Add(next);options.Controls.Add(controls);
                if(options.ShowDialog(this)!=DialogResult.OK)return;inset=corner.Value;range=distance.Value;
                allowMissingSupport=useFrame.Checked;
                strengthBasis=basis.SelectedIndex==2?MountConnection.WholeFastener:basis.SelectedIndex==1?"per_beam":null;
                releaseExtensionMetres=!travelMode.Enabled || travelMode.SelectedIndex==0 ? (double?)null :
                    travelMode.SelectedIndex==1 ? 0.0 : (double)travel.Value/1000;
            }
            // SolidWorks can leave the thread without the WinForms dispatcher
            // after the modal loop. Restore it before the scan creates progress callbacks.
            if(!(SynchronizationContext.Current is WindowsFormsSynchronizationContext))
                SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
            await ScanJoints();var stamp=model.GetUpdateStamp();var configuration=selection.Configuration;
            var rigidEnds=new HashSet<string>(project.Connections.Where(c=>c.Template=="fixed").Select(c=>c.AnchorB));
            var mountedOwners=new HashSet<string>(project.Anchors.Where(a=>rigidEnds.Contains(a.Id)).Select(a=>a.ComponentId));
            var supports=new HashSet<string>(project.JointWorkspace.Placements.GroupBy(p=>p.ComponentId)
                .Where(g=>mountedOwners.Contains(g.Key)&&g.All(p=>p.Fixed)).Select(g=>g.Key));
            foreach(var component in project.Components.Where(c=>c.Representation!="visual_only"&&string.IsNullOrEmpty(c.FrameAttachment)&&
                (!c.FastenerPatternReviewed&&AutoConnectPanel(c)||c.MvpRole=="frame"||c.Template=="calibrated_frame"||supports.Contains(c.Id))))
            {
                cancel.Token.ThrowIfCancellationRequested();
                await Export(component);
            }
            if(stamp!=model.GetUpdateStamp())throw new InvalidOperationException("CAD changed while exporting. Run Auto-connect again.");
            var output=NewFolder("auto-connect")+".json";var snapshot=output+".input.json";JsonFile.Write(snapshot,project);
            var arguments="auto-connect --project "+OwnedWorker.Quote(snapshot)+" --output "+OwnedWorker.Quote(output)+
                " --corner-inset "+((double)inset/1000).ToString(System.Globalization.CultureInfo.InvariantCulture)+
                " --support-distance "+((double)range/1000).ToString(System.Globalization.CultureInfo.InvariantCulture);
            if(allowMissingSupport)arguments+=" --allow-missing-support";
            if(strengthBasis!=null)arguments+=" --strength-basis "+strengthBasis;
            if(releaseExtensionMetres.HasValue)arguments+=releaseExtensionMetres.Value==0 ? " --clear-release-extension" :
                " --release-extension-m "+releaseExtensionMetres.Value.ToString("R",System.Globalization.CultureInfo.InvariantCulture);
            await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,Worker,arguments,new Progress<string>(Report),cancel.Token,null,settings.FrameOutput);
            var report=JsonFile.Read<AutoConnectReport>(output);
            if(report.Rows.Count==0)
            {
                status.Text="No physical panels are assigned for automatic fasteners.";
                return;
            }
            AutoConnectRow[] rows;
            using(var markers=new FastenerPreviewMarkers(model))
            using(var dialog=new Form {Text="Auto-connect — preview and apply",Width=520,Height=570,StartPosition=FormStartPosition.Manual,ShowInTaskbar=false})
            {
                const string help="Select a panel name to preview its fastener points. Tick its box to include it when applying. You can orbit, pan and zoom while reviewing.";
                var search=new TextBox {Dock=DockStyle.Top};
                var list=new ListView {Dock=DockStyle.Fill,View=View.Details,HeaderStyle=ColumnHeaderStyle.None,
                    CheckBoxes=true,FullRowSelect=true,MultiSelect=false,HideSelection=false,AccessibleName="Panel fastener proposals"};
                list.Columns.Add("Panel proposal");
                var detail=new TextBox {Dock=DockStyle.Bottom,Height=110,Multiline=true,ReadOnly=true,ScrollBars=ScrollBars.Vertical,Text=help};
                var apply=new Button {Text="Apply checked proposals",Dock=DockStyle.Bottom,Height=36};
                var checkedIds=new HashSet<string>(report.Rows.Where(r=>r.Status=="ready"&&r.HasVerifiedSupport).Select(r=>r.Id));
                var close=new Button {Text="Close",Dock=DockStyle.Bottom,Height=28};close.Click+=(s,e)=>dialog.Close();dialog.CancelButton=close;
                var reviewed=new TaskCompletionSource<bool>(TaskCreationOptions.RunContinuationsAsynchronously);
                var accepted=false;
                var filtering=false;
                AutoConnectRow SelectedRow()=>list.SelectedItems.Count==0?null:(AutoConnectRow)list.SelectedItems[0].Tag;
                void PreviewSelection()
                {
                    if(filtering)return;
                    var row=SelectedRow();
                    detail.Text=row?.ToString()??help;
                    var points=new List<double[]>();
                    var supportMarkers=new List<bool>();
                    if(row?.Connections!=null)
                    {
                        var ends=row.Anchors.ToDictionary(a=>a.Id);
                        foreach(var connection in row.Connections)
                        {
                            var site=ends[connection.AnchorB].Position;
                            var parent=project.Components.First(c=>c.Id==ends[connection.AnchorA].ComponentId).Name;
                            var support=connection.SupportPosition;
                            points.Add(AxisMapping.ToCad(site,AxisMapping.Standard));supportMarkers.Add(false);
                            if(support?.Length==3)
                            {
                                points.Add(AxisMapping.ToCad(support,AxisMapping.Standard));supportMarkers.Add(true);
                                var gap=Math.Sqrt(site.Zip(support,(a,b)=>(a-b)*(a-b)).Sum());
                                detail.AppendText($"\r\n{connection.Name} | {parent} | {gap*1000:0.##} mm to support");
                            }
                            else detail.AppendText($"\r\n{connection.Name} | {parent} | no CAD support");
                            if (connection.StrengthBasis == MountConnection.WholeFastener)
                                detail.AppendText($" | experimental release target {connection.Strength:0.##} N per fastener");
                            if (connection.ReleaseExtension is double travelLimit)
                                detail.AppendText($" | release after {travelLimit*1000:0.###} mm of stretch");
                        }
                    }
                    try
                    {
                        selection.ValidateDocument();
                        markers.Show(points.ToArray(),supportMarkers.ToArray());
                        if(markers.GraphicsError!=null)detail.Text+="\r\nPoint preview unavailable: "+markers.GraphicsError;
                    }
                    catch(Exception error){detail.Text+="\r\n"+error.Message;}
                }
                void Filter(bool selectFirstReady=false)
                {
                    var selected=SelectedRow();
                    var items=report.Rows.Where(r=>r.ToString().IndexOf(search.Text,StringComparison.OrdinalIgnoreCase)>=0)
                        .Select(r=>new ListViewItem(r.ToString()) {Tag=r,Checked=checkedIds.Contains(r.Id)}).ToArray();
                    var focused=items.FirstOrDefault(i=>i.Tag==selected);
                    if(selectFirstReady)focused=items.FirstOrDefault(i=>((AutoConnectRow)i.Tag).Status=="ready");
                    filtering=true;
                    list.BeginUpdate();
                    try
                    {
                        list.Items.Clear();
                        list.Items.AddRange(items);
                        list.AutoResizeColumns(ColumnHeaderAutoResizeStyle.ColumnContent);
                        if(focused!=null)
                        {
                            focused.Selected=true;
                            focused.Focused=true;
                            focused.EnsureVisible();
                        }
                    }
                    finally {list.EndUpdate();filtering=false;}
                    PreviewSelection();
                }
                search.TextChanged+=(s,e)=>Filter();
                list.SelectedIndexChanged+=(s,e)=>PreviewSelection();
                list.ItemCheck+=(s,e)=>{
                    if(filtering)return;
                    var row=(AutoConnectRow)list.Items[e.Index].Tag;
                    if(row.Status!="ready"){e.NewValue=CheckState.Unchecked;return;}
                    if(e.NewValue==CheckState.Checked)checkedIds.Add(row.Id);else checkedIds.Remove(row.Id);
                };
                apply.Click+=(s,e)=>{accepted=true;dialog.Close();};
                dialog.FormClosed+=(s,e)=>reviewed.TrySetResult(accepted);
                dialog.Controls.Add(list);dialog.Controls.Add(search);dialog.Controls.Add(detail);dialog.Controls.Add(close);dialog.Controls.Add(apply);
                var screen=Screen.FromControl(this).WorkingArea;
                dialog.Location=new Point(Math.Max(screen.Left,screen.Right-dialog.Width-12),screen.Top+40);
                dialog.Show(this);
                Filter(selectFirstReady:true);
                using(cancel.Token.Register(()=>{
                    try{dialog.BeginInvoke(new Action(dialog.Close));}catch(InvalidOperationException){}
                })) accepted=await reviewed.Task;
                cancel.Token.ThrowIfCancellationRequested();
                if(!accepted)return;
                rows=report.Rows.Where(r=>r.Status=="ready"&&checkedIds.Contains(r.Id)).ToArray();
            }
            selection.ValidateDocument();
            if(stamp!=model.GetUpdateStamp()||configuration!=selection.Configuration)throw new InvalidOperationException("CAD changed during review. Preview again.");
            if(rows.Length==0)return;
            if(rows.Any(r=>r.Connections==null||!project.Components.Any(c=>c.Id==r.ComponentId&&!c.FastenerPatternReviewed&&string.IsNullOrEmpty(c.FrameAttachment)&&AutoConnectPanel(c))||
                r.Connections.Any(c=>c.Template!="breakable_fastener")))
                throw new InvalidOperationException("Auto-connect only creates breakable panel fasteners. Generate a new preview.");
            File.Copy(project.FilePath,output+".before.beamng-project.json",false);
            var oldConnections=project.Connections;
            var oldAnchors=project.Anchors;
            var ownersByAnchor=oldAnchors.ToDictionary(a=>a.Id,a=>a.ComponentId);
            var replacedOwners=new HashSet<string>(rows.Select(row=>row.ComponentId));
            var replaced=new HashSet<MountConnection>(oldConnections.Where(c=>c.GeneratedSource=="auto_connect"&&!c.UserEdited&&
                ownersByAnchor.TryGetValue(c.AnchorB,out var owner)&&replacedOwners.Contains(owner)));
            var replacedEnds=new HashSet<string>(replaced.SelectMany(c=>new[]{c.AnchorA,c.AnchorB}));
            var newAnchors=rows.SelectMany(row=>row.Anchors).ToDictionary(a=>a.Id);
            project.Connections=oldConnections.Where(c=>!replaced.Contains(c)).Concat(rows.SelectMany(row=>row.Connections)).ToList();
            var used=project.ReferencedMountAnchorIds();
            project.Anchors=oldAnchors.Where(a=>!newAnchors.ContainsKey(a.Id)&&
                (a.GeneratedSource!="auto_connect"||!replacedEnds.Contains(a.Id)||used.Contains(a.Id))).Concat(newAnchors.Values).ToList();
            try{Save();}
            catch{project.Connections=oldConnections;project.Anchors=oldAnchors;throw;}
            RefreshLists();status.Text="Applied "+rows.Length+" panel fastener proposals. Undo project snapshot: "+output+".before.beamng-project.json";
        }
    }
}
