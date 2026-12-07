using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        [DataContract] private sealed class WeldPreviewReport
        {
            [DataMember] public WeldPreviewPanel[] Panels;
        }

        [DataContract] private sealed class WeldPreviewPanel
        {
            [DataMember] public string ReviewFingerprint;
            [DataMember] public double? WeldedLength,Perimeter;
            [DataMember] public double[][][] Spans,MissingSpans,AmbiguousSpans;
            [DataMember] public string[] GeometryIssues,CalibrationIssues;
            [DataMember] public WeldSeamResult[] Seams;
            [DataMember] public bool Authored;
        }

        [DataContract] private sealed class WeldSeamResult
        {
            [DataMember] public int Index;
            [DataMember] public string Support;
            [DataMember] public double MatchedLength,MissingLength;
            [DataMember] public double[][][] MatchedSpans,MissingSpans,RetainPaths;

            public string Label=>"Weld "+Index+" · "+(Support??"Unknown tube").Split('/').Last().Trim();
            public string ContactSummary=>$"Weld {Index} · {MatchedLength*1000:0.#} mm matched, {MissingLength*1000:0.#} mm missing";
        }

        private sealed class WeldReview
        {
            public VehicleProject Snapshot;
            public ComponentDefinition Frame,Panel;
            public string Directory;
            public int Stamp;
            public WeldPreviewPanel Result;
            public string Message;
        }

        private enum WeldDraftAction { Check, Add, KeepMatched, Remove, Clear }
        private enum WeldMarkers { Matched, Both, Missing, Ambiguous, Hidden }

        private readonly Dictionary<string,WeldReview> weldReviews=new Dictionary<string,WeldReview>();
        private TabPage weldPage;
        private ComboBox weldPanelPicker,weldMarkerMode;
        private DataGridView weldList;
        private Button checkWeld,addWeld,keepMatchedWelds,clearWelds,approveWelds;
        private TextBox weldDetails;
        private FastenerPreviewMarkers weldMarkers;
        private bool updatingWeldPicker,updatingWeldList;
        private WeldPreviewPanel displayedWeldResult;
        private string weldProjectPath;

        private ComponentDefinition SelectedWeldPanel=>weldPanelPicker?.SelectedItem as ComponentDefinition;
        private WeldSeamResult SelectedDraftWeld=>weldList?.CurrentRow?.Tag as WeldSeamResult;

        private void InitializeWeldEditor(TabPage page)
        {
            weldPage=page;
            page.AutoScroll=true;
            var fields=new TableLayoutPanel {Dock=DockStyle.Top,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,
                ColumnCount=1,Padding=new Padding(4)};
            fields.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            weldPanelPicker=new ComboBox {Name="WeldPanelChoice",
                DropDownStyle=ComboBoxStyle.DropDownList,Dock=DockStyle.Top,AccessibleName="Panel for weld review",FormattingEnabled=true};
            weldPanelPicker.Format+=(s,e)=>{if(e.ListItem is ComponentDefinition panel)e.Value=panel.Name;};
            weldList=new DataGridView {Name="WeldDraftRows",Dock=DockStyle.Top,Height=57,ReadOnly=true,
                AccessibleName="Draft welds",RowHeadersVisible=false,SelectionMode=DataGridViewSelectionMode.FullRowSelect,
                MultiSelect=false,AllowUserToAddRows=false,AllowUserToDeleteRows=false,AllowUserToResizeRows=false,
                BackgroundColor=SystemColors.Window,ScrollBars=ScrollBars.Vertical};
            weldList.Columns.Add(new DataGridViewTextBoxColumn {HeaderText="Weld",AutoSizeMode=DataGridViewAutoSizeColumnMode.Fill,
                SortMode=DataGridViewColumnSortMode.NotSortable});
            weldList.Columns.Add(new DataGridViewTextBoxColumn {HeaderText="Matched",Width=65,SortMode=DataGridViewColumnSortMode.NotSortable});
            weldList.Columns.Add(new DataGridViewTextBoxColumn {HeaderText="Gap",Width=59,SortMode=DataGridViewColumnSortMode.NotSortable});
            var deleteColumn=new DataGridViewButtonColumn {HeaderText="",Width=61,FlatStyle=FlatStyle.System};
            weldList.Columns.Add(deleteColumn);
            weldList.CellContentClick+=(s,e)=>{
                if(e.RowIndex>=0&&e.ColumnIndex==deleteColumn.Index&&weldList.Rows[e.RowIndex].Tag is WeldSeamResult weld)
                    Run(()=>EditWeldDraft(WeldDraftAction.Remove,weld.Index));
            };
            weldList.KeyDown+=(s,e)=>{
                if(e.KeyCode!=Keys.Delete||SelectedDraftWeld==null)return;
                var index=SelectedDraftWeld.Index;
                e.Handled=e.SuppressKeyPress=true;
                Run(()=>EditWeldDraft(WeldDraftAction.Remove,index));
            };
            weldMarkerMode=new ComboBox {Name="WeldPreviewSpanDisplay",DropDownStyle=ComboBoxStyle.DropDownList,
                Dock=DockStyle.Top,AccessibleName="Weld markers in the SolidWorks viewport"};
            weldMarkerMode.Items.AddRange(new object[]{"Matched contact (cyan)","Matched and missing (cyan and amber)",
                "Missing contact (amber)","Ambiguous contact (amber)","Hide markers"});
            weldMarkerMode.SelectedIndex=(int)WeldMarkers.Matched;
            var actions=Flow();
            Button WeldAction(string name,string caption,Action action)
            {
                var button=new Button {Name=name,Text=caption,AutoSize=true};
                button.Click+=(s,e)=>action();
                actions.Controls.Add(button);
                return button;
            }
            checkWeld=WeldAction("CheckWeldContact","Check contact",()=>Run(()=>EditWeldDraft(WeldDraftAction.Check)));
            addWeld=WeldAction("AddWeld","Add weld",()=>Run(()=>EditWeldDraft(WeldDraftAction.Add)));
            keepMatchedWelds=WeldAction("KeepMatchedWelds","Keep matched welds",()=>Run(()=>EditWeldDraft(WeldDraftAction.KeepMatched)));
            clearWelds=WeldAction("ClearWeldDraft","Clear draft",()=>Run(()=>EditWeldDraft(WeldDraftAction.Clear)));
            approveWelds=WeldAction("ApproveWelds","Approve welds",()=>Run(ApproveWeldDraft));
            WeldAction("ReviewWeldMaterials","Review Materials",()=>{if(SelectedWeldPanel is ComponentDefinition panel)ReviewMaterialsRequested?.Invoke(panel.Id);});
            var instructions=new Label {AutoSize=true,Text="Select two endpoints or connected panel edges, plus a face on the supporting tube. Click Add weld."};
            weldDetails=new TextBox {Name="WeldPreviewDetails",Dock=DockStyle.Top,Height=180,Multiline=true,ReadOnly=true,
                ScrollBars=ScrollBars.Vertical,BackColor=SystemColors.Window,AccessibleName="Weld contact and calibration results"};
            foreach(var field in new Control[]{new Label {AutoSize=true,Text="Panel"},weldPanelPicker,actions,instructions,
                weldList,weldMarkerMode,weldDetails})
            {
                fields.RowStyles.Add(new RowStyle(SizeType.AutoSize));
                fields.Controls.Add(field,0,fields.RowCount++);
            }
            page.Controls.Add(fields);
            fields.ClientSizeChanged+=(s,e)=>instructions.MaximumSize=new Size(Math.Max(80,fields.ClientSize.Width-16),0);
            weldPanelPicker.SelectedIndexChanged+=(s,e)=>{if(!updatingWeldPicker){weldMarkerMode.SelectedIndex=(int)WeldMarkers.Matched;ShowWeldReview();}};
            weldList.CurrentCellChanged+=(s,e)=>{if(!updatingWeldList)ShowWeldReview();};
            weldMarkerMode.SelectedIndexChanged+=(s,e)=>ShowWeldReview();
            page.VisibleChanged+=(s,e)=>{if(page.Visible)RefreshWeldEditor();else StopWeldMarkers();};
            page.Disposed+=(s,e)=>StopWeldMarkers();
        }

        private void RefreshWeldEditor(string selectedId=null)
        {
            if(weldPage?.Visible!=true||project==null)return;
            if(!string.Equals(weldProjectPath,project.FilePath,StringComparison.OrdinalIgnoreCase))
            {
                weldReviews.Clear();
                weldProjectPath=project.FilePath;
            }
            var selected=selectedId??SelectedWeldPanel?.Id??Selected?.Id;
            var panels=project.Components.Where(c=>AutoConnectPanel(c)&&FrameAttachmentCandidate(c)&&c.BodyIds?.Count==1)
                .OrderBy(c=>c.Name,StringComparer.CurrentCultureIgnoreCase).ToArray();
            updatingWeldPicker=true;
            try
            {
                weldPanelPicker.BeginUpdate();
                weldPanelPicker.Items.Clear();
                weldPanelPicker.Items.AddRange(panels);
                weldPanelPicker.SelectedItem=panels.FirstOrDefault(p=>p.Id==selected)??panels.FirstOrDefault();
            }
            finally{weldPanelPicker.EndUpdate();updatingWeldPicker=false;}
            ShowWeldReview();
        }

        private void ShowWeldReview(string error=null)
        {
            if(weldPage?.Visible!=true)return;
            var panel=SelectedWeldPanel;
            weldReviews.TryGetValue(panel?.Id??"",out var review);
            var current=IsCurrentWeldReview(review,panel);
            var result=current?review.Result:null;
            RefreshWeldList(result);
            var focus=SelectedDraftWeld;
            var weldCount=(review==null?panel?.WeldSeams:review.Panel.WeldSeams)?.Count??0;
            checkWeld.Enabled=addWeld.Enabled=panel!=null;
            clearWelds.Enabled=weldCount>0;
            var targets=ReviewSeams(result,focus?.Index);
            keepMatchedWelds.Enabled=targets.Any(seam=>seam.MissingLength>0)&&targets.Any(seam=>seam.RetainPaths?.Length>0);
            approveWelds.Enabled=!string.IsNullOrEmpty(result?.ReviewFingerprint);
            var lines=new List<string>();
            if(!string.IsNullOrEmpty(error))lines.Add(error);
            else if(!string.IsNullOrEmpty(review?.Message))lines.Add(review.Message);
            if(result!=null)
            {
                var length=(result.WeldedLength??0)*1000;
                if(result.Authored)lines.Add($"{weldCount} draft welds · {length:0.#} mm matched");
                else if(result.Perimeter.HasValue)lines.Add($"{length:0.#} of {result.Perimeter.Value*1000:0.#} mm of perimeter matched");
                if(focus!=null)lines.Add(focus.ContactSummary+" · "+focus.Support);
                lines.AddRange((result.GeometryIssues??Array.Empty<string>()).Select(issue=>"Contact · "+issue));
                lines.AddRange((result.CalibrationIssues??Array.Empty<string>()).Select(issue=>"Calibration · "+issue));
            }
            else lines.Add(panel==null?"Assign one sheet or plate body to a physical panel group.":
                "Check contact to preview this panel against the current frame.");
            try
            {
                var mode=(WeldMarkers)weldMarkerMode.SelectedIndex;
                var cyan=new List<double[]>();
                var amber=new List<double[]>();
                if(mode==WeldMarkers.Matched||mode==WeldMarkers.Both)Append(cyan,focus?.MatchedSpans??result?.Spans);
                if(mode==WeldMarkers.Missing||mode==WeldMarkers.Both)Append(amber,focus?.MissingSpans??result?.MissingSpans);
                if(mode==WeldMarkers.Ambiguous&&focus==null)Append(amber,result?.AmbiguousSpans);
                if(cyan.Count+amber.Count>0)
                {
                    weldMarkers=weldMarkers??new FastenerPreviewMarkers(model);
                    weldMarkers.Show(cyan.Concat(amber).ToArray(),Enumerable.Repeat(true,cyan.Count).Concat(Enumerable.Repeat(false,amber.Count)).ToArray());
                    if(weldMarkers.GraphicsError!=null)lines.Add(weldMarkers.GraphicsError);
                }
                else StopWeldMarkers();

                void Append(List<double[]> output,double[][][] spans)
                {
                    if(spans==null)return;
                    foreach(var span in spans)
                    {
                        output.Add(AxisMapping.ToCad(span[0],AxisMapping.Standard));
                        output.Add(AxisMapping.ToCad(span[0].Zip(span[1],(a,b)=>(a+b)/2).ToArray(),AxisMapping.Standard));
                        output.Add(AxisMapping.ToCad(span[1],AxisMapping.Standard));
                    }
                }
            }
            catch(Exception failure) when(failure is InvalidOperationException||failure is COMException||failure is NotSupportedException)
            { lines.Add("Viewport · "+failure.Message);StopWeldMarkers(); }
            weldDetails.Text=string.Join("\r\n",lines).Replace("\r\n","\n").Replace("\n","\r\n");
        }

        private void RefreshWeldList(WeldPreviewPanel result)
        {
            if(weldList.Rows.Count>0&&ReferenceEquals(displayedWeldResult,result))return;
            displayedWeldResult=result;
            updatingWeldList=true;
            try
            {
                weldList.SuspendLayout();
                weldList.Rows.Clear();
                weldList.Rows.Add("All welds",result?.WeldedLength is double length?$"{length*1000:0.#} mm":"");
                weldList.Rows[0].Cells[3]=new DataGridViewTextBoxCell();
                foreach(var weld in result?.Seams??Array.Empty<WeldSeamResult>())
                {
                    var row=weldList.Rows[weldList.Rows.Add(weld.Label,$"{weld.MatchedLength*1000:0.#} mm",
                        $"{weld.MissingLength*1000:0.#} mm","Delete")];
                    row.Tag=weld;
                    row.Cells[0].ToolTipText=weld.Support;
                    row.Cells[3].ToolTipText="Delete "+weld.Label+" from the draft. F1 opens the handbook. Ctrl+F1 copies the link.";
                }
                weldList.Height=weldList.ColumnHeadersHeight+Math.Min(7,weldList.Rows.Count)*weldList.RowTemplate.Height+4;
                weldList.CurrentCell=weldList.Rows[0].Cells[0];
            }
            finally{weldList.ResumeLayout();updatingWeldList=false;}
        }

        private void StopWeldMarkers()
        {
            weldMarkers?.Dispose();
            weldMarkers=null;
        }

        private bool IsCurrentWeldReview(WeldReview review,ComponentDefinition panel)
        {
            if(review==null||panel==null||review.Snapshot.FilePath!=project.FilePath)return false;
            try
            {
                selection.ValidateDocument();
                var frame=project.Components.FirstOrDefault(c=>c.Template=="calibrated_frame");
                return review.Stamp==model.GetUpdateStamp()&&selection.Configuration==panel.Configuration&&
                    frame?.Id==review.Frame.Id&&SameAssignedBodies(review.Frame,frame)&&SameAssignedBodies(review.Panel,panel)&&
                    review.Panel.Thickness==panel.Thickness&&review.Panel.MassPolicy==panel.MassPolicy&&
                    review.Panel.SurfaceMassMode==panel.SurfaceMassMode;
            }
            catch(Exception error) when(error is InvalidOperationException||error is COMException){return false;}
        }

        private static bool SameAssignedBodies(ComponentDefinition a,ComponentDefinition b)=>a.Configuration==b.Configuration&&
            new HashSet<string>(a.BodyIds??Enumerable.Empty<string>()).SetEquals(b.BodyIds??Enumerable.Empty<string>());

        private static WeldSeamResult[] ReviewSeams(WeldPreviewPanel result,int? index)=>
            (result?.Seams??Array.Empty<WeldSeamResult>()).Where(seam=>!index.HasValue||seam.Index==index.Value).ToArray();

        private static List<WeldSeam> KeepVerifiedWeldPaths(List<WeldSeam> seams,WeldSeamResult[] review)
        {
            if(review.Length==0||!review.Any(seam=>seam.RetainPaths?.Length>0)||
                review.Any(seam=>seam.Index<1||seam.Index>seams.Count))
                throw new InvalidOperationException("Check contact on the current weld before keeping its matched parts.");
            var replacing=review.Where(seam=>seam.MissingLength>0).ToDictionary(seam=>seam.Index);
            var kept=new List<WeldSeam>();
            for(var i=0;i<seams.Count;i++)
            {
                if(!replacing.TryGetValue(i+1,out var result))kept.Add(seams[i]);
                else
                    kept.AddRange((result.RetainPaths??Array.Empty<double[][]>()).Select(path=>
                        new WeldSeam {SupportBodyId=seams[i].SupportBodyId,Path=path}));
            }
            return kept;
        }

        private async Task EditWeldDraft(WeldDraftAction action,int weldIndex=0)
        {
            var id=SelectedWeldPanel?.Id;
            var panel=project.Components.FirstOrDefault(c=>c.Id==id);
            try
            {
                if(panel==null)throw new InvalidOperationException("Choose a panel to review.");
                var frame=project.Components.SingleOrDefault(c=>c.Template=="calibrated_frame");
                if(frame==null||frame.Representation=="visual_only"||!string.IsNullOrEmpty(frame.FrameAttachment))
                    throw new InvalidOperationException("Assign one physical calibrated frame before reviewing welds.");
                weldReviews.TryGetValue(id,out var previous);
                var seam=action==WeldDraftAction.Add?WeldPathCapture.Capture(app,model,selection,panel,frame):null;
                var compatible=previous!=null&&SameAssignedBodies(previous.Frame,frame)&&SameAssignedBodies(previous.Panel,panel);
                var current=IsCurrentWeldReview(previous,panel);
                var next=new List<WeldSeam>((compatible?previous.Panel.WeldSeams:panel.WeldSeams)??Enumerable.Empty<WeldSeam>());
                var removed=0;
                if(seam!=null)
                {
                    if(next.Any(existing=>SameWeldSeam(existing,seam)))
                        throw new InvalidOperationException("That weld is already in the draft. Select a new path or delete the weld from the list.");
                    next.Add(seam);
                }
                else if(action==WeldDraftAction.Remove)
                {
                    removed=weldIndex;
                    if(removed<1||removed>next.Count)throw new InvalidOperationException("Choose a current weld to delete.");
                    next.RemoveAt(removed-1);
                }
                else if(action==WeldDraftAction.Clear)next.Clear();
                else if(action==WeldDraftAction.KeepMatched)
                {
                    if(!current)throw new InvalidOperationException("CAD changed. Check contact before keeping matched welds.");
                    next=KeepVerifiedWeldPaths(next,ReviewSeams(previous.Result,SelectedDraftWeld?.Index));
                }

                weldDetails.Text="Checking weld contact…";
                approveWelds.Enabled=false;
                var review=action==WeldDraftAction.Check||!current?await CaptureWeldReview(frame,panel):previous;
                var before=current?previous.Result:null;
                var old=(review.Panel.WeldSeams,review.Panel.WeldReviewFingerprint);
                var changed=action!=WeldDraftAction.Check;
                var draftFingerprint=changed?null:compatible?previous.Panel.WeldReviewFingerprint:panel.WeldReviewFingerprint;
                try
                {
                    review.Panel.WeldSeams=next.Count==0?null:next;
                    review.Panel.WeldReviewFingerprint=draftFingerprint;
                    var output=Path.Combine(review.Directory,Guid.NewGuid().ToString("N")+".json");
                    await WorkerRun("weld-preview",output,id,review.Snapshot);
                    if(!IsCurrentWeldReview(review,panel))throw new InvalidOperationException("CAD changed during review. Check contact again.");
                    var evaluated=JsonFile.Read<WeldPreviewReport>(output).Panels.Single();
                    if(action==WeldDraftAction.KeepMatched&&evaluated.WeldedLength.GetValueOrDefault()+1e-7<before.WeldedLength.GetValueOrDefault())
                        throw new InvalidOperationException("Trimming would lose verified contact. Your draft welds are still available for review.");
                    review.Result=evaluated;
                }
                catch{(review.Panel.WeldSeams,review.Panel.WeldReviewFingerprint)=old;throw;}
                weldReviews[id]=review;
                review.Message="";
                if(seam!=null)
                {
                    var added=((review.Result.WeldedLength??0)-(before?.Authored==true?before.WeldedLength??0:0))*1000;
                    var evaluated=review.Result.Seams?.LastOrDefault();
                    review.Message=evaluated==null?$"Weld {next.Count} added. {Math.Max(0,added):0.#} mm matched.":
                        $"Weld {next.Count} added. {evaluated.MatchedLength*1000:0.#} mm matched and {evaluated.MissingLength*1000:0.#} mm missing.";
                    weldMarkerMode.SelectedIndex=(int)WeldMarkers.Both;
                }
                else if(action==WeldDraftAction.Clear||action==WeldDraftAction.Remove)
                {
                    review.Message=action==WeldDraftAction.Clear?"Draft cleared.":$"Weld {removed} deleted from the draft.";
                    if(!review.Result.Authored)weldMarkerMode.SelectedIndex=(int)WeldMarkers.Matched;
                }
                else if(action==WeldDraftAction.KeepMatched)
                {
                    review.Message=$"{review.Result.WeldedLength.GetValueOrDefault()*1000:0.#} mm of verified contact kept in this draft.";
                    weldMarkerMode.SelectedIndex=(int)WeldMarkers.Both;
                }
                ShowWeldReview();
            }
            catch(Exception error) when(error is InvalidOperationException||error is COMException||error is IOException||
                error is UnauthorizedAccessException||error is SerializationException)
            {
                ShowWeldReview(error.Message);
                Report(error.Message);
            }
        }

        private async Task<WeldReview> CaptureWeldReview(ComponentDefinition frame,ComponentDefinition panel)
        {
            var snapshot=project.Snapshot();
            var review=new WeldReview {Snapshot=snapshot,Stamp=model.GetUpdateStamp(),Directory=NewFolder("weld-preview"),
                Frame=snapshot.Components.Single(c=>c.Id==frame.Id),Panel=snapshot.Components.Single(c=>c.Id==panel.Id)};
            review.Panel.FrameAttachment="welded";
            var frameOutput=Path.Combine(review.Directory,"frame");
            var frameGeometry=await selection.ExportGeometryOnlyAsync(Assignment(review.Frame),frameOutput,cancel.Token);
            if(!new HashSet<string>(review.Frame.BodyIds).SetEquals(frameGeometry.Meshes.Select(m=>m.Id)))
                throw new InvalidOperationException("Frame body ownership changed. Review the frame assignment.");
            review.Frame.GeometryDirectory=frameOutput;
            await AttachmentBuildIntake.ExportGeometryAsync(selection,review.Panel,Path.Combine(review.Directory,"panel"),cancel.Token,Report);
            if(!IsCurrentWeldReview(review,panel))throw new InvalidOperationException("CAD changed during export. Check contact again.");
            return review;
        }

        private Task ApproveWeldDraft()
        {
            var panel=SelectedWeldPanel;
            try
            {
                if(panel==null||!weldReviews.TryGetValue(panel.Id,out var review)||!IsCurrentWeldReview(review,panel)||
                    string.IsNullOrEmpty(review.Result?.ReviewFingerprint))
                    throw new InvalidOperationException("Check this panel's current contact and calibration inputs before approving.");
                var actual=project.Components.Single(c=>c.Id==panel.Id);
                ValidateFrameAttachment(actual,"welded");
                ValidateAttachmentSupports(new Dictionary<string,string>{{actual.Id,"welded"}});
                var before=(actual.FrameAttachment,actual.WeldSeams,actual.WeldReviewFingerprint);
                actual.FrameAttachment="welded";
                actual.WeldSeams=review.Panel.WeldSeams;
                actual.WeldReviewFingerprint=review.Panel.WeldReviewFingerprint=review.Result.ReviewFingerprint;
                try{Save();}
                catch{(actual.FrameAttachment,actual.WeldSeams,actual.WeldReviewFingerprint)=before;throw;}
                review.Message="Welds approved and saved.";
                RefreshLists();
                RefreshWeldEditor(actual.Id);
            }
            catch(Exception error) when(error is InvalidOperationException||error is COMException||error is IOException||
                error is UnauthorizedAccessException||error is SerializationException)
            { ShowWeldReview(error.Message);Report(error.Message); }
            return Task.CompletedTask;
        }

        private static bool SameWeldSeam(WeldSeam a,WeldSeam b)
        {
            if(a.SupportBodyId!=b.SupportBodyId||a.Path?.Length!=b.Path.Length)return false;
            bool Matches(IEnumerable<double[]> path)=>a.Path.Zip(path,(first,second)=>first?.Length==3&&second?.Length==3&&
                first.Zip(second,(x,y)=>Math.Abs(x-y)).All(delta=>delta<=1e-6)).All(match=>match);
            return Matches(b.Path)||Matches(b.Path.Reverse());
        }
    }
}
