using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Diagnostics;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    // Hosted by a native SolidWorks Task Pane, not a floating parent window.
    internal sealed partial class ProjectWorkspace : UserControl
    {
        private readonly ISldWorks app;
        private readonly ExporterSettings preferences;
        private readonly ProjectSession session=new ProjectSession();
        private readonly Label header=new Label {Name="ProjectContext",Dock=DockStyle.Top,AutoSize=true,Padding=new Padding(6)};
        private readonly ToolTip headerInfo=new ToolTip();
        private readonly Label task=new Label {Name="WorkspaceTask",AutoSize=true,Visible=false};
        private readonly Label pageTitle=new Label {Name="WorkspacePage",AutoSize=true,Font=new Font(SystemFonts.MessageBoxFont,FontStyle.Bold)};
        private readonly Panel content=new Panel {Dock=DockStyle.Fill,AutoScroll=true};
        private readonly TextBox details=new TextBox {Name="WorkspaceLog",Multiline=true,ReadOnly=true,Dock=DockStyle.Bottom,Height=150,ScrollBars=ScrollBars.Both,Visible=false};
        private readonly TableLayoutPanel footer=new TableLayoutPanel {Dock=DockStyle.Bottom,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,Padding=new Padding(6),ColumnCount=1,RowCount=3};
        private readonly FlowLayoutPanel taskActions=new FlowLayoutPanel {Dock=DockStyle.Fill,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,WrapContents=false,Margin=Padding.Empty,Visible=false};
        private readonly ProgressBar progress=new ProgressBar {Name="WorkspaceProgress",Dock=DockStyle.Fill,Style=ProgressBarStyle.Marquee,Visible=false};
        private readonly Button stop=new Button {Name="WorkspaceStop",Text="Stop",AutoSize=true,Visible=false};
        private readonly Button logs=new Button {Name="WorkspaceTaskDetails",Text="Task details",AutoSize=true,Visible=false};
        private readonly FlowLayoutPanel navigation=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true,WrapContents=true};
        private readonly WorkflowNextStep nextStep=new WorkflowNextStep {Visible=false};
        private readonly Lazy<MvpCatalog> catalog=new Lazy<MvpCatalog>(MvpCatalog.Load);
        private readonly Timer timer=new Timer {Interval=200};
        private VehicleReadiness readiness;
        private (VehicleReadiness Step, System.Action Follow) companionHandoff;
        private ComponentWorkflow components;
        private FrameWorkflow frame;
        private ModManager delivery;
        private SettingsPanel settingsPanel;
        private string stage="Overview";
        private string creationLog="";
        private Form activeEditor;
        private string cadContextProblem;
        private bool refreshing;
        private bool resumeAfterTask;
        private bool disposingWorkspace;
        internal bool IsBusy=>(components?.IsBusy??false)||(frame?.IsBusy??false)||(delivery?.IsBusy??false)||materialTask!=null;
        internal ProjectSession Session=>session;
        internal string CurrentStage=>stage;

        public ProjectWorkspace(ISldWorks app):this(app,new ExporterSettings(null)){}
        internal ProjectWorkspace(ISldWorks app,ExporterSettings preferences)
        {
            this.preferences=preferences;
            openCurrent=RegisteredButton.OpenCurrentCompanion(this);
            openCurrent.Dock=DockStyle.Top;
            openCurrent.Visible=false;
            this.app=app;Name="BeamNgProjectWorkspace";Dock=DockStyle.Fill;
            for(var row=0;row<footer.RowCount;row++)footer.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            footer.Controls.Add(task,0,0);footer.Controls.Add(progress,0,1);footer.Controls.Add(taskActions,0,2);
            taskActions.Controls.Add(stop);taskActions.Controls.Add(logs);
            task.TextChanged+=(s,e)=>task.Visible=!string.IsNullOrWhiteSpace(task.Text);
            logs.Click+=(s,e)=>details.Visible=!details.Visible;
            stop.Click+=(s,e)=>StopTask();
            foreach(var name in new[]{"Overview","Project","Components","Materials","Joints","Driveline","Frame","Build","Verify","Delivery","Settings"})
            {var title=name;var button=new Button {Text=title,AutoSize=true,AccessibleName=title};button.Click+=(s,e)=>Navigate(title);navigation.Controls.Add(button);}
            Controls.Add(content);Controls.Add(details);Controls.Add(footer);Controls.Add(nextStep);Controls.Add(navigation);Controls.Add(openCurrent);Controls.Add(header);
            nextStep.FollowRequested+=FollowNextStep;
            session.Changed+=()=>{UpdateHeader();RefreshReadiness();};
            timer.Tick+=(s,e)=>{try{if(!disposingWorkspace)UpdateTask();}catch(System.Runtime.InteropServices.COMException){task.Text="SolidWorks context unavailable. Activate the project assembly to continue.";}};timer.Start();
            FitTaskMessage();
            Navigate("Overview");
        }
        internal bool ResolveChanges()=>!IsBusy&&(components==null||components.ResolveDraft())&&
            (materials==null||materials.ResolvePropertiesDraft())&&(settingsPanel==null||settingsPanel.ResolveChanges())&&
            (delivery==null||delivery.ResolveChanges());
        internal bool Navigate(string target)
        {
            if(!ResolveChanges()){task.Text=IsBusy?"A task is running. Stop it before changing tasks.":"Resolve pending edits to continue.";return false;}
            try
            {
                if(settingsPanel!=null){settingsPanel.Dispose();settingsPanel=null;}
                if(target!="Overview"&&target!="Project"&&target!="Settings"&&target!="Delivery"&&session.Project==null)
                {
                    var model=ActiveAssembly();
                    SelectProject(preferences.Reload().ProjectForDocument(model.GetPathName()),model);
                }
                if(session.Project!=null&&target!="Overview"&&target!="Project"&&target!="Settings"&&target!="Delivery")
                {UpdateHeader();if(cadContextProblem!=null)throw new InvalidOperationException(cadContextProblem);}
                if(activeEditor!=null)activeEditor.Hide();ClearContent();activeEditor=null;linkRefusal=null;task.Text="";
                stage=target;pageTitle.Text=target;UpdateHeader();
                if(target=="Overview"){ShowOverview();return true;}
                if(target=="Settings")
                {settingsPanel=new SettingsPanel(preferences.Reload());content.Controls.Add(settingsPanel);return true;}
                if(target=="Project"){ShowProject();return true;}
                if(target=="Materials"){ShowMaterials();return true;}
                if(target=="Frame")
                {
                    if(frame==null||frame.IsDisposed)
                    {
                        frame=new FrameWorkflow(app,session.Model)
                        {
                            ExternalCadTaskActive=()=>components?.IsBusy==true||materialTask!=null,
                            CurrentProject=()=>VehicleProject.Load(session.Project.FilePath)
                        };
                        frame.NavigationRequested+=name=>Navigate(name);
                        frame.UseProjectMaterials(issuesOnly=>OpenMaterials(null,issuesOnly));
                    }
                    Host(frame);return true;
                }
                if(target=="Delivery")
                {
                    if(delivery==null||delivery.IsDisposed)
                    {
                        delivery=new ModManager(preferences.Reload(),null,session.Project) {SolidWorksApplication=app};
                        delivery.ProjectChanged+=()=>{
                            var selected=delivery.CurrentProject;if(selected==null)return;
                            if(session.Project?.FilePath!=selected.FilePath){components?.Close();frame?.Close();components=null;frame=null;ClearMaterials();session.Select(selected,session.Model);}
                            else session.Refresh();
                        };
                    }
                    delivery.RefreshForWorkspace();Host(delivery);return true;
                }
                EnsureComponents();components.ReloadProject();components.ShowStage(target);Host(components);return true;
            }
            catch(Exception error){if(activeEditor!=null)activeEditor.Hide();activeEditor=null;stage="Overview";task.Text=error.Message==cadContextProblem?"":error.Message;ShowOverview();return false;}
            finally {UpdateTaskFooter();UpdateNextStep();}
        }
        private void EnsureComponents()
        {
            if(components!=null&&!components.IsDisposed)return;
            components=new ComponentWorkflow(app,session.Model,preferences.Reload(),useProjectMaterials:true);
            components.MaterialInputsChanged+=(targets,stampBeforeWrite)=>
            {
                MarkMaterialsStale("Material assignments changed. Refresh to check SolidWorks.");
                if(frame!=null&&!frame.IsDisposed)frame.OnComponentMaterialsChanged(targets,stampBeforeWrite);
            };
            components.ReviewMaterialsRequested+=id=>OpenMaterials(id,false);
            components.NavigationRequested+=name=>BeginInvoke(new System.Action(()=>Navigate(name)));
            components.SuspensionSetupRequested+=id=>BeginInvoke(new System.Action(()=>
            {
                if(Navigate("Joints"))components.SelectSuspensionSetup(id);
            }));
            components.ContextChanged+=(project,model)=>
            {
                var message=components.TaskMessage;
                var setupOwner=components.SelectedSuspensionSetupOwnerId;
                BeginInvoke(new System.Action(()=>
                {
                    if(disposingWorkspace)return;
                    SelectProject(project,model);
                    if(Navigate("Joints"))
                    {
                        if(setupOwner!=null)components.SelectSuspensionSetup(setupOwner);
                        components.TaskMessage=message;
                        UpdateTaskFooter();
                    }
                }));
            };
            components.ProjectChanged+=()=>
            {
                if(disposingWorkspace||refreshing)return;
                if(activeEditor==components)UpdateTaskFooter();
                refreshing=true;
                try
                {
                    if(!ComponentAssignments.SameDocument(components.CurrentProject.SourceDocument,session.Project.SourceDocument)||components.CurrentProject.FilePath!=session.Project.FilePath)
                    {session.Select(components.CurrentProject,session.Model);frame?.Close();frame=null;delivery?.Close();delivery=null;ClearMaterials();}
                    else session.Refresh();
                }
                finally {refreshing=false;}
            };
            components.UseDockedNavigation();
        }
        private void ClearContent()
        {
            foreach(Control child in content.Controls.Cast<Control>().ToArray())
            {
                content.Controls.Remove(child);
                if(child!=components&&child!=frame&&child!=delivery&&child!=materials)child.Dispose();
            }
        }
        private void Host(Form form)
        {
            activeEditor=form;form.TopLevel=false;form.FormBorderStyle=FormBorderStyle.None;form.MinimumSize=Size.Empty;
            form.Dock=DockStyle.Fill;content.Controls.Add(form);form.Show();
            if(form==components)components.UseDockedNavigation();
        }
        private FlowLayoutPanel Stack()
        {
            var panel=new FlowLayoutPanel {Dock=DockStyle.Top,AutoSize=true,FlowDirection=FlowDirection.TopDown,WrapContents=false,Padding=new Padding(8)};
            content.Controls.Add(panel);return panel;
        }
        private static void Explanation(Control parent,string text)
        {parent.Controls.Add(new Label {Text=text,AutoSize=true,MaximumSize=new Size(420,0),Margin=new Padding(3,5,3,8)});}
        private static void Action(Control parent,string text,System.Action action,string name=null)
        {
            var button=new Button {Name=name??"",Text=text,AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,AccessibleName=text,Padding=new Padding(8,4,8,4)};
            button.Click+=(s,e)=>{try{action();}catch(Exception error){MessageBox.Show(parent,error.Message,"beamng.cad",MessageBoxButtons.OK,MessageBoxIcon.Information);}};
            parent.Controls.Add(button);
        }
        private static void ProjectAction(Control parent, RegisteredButton button)
        {
            button.AutoSizeMode=AutoSizeMode.GrowAndShrink;
            button.AccessibleName=button.Text;
            button.Padding=new Padding(8,4,8,4);
            parent.Controls.Add(button);
        }

        private void WithProjectGuard(System.Action action)
        {
            try { action(); }
            catch(Exception error) { MessageBox.Show(this,error.Message,"beamng.cad",MessageBoxButtons.OK,MessageBoxIcon.Information); }
        }

        private void ShowOverview()
        {
            ClearContent();var panel=Stack();panel.Controls.Add(new Label {Text="Vehicle project",AutoSize=true,Font=pageTitle.Font});
            if(session.Project==null)
            {
                Explanation(panel,"Start with a saved SolidWorks assembly. New from CAD creates a separate project with unassigned groups; no physics is imported or generated.");
                ProjectAction(panel, RegisteredButton.NewFromCad(this));
                ProjectAction(panel, RegisteredButton.ResumeCurrentAssembly(this));
                ProjectAction(panel, RegisteredButton.OpenSavedProject(this));
                return;
            }
            var project=session.Project;
            if(File.Exists(project.LastBuildReceipt))
            {Explanation(panel,"A package exists. Review verification evidence for its exact revision before relying on its behavior. Generation success does not establish physical qualification.");Action(panel,"Verify package",()=>Navigate("Verify"),"OverviewVerifyPackage");Action(panel,"Review delivery",()=>Navigate("Delivery"));}
            var pending=project.Components.Count(c=>c.AppearancePackageState=="pending"||c.AppearancePackageState=="failed");
            if(pending>0){Explanation(panel,pending+" groups have pending appearance updates. These are separate from physical CAD and spring changes.");Action(panel,"Update saved appearances",()=>Navigate("Build"));}
            Action(panel,"Project setup / start fresh",()=>Navigate("Project"));
        }
        private void ShowProject()
        {
            var panel=Stack();
            if (session.Project != null) ShowProjectLinks(panel);
            Explanation(panel,"Project setup. Starting fresh preserves all earlier projects and packages.");
            ProjectAction(panel, RegisteredButton.NewFromCad(this));
            ProjectAction(panel, RegisteredButton.OpenSavedProject(this));
            ProjectAction(panel, RegisteredButton.ResumeProject(this));
            if(session.Project!=null)
            {
                Action(panel,"Vehicle layout and project tools...",OpenProjectTools);
                ProjectAction(panel, RegisteredButton.SeatCamera(this));
            }
        }
        private void OpenProjectTools()
        {
            UpdateHeader();
            if(cadContextProblem!=null)throw new InvalidOperationException(cadContextProblem);
            EnsureComponents();components.ReloadProject();
            ClearContent();components.ShowStage("Project");Host(components);
        }
        private void RefreshReadiness()
        {
            try {readiness=session.Project==null?null:VehicleReadiness.Evaluate(session.Project,catalog.Value,session.Configuration);}
            catch(Exception error) when(error is IOException||error is InvalidOperationException||error is ArgumentException||error is System.Runtime.Serialization.SerializationException)
            {
                readiness=new VehicleReadiness {Title="Review vehicle setup",Detail=error.Message,Stage="Project",ActionText="Open project tools"};
            }
            companionHandoff=GetCompanionHandoff();
            UpdateNextStep();
        }
        private (VehicleReadiness Step, System.Action Follow) GetCompanionHandoff()
        {
            // Joints readiness follows the required CAD checks for native projects.
            if(readiness?.Stage!="Joints"||readiness.OpenSuspensionSetup||string.IsNullOrEmpty(session.Configuration))return default;
            var rackSource=session.Project.JointWorkspace.RackAxisSource;
            if(rackSource==RackMotionSettings.TieRodPoints||rackSource==RackMotionSettings.AxisPoints)return default;
            try
            {
                var project=session.Project;
                var path=CompanionAssemblyLink.Find(project);
                if(path==null)
                    return (new VehicleReadiness {
                        Title="Required CAD groups assigned",
                        Detail="Create a companion copy for reference geometry and mates. Choose a writable parent folder. The add-in creates a dated subfolder and opens Joints in the copy.",
                        ActionText=CompanionAssemblyPanel.CreateButtonText},()=>components.RequestCompanionCopy(DiagnosticSource.ProjectWorkspace));

                var receipt=CompanionAssemblyLink.Read(path);
                if(ComponentAssignments.SameDocument(project.FilePath,receipt.SourceProject))
                    return (new VehicleReadiness {
                        Title="Continue in the companion copy",
                        Detail="Open the saved copy to add references and mates. After changing source assignments, use Update companion assembly in Project tools.",
                        OpenLinkedCompanion=true,ActionText=ButtonHandbook.ById("open-companion").label},()=>components.RequestOpenCompanion());
            }
            catch(Exception error) when(error is IOException||error is InvalidDataException||error is UnauthorizedAccessException||error is ArgumentException||error is System.Runtime.Serialization.SerializationException)
            {
                return (new VehicleReadiness {
                    Title="Check the companion link",
                        Detail="Choose Locate existing companion and review the source and companion files before linking.",
                    Stage="Project",ActionText="Review project links"},()=>Navigate("Project"));
            }
            return default;
        }
        private VehicleReadiness CurrentNextStep()
        {
            if(cadContextProblem!=null||readiness==null||stage=="Settings"||stage=="Materials"||stage=="Verify"||stage=="Delivery"||stage=="Log")return null;
            if(stage=="Frame"&&frame!=null)return frame.NextFrameStep(readiness,session.Project);
            if(stage=="Components"&&companionHandoff.Step!=null)return companionHandoff.Step;
            return readiness;
        }
        private void UpdateNextStep()
        {
            var state=CurrentNextStep();
            var alreadyThere=stage=="Joints"&&state?.Stage=="Joints"&&(!state.OpenSuspensionSetup||
                components?.ShowingSuspensionSetup==true&&components.SelectedSuspensionSetupOwnerId==state.ComponentId);
            nextStep.ShowState(alreadyThere?null:state,stage=="Frame"?frame?.PreviewStatus:null,IsBusy);
        }
        private void FollowNextStep()
        {
            var state=CurrentNextStep();
            if(state==null)return;
            try
            {
                if(state.Stage=="Materials")
                {
                    if(state.OpenPhysicalProperties)
                    {
                        if(Navigate("Materials"))materials.FocusPhysicalProperties(state.ComponentId);
                    }
                    else OpenMaterials(null,true);
                    return;
                }
                if(ReferenceEquals(state,companionHandoff.Step)&&companionHandoff.Follow!=null)
                {
                    if(!IsBusy)companionHandoff.Follow();
                    return;
                }
                var companionTools=ReferenceEquals(state,companionHandoff.Step);
                if(stage!=state.Stage||activeEditor==null)
                {
                    if(!Navigate(state.Stage))return;
                }
                else if(!ResolveChanges())return;
                if(state.Stage=="Driveline")
                {
                    var current=CurrentNextStep();
                    if(current?.Stage=="Driveline")components.FocusDrivelineItem(current.DrivelineTargetKind,current.DrivelineTargetId);
                    return;
                }
                if(state.Stage=="Project"&&session.Project!=null)
                {
                    if(activeEditor!=components)OpenProjectTools();
                    components.ShowSetupAction(companionTools);
                }
                if(state.OpenAppearances)components.ShowAppearanceAssignments();
                else if(state.OpenSuspensionSetup)components.SelectSuspensionSetup(state.ComponentId);
                else if(state.Stage=="Components"&&!string.IsNullOrEmpty(state.ComponentId))components.FocusComponent(state.ComponentId);
                if(state.Stage=="Frame")frame?.OpenNextFrameAction();
            }
            catch(Exception error) {task.Text=error.Message;MessageBox.Show(this,error.Message,"beamng.cad",MessageBoxButtons.OK,MessageBoxIcon.Information);}
        }
        private ModelDoc2 ActiveAssembly()
        {
            var model=app.ActiveDoc as ModelDoc2;
            if(model==null)throw new InvalidOperationException("Open and save your top-level assembly first.");
            new FrameSelection(app,model).ValidateDocument();return model;
        }
        private bool ResumeActive()
        {
            if(!ResolveChanges())return false;
            var model=ActiveAssembly();
            var opened=SavedProjectOpening.Resume(model.GetPathName(),preferences.SettingsPath);
            SelectOpenedProject(opened,model);
            return true;
        }
        private void NewProject()
        {
            if(!ResolveChanges())return;
            var model=ActiveAssembly();
            var creation=FreshProjectCreation.Review(model.GetPathName());
            using(var mode=new HandbookForm {Text="New CAD project — authoring method",Width=480,Height=210,StartPosition=FormStartPosition.CenterParent})
            {
                var native=new RadioButton {Text="Native CAD mates and hardpoints (recommended)",Checked=true,Dock=DockStyle.Top,Height=35};
                var reviewed=new RadioButton {Text="Reviewed template JSON mounting definition",Dock=DockStyle.Top,Height=35};
                var next=RegisteredButton.ChooseProjectLocation();
                next.Dock=DockStyle.Bottom;
                next.Height=32;
                mode.Controls.Add(reviewed);mode.Controls.Add(native);mode.Controls.Add(next);mode.AcceptButton=next;
                if(mode.ShowDialog(this)!=DialogResult.OK)return;
                using(var picker=new SaveFileDialog {Filter="Vehicle project|*.beamng-project.json",FileName=Path.GetFileNameWithoutExtension(model.GetPathName())+"-new.beamng-project.json",InitialDirectory=Path.GetDirectoryName(model.GetPathName())})
                {
                    if(picker.ShowDialog(this)!=DialogResult.OK)return;
                    new FrameSelection(app,model).ValidateDocument();
                    var receipt=creation.Create(picker.FileName,native.Checked?"authored":"legacy",System.Threading.CancellationToken.None);
                    SelectProject(VehicleProject.Load(receipt.ProjectPath),model);
                    creationLog=new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(receipt);
                    Navigate("Project");
                }
            }
        }
        private void OpenProject()
        {
            if(!ResolveChanges())return;
            using(var picker=new OpenFileDialog {Filter="Vehicle project|*.beamng-project.json;*.json"})
            {
                if(picker.ShowDialog(this)!=DialogResult.OK)return;
                var opened=SavedProjectOpening.Open(picker.FileName);var model=app.ActiveDoc as ModelDoc2;
                if(model!=null&&!ComponentAssignments.SameDocument(model.GetPathName(),opened.SourceDocument))model=null;
                SelectOpenedProject(opened,model);Navigate("Overview");
            }
        }
        private void SelectOpenedProject(SavedProjectOpening opened,ModelDoc2 model)
        {
            SelectProject(opened.Project,model);
            creationLog=new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(opened);
        }
        private void SelectProject(VehicleProject project,ModelDoc2 model)
        {
            if(IsBusy)throw new InvalidOperationException("Wait for the running task to finish.");
            creationLog="";
            components?.Close();frame?.Close();delivery?.Close();components=null;frame=null;delivery=null;activeEditor=null;
            ClearMaterials();
            var settings=preferences.Reload();settings.SelectProject(project);settings.LastBuildReceipt=project.LastBuildReceipt;settings.Save();session.Select(project,model);
        }
        private void UpdateHeader()
        {
            var project=session.Project;
            var previousConfiguration=session.Configuration;
            var problem=project==null?null:session.ContextProblem(app);
            cadContextProblem=problem;
            var configuration=session.Configuration??"configuration unavailable";
            var context=project==null?"beamng.cad — choose a vehicle project":session.Edition+"\r\n"+stage+" | "+Path.GetFileName(project.FilePath)+"\r\n"+
                Path.GetFileName(project.SourceDocument)+" | "+configuration+"\r\nPackage: "+session.PackageLabel+"\r\n"+(problem??"CAD context current");
            var compact=stage=="Joints"&&project!=null;
            header.Text=compact?session.Edition+"\r\nJoints | "+configuration+(problem==null?"":"\r\n"+problem):context;
            var tooltip=compact?context:"";
            if(headerInfo.GetToolTip(header)!=tooltip)headerInfo.SetToolTip(header,tooltip);
            openCurrent.Visible = session.SourceChoice != null && session.LinkedCopy != null &&
                !ComponentAssignments.SameDocument(project.FilePath,session.LinkedCopy.SourceProject) &&
                !ComponentAssignments.SameDocument(project.FilePath,session.SourceChoice.Project);
            openCurrent.Enabled = !IsBusy;
            FitHeader();
            if(session.Configuration!=previousConfiguration)RefreshReadiness();
        }
        private void FitHeader()=>header.MaximumSize=new Size(Math.Max(180,ClientSize.Width-12),0);
        private void FitTaskMessage()=>task.MaximumSize=new Size(Math.Max(1,ClientSize.Width-footer.Padding.Horizontal-task.Margin.Horizontal),0);
        private void UpdateTaskFooter()
        {
            var busy=IsBusy;
            navigation.Enabled=!busy;
            var framePercent=activeEditor==frame?frame?.TaskPercent:null;
            progress.Style=framePercent.HasValue?ProgressBarStyle.Continuous:ProgressBarStyle.Marquee;
            if(framePercent.HasValue)progress.Value=framePercent.Value;
            progress.Visible=busy;
            var canStop=(components?.CanStopTask??false)||(frame?.IsBusy??false)||(materialTask!=null&&!materialPickerOpen);
            stop.Visible=canStop;
            var taskLog="";
            if (busy) linkRefusal = null;
            if(activeEditor!=null&&activeEditor==components)
            {
                var message=components.TaskMessage;
                task.Text=linkRefusal ?? (stage=="Joints"&&message.StartsWith("Project package:",StringComparison.Ordinal)?"":message);
                taskLog=components.TaskLog;
            }
            else if(activeEditor!=null&&activeEditor==frame){task.Text=linkRefusal??frame.TaskMessage;taskLog=frame.TaskLog;}
            else if(activeEditor!=null&&activeEditor==delivery){task.Text=linkRefusal??delivery.TaskMessage;taskLog=delivery.TaskLog;}
            else if(stage=="Materials"){task.Text=linkRefusal??materialTaskMessage;taskLog=materialTaskLog;}
            if((stage=="Project" || stage=="Overview") && creationLog.Length>0) taskLog=creationLog+System.Environment.NewLine+taskLog;
            var hasDetails=!string.IsNullOrWhiteSpace(taskLog);
            if(details.Text!=taskLog)details.Text=taskLog;
            if(!hasDetails)details.Visible=false;
            logs.Visible=hasDetails;
            taskActions.Visible=canStop||hasDetails;
            if(components!=null)components.HideDockedTaskControls();
            if(frame!=null)frame.HideDockedTaskControls();
        }
        private void UpdateTask()
        {
            UpdateTaskFooter();
            if(IsBusy)resumeAfterTask=true;
            else if(resumeAfterTask){resumeAfterTask=false;session.Refresh();}
            UpdateHeader();
            UpdateMaterialsContext();
            UpdateNextStep();
        }
        internal bool PrepareToClose()
        {
            if(materialPickerOpen || (components?.IsBusy==true&&!components.CanStopTask))
            {
                task.Text="Close the material picker before closing the add-in.";
                return false;
            }
            if(IsBusy){StopTask();task.Text="Stopping. Wait for cleanup before closing the add-in.";return false;}
            return ResolveChanges();
        }
        internal void StopTask(){components?.StopTask();frame?.StopTask();if(!materialPickerOpen)materialTask?.Cancel();}
        // Docking sends resize notifications synchronously. Update CAD context
        // on the normal refresh path, outside that window message.
        protected override void OnResize(EventArgs e){base.OnResize(e);if(header!=null)FitHeader();if(footer!=null)FitTaskMessage();}
        protected override void Dispose(bool disposing)
        {
            if(disposing){disposingWorkspace=true;timer.Dispose();headerInfo.Dispose();components?.Dispose();frame?.Dispose();delivery?.Dispose();settingsPanel?.Dispose();ClearMaterials();}
            base.Dispose(disposing);
        }
    }
}
