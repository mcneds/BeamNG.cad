using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using System.Threading;
using System.Diagnostics;
using System.Collections.Concurrent;
using System.Text;
using System.Web.Script.Serialization;
using BeamNG.Cad.Preparation;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;
namespace BeamNG.Cad.UI
{
    internal sealed partial class FrameWorkflow : HandbookForm
    {
        private FrameSelection selection;
        private ModelDoc2 model;
        private readonly string sourceDocument;
        private readonly string sourceConfiguration;
        private readonly ISldWorks app;
        private ExporterSettings settings;
        private PreparationFile preparation;
        private FrameAssignment frame;
        internal SavedFrameReceipt LastFrameHighlight { get; private set; }

        private void ShowSavedSelection()
        {
            LastFrameHighlight=null;
            selection.ValidateDocument();
            LastFrameHighlight=SavedFrame.Show(app,sourceDocument,sourceConfiguration,model.GetUpdateStamp(),
                frame?.Id,preparation.Revision,CancellationToken.None);
            log.AppendText(new JavaScriptSerializer().Serialize(LastFrameHighlight)+System.Environment.NewLine);
        }
        internal bool IsForDocument(string document)=>ComponentAssignments.SameDocument(document,sourceDocument);
        private readonly TextBox summary = new TextBox { Multiline=true, ReadOnly=true, ScrollBars=ScrollBars.Vertical, Dock=DockStyle.Fill };
        private readonly TextBox log = new TextBox { Multiline=true, ReadOnly=true, ScrollBars=ScrollBars.Vertical, Dock=DockStyle.Fill };
        private readonly Label status = new Label { AutoSize=true, Dock=DockStyle.Top };
        private readonly FlowLayoutPanel controls = new FlowLayoutPanel { AutoSize=true, Dock=DockStyle.Top, FlowDirection=FlowDirection.TopDown, WrapContents=false };
        private readonly HullOptionsPanel hullOptions = new HullOptionsPanel();
        private readonly FramePreviewPane previewPane=new FramePreviewPane();
        private TabControl tabs=>previewPane.Editors;
        private readonly TabPage logTab = new TabPage("Preparation log");
        private readonly TabPage materialTab = new TabPage("SolidWorks materials");
        private readonly Button accept;
        private readonly Button viewPrepared;
        private readonly Button stop;
        private CancellationTokenSource cancellation;
        private FramePreviewWindow previewWindow;
        private int? previewStamp;
        private int preparedStamp;
        private ComponentWorkflow componentWindow;
        private string prepared;
        private string preparedHullForReuse;
        private string generation;
        private string requestedFixedGeneration;
        private string preparedFixedGeneration;
        private readonly ComboBox materialCase=new ComboBox {Name="CalibrationCase",DropDownStyle=ComboBoxStyle.DropDownList,Width=160};
        private readonly TextBox materialSummary=new TextBox {Name="SolidWorksMaterials",Multiline=true,ReadOnly=true,Dock=DockStyle.Fill,ScrollBars=ScrollBars.Both,WordWrap=false};
        private string preparedMaterials;
        private readonly FlowLayoutPanel materialActions=new FlowLayoutPanel {AutoSize=true,Dock=DockStyle.Fill};
        private bool materialPicking;
        internal Func<bool> ExternalCadTaskActive { get; set; }
        internal Func<VehicleProject> CurrentProject { get; set; }
        private readonly ComboBox verificationMode=new ComboBox {Name="VerificationMode",DropDownStyle=ComboBoxStyle.DropDownList,Width=200};
        private readonly Button fixtures,calibrate,package,verify,diagnostics;
        private readonly Button acceptFrameOnly;
        private bool fixturesApproved;
        private string mountPlanProblem;
        private string materialProblem;
        internal bool IsBusy=>cancellation!=null||(previewWindow?.IsOptimizing??false);
        internal string PreviewStatus=>prepared!=null?"Prepared hull ready":previewStamp.HasValue&&previewWindow.HasSnapshot?"Proxy preview ready":null;
        internal string TaskMessage=>(previewWindow?.IsOptimizing??false)?previewWindow.SearchMessage:
            taskElapsed.IsRunning&&progressPhase!=null?progressText.Text:status.Text+"\r\n"+progressText.Text;
        internal int? TaskPercent=>taskElapsed.IsRunning&&taskProgress.Style==ProgressBarStyle.Continuous?taskProgress.Value:(int?)null;
        internal string TaskLog=>log.Text;
        internal event Action<string> NavigationRequested;
        internal void StopTask(){cancellation?.Cancel();previewWindow?.StopSearch();}
        internal void HideDockedTaskControls(){status.Visible=false;taskProgress.Visible=false;progressText.Visible=false;stop.Visible=false;}
        internal VehicleReadiness NextFrameStep(VehicleReadiness projectStep,VehicleProject project)
        {
            if(materialProblem!=null)
                return new VehicleReadiness {Title="Review Materials",Detail=materialProblem,Stage="Materials",ActionText="Review Materials"};
            if(generation!=null)
            {
                if(!fixturesApproved)return FrameStep("Fixtures need review","Review orientation, supports and loads before calibrating.","Review fixtures");
                if(package.Enabled)return FrameStep("Calibration accepted","Package the calibrated frame from Build / calibration.","Open packaging controls");
                return FrameStep("Fixtures approved","Run calibration using the frame's CAD materials.","Open calibration controls");
            }
            if(projectStep.CanGenerateFrame&&!string.IsNullOrEmpty(mountPlanProblem))
            {
                var destination=projectStep.Stage=="Frame"?(project.JointWorkspace.Mode=="authored"?"Joints":"Project"):projectStep.Stage;
                return new VehicleReadiness {Title="Mounting preflight needs attention",
                    Detail=mountPlanProblem,Stage=destination,ActionText="Review mounting inputs"};
            }
            if(projectStep.Stage!="Frame")return projectStep;
            if(prepared!=null)return FrameStep("Accept the prepared hull","Acceptance checks the current mounting inputs and opens fixture review.","Open hull acceptance");
            if(frame!=null)return FrameStep("Prepare the actual hull","Use the preview to review the shape, then prepare the hull for generation.","Open hull preparation");
            return FrameStep("Assign the frame bodies","Select the frame bodies in SolidWorks and save the selection in Selected geometry.","Open frame selection");
        }
        private static VehicleReadiness FrameStep(string title,string detail,string action)=>new VehicleReadiness {
            Title=title,Detail=detail,ActionText=action,Stage="Frame",CanGenerateFrame=true};
        internal void OpenNextFrameAction()
        {
            if(generation!=null)
            {
                tabs.SelectedTab=(TabPage)calibrate.Parent.Parent;
                if(!fixturesApproved)Try(ReviewFixtures);
                else if(package.Enabled)package.Focus();
                else calibrate.Focus();
            }
            else if(frame!=null)
            {
                tabs.SelectedTab=(TabPage)accept.Parent.Parent;
                if(prepared!=null)accept.Focus();
                else accept.Parent.Controls.OfType<Button>().First().Focus();
            }
            else tabs.SelectedTab=(TabPage)controls.Parent;
        }
        private bool closing;
        private readonly ProgressBar taskProgress=new ProgressBar {Name="TaskProgress",Width=540,Height=18,Style=ProgressBarStyle.Continuous,Visible=false};
        private readonly Label progressText=new Label {AutoSize=true,MaximumSize=new Size(560,0)};
        private readonly Stopwatch taskElapsed=new Stopwatch();
        private string progressPhase;
        private TimeSpan phaseStartedAt;
        private TimeSpan lastProgressAt;
        private string progressDetail="";
        private string batchDetail="";
        private string studyOutcome;
        private string taskResult="Finished";
        private string ShowProgress(string line)
        {
            // Worker output can still be queued when a task ends. It must not revive its UI.
            if(!taskElapsed.IsRunning)return null;
            try {
                var data=new JavaScriptSerializer().Deserialize<System.Collections.Generic.Dictionary<string,object>>(line.Substring(13));
                var phase=Convert.ToString(data["phase"]);
                if(string.IsNullOrWhiteSpace(phase))throw new FormatException("Missing progress phase.");
                var detail=data.ContainsKey("detail")?Convert.ToString(data["detail"]):"";
                var done=data.ContainsKey("completed")&&data["completed"]!=null?Convert.ToDouble(data["completed"]):(double?)null;
                var total=data.ContainsKey("total")&&data["total"]!=null?Convert.ToDouble(data["total"]):(double?)null;
                var hasCount=done.HasValue&&total>0;
                var measured=hasCount&&!(data.TryGetValue("indeterminate",out var indeterminate)&&Equals(indeterminate,true));
                var summary=phase+(hasCount?" "+done.Value.ToString("0.##")+" / "+total.Value.ToString("0.##"):"");
                if(!string.IsNullOrWhiteSpace(detail))summary+=" - "+detail;
                var newPhase=phase!=progressPhase;
                var outcome=data.ContainsKey("outcome");
                var checkpoint=data.TryGetValue("checkpoint",out var value)&&Equals(value,true);
                var record=newPhase||outcome||checkpoint||(measured&&done>=total&&summary!=progressDetail);

                lastProgressAt=taskElapsed.Elapsed;
                if(newPhase)phaseStartedAt=lastProgressAt;
                progressPhase=phase;
                progressDetail=summary;
                taskProgress.Style=measured?ProgressBarStyle.Continuous:ProgressBarStyle.Marquee;
                if(measured)taskProgress.Value=(int)Math.Max(0,Math.Min(100,done.Value/total.Value*100));
                if(phase=="Test batch")batchDetail=summary;
                if(outcome)studyOutcome=summary;
                return record?"["+DateTime.Now.ToString("HH:mm:ss")+"] "+summary:null;
            } catch(Exception) { pendingLog.Enqueue("Invalid progress record: "+line);return null; }
        }
        private readonly System.Windows.Forms.Timer saveTimer = new System.Windows.Forms.Timer { Interval=300 };
        private int? pendingHullStamp;
        private readonly System.Windows.Forms.Timer logTimer = new System.Windows.Forms.Timer { Interval=100 };
        private readonly ConcurrentQueue<string> pendingLog = new ConcurrentQueue<string>();
        private void FlushLog()
        {
            var text=new StringBuilder();
            while(pendingLog.TryDequeue(out var line))
            {
                var entry=line.StartsWith("CAD_PROGRESS ",StringComparison.Ordinal)?ShowProgress(line):line;
                if(entry!=null)text.AppendLine(entry);
            }
            if(taskElapsed.IsRunning)
            {
                var elapsed=taskElapsed.Elapsed;
                var detail=progressPhase==null&&progressDetail==status.Text?"":progressDetail;
                var batch=string.IsNullOrEmpty(batchDetail)||batchDetail==detail?"":batchDetail+" | ";
                progressText.Text=(string.IsNullOrEmpty(detail)?"":detail+"\r\n")+batch+"Elapsed "+FormatDuration(elapsed)+
                    (progressPhase==null?"":" | Phase "+FormatDuration(elapsed-phaseStartedAt)+
                    " | Last update "+FormatDuration(elapsed-lastProgressAt)+" ago");
            }
            if(text.Length>0 && !IsDisposed) log.AppendText(text.ToString());
        }
        private static string FormatDuration(TimeSpan elapsed)=>elapsed.ToString(@"hh\:mm\:ss");
        private void UpdateTaskProgress(bool running)
        {
            // Drain the previous task before starting the next, and the final records before stopping.
            FlushLog();
            if(running)
            {
                studyOutcome=null;taskResult="Finished";progressPhase=null;
                progressDetail="Working...";batchDetail="";
                taskProgress.Value=0;taskProgress.Style=ProgressBarStyle.Marquee;taskProgress.Visible=true;
                taskElapsed.Restart();progressText.Text="Working...";
            }
            else
            {
                var wasRunning=taskElapsed.IsRunning;
                taskElapsed.Stop();taskProgress.Visible=false;taskProgress.Style=ProgressBarStyle.Continuous;taskProgress.Value=0;
                if(wasRunning)
                    progressText.Text=taskResult+" - "+status.Text+"\r\nElapsed "+FormatDuration(taskElapsed.Elapsed);
            }
        }
        private sealed class WorkerProgress : IProgress<string>
        {
            private readonly Action<string> report;
            public WorkerProgress(Action<string> report) { this.report=report; }
            public void Report(string value) => report(value);
        }
        private void ValidateGeneration()
        {
            selection.ValidateDocument();
            if(frame != null && frame.Configuration != selection.Configuration)
                throw new InvalidOperationException("Configuration changed. Reopen the frame workflow and prepare again.");
        }
        public FrameWorkflow(ISldWorks app, ModelDoc2 model) : this(app, model, new ExporterSettings(null)) { }

        internal FrameWorkflow(ISldWorks app, ModelDoc2 model, ExporterSettings preferences)
        {
            this.app=app;this.model=model;selection=new FrameSelection(app,model);selection.ValidateDocument();
            sourceDocument=selection.Document;sourceConfiguration=selection.Configuration;
            settings=preferences;preparation=PreparationFile.Load(selection.Document);frame=preparation.Frame(selection.Configuration);
            Text="beamng.cad - Frame";Width=780;Height=900;MinimumSize=new Size(680,620);ShowInTaskbar=false;
            var layout=new TableLayoutPanel { Dock=DockStyle.Fill, ColumnCount=1, RowCount=2, Padding=new Padding(4) };
            layout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));
            layout.RowStyles.Add(new RowStyle(SizeType.Percent,100));layout.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            Controls.Add(layout);
            controls.Controls.Add(new Label { AutoSize=true, MaximumSize=new Size(560,0), Text="Select bodies, faces, body/cut-list folders, or components in SolidWorks. Faces select their owning body; folders select their contained bodies. Generated meshes stay external." });
            var actions=new FlowLayoutPanel { AutoSize=true };
            actions.Controls.Add(RegisteredButton.CaptureFrameSelection(this));
            actions.Controls.Add(RegisteredButton.ShowSavedSelection(this));
            AddButton(actions,"Move selection to Tabs",()=>MoveFrameBodies(toTabs:true));
            AddButton(actions,"Move selection to Frame",()=>MoveFrameBodies(toTabs:false));
            actions.Controls.Add(RegisteredButton.LoadFrameData(this));
            actions.Controls.Add(RegisteredButton.RemoveFrameAssignment(this));
            controls.Controls.Add(actions);
            var storage=new FlowLayoutPanel {AutoSize=true,MaximumSize=new Size(680,0)};
            var buildPath=new TextBox {Name="BuildDirectory",ReadOnly=true,Width=470,Text=settings.FrameOutput};
            storage.Controls.Add(new Label {Text="Build directory",AutoSize=true});storage.Controls.Add(buildPath);
            AddButton(storage,"Choose build directory...",()=>{
                using(var picker=new FolderBrowserDialog {Description="Store new CAD exports, builds and test evidence here",SelectedPath=settings.FrameOutput,ShowNewFolderButton=true})
                    if(picker.ShowDialog(this)==DialogResult.OK){settings.FrameOutput=BuildStorage.EnsureDirectory(picker.SelectedPath);settings.Save();buildPath.Text=settings.FrameOutput;status.Text="New builds will use "+settings.FrameOutput+". Existing generations keep their current paths.";}
            });controls.Controls.Add(storage);
            var saveReports=new CheckBox {Name="SaveBuildReports",Text="Save full build report (failures are always kept)",AutoSize=true,Checked=settings.SaveBuildReports=="true"};
            saveReports.CheckedChanged+=(s,e)=>{settings.SaveBuildReports=saveReports.Checked?"true":"false";settings.Save();};controls.Controls.Add(saveReports);
            var selectionTab=new TabPage("Selected geometry") {AutoScroll=true};
            summary.Dock=DockStyle.Top;summary.Height=140;
            selectionTab.Controls.Add(summary);selectionTab.Controls.Add(controls);
            var hullTab=new TabPage("Hull settings");hullTab.Controls.Add(hullOptions);
            var hullActions=new FlowLayoutPanel {AutoSize=true,Dock=DockStyle.Top};hullTab.Controls.Add(hullActions);
            var buildTab=new TabPage("Build / calibration") {AutoScroll=true};
            var materialLayout=new TableLayoutPanel {Dock=DockStyle.Fill,RowCount=2,ColumnCount=1};
            materialLayout.RowStyles.Add(new RowStyle(SizeType.AutoSize));materialLayout.RowStyles.Add(new RowStyle(SizeType.Percent,100));
            materialActions.Controls.Add(RegisteredButton.AssignFrameMaterial(this));
            materialActions.Controls.Add(RegisteredButton.RefreshFrameMaterials(this));
            materialActions.Controls.Add(new Label {AutoSize=true,MaximumSize=new Size(650,0),Text="Choose a material and click Apply. Instances of the same part configuration share body materials. Save the CAD documents to keep changes."});
            materialLayout.Controls.Add(materialActions,0,0);materialLayout.Controls.Add(materialSummary,0,1);materialTab.Controls.Add(materialLayout);
            logTab.Controls.Add(log);tabs.TabPages.AddRange(new[]{hullTab,selectionTab,materialTab,buildTab,logTab});tabs.SelectedTab=hullTab;
            layout.Controls.Add(previewPane,0,0);
            previewWindow=previewPane.Preview;
            previewWindow.RefreshRequested+=()=>OpenLivePreview(true);
            previewWindow.SettingsRequested+=()=>tabs.SelectedTab=hullTab;
            previewWindow.Measured+=line=>pendingLog.Enqueue(line);
            previewWindow.CheckContextRequested+=()=>{if(cancellation!=null)throw new InvalidOperationException("Wait for the running frame task before searching or checking candidates.");ValidateGeneration();if(!previewStamp.HasValue||model.GetUpdateStamp()!=previewStamp.Value)throw new InvalidOperationException("CAD changed since preview capture. Refresh CAD before searching or checking candidates.");};
            previewWindow.ApplyRequested+=value=>{if(IsBusy)return;hullOptions.Value=value;OptionsChanged();};
            previewWindow.SearchBusyChanged+=running=>{
                foreach(Control control in accept.Parent.Controls)control.Enabled=!running;
                foreach(Control control in stop.Parent.Controls)control.Enabled=!running;
                controls.Enabled=materialActions.Enabled=!running;
                stop.Enabled=running;
                if(!running){Busy(cancellation!=null);if(closing&&cancellation==null)Close();}
            };
            var parameters=new FlowLayoutPanel { AutoSize=true, Dock=DockStyle.Top, MaximumSize=new Size(580,0) };
            parameters.Controls.Add(new Label { AutoSize=true, MaximumSize=new Size(560,0), Text="Physical materials come from the selected bodies' SolidWorks assignments. Select bodies/components in SolidWorks to edit their materials explicitly; Refresh reads them without changes." });
            AddButton(hullActions,"Live proxy preview",()=>OpenLivePreview());
            AddButton(hullActions,"Prepare actual hull",()=>Prepare());
            viewPrepared=AddButton(hullActions,"View prepared hull",ShowPreparedHull);
            AddButton(parameters,"Refit on existing frame graph",()=>{
                if(cancellation!=null)return;
                using(var picker=new OpenFileDialog {Filter="Generation review (review.json)|review.json",Title="Choose the frame generation whose nodes and beams must remain fixed"})
                    if(picker.ShowDialog(this)==DialogResult.OK){GenerationReview.Load(picker.FileName);requestedFixedGeneration=Path.GetDirectoryName(picker.FileName);Prepare();}
            });
            accept=AddButton(hullActions,"Accept hull for vehicle",()=>StartGeneration());accept.Enabled=false;
            acceptFrameOnly=AddButton(hullActions,"Accept hull for frame only",()=>StartGeneration(frameOnly:true));acceptFrameOnly.Enabled=false;
            fixtures=AddButton(parameters,"Review fixtures",()=>ReviewFixtures());
            calibrate=AddButton(parameters,"Calibrate CAD frame",()=>RunCalibration(false));
            package=AddButton(parameters,"Package calibrated mod",()=>Package());
            verify=AddButton(parameters,"Verify in BeamNG",()=>RunCalibration(true));
            verificationMode.Items.AddRange(new object[]{"Quick check (4 tests)","Full verification (22 tests)"});
            verificationMode.SelectedIndex=settings.VerificationMode=="full"?1:0;
            verificationMode.SelectedIndexChanged+=(s,e)=>{settings.VerificationMode=verificationMode.SelectedIndex==0?"quick":"full";settings.Save();};
            parameters.Controls.Add(verificationMode);
            diagnostics=AddButton(parameters,"Run diagnostics in BeamNG",()=>RunCalibration(true,true));
            parameters.Controls.Add(taskProgress);parameters.Controls.Add(progressText);
            materialCase.Items.Add("solidworks-assigned");materialCase.SelectedIndex=0;materialCase.Visible=false;
            parameters.Controls.Add(materialCase);
            AddButton(parameters,"Open generation...",()=>{
                using(var picker=new OpenFileDialog {Filter="Generation fixtures|review.json",InitialDirectory=settings.LastCalibrationGeneration})
                    if(picker.ShowDialog(this)==DialogResult.OK){var review=GenerationReview.Load(picker.FileName);InvalidatePreview();generation=Path.GetDirectoryName(picker.FileName);fixturesApproved=review.approved;Busy(false);status.Text="Opened immutable generation: "+generation;}
            });
            AddButton(parameters,"Open calibration report",()=>{
                if(generation==null)throw new InvalidOperationException("Create or open a generation first.");
                var report=Path.Combine(generation,"study","index.html");
                if(verificationMode.SelectedIndex==0 && File.Exists(Path.Combine(generation,"study","quick-verification.json")))report=Path.Combine(generation,"study","quick-verification.json");
                System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(File.Exists(report)?report:Path.Combine(generation,"study","build-result.json")){UseShellExecute=true});
            });
            fixtures.Enabled=calibrate.Enabled=package.Enabled=verify.Enabled=false;
            stop=AddButton(parameters,"Stop",()=>cancellation?.Cancel());stop.Enabled=false;
            AddButton(parameters,"Manage Mod",()=>{
                if(NavigationRequested!=null){NavigationRequested("Delivery");return;}
                var current=new ExporterSettings(null);var project=current.ProjectForDocument(selection.Document);
                new ModManager(current,null,project) {SolidWorksApplication=app}.Show(this);
            });
            AddButton(parameters,"Components / mounts",()=>{
                if(NavigationRequested!=null){NavigationRequested("Components");return;}
                if(componentWindow!=null&&!componentWindow.IsDisposed){componentWindow.Activate();return;}
                componentWindow=new ComponentWorkflow(app,model);componentWindow.Show(this);
            });
            buildTab.Controls.Add(parameters);layout.Controls.Add(status,0,1);
            if (frame != null)
            {
                hullOptions.Value=frame.Hull;
                summary.Text=string.Join("\r\n", frame.Selections.ConvertAll(s=>s.Name));
                status.Text="Restored saved frame selection and hull settings for '"+selection.Configuration+"'. Use Components / mounts > Use saved frame to link it to your project.";
                Shown+=(s,e)=>BeginInvoke(new Action(()=>{
                    Try(InspectSavedFrame);
                }));
            }
            hullOptions.ValueChanged+=(s,e)=>OptionsChanged();
            saveTimer.Tick+=(s,e)=> {saveTimer.Stop();if(frame!=null)Try(SaveHullSettings);};
            logTimer.Tick+=(s,e)=>{FlushLog();CheckPreviewContext();};logTimer.Start();
            FormClosing+=(s,e)=> {
                if(materialPicking) {e.Cancel=true;status.Text="Close the material picker first.";}
                else if(IsBusy) {closing=true;StopTask();e.Cancel=true;}
                else { if(saveTimer.Enabled && frame!=null) Try(SaveHullSettings); saveTimer.Stop();previewWindow?.Dispose(); }
            };
            FormClosed+=(s,e)=> {saveTimer.Dispose();logTimer.Dispose();};
            Disposed+=(s,e)=>{saveTimer.Dispose();logTimer.Dispose();previewWindow?.Dispose();};
            tabs.SizeChanged+=(s,e)=>{
                var width=Math.Max(230,tabs.ClientSize.Width-30);controls.MaximumSize=new Size(width,0);actions.MaximumSize=new Size(width,0);parameters.MaximumSize=new Size(width,0);storage.MaximumSize=new Size(width,0);buildPath.Width=Math.Max(180,width-30);taskProgress.Width=Math.Min(540,width-20);
                foreach(var label in controls.Controls.OfType<Label>())label.MaximumSize=new Size(width-12,0);
                foreach(var label in parameters.Controls.OfType<Label>())label.MaximumSize=new Size(width-12,0);
            };
            Busy(false);
        }
        private Button AddButton(Control parent,string label,Action action)
        { var button=new Button { Text=label,AutoSize=true };button.Click+=(s,e)=>Try(action);parent.Controls.Add(button);return button; }
        internal void UseProjectMaterials(Action<bool> open)
        {
            tabs.TabPages.Remove(materialTab);
            AddButton(accept.Parent,"Review Materials",()=>open(materialProblem!=null)).Name="ReviewFrameMaterials";
        }
        private void Try(Action action) { try { action(); } catch(Exception e) {status.Text=e.Message;log.AppendText(e+System.Environment.NewLine);} }
        private void InspectSavedFrame()
        {
            try
            {
                var timer=Stopwatch.StartNew();summary.Text=selection.Summary(frame);
                pendingLog.Enqueue("Selection inspection: "+timer.ElapsedMilliseconds+" ms.");
                RefreshMaterials();
            }
            catch(Exception e) when(e.GetBaseException() is LightweightComponentException)
            {
                // Opening the workspace must not resolve CAD or report a normal
                // unloaded state as a failed assignment. Keep saved names visible.
                summary.Text=string.Join("\r\n",frame.Selections.ConvertAll(s=>s.Name));
                materialSummary.Text="Materials have not been inspected. "+e.GetBaseException().Message;
                status.Text="Saved frame restored; some component data is lightweight. Choose Live proxy preview for an approximation, Load frame data to inspect materials, or Prepare actual hull for full preparation.";
            }
        }
        internal CadMaterialAssignmentReceipt LastFrameAssignment { get; private set; }

        private async void SetMaterials()
        {
            if(IsBusy)return;
            if(frame==null){status.Text="Define the frame selection first.";return;}
            cancellation=new CancellationTokenSource();
            LastFrameAssignment = null;
            var mayHaveWritten=false;
            MaterialSnapshot before=null;
            string previousFrameMaterials=null;
            var previousContext=SynchronizationContext.Current;
            try
            {
                Busy(true);
                var targetTime=Stopwatch.StartNew();
                progressDetail="Loading selected component data and inspecting material targets...";
                status.Text=progressDetail;
                selection.ValidateDocument();
                var review = CadMaterialAssignment.Review(app, sourceDocument, sourceConfiguration,
                    model.GetUpdateStamp(), "frame", cancellation.Token, groupId: frame.Id);
                RequireSameMaterialFrame(review.Context.Frame);
                pendingLog.Enqueue("Material targets: "+targetTime.ElapsedMilliseconds+" ms.");
                Action<string> reportStatus=message=>{
                    progressDetail=message;status.Text=message;
                    progressText.Refresh();status.Refresh();
                };
                status.Text="Choose a SolidWorks material for "+review.Targets.Count+" unique bodies.";
                progressDetail=status.Text;
                materialPicking=true;stop.Enabled=false;
                CadMaterialOption choice;
                try {choice=MaterialPicker.Pick(this,review,pendingLog.Enqueue);}
                finally { materialPicking=false;stop.Enabled=true; }
                cancellation.Token.ThrowIfCancellationRequested();
                if(choice==null){status.Text="Material assignment cancelled.";taskResult="Cancelled";return;}

                // The host message loop can supply a WPF context. Resume native
                // assignments and preview updates on this WinForms UI thread.
                if(!(SynchronizationContext.Current is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());

                if(frame!=null)
                {
                    var beforeTime=Stopwatch.StartNew();
                    try
                    {
                        before=selection.ReadMaterials(frame);
                        if(before.Bodies.TrueForAll(b=>b.Error==null))previousFrameMaterials=before.Fingerprint();
                    }
                    catch(Exception e) {pendingLog.Enqueue("Saved frame material snapshot unavailable: "+e.Message);}
                    finally {pendingLog.Enqueue("Saved frame material snapshot before assignment: "+beforeTime.ElapsedMilliseconds+" ms.");}
                }

                var progressTime=Stopwatch.StartNew();
                LastFrameAssignment=await CadMaterialAssignment.ApplyAsync(app,review,choice,cancellation.Token,(done,total,label)=>{
                    if(done!=1 && done!=total && progressTime.ElapsedMilliseconds<12)return;
                    progressTime.Restart();
                    taskProgress.Style=ProgressBarStyle.Continuous;taskProgress.Value=done*100/total;
                    progressDetail="Checking "+choice.Name+": "+done+" / "+total+" bodies";
                    status.Text=progressDetail;
                },reportStatus);
                var result=LastFrameAssignment.Result;
                mayHaveWritten=result.MayHaveWritten;
                status.Text=result.Summary;
                taskResult=result.Error!=null?"Failed":result.Cancelled?"Cancelled":"Finished";
                pendingLog.Enqueue(choice.Name+": "+result.Summary);
                foreach(var detail in result.Diagnostics)pendingLog.Enqueue(detail);
                foreach(var label in result.Applied)pendingLog.Enqueue("Assigned: "+label);
                foreach(var label in result.AlreadyAssigned)pendingLog.Enqueue("Already assigned: "+label);
                foreach(var label in result.Remaining)pendingLog.Enqueue("Not confirmed: "+label);
                if(!mayHaveWritten && result.AlreadyAssigned.Count>0 && frame!=null)
                {
                    if(before!=null)materialSummary.Text=before.Summary();
                    if(PreparedMaterialsChanged(previousFrameMaterials) || (generation!=null && previousFrameMaterials==null))
                    {
                        InvalidatePreview();
                        status.Text+=previousFrameMaterials==null?" Saved frame could not be verified; prepare it again before building.":" Frame materials changed; prepare the frame again.";
                    }
                }
            }
            catch(OperationCanceledException){taskResult="Cancelled";status.Text="Material assignment cancelled.";}
            catch(Exception e){taskResult="Failed";status.Text=e.Message;pendingLog.Enqueue(e.ToString());}
            finally
            {
                materialPicking=false;
                var outcome=status.Text;
                // Even a rejected readback may follow a successful native write.
                if(mayHaveWritten&&frame!=null)
                {
                    var afterTime=Stopwatch.StartNew();
                    try
                    {
                        var after=selection.ReadMaterials(frame);
                        var unverifiable=previousFrameMaterials==null || after.Bodies.Exists(b=>b.Error!=null);
                        var fingerprint=unverifiable?null:after.Fingerprint();
                        if(unverifiable || previousFrameMaterials!=fingerprint || PreparedMaterialsChanged(fingerprint))
                        {
                            InvalidatePreview();
                            outcome+=unverifiable?" Saved frame could not be verified; prepare it again before building.":" Frame materials changed; prepare the frame again.";
                        }
                        materialSummary.Text=after.Summary();
                    }
                    catch(Exception e)
                    {
                        InvalidatePreview();
                        materialSummary.Text="Saved frame materials could not be checked: "+e.Message;
                        outcome+=" Saved frame could not be checked; prepare it again before building.";
                        pendingLog.Enqueue("Saved frame invalidated after material assignment: "+e.Message);
                    }
                    finally {pendingLog.Enqueue("Saved frame material summary after assignment: "+afterTime.ElapsedMilliseconds+" ms.");}
                }
                try
                {
                    status.Text=outcome;
                    cancellation.Dispose();cancellation=null;
                    Busy(false);
                    if(closing)Close();
                }
                finally {SynchronizationContext.SetSynchronizationContext(previousContext);}
            }
        }
        internal CadMaterialInspection LastFrameMaterials { get; private set; }

        private void RequireSameMaterialFrame(FrameAssignment saved)
        {
            if (!frame.Selections.Select(s => (s.Kind, s.ComponentReference, s.Reference))
                .SequenceEqual(saved.Selections.Select(s => (s.Kind, s.ComponentReference, s.Reference))))
                throw new InvalidOperationException("stale_frame: saved bodies changed. Reopen Frame before working with materials.");
        }

        internal SavedFrameReceipt LastFrameLoad { get; private set; }

        private void LoadFrameData()
        {
            if (cancellation != null) return;
            LastFrameLoad = null;
            LastFrameMaterials = null;
            selection.ValidateDocument();
            var receipt = SavedFrame.Load(app, sourceDocument, sourceConfiguration, model.GetUpdateStamp(),
                frame?.Id, preparation.Revision, CancellationToken.None);
            LastFrameLoad = receipt;
            LastFrameMaterials = receipt.Materials;
            summary.Text = receipt.Summary;
            status.Text = "Saved frame data loaded and inspected.";
            DisplayFrameMaterials(receipt.Materials.Snapshot);
        }

        private void RefreshSavedFrame()
        {
            if (cancellation == null) RefreshMaterials();
        }

        private void RefreshMaterials()
        {
            LastFrameMaterials = null;
            if(frame==null){materialSummary.Text="Define the frame selection first.";return;}
            MaterialSnapshot snapshot;
            try
            {
                selection.ValidateDocument();
                var receipt = CadMaterialAudit.ReadGroup(app, sourceDocument, sourceConfiguration,
                    model.GetUpdateStamp(), "frame", frame.Id, cancellation?.Token ?? CancellationToken.None);
                RequireSameMaterialFrame(receipt.Context.Frame);
                LastFrameMaterials = receipt;
                snapshot = receipt.Snapshot;
            }
            catch(Exception e) { materialSummary.Text=e.Message;throw; }
            DisplayFrameMaterials(snapshot);
        }

        private void DisplayFrameMaterials(MaterialSnapshot snapshot)
        {
            materialSummary.Text=snapshot.Summary();
            if(prepared!=null && preparedMaterials!=null && PreparedMaterialsChanged(snapshot.Fingerprint()))
            {
                InvalidatePreview();if(cancellation==null)Busy(false);status.Text="SolidWorks materials changed. Prepare again to capture and calibrate the new assignments.";
            }
        }
        private bool PreparedMaterialsChanged(string fingerprint)
            => prepared!=null && preparedMaterials!=null && preparedMaterials!=fingerprint;

        internal void OnComponentMaterialsChanged(IReadOnlyCollection<(string Document,string Configuration,string Body)> targets,int stampBeforeWrite)
        {
            if(frame==null||targets.Count==0)return;
            string message;
            try
            {
                if(!selection.MaterialTargetsOverlap(frame,targets) && !WeldMaterialsOverlap(targets))
                {
                    // SolidWorks can change the assembly stamp for material
                    // writes to unrelated parts. Preserve only current captures.
                    int stampAfterWrite=model.GetUpdateStamp();
                    if(previewStamp==stampBeforeWrite)previewStamp=stampAfterWrite;
                    if(prepared!=null&&preparedStamp==stampBeforeWrite)preparedStamp=stampAfterWrite;
                    return;
                }
                message="Saved frame materials changed. Prepare the frame again before building.";
            }
            catch(Exception error)
            {
                pendingLog.Enqueue("Saved frame material overlap could not be verified: "+error.Message);
                message="Saved frame materials could not be verified. Prepare the frame again before building.";
            }

            InvalidateMaterialPreparation(message);
        }
        internal void OnWeldedPhysicalPropertiesChanged()
        {
            InvalidateMaterialPreparation("Welded panel physical properties changed. Prepare the frame again before building.");
        }
        private void InvalidateMaterialPreparation(string message)
        {
            previewStamp=null;
            InvalidatePreview();
            if(previewWindow!=null&&!previewWindow.IsDisposed)previewWindow.MarkStale(message);
            materialSummary.Text="Refresh materials to inspect the saved frame.";
            status.Text=message;
            Busy(false);
        }
        private bool WeldMaterialsOverlap(IReadOnlyCollection<(string Document,string Configuration,string Body)> targets)
        {
            if((prepared==null&&generation==null)||CurrentProject==null)return false;
            var welds=CurrentProject().Components.Where(component=>component.WeldedToFrame);
            var weldSelection=new FrameSelection(app,model,true);
            foreach(var weld in welds)
            {
                AssignmentInspection.CheckDocument(weld,false,selection.Document);
                if(weldSelection.MaterialTargetsOverlap(AssignmentInspection.Capture(weld,false),targets))return true;
            }
            return false;
        }
        private void RefreshCases()
        {
            if(generation==null)return;
            var selected=materialCase.SelectedItem as string;
            var choices=new System.Collections.Generic.List<string>();
            var study=Path.Combine(generation,"study","calibration-study.json");
            if(File.Exists(study))
            {
                var data=new JavaScriptSerializer {MaxJsonLength=int.MaxValue}.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(study));
                choices.AddRange(((System.Collections.Generic.Dictionary<string,object>)data["candidates"]).Keys);
            }
            else if(File.Exists(Path.Combine(generation,"source","material-snapshot.json")))choices.Add("solidworks-assigned");
            else choices.AddRange(new[]{"4130-annealed","4130-normalized"});
            if(choices.Count==0)return;
            materialCase.Items.Clear();materialCase.Items.AddRange(choices.ConvertAll(c=>(object)c).ToArray());
            materialCase.SelectedItem=choices.Contains(selected)?selected:choices[0];materialCase.Visible=choices.Count>1;
        }
        private void InvalidatePreview()
        {
            prepared=null;generation=null;preparedFixedGeneration=null;
            mountPlanProblem=null;materialProblem=null;fixturesApproved=false;
            fixtures.Enabled=calibrate.Enabled=package.Enabled=verify.Enabled=false;accept.Enabled=viewPrepared.Enabled=acceptFrameOnly.Enabled=false;
            if(previewWindow!=null&&!previewWindow.IsDisposed)previewWindow.UpdateOptions(hullOptions.Value);
        }
        private FramePreviewWindow PreviewWindow()
        {
            return previewWindow;
        }
        private async void OpenLivePreview(bool refresh=false)
        {
            if(IsBusy)return;
            var window=PreviewWindow();
            try{RefreshDocumentContext();ValidateGeneration();}
            catch(Exception error){status.Text=error.Message;window.MarkStale(error.Message);return;}
            if(window.HasSnapshot&&!refresh){window.UpdateOptions(hullOptions.Value);return;}
            cancellation=new CancellationTokenSource();Busy(true);previewStamp=null;
            window.MarkStale("Capturing saved frame display geometry…");
            try
            {
                ValidateGeneration();if(frame==null)throw new InvalidOperationException("Define the frame selection first.");
                var stamp=model.GetUpdateStamp();
                var points=await selection.CapturePreviewAsync(frame,cancellation.Token,line=>{status.Text=line;window.SetMessage(line);});
                cancellation.Token.ThrowIfCancellationRequested();ValidateGeneration();
                if(model.GetUpdateStamp()!=stamp)throw new InvalidOperationException("CAD changed during capture. Refresh the live preview.");
                if(!window.IsDisposed){previewStamp=stamp;window.SetSnapshot(points,hullOptions.Value);}
                status.Text="Proxy preview ready. Use Hull settings to adjust the shape.";
            }
            catch(OperationCanceledException){taskResult="Cancelled";status.Text="Preview capture stopped.";}
            catch(Exception error){taskResult="Failed";status.Text=error.Message;window.SetMessage(error.Message);pendingLog.Enqueue(error.ToString());}
            finally{cancellation.Dispose();cancellation=null;Busy(false);if(closing)Close();}
        }
        private void CheckPreviewContext()
        {
            if(cancellation!=null||ExternalCadTaskActive?.Invoke()==true)return;
            try{RefreshDocumentContext();}
            catch(Exception error)
            {
                if(previewStamp.HasValue||prepared!=null)
                {previewStamp=null;InvalidatePreview();previewWindow.MarkStale(error.Message);}
                return;
            }
            if(!previewStamp.HasValue)return;
            try
            {
                ValidateGeneration();
                if(model.GetUpdateStamp()==previewStamp.Value)return;
            }
            catch(Exception) { }
            previewStamp=null;InvalidatePreview();
            if(previewWindow!=null&&!previewWindow.IsDisposed)previewWindow.MarkStale("CAD document, configuration or geometry changed.");
        }
        private void RefreshDocumentContext()
        {
            // Never replace the document underneath an in-flight export/capture.
            if(IsBusy)return;
            var active=app.ActiveDoc as ModelDoc2;
            if(active==null||!ComponentAssignments.SameDocument(active.GetPathName(),sourceDocument))
                throw new InvalidOperationException("Activate the frame's source assembly to refresh CAD.");
            if(active.ConfigurationManager.ActiveConfiguration.Name!=sourceConfiguration)
                throw new InvalidOperationException("Activate configuration '"+sourceConfiguration+"' to refresh this frame.");
            bool same;
            try{same=app.IsSame(active,model)==(int)SolidWorks.Interop.swconst.swObjectEquality.swObjectSame;}
            catch(System.Runtime.InteropServices.COMException error) when(error.ErrorCode==unchecked((int)0x80010108)){same=false;}
            if(same)return;
            var replacement=new FrameSelection(app,active);replacement.ValidateDocument();
            // A reopened document can reuse the same path and stamp. Never replay the old timer there.
            var discarded = pendingHullStamp.HasValue;
            saveTimer.Stop();
            pendingHullStamp = null;
            previewStamp=null;InvalidatePreview();previewWindow.MarkStale("Source assembly reopened. Capture fresh display geometry.");
            model=active;selection=replacement;
            preparation=PreparationFile.Load(sourceDocument);frame=preparation.Frame(sourceConfiguration);
            if(frame!=null){hullOptions.Value=frame.Hull;summary.Text=string.Join("\r\n",frame.Selections.ConvertAll(s=>s.Name));}
            else summary.Clear();
            status.Text = discarded
                ? "Source assembly reopened. Pending hull changes were discarded. Review the saved settings."
                : "Source assembly reopened. Saved frame restored. Refresh CAD for a new preview.";
        }
        private async void ShowPreparedHull()
        {
            if(IsBusy||prepared==null)return;
            cancellation=new CancellationTokenSource();Busy(true);
            try
            {
                ValidateGeneration();
                if(model.GetUpdateStamp()!=preparedStamp){InvalidatePreview();throw new InvalidOperationException("CAD changed since preparation. Prepare the frame again.");}
                await PreviewWindow().ShowExactAsync(Path.Combine(prepared,"mochi_hull.off"),cancellation.Token);
                status.Text="Showing the actual prepared hull. Live proxy preview returns to the approximation.";
            }
            catch(OperationCanceledException){taskResult="Cancelled";status.Text="Preview display stopped; prepared hull retained.";}
            catch(Exception error){taskResult="Failed";status.Text=error.Message;pendingLog.Enqueue(error.ToString());}
            finally{cancellation.Dispose();cancellation=null;Busy(false);if(closing)Close();}
        }
        internal FrameDefinitionReceipt LastFrameEdit { get; private set; }

        private FrameDefinitionEdit BeginDefinition(string mode)
        {
            LastFrameEdit = null;
            selection.ValidateDocument();
            var stamp = mode == "hull" && pendingHullStamp.HasValue ? pendingHullStamp.Value : model.GetUpdateStamp();
            return FrameDefinitionEdit.Begin(app, sourceDocument, sourceConfiguration, stamp,
                preparation.Revision, frame?.Id, mode, CancellationToken.None,
                mode == "remove" ? null : new FrameHullSettings(hullOptions.Value));
        }

        private void SaveDefinition(FrameDefinitionEdit edit)
        {
            LastFrameEdit = edit.Commit();
            LastFrameLoad = null;
            LastFrameHighlight = null;
            saveTimer.Stop();
            pendingHullStamp = null;
            preparation = LastFrameEdit.Saved;
            frame = preparation.Frame(sourceConfiguration);
            log.AppendText(new JavaScriptSerializer().Serialize(LastFrameEdit) + System.Environment.NewLine);
        }

        private void SaveHullSettings() => SaveDefinition(BeginDefinition("hull"));

        private void CaptureSelection()
        {
            if (IsBusy) return;
            var pending = saveTimer.Enabled;
            saveTimer.Stop();
            try
            {
                var edit = BeginDefinition("capture");
                if (MessageBox.Show(this,edit.Summary+"\r\n\r\nUse this selection as the frame?",
                    "Frame selection",MessageBoxButtons.OKCancel) != DialogResult.OK) return;
                SaveDefinition(edit);
                InvalidatePreview();
                previewStamp = null;
                if (previewWindow != null && !previewWindow.IsDisposed) previewWindow.MarkStale("Frame selection changed.");
                summary.Text = edit.Summary;
                RefreshMaterials();
                status.Text = "Frame selection and hull settings saved. In Components / mounts, choose the frame and Use saved frame.";
            }
            finally
            {
                if (pending && LastFrameEdit == null) saveTimer.Start();
            }
        }

        private void RemoveFrameAssignment()
        {
            if (IsBusy) return;
            SaveDefinition(BeginDefinition("remove"));
            InvalidatePreview();
            previewStamp = null;
            if (previewWindow != null && !previewWindow.IsDisposed) previewWindow.MarkStale("Frame assignment removed.");
            summary.Clear();
            materialSummary.Clear();
            LastFrameMaterials = null;
            status.Text = "Removed the saved frame for " + sourceConfiguration + ". Review the separate project assignment.";
        }

        private void MoveFrameBodies(bool toTabs)
        {
            if(IsBusy||ExternalCadTaskActive?.Invoke()==true)return;
            ValidateGeneration();
            var current=CurrentProject?.Invoke()??settings.ProjectForDocument(selection.Document);
            var prepPath=PreparationFile.FileName(selection.Document);
            var prior=File.ReadAllBytes(prepPath);
            var updates=PreparationFile.Load(selection.Document);
            var saved=updates.Frame(selection.Configuration)??throw new InvalidOperationException("Define the frame selection first.");
            var frameGroup=current.Components.SingleOrDefault(c=>c.Template=="calibrated_frame");
            if(frameGroup==null)throw new InvalidOperationException("Use the saved frame in Components before moving bodies between groups.");
            var frameBodies=selection.BodyReferences(saved);
            if(!new HashSet<string>(frameGroup.BodyIds).SetEquals(frameBodies.Keys))
                throw new InvalidOperationException("Frame and Components have different saved frame bodies. Use the saved frame in Components first.");
            var tabsGroup=current.Components.SingleOrDefault(c=>string.Equals(c.Name,"Tabs",StringComparison.OrdinalIgnoreCase));
            if(tabsGroup==null&&!toTabs)throw new InvalidOperationException("There is no Tabs group in this project.");
            if(tabsGroup!=null&&(!tabsGroup.FixedToFrame||tabsGroup.Representation=="visual_only"))
                throw new InvalidOperationException("Set Tabs to Fixed to frame in Frame attachments before moving bodies.");
            var items=new FrameSelection(app,model,true);
            var tabsBodies=tabsGroup?.Selections?.Count>0
                ?items.BodyReferences(AssignmentInspection.Capture(tabsGroup,false))
                :new Dictionary<string,SelectionReference>();
            if(tabsGroup!=null&&!new HashSet<string>(tabsGroup.BodyIds).SetEquals(tabsBodies.Keys))
                throw new InvalidOperationException("Tabs body ownership changed. Review its CAD assignment before moving bodies.");
            var picked=selection.BodyReferences(selection.Capture());
            var from=toTabs?frameBodies:tabsBodies;
            var to=toTabs?tabsBodies:frameBodies;
            if(picked.Count==0||picked.Keys.Any(id=>!from.ContainsKey(id)))
                throw new InvalidOperationException("Select only bodies assigned to "+(toTabs?"Frame":"Tabs")+".");
            if(toTabs&&picked.Count==frameBodies.Count)throw new InvalidOperationException("Keep at least one structural body in Frame.");
            var locked=new HashSet<string>(current.JointWorkspace.Members.SelectMany(m=>m.BodyIds));
            locked.UnionWith(current.Components.Where(c=>c.WeldedToFrame).SelectMany(c=>c.WeldSeams??new List<WeldSeam>())
                .Select(s=>s.SupportBodyId));
            var bodyReferences=new HashSet<string>(picked.Values.Select(p=>p.ComponentReference+"|"+p.Reference));
            var usedPoints=current.ReferencedMountAnchorIds();
            if(picked.Keys.Any(locked.Contains)||current.Anchors.Any(a=>usedPoints.Contains(a.Id)&&
                a.BodyReferences?.Any(r=>bodyReferences.Contains(a.ComponentReference+"|"+r))==true))
                throw new InvalidOperationException("A selected body supports a saved weld, joint or connection. Reassign that reference before moving the body.");
            foreach(var row in picked){from.Remove(row.Key);to.Add(row.Key,row.Value);}
            if(tabsBodies.Count==0&&tabsGroup!=null&&(current.Anchors.Any(a=>a.ComponentId==tabsGroup.Id&&usedPoints.Contains(a.Id))||
                current.Components.Any(c=>c.VisualParentId==tabsGroup.Id)||tabsGroup.AppearanceSelections?.Count>0))
                throw new InvalidOperationException("Tabs owns saved points or appearance. Move or clear those references before emptying it.");
            var target=toTabs?"Tabs":"Frame";
            var stamp=model.GetUpdateStamp();
            var projectBytes=File.ReadAllBytes(current.FilePath);
            var message=string.Join(System.Environment.NewLine,picked.Values.Select(p=>p.Name))+System.Environment.NewLine+System.Environment.NewLine+
                "Move these bodies to "+target+"?";
            if(MessageBox.Show(this,message,"Move CAD bodies",MessageBoxButtons.OKCancel,MessageBoxIcon.Question)!=DialogResult.OK)return;
            ValidateGeneration();
            if(model.GetUpdateStamp()!=stamp||!prior.SequenceEqual(File.ReadAllBytes(prepPath))||
                !projectBytes.SequenceEqual(File.ReadAllBytes(current.FilePath)))
                throw new InvalidOperationException("CAD or the project changed during review. Select the bodies again.");
            saved.Selections=frameBodies.Values.ToList();
            frameGroup.BodyIds.Clear();
            if(tabsGroup==null)
            {
                tabsGroup=new ComponentDefinition {Name="Tabs",MvpRole="accessory",FrameAttachment="fixed"};
                current.Components.Add(tabsGroup);
            }
            else tabsGroup.BodyIds.Clear();
            ComponentAssignments.Physical(current,frameGroup,saved,frameBodies.Keys.ToList(),selection.Document);
            if(tabsBodies.Count==0)
            {
                current.Anchors.RemoveAll(a=>a.ComponentId==tabsGroup.Id&&a.GeneratedSource=="auto_connect"&&!usedPoints.Contains(a.Id));
                if(current.Anchors.Any(a=>a.ComponentId==tabsGroup.Id))
                    throw new InvalidOperationException("Tabs contains saved CAD points. Remove or reassign them before emptying the group.");
                current.Components.Remove(tabsGroup);
            }
            else ComponentAssignments.Physical(current,tabsGroup,new FrameAssignment {Configuration=selection.Configuration,
                Selections=tabsBodies.Values.ToList()},tabsBodies.Keys.ToList(),selection.Document);
            updates.Save(saved);
            try{current.Save();}
            catch(Exception error)
            {
                var rollback=prepPath+".rollback-"+Guid.NewGuid().ToString("N");
                try{File.WriteAllBytes(rollback,prior);File.Replace(rollback,prepPath,null);}
                catch(Exception restore){throw new AggregateException("Frame assignment rollback failed. The original is retained in the preparation backup.",error,restore);}
                throw;
            }
            preparation=updates;frame=saved;InvalidatePreview();previewStamp=null;
            InspectSavedFrame();
            status.Text="Moved "+picked.Count+" bodies to "+target+". Prepare the updated frame to continue.";
        }
        private void SaveOptions()
        {
            if(frame==null) return;
            frame.Hull=hullOptions.Value;
        }
        private void OptionsChanged()
        {
            if(cancellation!=null) return;InvalidatePreview();SaveOptions();
            status.Text="Hull settings changed. Live approximation updates from its CAD snapshot; prepare again to review the actual hull.";
            saveTimer.Stop();
            if(frame!=null) Try(() => {
                selection.ValidateDocument();
                pendingHullStamp = model.GetUpdateStamp();
                saveTimer.Start();
            });
        }
        private void Busy(bool value)
        {
            if(!value)RefreshCases();
            UpdateTaskProgress(value);
            controls.Enabled=!value;
            materialActions.Enabled=!value;
            hullOptions.Enabled=!value;
            // Freeze all generation inputs while a snapshot or build is in progress.
            var parent=accept.Parent;
            foreach(Control control in parent.Controls) control.Enabled=!value;
            foreach(Control control in stop.Parent.Controls) control.Enabled=!value;
            taskProgress.Enabled=progressText.Enabled=true;
            stop.Enabled=value;accept.Enabled=!value && prepared!=null;
            acceptFrameOnly.Enabled=!value&&prepared!=null&&preparedFixedGeneration==null;
            viewPrepared.Enabled=!value&&prepared!=null;
            fixtures.Enabled=!value && generation!=null && !Directory.Exists(Path.Combine(generation,"study"));
            calibrate.Enabled=!value && generation!=null;
            var accepted=AcceptedCalibration();
            package.Enabled=verify.Enabled=!value && accepted;
            diagnostics.Enabled=!value && generation!=null && File.Exists(Path.Combine(generation,"study","calibration-study.json"));
        }
        private bool AcceptedCalibration()
        {
            try {
                if(generation==null)return false;
                var data=new JavaScriptSerializer().Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(Path.Combine(generation,"study","calibration-study.json")));
                var candidates=(System.Collections.Generic.Dictionary<string,object>)data["candidates"];
                if(candidates.Count==0)return false;
                foreach(var candidate in candidates.Values)
                    if(!Convert.ToBoolean(((System.Collections.Generic.Dictionary<string,object>)candidate)["offline_accepted"]))return false;
                return true;
            } catch(IOException){return false;} catch(ArgumentException){return false;} catch(System.Collections.Generic.KeyNotFoundException){return false;}
        }
        private static string FindLatestPreparedHull(string outputRoot)
        {
            // CAD run names start with their UTC creation timestamp. Python checks the
            // candidate's geometry, settings, tools and sealed hull before reuse.
            try
            {
                return Directory.EnumerateDirectories(outputRoot,"cad-*")
                    .OrderByDescending(path=>Path.GetFileName(path),StringComparer.Ordinal)
                    .Select(path=>Path.Combine(path,"prepared"))
                    .FirstOrDefault(path=>File.Exists(Path.Combine(path,"hull-provenance.json"))&&
                        File.Exists(Path.Combine(path,"mochi_hull.off")));
            }
            catch(IOException) {return null;}
            catch(UnauthorizedAccessException) {return null;}
        }
        private async void Prepare()
        {
            if(IsBusy) return;
            var fixedGeneration=requestedFixedGeneration;requestedFixedGeneration=null;
            saveTimer.Stop();cancellation=new CancellationTokenSource();Busy(true);InvalidatePreview();
            try
            {
                settings=new ExporterSettings(null); selection.ValidateDocument();if(frame==null)throw new InvalidOperationException("Define the frame selection first.");
                SaveOptions();frame.Hull.Validate();SaveHullSettings();settings.Save();
                var outputRoot=BuildStorage.EnsureDirectory(settings.FrameOutput);
                var reusableHull=preparedHullForReuse??FindLatestPreparedHull(outputRoot);
                var run=Path.Combine(outputRoot,"cad-"+DateTime.UtcNow.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N").Substring(0,8));
                var meshes=Path.Combine(run,"meshes");status.Text="Exporting selected frame bodies...";progressDetail="CAD export";
                var timer=Stopwatch.StartNew();
                var stamp=model.GetUpdateStamp();
                if(previewStamp!=stamp&&previewWindow!=null&&!previewWindow.IsDisposed)previewWindow.MarkStale("Preparing a fresh CAD snapshot.");
                await selection.ExportPhysicalAsync(frame,meshes,cancellation.Token,line=>pendingLog.Enqueue(line));
                pendingLog.Enqueue("CAD export: "+timer.ElapsedMilliseconds+" ms.");
                var output=Path.Combine(run,"prepared");var script=Path.Combine(Path.GetDirectoryName(typeof(FrameWorkflow).Assembly.Location),"FramePipeline","prepare_frame.py");
                var buildProject=settings.ProjectForDocument(selection.Document);
                if(fixedGeneration!=null&&buildProject.Components.Any(c=>c.WeldedToFrame))
                    throw new InvalidOperationException("Welded panels require a fresh frame graph. Use normal frame preparation.");
                var weldProject=await FrameAttachmentExport.CaptureAsync(app,model,buildProject,Path.Combine(run,"weld-inputs"),cancellation.Token,line=>pendingLog.Enqueue(line));
                if(weldProject!=null && ReportMaterialProblems(ProjectMaterialAudit.ReadPreparationIssues(
                    meshes,JsonFile.Read<VehicleProject>(weldProject),includeFrame:false,includeWelds:true),
                    "Welded material and sheet thickness inputs need attention before preparing the hull."))return;
                var fileLogGate=new object();
                var progress=new WorkerProgress(line=> {pendingLog.Enqueue(line);lock(fileLogGate)File.AppendAllText(Path.Combine(run,"preparation.log"),line+System.Environment.NewLine);});
                status.Text="Preparing hull in background...";
                tabs.SelectedTab=logTab;
                progressDetail="Hull preparation";
                await OwnedWorker.RunWithScratch(fixedGeneration==null||weldProject!=null?settings.CalibrationPythonExecutable:settings.PythonExecutable,script,"--geometry "+OwnedWorker.Quote(Path.Combine(meshes,"geometry.json"))
                    +" --materials "+OwnedWorker.Quote(settings.FrameSource)+" --output "+OwnedWorker.Quote(output)
                    +" --blender "+OwnedWorker.Quote(settings.BlenderExecutable)+" --cgal "+OwnedWorker.Quote(settings.CgalPythonExecutable)
                    +(fixedGeneration==null?" --validate-sections":"")
                    +(reusableHull==null?"":" --reuse-hull-from "+OwnedWorker.Quote(reusableHull))
                    +(weldProject==null?"":" --project "+OwnedWorker.Quote(weldProject)),progress,cancellation.Token,null,settings.FrameOutput);
                if(fixedGeneration!=null)
                {
                    // Explicit fixed-graph refitting must still verify the old
                    // mount contract before presenting that graph for reuse.
                    await PrepareMountPlan(output,cancellation.Token);
                    await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,Path.Combine(Path.GetDirectoryName(script),"calibration_worker.py"),
                        "fixed-preview --job "+OwnedWorker.Quote(fixedGeneration)+" --source "+OwnedWorker.Quote(output),progress,cancellation.Token,null,settings.FrameOutput);
                }
                Action validate=()=> {ValidateGeneration();if(model.GetUpdateStamp()!=stamp)throw new InvalidOperationException("Assembly changed during preparation. Prepare again.");};
                validate();
                progressDetail="Loading prepared hull viewport";
                // A failed/closed viewport must not discard a successfully prepared hull.
                string previewError=null;
                try {await PreviewWindow().ShowExactAsync(Path.Combine(output,"mochi_hull.off"),cancellation.Token);}
                catch(OperationCanceledException) when(!cancellation.IsCancellationRequested){previewError="Preview window closed. Prepared hull retained.";}
                catch(Exception error) when(!(error is OperationCanceledException)){previewError="Preview unavailable: "+error.Message;pendingLog.Enqueue(error.ToString());}
                cancellation.Token.ThrowIfCancellationRequested();validate();
                prepared=output;preparedHullForReuse=output;preparedStamp=stamp;previewStamp=stamp;preparedFixedGeneration=fixedGeneration;
                preparedMaterials=JsonFile.Read<MaterialSnapshot>(Path.Combine(meshes,"material-snapshot.json")).Fingerprint();
                RefreshMaterials();if(prepared==null)throw new InvalidOperationException("Materials changed during preparation. Prepare again.");
                status.Text=previewError??(fixedGeneration!=null?"Prepared hull ready. Existing nodes and beams retained for refitting.":"Prepared hull ready for review.");
            }
            catch(OperationCanceledException){taskResult="Cancelled";status.Text="Preparation stopped.";}
            catch(Exception e){taskResult="Failed";status.Text=e.Message;log.AppendText(e+System.Environment.NewLine);}
            finally{cancellation.Dispose();cancellation=null;Busy(false);if(closing)Close();}
        }
        private IProgress<string> ProgressLog()=>new WorkerProgress(line=>pendingLog.Enqueue(line));
        private bool ReportMaterialProblems(IReadOnlyList<string> issues,string message)
        {
            if(issues.Count==0)return false;
            materialProblem=message;
            taskResult="Review Materials";
            status.Text=message;
            log.AppendText(string.Join(System.Environment.NewLine,issues)+System.Environment.NewLine);
            tabs.SelectedTab=logTab;
            return true;
        }
        private async System.Threading.Tasks.Task CheckWeldSnapshot(string output,VehicleProject vehicleProject,CancellationToken token)
        {
            var progress=ProgressLog();
            var weldSnapshot=Path.Combine(output,"welded-panels.json");
            if(File.Exists(weldSnapshot)||vehicleProject.Components.Any(c=>c.WeldedToFrame))
            {
                var worker=Path.Combine(Path.GetDirectoryName(typeof(FrameWorkflow).Assembly.Location),"FramePipeline","component_worker.py");
                var snapshot=vehicleProject.Snapshot();
                var root=Path.Combine(Path.GetDirectoryName(output),"weld-check-"+Guid.NewGuid().ToString("N"));
                var stamp=model.GetUpdateStamp();
                if(snapshot.Components.Any(c=>c.WeldedToFrame&&(c.WeldSeams?.Count>0||!string.IsNullOrEmpty(c.WeldReviewFingerprint))))
                {
                    var support=snapshot.Components.Single(c=>c.Template=="calibrated_frame");
                    var capture=Path.Combine(root,"supports");
                    var geometry=new FrameAssignment {Id=support.Id,Configuration=support.Configuration,Selections=support.Selections};
                    await selection.ExportGeometryOnlyAsync(geometry,capture,token);
                    support.GeometryDirectory=capture;
                }
                var path=await FrameAttachmentExport.CaptureAsync(app,model,snapshot,root,token,progress.Report);
                if(model.GetUpdateStamp()!=stamp)throw new InvalidOperationException("CAD changed during the weld check. Review and prepare the frame again.");
                await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,worker,
                    "weld-check --project "+OwnedWorker.Quote(path??vehicleProject.FilePath)+" --output "+OwnedWorker.Quote(weldSnapshot),progress,token,null,settings.FrameOutput);
            }
        }
        private async System.Threading.Tasks.Task PrepareMountPlan(string output,CancellationToken token)
        {
            status.Text="Checking vehicle hardpoints for generation…";progressDetail="Mounting definition";
            var vehicleProject=settings.ProjectForDocument(selection.Document);
            var progress=ProgressLog();
            if(vehicleProject.JointWorkspace.Mode=="authored")
            {
                await JointReview.Refresh(app,model,vehicleProject,settings,progress,token);
                var repair=AttachmentBuildIntake.RefreshPoints(app,model,vehicleProject,token,progress.Report);
                vehicleProject.Save();
                if(repair.Count>0)throw new InvalidOperationException(AttachmentBuildIntake.RepairMessage(repair));
            }
            await CheckWeldSnapshot(output,vehicleProject,token);
            var mountPath=Path.Combine(output,"frame-mounts.json");
            if(vehicleProject.JointWorkspace.Mode=="authored"||!string.IsNullOrWhiteSpace(vehicleProject.TemplateDefinitionPath))
            {
                var snapshot=vehicleProject.Snapshot();
                var intake=Path.Combine(Path.GetDirectoryName(output),"mount-intake-"+Guid.NewGuid().ToString("N"));
                var intakeSelection=new FrameSelection(app,model,true);
                var stamp=model.GetUpdateStamp();
                var configuration=intakeSelection.Configuration;
                var generatedOwners=new HashSet<string>(snapshot.ActiveMountAnchors()
                    .Where(a=>a.GeneratedSource=="auto_connect").Select(a=>a.ComponentId));
                foreach(var component in snapshot.Components.Where(c=>generatedOwners.Contains(c.Id)))
                {
                    token.ThrowIfCancellationRequested();
                    if(component.Template=="calibrated_frame")
                    {
                        var frameCapture=Path.Combine(Path.GetDirectoryName(output),"meshes");
                        var capturedPath=Path.Combine(frameCapture,"geometry.json");
                        if(File.Exists(capturedPath))
                        {
                            var captured=JsonFile.Read<GeometryPackage>(capturedPath);
                            if(captured.Configuration==configuration&&ComponentAssignments.SameDocument(captured.SourceDocument,selection.Document)&&
                                new HashSet<string>(component.BodyIds).SetEquals(captured.Meshes.Select(mesh=>mesh.Id)))
                            {
                                component.GeometryDirectory=frameCapture;
                                continue;
                            }
                        }
                    }
                    var directory=Path.Combine(intake,Guid.NewGuid().ToString("N"));
                    await AttachmentBuildIntake.ExportGeometryAsync(intakeSelection,component,directory,token,progress.Report);
                }
                intakeSelection.ValidateDocument();
                if(model.GetUpdateStamp()!=stamp||intakeSelection.Configuration!=configuration)
                    throw new InvalidOperationException("CAD changed during mounting review. Prepare the frame again.");
                var input=Path.Combine(intake,"project.json");
                var report=Path.Combine(Path.GetDirectoryName(output),"mount-attachments.json");
                try
                {
                    JsonFile.Write(input,snapshot);
                    await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,Path.Combine(Path.GetDirectoryName(typeof(FrameWorkflow).Assembly.Location),"FramePipeline","component_worker.py"),
                        "mount-plan --project "+OwnedWorker.Quote(input)+" --output "+OwnedWorker.Quote(mountPath)+
                        " --attachment-report "+OwnedWorker.Quote(report),progress,token,null,settings.FrameOutput);
                    AttachmentBuildReport.WriteToLog(report,progress.Report);
                }
                finally{File.Delete(input);}
            }
            else if(File.Exists(mountPath))
                throw new InvalidOperationException("Mounting definition changed since the previous generation attempt. Prepare the frame again.");
        }
        private async void StartGeneration(bool frameOnly=false)
        {
            if(IsBusy||prepared==null)return;
            var reviewAfterBuild=false;
            mountPlanProblem=null;materialProblem=null;fixturesApproved=false;
            cancellation=new CancellationTokenSource();Busy(true);
            try{
                settings=new ExporterSettings(null);
                generation=null;
                ValidateGeneration();
                if(model.GetUpdateStamp()!=preparedStamp){InvalidatePreview();throw new InvalidOperationException("CAD changed since preparation. Prepare the frame again.");}
                RefreshMaterials();if(prepared==null)throw new InvalidOperationException("Materials changed; prepare the frame again.");
                var frameExport=Path.Combine(Path.GetDirectoryName(prepared),"meshes");
                if(ReportMaterialProblems(ProjectMaterialAudit.ReadPreparationIssues(frameExport,null,includeFrame:true,includeWelds:false),
                    "Frame material inputs need attention before generation and calibration."))return;
                try
                {
                    if(frameOnly)await CheckWeldSnapshot(prepared,settings.ProjectForDocument(selection.Document),cancellation.Token);
                    else await PrepareMountPlan(prepared,cancellation.Token);
                }
                catch(InvalidOperationException error)
                {
                    var reason=error.Message.Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries).FirstOrDefault()??"Check the current mounting definition.";
                    mountPlanProblem=reason.StartsWith("Bind required CAD hardpoints",StringComparison.Ordinal)
                        ?"Bind the missing CAD hardpoints in Joints. The Preparation log lists them."
                        :reason.Length>240?reason.Substring(0,237)+"... See Preparation log.":reason;
                    throw;
                }
                ValidateGeneration();
                if(model.GetUpdateStamp()!=preparedStamp){InvalidatePreview();throw new InvalidOperationException("CAD changed during mounting review. Prepare the frame again.");}
                if(preparedFixedGeneration!=null)
                    await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,Path.Combine(Path.GetDirectoryName(typeof(FrameWorkflow).Assembly.Location),"FramePipeline","calibration_worker.py"),
                        "fixed-preview --job "+OwnedWorker.Quote(preparedFixedGeneration)+" --source "+OwnedWorker.Quote(prepared),ProgressLog(),cancellation.Token,null,settings.FrameOutput);
                generation=await CalibrationBuilder.PrepareAsync(settings,prepared,ProgressLog(),cancellation.Token,frameOnly);
                settings.LastCalibrationGeneration=generation;settings.Save();
                status.Text=(frameOnly?"Frame-only generation prepared.":"Vehicle frame generation prepared.")+" Review orientation and fixtures next.";
                reviewAfterBuild=true;
            }catch(OperationCanceledException){taskResult="Cancelled";status.Text="Generation stopped.";}
            catch(Exception e){taskResult="Failed";status.Text=e.Message.IndexOf("Bind required CAD hardpoints",StringComparison.Ordinal)>=0?
                "Required vehicle hardpoints are missing. Open Joints to bind them, then accept this prepared hull again. Details are in Preparation log.":e.Message;log.AppendText(e+System.Environment.NewLine);}
            finally
            {
                cancellation.Dispose();cancellation=null;Busy(false);
                if(closing)Close();
                else if(reviewAfterBuild)Try(ReviewFixtures);
            }
        }
        private void ReviewFixtures()
        {
            if(IsBusy||generation==null)return;
            using(var review=new FixtureReview(Path.Combine(generation,"review.json")))
                if(review.ShowDialog(this)==DialogResult.OK)fixturesApproved=true;
            status.Text=fixturesApproved?"Orientation and fixtures approved for this generation. Calibrate next.":"Fixtures need review before calibration.";
        }
        private async void RunCalibration(bool live,bool diagnostic=false)
        {
            if(IsBusy||generation==null)return;
            cancellation=new CancellationTokenSource();Busy(true);tabs.SelectedTab=logTab;
            try{
                status.Text=live?"Verifying this generation in the isolated BeamNG profile...":"Auditing CAD bodies and fitting this generation's graph...";
                await CheckWeldSnapshot(Path.Combine(generation,"source"),settings.ProjectForDocument(selection.Document),cancellation.Token);
                var selected=(string)materialCase.SelectedItem;
                if(live)await CalibrationBuilder.VerifyModeAsync(settings,generation,selected,diagnostic?"full":verificationMode.SelectedIndex==0?"quick":"full",ProgressLog(),cancellation.Token,diagnostic);
                else await CalibrationBuilder.CalibrateSelectedAsync(settings,generation,selected,ProgressLog(),cancellation.Token);
                FlushLog();
                status.Text=studyOutcome??"Study finished. Open the build result for generation, recording and qualification results.";
                var report=Path.Combine(generation,"study","index.html");
                if(File.Exists(report) && (!live || diagnostic || verificationMode.SelectedIndex==1))System.Diagnostics.Process.Start(new System.Diagnostics.ProcessStartInfo(report){UseShellExecute=true});
            }catch(OperationCanceledException){taskResult="Cancelled";status.Text="Calibration / verification stopped; completed evidence retained.";}
            catch(Exception e){taskResult="Failed";status.Text=e.Message;log.AppendText(e+System.Environment.NewLine);}
            finally{cancellation.Dispose();cancellation=null;Busy(false);if(closing)Close();}
        }
        private async void Package()
        {
            if(IsBusy||generation==null)return;
            var selected=(string)materialCase.SelectedItem;
            cancellation=new CancellationTokenSource();Busy(true);
            try{
                settings=new ExporterSettings(null);
                var project=settings.ProjectForDocument(selection.Document);
                await CheckWeldSnapshot(Path.Combine(generation,"source"),project,cancellation.Token);
                settings.LastBuildReceipt=await CalibrationBuilder.PackageProjectAsync(settings,generation,selected,project,ProgressLog(),cancellation.Token);
                project.SelectFrameBuild(settings.LastBuildReceipt);settings.LastProjectPath=project.FilePath;settings.Save();
                status.Text="Calibrated package created. Qualification is shown in Manage Mod; use it to customize or install.";
            }catch(OperationCanceledException){taskResult="Cancelled";status.Text="Packaging stopped.";}
            catch(Exception e){taskResult="Failed";status.Text=e.Message;log.AppendText(e+System.Environment.NewLine);}
            finally{cancellation.Dispose();cancellation=null;Busy(false);if(closing)Close();}
        }
    }
}
