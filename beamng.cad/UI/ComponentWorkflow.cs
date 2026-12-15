using static BeamNG.Cad.Preparation.VehicleCadIntake;
using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Diagnostics;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;
using Environment=System.Environment;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow : HandbookForm
    {
        private const string RetiredFrontShaftRole = "front_propshaft";
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly FrameSelection selection;
        private readonly SketchPointTools sketchPointTools;
        private VehicleProject project;
        private ExporterSettings settings;
        private readonly ComponentAssignmentList components=new ComponentAssignmentList();
        private readonly TextBox componentSearch=new TextBox {Name="ComponentSearch",Dock=DockStyle.Fill};
        private readonly Label componentCount=new Label {Name="ComponentCount",AutoSize=true};
        private readonly TextBox activeProject=new TextBox {Name="ActiveProjectPath",Dock=DockStyle.Top,ReadOnly=true};
        private readonly ListBox anchors=new ListBox {Name="MountAnchors",Dock=DockStyle.Fill,DisplayMember="Label",SelectionMode=SelectionMode.MultiExtended};
        private readonly Button editMountPoint=new Button {Name="EditMountPoint",Text="Edit…",AutoSize=true,Enabled=false};
        private readonly RegisteredButton removeMountPoints;
        private readonly MountOwnerPanel mountOwner=new MountOwnerPanel();
        private readonly ListBox connections=new ListBox {Name="MountConnections",Dock=DockStyle.Fill,DisplayMember="Label"};
        private readonly ComboBox template=new ComboBox {DropDownStyle=ComboBoxStyle.DropDownList,Width=130};
        private readonly MvpCatalog mvpCatalog=MvpCatalog.Load();
        private readonly ReferenceSkeleton referenceSkeleton=new ReferenceSkeleton();
        private JointWorkspacePanel jointsPanel;
        private readonly TemplateImportPanel templateImport=new TemplateImportPanel();
        private readonly AssignmentInspectionPanel assignmentInspection=new AssignmentInspectionPanel();
        private readonly FrameAssignmentPanel frameAssignment=new FrameAssignmentPanel();
        private readonly CompanionAssemblyPanel companionPanel=new CompanionAssemblyPanel();
        private readonly RegisteredButton assignSelection;
        private readonly RegisteredButton addToGroup;
        private readonly RegisteredButton removeSelectedBodies;
        private readonly RegisteredButton clearBodies;
        private readonly RegisteredButton assignComponents;
        private readonly RegisteredButton newCadGroup;
        private readonly Label sourceAssignmentHint=new Label {AutoSize=true,MaximumSize=new System.Drawing.Size(390,0),
            Text="Add groups and restore bodies in the source project. Remove selected hides bodies here and excludes them from the mod."};
        private bool workingCopyCad;
        private FrameAssignment savedFrame;
        private string savedFrameRevision;
        internal SavedFrameReceipt LastSavedFrame { get; private set; }
        private string savedFrameError;
        private string[] otherFrameConfigurations=Array.Empty<string>();
        private Action continueTemplate;
        private readonly ComboBox mvpRole=new ComboBox {Name="MvpRole",DropDownStyle=ComboBoxStyle.DropDownList,Width=260,DisplayMember="Label"};
        private readonly Label frontShaftRoleHint = new Label {
            Name = "FrontShaftRoleHint", AutoSize = true, MaximumSize = new System.Drawing.Size(240, 0), Visible = false,
            Text = "Choose Driveshaft to replace the saved role."
        };
        private readonly TextBox mvpChecklist=new TextBox {Name="MvpChecklist",Multiline=true,ReadOnly=true,ScrollBars=ScrollBars.Both,Dock=DockStyle.Fill,WordWrap=false};
        private readonly Dictionary<string,ComboBox> templateChoices=new Dictionary<string,ComboBox>();
        private const string StiffPanelMethod="stiff_panel";
        private readonly ComboBox method=new ComboBox {Name="ComponentHullMethod",DropDownStyle=ComboBoxStyle.DropDownList,FormattingEnabled=true,Width=185};
        private readonly Label panelMethodHint=new Label {AutoSize=true,MaximumSize=new System.Drawing.Size(390,0)};
        private string inspectedPanelGeometry;
        private bool sheetGeometry;
        private readonly ComponentPhysicalPropertiesEditor physicalProperties;
        private readonly CheckBox flipAutoNormal=new CheckBox {Text="Reverse auto-bolt normal",AutoSize=true};
        private readonly List<Control> componentActions=new List<Control>();
        private readonly TextBox componentName=new TextBox {Name="ComponentName",Width=180,Text="Component"};
        private readonly TextBox anchorName=new TextBox {Name="AnchorName",Width=150,Text="Mount"};
        private readonly NumericUpDown spacing=Number(0,10000,0),alpha=Number(0,10000,0),wrapOffset=Number(0,1000,0);
        private readonly NumericUpDown[] offsets={Number(-10000,10000,0),Number(-10000,10000,0),Number(-10000,10000,0)};
        private readonly Label status=new Label {Name="ComponentStatus",AutoSize=true,Dock=DockStyle.Top};
        private readonly TextBox log=new TextBox {Name="ComponentLog",Multiline=true,ReadOnly=true,ScrollBars=ScrollBars.Vertical,Dock=DockStyle.Fill};
        private readonly Label verificationState=new Label {Name="PackageVerificationStatus",AutoSize=true};
        private readonly ProgressBar progress=new ProgressBar {Dock=DockStyle.Bottom,Visible=false};
        private readonly Panel editor=new Panel {Dock=DockStyle.Fill};
        private readonly Button stop=new Button {Name="StopComponentTask",Text="Stop task",Dock=DockStyle.Bottom,Visible=false};
        private CancellationTokenSource cancel;
        private bool closing;
        private bool refreshingComponents;
        private string batchDetail="";
        private string lastSearch="";
        private string lastNewGroupRoleId="";
        private ComponentDefinition Selected=>components.SelectedItem as ComponentDefinition;

        private sealed class AnchorItem {public string Id;public string Label {get;set;}}

        public ComponentWorkflow(ISldWorks app,ModelDoc2 model):this(app,model,new ExporterSettings(null)){}
        internal ComponentWorkflow(ISldWorks app,ModelDoc2 model,ExporterSettings preferences)
            :this(app,model,preferences,false){}
        internal ComponentWorkflow(ISldWorks app,ModelDoc2 model,ExporterSettings preferences,bool useProjectMaterials)
        {
            assignSelection=RegisteredButton.SetToSelected(this);
            addToGroup=RegisteredButton.AddToComponent(this);
            removeSelectedBodies=RegisteredButton.RemoveSelected(this);
            clearBodies=RegisteredButton.ClearBodies(this);
            assignComponents=RegisteredButton.AssignWholeComponents(this);
            newCadGroup=RegisteredButton.NewComponent(this);
            this.app=app;this.model=model;selection=new FrameSelection(app,model,true);selection.ValidateDocument();
            sketchPointTools=new SketchPointTools(app,model,this);
            settings=preferences;project=OpenSelectedProject();
            Text="beamng.cad - Components and mounts";Width=1050;Height=900;MinimumSize=new System.Drawing.Size(850,650);ShowInTaskbar=false;
            template.Items.AddRange(new object[]{"auto","bulk","panel"});template.SelectedIndex=0;
            method.Items.AddRange(new object[]{"auto","alpha_wrap","convex","rigid"});method.SelectedIndex=0;
            method.Format+=(s,e)=>{e.Value=(e.ListItem as string) switch {
                "auto"=>"Automatic","alpha_wrap"=>"Alpha wrap","convex"=>"Convex hull","rigid"=>"Rigid mass",
                "oriented_box"=>"Oriented box",StiffPanelMethod=>"Stiff detachable panel",_=>e.ListItem };};
            RefreshRoles(null);
            var tabs=new TabControl {Name="WorkflowPages",Dock=DockStyle.Fill};
            var referencePage=new TabPage("Joints & mounts");
            var partPage=new TabPage("Components");var mountPage=new TabPage("Mounting points");var connectionPage=new TabPage("Connections");
            var weldPage=new TabPage("Welds") {Name="WeldsPage"};
            var mvpPage=CreateVehicleSetup(tabs,referencePage);
            tabs.TabPages.AddRange(new[]{mvpPage,partPage,referencePage});
            var partLayout=new TableLayoutPanel {Dock=DockStyle.Fill,ColumnCount=2,RowCount=1};
            partLayout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,34));partLayout.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,66));
            var details=new TabControl {Name="ComponentDetails",Dock=DockStyle.Fill};
            var groupColumn=new TableLayoutPanel {Dock=DockStyle.Fill,ColumnCount=1,RowCount=3};
            groupColumn.RowStyles.Add(new RowStyle(SizeType.AutoSize));groupColumn.RowStyles.Add(new RowStyle(SizeType.AutoSize));groupColumn.RowStyles.Add(new RowStyle(SizeType.Percent,100));
            var search=new TableLayoutPanel {Dock=DockStyle.Top,AutoSize=true,ColumnCount=1,Padding=new Padding(3)};
            search.Controls.Add(new Label {AutoSize=true,Text="Find component (name or role)"});search.Controls.Add(componentSearch);search.Controls.Add(componentCount);
            groupColumn.Controls.Add(assignmentInspection,0,0);groupColumn.Controls.Add(search,0,1);groupColumn.Controls.Add(components,0,2);
            partLayout.Controls.Add(groupColumn,0,0);partLayout.Controls.Add(details,1,0);partPage.Controls.Add(partLayout);

            assignmentInspection.ShowRequested+=()=>Run(ShowAssignedGeometry);
            components.DoubleClick+=(s,e)=>assignmentInspection.ShowCurrent();
            var assignment=DetailPage(details,"CAD assignment");
            var partButtons=Section(assignment,"Assign a physical group","Select a component row and pick bodies in SolidWorks. Use Set to selected to replace its CAD, Add to component to append, or Remove selected to subtract. Clear bodies empties the CAD assignment and keeps the component.");
            partButtons.Controls.Add(RegisteredButton.OpenMovingMembers(this));
            partButtons.Controls.Add(openSuspensionSetup);
            openSuspensionSetup.Click+=(s,e)=>OpenSelectedSuspensionSetup();
            Labeled(partButtons,"Role",mvpRole);
            partButtons.Controls.Add(frontShaftRoleHint);
            Labeled(partButtons,"Name",componentName);
            ReferenceLink(partButtons,()=>{referenceSkeleton.SelectRole(RoleFor(Selected));jointsPanel.ShowHardpoints();tabs.SelectedTab=referencePage;});
            partButtons.Controls.Add(sourceAssignmentHint);
            partButtons.Controls.Add(newCadGroup);
            partButtons.Controls.Add(RegisteredButton.BrakeComponentSettings(this));
            partButtons.Controls.Add(RegisteredButton.SetCaliperContactFaces(this));
            partButtons.Controls.Add(RegisteredButton.RemeasureCaliperFaces(this));
            partButtons.Controls.Add(assignSelection);partButtons.Controls.Add(addToGroup);partButtons.Controls.Add(assignComponents);
            partButtons.Controls.Add(removeSelectedBodies);partButtons.Controls.Add(clearBodies);
            partButtons.Controls.Add(frameAssignment);
            frameAssignment.DefineRequested+=()=>Run(OpenFrameDefinition);frameAssignment.UseSavedRequested+=()=>Run(AddFrame);
            var ownership=Section(assignment,"Selected group","Faces select their owning body. For the frame, save the frame selection in the frame workflow before using Use saved frame.");

            if(useProjectMaterials)AddReviewMaterialsButton(ownership);
            ownership.Controls.Add(RegisteredButton.RemoveComponent(this));
            var narrowInspection=new Panel {AutoSize=true,Dock=DockStyle.Top,Visible=false};
            assignment.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            assignment.Controls.Add(narrowInspection,0,assignment.RowCount++);
            partLayout.Resize+=(s,e)=>
            {
                var narrow=partLayout.ClientSize.Width<760;
                var browserHeight=Math.Min(320,partLayout.ClientSize.Height*2/5);
                ResponsiveLayout.Split(partLayout,groupColumn,details,narrow,browserHeight);
                if(narrow)
                {
                    if(assignmentInspection.Parent!=narrowInspection)narrowInspection.Controls.Add(assignmentInspection);
                }
                else if(assignmentInspection.Parent!=groupColumn)groupColumn.Controls.Add(assignmentInspection,0,0);
                narrowInspection.Visible=narrow;
            };
            var appearance=Section(DetailPage(details,"Appearance"),"Assign the visible mesh","Generation uses the physical CAD by default. A separate appearance assignment overrides its visible mesh. Pending means the saved appearance still needs packaging; it does not change physical mass or ownership.");
            appearance.Controls.Add(RegisteredButton.SaveVisualAssignment(this));
            appearance.Controls.Add(RegisteredButton.PackageSavedAppearances(this));
            appearance.Controls.Add(RegisteredButton.AlignAppearance(this));
            continueTemplate=()=>
            {
                tabs.SelectedTab=partPage;
                details.SelectedTab=details.TabPages.Cast<TabPage>().Single(p=>p.Text=="Appearance");
                if(Selected==null||Selected.Template=="calibrated_frame")
                    components.SelectedItem=project.Components.FirstOrDefault(c=>c.MvpRole=="engine")??project.Components.FirstOrDefault();
                status.Text="Select a group and its CAD bodies, then Save visual assignment. Package saved appearances applies those saved selections to the imported physics.";
            };
            templateImport.ContinueRequested+=()=>continueTemplate();
            var properties=DetailPage(details,useProjectMaterials?"Property refit":"Physical properties");
            if(!useProjectMaterials)
            {
                AddComponentMaterialControls(properties);
                physicalProperties=new ComponentPhysicalPropertiesEditor();
                properties.RowStyles.Add(new RowStyle(SizeType.AutoSize));
                properties.Controls.Add(physicalProperties,0,properties.RowCount++);
                var actions=Flow();
                Button(actions,"Accept visual only with excluded mass",()=>Run(AcknowledgeVisualMass));
                componentActions.AddRange(actions.Controls.OfType<Button>());
                properties.RowStyles.Add(new RowStyle(SizeType.AutoSize));
                properties.Controls.Add(actions,0,properties.RowCount++);
            }
            var refit=Section(properties,"Refit an existing physical graph","Use this only to apply new CAD mass, centre and inertia to an existing package. Node positions and mounts stay fixed. A frame needs the separate frame calibration workflow.");
            Button(refit,"Recalibrate properties from selection",()=>Run(RecalibrateProperties));
            var hull=DetailPage(details,"Hull preview");
            AttachHullViewport((TabPage)hull.Parent,hull);
            var hullButtons=Section(hull,"Representation and density","Start with Auto and zero-valued density settings. Preview one group to inspect its collision representation. Suspension physics uses the reviewed parametric template when building a complete vehicle.");
            hullButtons.Controls.Add(RegisteredButton.GenerateComponentPreview(this));
            Labeled(hullButtons,"Representation",template);Labeled(hullButtons,"Geometry method",method);
            hullButtons.Controls.Add(panelMethodHint);
            Labeled(hullButtons,"Spacing mm (0 auto)",spacing);Labeled(hullButtons,"Alpha mm (0 auto)",alpha);Labeled(hullButtons,"Wrap offset mm",wrapOffset);
            hullButtons.Controls.Add(RegisteredButton.EstimateFromCad(this));
            foreach(var panel in new[]{ownership,appearance,refit,hullButtons})
                componentActions.AddRange(panel.Controls.OfType<Button>());
            var mountButtons=Flow();mountButtons.Controls.Add(mountOwner);mountButtons.SetFlowBreak(mountOwner,true);
            mountOwner.OwnerChanged+=SelectMountOwner;
            mountButtons.Controls.Add(RegisteredButton.CaptureMountPoints(this));
            editMountPoint.Click+=(s,e)=>Run(EditMountPoint);
            mountButtons.Controls.Add(editMountPoint);
            Button(mountButtons,"Refresh",()=>Run(()=>{ResolveAnchors();Save();RefreshLists();return Task.CompletedTask;}));
            removeMountPoints=RegisteredButton.RemoveMountPoints(this);
            removeMountPoints.Enabled=false;
            mountButtons.Controls.Add(removeMountPoints);
            LayoutAttachmentList(mountPage,mountButtons,anchors,"Captured CAD locations for the selected group");
            mountPage.SizeChanged+=(s,e)=>mountOwner.FitWidth(mountPage.ClientSize.Width);
            var connectionButtons=Flow();
            Button(connectionButtons,"Add…",()=>OpenFastenerEditor(false));
            Button(connectionButtons,"Edit…",()=>OpenFastenerEditor(true));
            var autoConnect=new Button {Name="AutoConnectFasteners",Text="Auto-connect…",AutoSize=true};
            autoConnect.Click+=(s,e)=>Run(AutoConnect);
            connectionButtons.Controls.Add(autoConnect);
            connectionButtons.Controls.Add(flipAutoNormal);
            componentActions.Add(flipAutoNormal);
            connectionButtons.Controls.Add(RegisteredButton.RemoveConnection(this));
            connectionButtons.Controls.Add(RegisteredButton.OpenFrameAttachments(this));
            connectionButtons.Controls.Add(RegisteredButton.VerifyPackage(this));
            // Leave room for wrapped preview feedback in the narrow task pane.
            foreach(Control command in connectionButtons.Controls)
                command.Margin=new Padding(3,1,3,1);
            LayoutAttachmentList(connectionPage,connectionButtons,connections,"Saved connections",savedFastenerPreviewStatus);
            connections.FormattingEnabled=true;
            connections.Format+=(s,e)=>{
                if(e.ListItem is MountConnection connection)
                {
                    var child=project.Anchors.FirstOrDefault(a=>a.Id==connection.AnchorB)?.ComponentId;
                    var group=project.Components.FirstOrDefault(c=>c.Id==child);
                    var type=connection.Template=="fixed"?"non-breaking":"breakable";
                    e.Value=connection.Name+" | "+type+(group?.FrameAttachment!=null?" | inactive (frame attached)":"");
                }
            };
            jointsPanel=new JointWorkspacePanel(referenceSkeleton,mountPage,connectionPage,weldPage);referencePage.Controls.Add(jointsPanel);
            InitializeWeldEditor(weldPage);
            jointsPanel.AddSuspensionSetup(CreateSuspensionSetup(),ResolveSuspensionDraft,ResetRackSketchTools);
            InitializeSavedAttachmentPreview(mountPage,connectionPage,tabs,referencePage);
            jointsPanel.SketchViewRequested+=enabled=>RunSketchPointTool(()=>sketchPointTools.ShowPoints(enabled));
            jointsPanel.SketchFilterRequested+=enabled=>RunSketchPointTool(()=>sketchPointTools.FilterSelection(enabled));
            jointsPanel.SketchLineEndpointsRequested+=enabled=>RunSketchPointTool(()=>sketchPointTools.SetIncludeLineEndpoints(enabled));
            sketchPointTools.Changed+=()=>{
                if(!jointsPanel.IsDisposed)jointsPanel.SetSketchTools(sketchPointTools.Showing,sketchPointTools.Filtering,sketchPointTools.IncludeLineEndpoints);
                RefreshRackSketchTools();
                FastenerViewportChanged();
            };
            sketchPointTools.Failed+=ReportSketchPointFailure;
            VisibleChanged+=(s,e)=>{if(!Visible&&fastenerEditor==null)sketchPointTools.Reset();};
            tabs.Deselecting+=(s,e)=>{
                if(e.TabPage==referencePage&&jointsPanel.ShowingSuspensionSetup&&!ResolveSuspensionDraft())e.Cancel=true;
            };
            tabs.Selected+=(s,e)=>{
                UpdateDraftFooterVisibility(e.TabPage.Text);
                if(e.TabPage!=referencePage&&fastenerEditor==null)sketchPointTools.Reset();
            };
            flipAutoNormal.VisibleChanged+=(s,e)=>UpdateDraftFooterVisibility(tabs.SelectedTab?.Text);
            Disposed+=(s,e)=>{fastenerEditor?.Dispose();sketchPointTools.Dispose();};
            Disposed+=(s,e)=>attachmentChecklist?.Dispose();
            jointsPanel.ModeChanged+=value=>Run(()=>{project.JointWorkspace.Mode=value;Save();RefreshLists();return Task.CompletedTask;});
            jointsPanel.TemplateHardpointsRequested+=()=>Run(()=>
            {
                using(var dialog=new OpenFileDialog {Filter="Vehicle template definition (*.json)|*.json",Title="Choose the reviewed template and mounting definition"})
                {
                    if(dialog.ShowDialog(this)!=DialogResult.OK)return Task.CompletedTask;
                    LoadReviewedDefinition(dialog.FileName);
                }
                Save();RefreshLists();status.Text="Template definition selected. Its mounting plan must be included in fresh frame calibration.";
                return Task.CompletedTask;
            });
            jointsPanel.ParametersRequested+=()=>Run(()=>{using(var editor=new JointParametersPanel(project.JointWorkspace.Parameters))if(editor.ShowDialog(this)==DialogResult.OK){project.JointWorkspace.Parameters=editor.Values;Save();}return Task.CompletedTask;});
            jointsPanel.ScanRequested+=()=>Run(ScanJoints);
            jointsPanel.NativeMateRequested+=()=>Run(()=>{sketchPointTools.Reset();PrepareNativeMate();return Task.CompletedTask;});
            jointsPanel.CaptureRequested+=request=>Run(()=>{CaptureJointPoint(request);return Task.CompletedTask;});
            jointsPanel.MirrorRequested += MirrorRequestedPoint;
            jointsPanel.MirrorSideRequested += MirrorRequestedSide;
            jointsPanel.RemoveMirrorRequested += RemoveRequestedMirror;
            jointsPanel.BindJointRequested += BindRequestedJoint;
            jointsPanel.ApproveRequested+=id=>Run(()=>{ApproveJoint(id);return Task.CompletedTask;});
            jointsPanel.PositioningRequested+=id=>Run(async()=>{var value=project.JointWorkspace.Joints.Single(j=>j.Id==id);foreach(var mate in project.JointWorkspace.Mates.Where(m=>value.MateIds.Contains(m.Id)))mate.PositioningOnly=value.Status!="positioning_only";await ScanJoints();});
            jointsPanel.ValidateRequested+=()=>Run(CheckJointDefinition);
            jointsPanel.OwnerSelected+=id=>{var item=project.Components.FirstOrDefault(c=>c.Id==id);if(item!=null)components.SelectedItem=item;};
            jointsPanel.HighlightRequested+=id=>Run(()=>{HighlightJoint(id);return Task.CompletedTask;});
            InitializeDriveline(tabs);
            var buildPage=new TabPage("Build");var buildStack=Sections();buildPage.AutoScroll=true;buildPage.Controls.Add(buildStack);tabs.TabPages.Add(buildPage);
            var refresh=Section(buildStack,"1. Export current CAD","For the first real-data pass, refresh the tagged groups and inspect the checklist. Fix missing roles, duplicate ownership and material inputs before building.");
            refresh.Controls.Add(RegisteredButton.RefreshTaggedCad(this));
            var generation=Section(buildStack,"2. Generate a fresh package","Load reviewed real hardpoints, then prepare, calibrate and package the frame with that mounting plan. This step refreshes physical CAD and builds the full vehicle.");
            Button(generation,"Regenerate physics / package",()=>Run(Build));
            generation.Controls.Add(RegisteredButton.BuildFinalDriveVariantFromCapture(this));
            Button(generation,"Vehicle test jobs",()=>new VehicleTestJobsForm(settings).Show());
            generation.Controls.Add(RegisteredButton.PublishVehicleCapture(this));
            generation.Controls.Add(RegisteredButton.PackageSavedAppearances(this));
            generation.Controls.Add(vehicleCalibrationState);
            generation.Controls.Add(RegisteredButton.ChooseVehicleCalibration(this));
            generation.Controls.Add(RegisteredButton.ClearCalibration(this));
            var verifyPage=new TabPage("Verify") {AutoScroll=true};var verifyStack=Sections();verifyPage.Controls.Add(verifyStack);tabs.TabPages.Add(verifyPage);
            var verification=Section(verifyStack,"Review the generated package","Check archive spawn to confirm the completed ZIP loads in BeamNG. Verify scenarios runs the full suite for vehicle behavior and records separate evidence.");
            verification.Controls.Add(verificationState);
            verification.Controls.Add(RegisteredButton.CheckArchiveSpawn(this));
            verification.Controls.Add(RegisteredButton.VerifyScenarios(this));
            Button(verification,"Manage project mod",()=>Run(()=>{if(NavigationRequested!=null)NavigationRequested("Delivery");else new ModManager(settings.Reload(),null,VehicleProject.Load(project.FilePath)) {SolidWorksApplication=app}.Show(this);return Task.CompletedTask;}));
            var logPage=new TabPage("Log");logPage.Controls.Add(log);tabs.TabPages.Add(logPage);
            editor.Controls.Add(tabs);Controls.Add(editor);Controls.Add(progress);Controls.Add(status);Controls.Add(activeProject);
            status.Padding=new Padding(8);SizeChanged+=(s,e)=>status.MaximumSize=new System.Drawing.Size(Math.Max(200,ClientSize.Width-16),0);
            stop.Click+=(s,e)=>StopTask();Controls.Add(stop);
            components.SelectedIndexChanged+=(s,e)=>ComponentSelectionChanged();
            anchors.SelectedIndexChanged+=(s,e)=>RefreshMountAnchorSelection();
            componentSearch.TextChanged+=(s,e)=>{if(!refreshingComponents){if(ResolveDraft())RefreshComponentList();else {refreshingComponents=true;componentSearch.Text=lastSearch;refreshingComponents=false;}}lastSearch=componentSearch.Text;};
            componentSearch.KeyDown+=(s,e)=>{if(e.KeyCode==Keys.Escape){componentSearch.Clear();e.SuppressKeyPress=true;}};
            KeyPreview=true;KeyDown+=(s,e)=>{if(e.Control&&e.KeyCode==Keys.F){tabs.SelectedTab=partPage;componentSearch.Focus();componentSearch.SelectAll();e.SuppressKeyPress=true;}};
            mvpRole.SelectedIndexChanged += (s,e) => {
                frontShaftRoleHint.Visible = Selected?.MvpRole == RetiredFrontShaftRole && mvpRole.SelectedItem == null;
                UpdateFrameActions();
            };
            template.SelectionChangeCommitted+=(s,e)=>UpdatePanelMethod(Selected);
            mvpRole.SelectionChangeCommitted+=(s,e)=>UpdatePanelMethod(Selected);
            method.SelectedIndexChanged+=(s,e)=>UpdatePanelMethodHint();
            connections.SelectedIndexChanged+=(s,e)=>RefreshSavedAttachmentPreview();
            FormClosing+=(s,e)=>{
                if(cancel!=null){e.Cancel=true;closing=!pickingComponentMaterial;StopTask();}
                else if(!ResolveDraft())e.Cancel=true;
            };
            Activated+=(s,e)=>{if(cancel==null){RefreshFrameDefinition();RefreshCompanion();}};
            RefreshFrameDefinition();RefreshLists();InitializeDrafts();ShowStage("Project");status.Text="Project package: "+project.Identity.Namespace+".zip";
        }
        private static NumericUpDown Number(decimal min,decimal max,decimal value)=>new NumericUpDown {Minimum=min,Maximum=max,Value=value,DecimalPlaces=2,Width=100};
        private static decimal Clamp(NumericUpDown field,double value)=>Math.Max(field.Minimum,Math.Min(field.Maximum,(decimal)value));
        private static FlowLayoutPanel Flow()=>new FlowLayoutPanel {AutoSize=true,Dock=DockStyle.Top,WrapContents=true};
        private static void Field(Control root,string name,Control value)
        {
            // Keep each label with its control when the window wraps to another row.
            var pair=new FlowLayoutPanel {AutoSize=true,AutoSizeMode=AutoSizeMode.GrowAndShrink,WrapContents=false,Margin=new Padding(0)};
            pair.Controls.Add(new Label {Text=name,AutoSize=true,Margin=new Padding(4,7,2,2)});pair.Controls.Add(value);root.Controls.Add(pair);
        }
        private static void Button(Control root,string name,Action action){var b=new Button {Text=name,AutoSize=true};b.Click+=(s,e)=>action();root.Controls.Add(b);}
        private static void ReferenceLink(Control root,Action action){var link=new LinkLabel {Text="Locate on reference skeleton",AutoSize=true,Margin=new Padding(3,8,3,8)};link.LinkClicked+=(s,e)=>action();root.Controls.Add(link);}
        private static TableLayoutPanel Sections(){var table=new TableLayoutPanel {Dock=DockStyle.Top,AutoSize=true,ColumnCount=1,Padding=new Padding(10)};table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent,100));return table;}
        private static TableLayoutPanel DetailPage(TabControl tabs,string title)
        {
            var page=new TabPage(title) {AutoScroll=true};var stack=Sections();page.Controls.Add(stack);tabs.TabPages.Add(page);return stack;
        }
        private static FlowLayoutPanel Section(TableLayoutPanel stack,string title,string description)
        {
            var group=new GroupBox {Text=title,AutoSize=true,Dock=DockStyle.Fill,Padding=new Padding(10),Margin=new Padding(0,0,0,12)};
            var body=Flow();body.FlowDirection=FlowDirection.TopDown;body.WrapContents=false;
            body.Controls.Add(new Label {Text=description,AutoSize=true,MaximumSize=new System.Drawing.Size(460,0),Margin=new Padding(3,4,3,12)});
            ResponsiveLayout.FlowSection(group,body);
            group.Controls.Add(body);stack.RowStyles.Add(new RowStyle(SizeType.AutoSize));stack.Controls.Add(group,0,stack.RowCount++);return body;
        }
        private static void Labeled(Control parent,string title,Control value)
        {
            var row=new FlowLayoutPanel {AutoSize=true,WrapContents=false,Margin=new Padding(0,3,0,3)};
            row.Controls.Add(new Label {Text=title,Width=150,Height=24,TextAlign=System.Drawing.ContentAlignment.MiddleLeft});row.Controls.Add(value);parent.Controls.Add(row);
        }
        private ComponentDefinition Required()=>Selected??throw new InvalidOperationException("Assign CAD geometry first, then select its entry in the Components list.");
        private FrameAssignment Assignment(ComponentDefinition c)=>new FrameAssignment {Id=c.Id,Role=c.Template,Configuration=c.Configuration,Selections=c.Selections,Hull=c.Hull};
        private Task ShowAssignedGeometry()
        {
            var component = Required();
            selection.ValidateDocument();
            var receipt = ComponentAssignmentApi.Show(app, project.FilePath, ModPackage.Hash(project.FilePath), selection.Document,
                selection.Configuration, component.Id, assignmentInspection.Appearance ? "appearance" : "physical",
                assignmentInspection.Zoom, cancel.Token);
            status.Text = "Highlighted " + component.Name + " (" + receipt.Role + " CAD, " + receipt.BodyIds.Length + " bodies).";
            log.AppendText(status.Text + Environment.NewLine + string.Join(Environment.NewLine, receipt.SelectionNames) + Environment.NewLine
                + new JavaScriptSerializer().Serialize(receipt) + Environment.NewLine);
            return Task.CompletedTask;
        }
        private string NewFolder(string prefix)=>NewOutputPath(settings,prefix);

        private void Save()
        {
            PersistProject();
            ProjectChanged?.Invoke();
        }
        private void PersistProject()
        {
            // Preserve packaging/profile changes made by a modeless manager.
            var latest=VehicleProject.Load(project.FilePath);project.LastBuildReceipt=latest.LastBuildReceipt;project.FrameBuildReceipt=latest.FrameBuildReceipt;project.Save();
        }
        private void RefreshLists()
        {
            if (shaftEdit != null && !MeasurementMatchesProject()) ResetShaftMeasurement();
            drivelinePanel.Configure(project);
            RefreshVehicleCalibration();
            activeProject.Text=project.Components.Count+" groups | Project: "+project.FilePath;
            Text="beamng.cad - "+Path.GetFileName(project.SourceDocument)+" - Components and mounts";
            ComponentAssignments.UpdateStatus(project);
            mountOwner.SetComponents(project.Components,Selected?.Id);
            RefreshComponentList();
            var selectedConnection=(connections.SelectedItem as MountConnection)?.Id;
            var connectionTop=connections.TopIndex;
            refreshingFastenerList=true;
            try
            {
                connections.DataSource=null;connections.DisplayMember="Label";connections.DataSource=project.Connections.ToList();
                connections.SelectedItem=project.Connections.FirstOrDefault(c=>c.Id==selectedConnection)??project.Connections.FirstOrDefault();
                if(connections.Items.Count>0)connections.TopIndex=Math.Max(0,Math.Min(connectionTop,connections.Items.Count-1));
            }
            finally {refreshingFastenerList=false;}
            RefreshSavedAttachmentPreview();
            mvpChecklist.Text=mvpCatalog.Checklist(project);
            templateImport.SetState(project.Components.Count,project.PhysicsTemplateReceipt);
            referenceSkeleton.Configure(mvpCatalog,project);
            jointsPanel?.Configure(mvpCatalog,project);
            RefreshSuspensionSetup();
            RefreshAttachmentChecklist();
            RefreshFastenerEditor();
            RefreshWeldEditor();
            RefreshCompanion();
        }
        private void RefreshCompanion()
        {
            copiedBodyRemovalGroups.Clear();
            workingCopyCad=false;
            try
            {
                var path=CompanionAssemblyLink.Find(project);
                workingCopyCad=path!=null;
                var receipt=path==null?null:CompanionAssemblyLink.ReadIdentity(path);
                workingCopyCad=receipt!=null&&!ComponentAssignments.SameDocument(project.FilePath,receipt.SourceProject);
                if(workingCopyCad)
                {
                    var assignmentReceipt=receipt;
                    if(ComponentAssignments.SameDocument(project.SourceDocument,receipt.PreviousAssembly))
                        assignmentReceipt=CompanionAssemblyLink.Read(Path.Combine(Path.GetDirectoryName(receipt.Assembly),"previous-working-assembly.json"));
                    if(ComponentAssignments.SameDocument(project.FilePath,assignmentReceipt.Project))
                        copiedBodyRemovalGroups.UnionWith(assignmentReceipt.Groups.Where(g=>!AssociationAssembly.KeepsReplacement(g))
                            .Where(g=>g.Scopes?.ContainsKey("cad")==true).Select(g=>g.Id));
                }
                companionPanel.SetState(path!=null,CompanionAssemblyLink.Describe(project,receipt));
            }
            catch(Exception e){companionPanel.SetState(false,"Companion link needs attention: "+e.Message);}
            UpdateFrameActions();
        }
        private void RefreshComponentList()
        {
            // Binding briefly selects null/the first row. Inspect only the final selection.
            var selected=Selected?.Id;refreshingComponents=true;
            try {components.ShowComponents(project.Components,componentSearch.Text,selected);}
            finally {refreshingComponents=false;}
            componentCount.Text=components.Items.Count+" of "+project.Components.Count+" groups"+(components.Items.Count==0?" - no matches":"");
            LoadParameters();
        }
        private Task NewTaggedGroup()
        {
            RequireSourceAssignment();
            var creation=ComponentGroupCreation.Begin(project.FilePath,ModPackage.Hash(project.FilePath),cancel.Token);
            ComponentGroupReceipt receipt;
            using(var dialog=new HandbookForm {Text="New CAD group",Width=480,Height=230,StartPosition=FormStartPosition.CenterParent})
            {
                var fields=new FlowLayoutPanel {Dock=DockStyle.Fill,FlowDirection=FlowDirection.TopDown,WrapContents=false,Padding=new Padding(12)};
                var role=new ComboBox {Name="NewGroupRole",DropDownStyle=ComboBoxStyle.DropDownList,Width=400,DisplayMember="Label"};
                role.Items.AddRange(creation.Roles.Cast<object>().ToArray());
                role.SelectedItem=role.Items.Cast<ComponentGroupRole>().FirstOrDefault(item=>item.Id==lastNewGroupRoleId)??role.Items[0];
                var name=new TextBox {Name="NewGroupName",Width=400,Text="New component"};
                fields.Controls.Add(new Label {Text="Choose this new group's role and name.",AutoSize=true});fields.Controls.Add(role);fields.Controls.Add(name);
                var add=RegisteredButton.CreateNewGroup();fields.Controls.Add(add);dialog.Controls.Add(fields);dialog.AcceptButton=add;
                if(dialog.ShowDialog(this)!=DialogResult.OK)return Task.CompletedTask;
                selection.ValidateDocument();
                receipt=creation.Create(name.Text,((ComponentGroupRole)role.SelectedItem).Id);
            }
            project=VehicleProject.Load(project.FilePath);
            var created=project.Components.Single(c=>c.Id==receipt.ComponentId);
            lastNewGroupRoleId=receipt.RequestedRoleId;
            log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
            ProjectChanged?.Invoke();
            refreshingComponents=true;
            try {componentSearch.Clear();} finally {refreshingComponents=false;}
            RefreshLists();components.SelectedItem=created;componentName.Focus();componentName.SelectAll();
            status.Text="New group saved. Pick its CAD bodies, then click Set to selected.";
            return Task.CompletedTask;
        }
        private void LoadParameters()
        {
            loadingDraft=true;
            try {
            mountOwner.SelectOwner(Selected?.Id);RefreshMountAnchors();
            UpdateFrameActions();
            assignmentInspection.PreferAppearance=!string.IsNullOrEmpty(project.PhysicsTemplateReceipt) &&
                (Selected==null || ComponentAssignments.State(project,Selected,false)!="saved");
            assignmentInspection.SetComponent(Selected);
            if(physicalProperties!=null)
            {
                LoadComponentMaterialControls(Selected);
                physicalProperties.LoadGroup(project,Selected);
            }
            openSuspensionSetup.Visible=IsSuspensionSetupOwner(Selected);
            var c=Selected;draftOwner=c;foreach(var action in componentActions)action.Enabled=c!=null;
            if (c == null)
            {
                UpdatePanelMethod(null);
                frontShaftRoleHint.Visible = false;
                return;
            }
            componentName.Text=c.Name;componentName.Modified=false;template.SelectedItem=c.Template;
            RefreshRoles(c);
            UpdatePanelMethod(c,c.Method??"auto");
            spacing.Value=Clamp(spacing,c.Spacing*1000);alpha.Value=Clamp(alpha,c.Alpha*1000);wrapOffset.Value=Clamp(wrapOffset,c.WrapOffset*1000);
            flipAutoNormal.Checked=c.AutoConnectNormalFlip;
            } finally {loadingDraft=false;draftBaseline=DraftKey();UpdateDraftState();CheckHullPreviewContext();}
        }
        private void RefreshRoles(ComponentDefinition component)
        {
            var roles = mvpCatalog.AssignableRoles(project).ToList();
            string savedRole = component?.MvpRole;
            bool hideSavedRole = savedRole == RetiredFrontShaftRole;
            var old = hideSavedRole ? null : mvpCatalog.Roles.FirstOrDefault(r => r.Id == savedRole);
            if(old!=null&&!roles.Any(r=>r.Id==old.Id))roles.Add(old);
            mvpRole.Items.Clear();mvpRole.Items.AddRange(new[]{new MvpRole {Id="",Label="Unassigned role",Representation="auto"}}.Concat(roles).Cast<object>().ToArray());
            mvpRole.SelectedItem = hideSavedRole ? null : mvpRole.Items.Cast<MvpRole>().FirstOrDefault(r => r.Id == savedRole) ?? mvpRole.Items[0];
            frontShaftRoleHint.Visible = hideSavedRole;
        }

        private void UpdatePanelMethod(ComponentDefinition component,string savedMethod=null)
        {
            var requested=savedMethod??method.SelectedItem as string??"auto";
            var role=RoleFor(component);
            bool panel=component!=null && (physicalProperties?.IsPhysical??(component.Representation!="visual_only")) && !component.FixedToFrame && !component.WeldedToFrame &&
                (role.StartsWith("panel",StringComparison.Ordinal) || ((role==""||role=="accessory") && template.SelectedItem as string=="panel"));
            var path=panel?component.GeometryDirectory:null;
            if(path!=inspectedPanelGeometry)
            {
                inspectedPanelGeometry=path;
                var meshes=string.IsNullOrEmpty(path)?null:ReadCachedMaterialGeometry(path,component.Name)?.Meshes;
                sheetGeometry=meshes?.Count>0 && meshes.All(mesh=>mesh.BodyKind=="surface");
            }
            // Keep a saved method representable while editing a project with stale exports.
            // The worker rechecks actual geometry when previewing or generating.
            bool available=panel && (sheetGeometry || (requested==StiffPanelMethod && component.Method==StiffPanelMethod));
            if(available && !method.Items.Contains(StiffPanelMethod))method.Items.Add(StiffPanelMethod);
            if(!available)method.Items.Remove(StiffPanelMethod);
            if(savedMethod=="oriented_box" && !method.Items.Contains(savedMethod))method.Items.Add(savedMethod);
            if(requested!="oriented_box")method.Items.Remove("oriented_box");
            method.SelectedItem=method.Items.Contains(requested)?requested:"auto";
            panelMethodHint.Visible=panel;
            UpdatePanelMethodHint();
        }

        private void UpdatePanelMethodHint()
        {
            var stiff=method.SelectedItem as string==StiffPanelMethod;
            panelMethodHint.Text=stiff && !sheetGeometry?"Use Estimate from CAD to verify the sheet assignment before generating.":
                stiff?"The sheet carries its own mass and collision surface. Set its removable bolts in Fasteners.":
                string.IsNullOrEmpty(inspectedPanelGeometry)?"Estimate from CAD to check whether this group contains only sheet surfaces.":
                sheetGeometry?"Choose Stiff detachable panel to keep the sheet shape when a bolted panel is pulled.":
                "Stiff detachable panel requires a group made entirely from CAD sheet surfaces.";
            spacing.Enabled=alpha.Enabled=wrapOffset.Enabled=!stiff;
        }

        // A blank picker preserves the hidden saved tag. Unassigned is an explicit choice.
        private string RoleFor(ComponentDefinition component) => (mvpRole.SelectedItem as MvpRole)?.Id ??
            (component?.MvpRole == RetiredFrontShaftRole ? RetiredFrontShaftRole : "");

        private void SaveParameters()
        {
            WriteParameters(draftOwner??Required());
            Save();RefreshLists();
        }
        private void WriteParameters(ComponentDefinition c)
        {
            if(ComponentDraftIssue is string issue)throw new InvalidOperationException(issue);
            var nextName=componentName.Text.Trim();if(nextName.Length==0)throw new InvalidOperationException("Name the component.");c.Name=nextName;
            c.MvpRole=c.Template=="calibrated_frame"?"frame":RoleFor(c);
            if(c.Template!="calibrated_frame"){c.Template=(string)template.SelectedItem??"auto";c.Method=(string)method.SelectedItem??"auto";c.Spacing=(double)spacing.Value/1000;c.Alpha=(double)alpha.Value/1000;c.WrapOffset=(double)wrapOffset.Value/1000;}
            physicalProperties?.WriteTo(c);
            c.AutoConnectNormalFlip=flipAutoNormal.Checked;
        }
        private Task AddComponent()=>AddAssignment(false);
        private Task AddAssignment(bool wholeComponents)=>AssignGeometry(wholeComponents,false);
        private Task AssignGeometry(bool wholeComponents,bool append)
        {
            RequireSourceAssignment();
            var role=RoleFor(Selected);
            if(role=="frame")throw new InvalidOperationException("Frame assignment uses the Frame workflow.");
            var edit=BeginPhysicalEdit(wholeComponents?"wholeComponents":append?"append":"replace",Selected);
            var receipt=edit.Commit();
            var changed=DisplayAssignmentEdit(receipt);
            status.Text="CAD assignment saved: "+changed.Name+" ("+receipt.BodyIds.Length+" unique bodies in group). Use Show in SolidWorks to inspect it. Refresh tagged CAD exports it when needed.";
            return Task.CompletedTask;
        }

        private PhysicalAssignmentEdit BeginPhysicalEdit(string mode,ComponentDefinition component)
        {
            selection.ValidateDocument();
            return PhysicalAssignmentEdit.Begin(app,project.FilePath,ModPackage.Hash(project.FilePath),selection.Document,
                selection.Configuration,component?.Id,mode,cancel.Token);
        }

        private ComponentDefinition DisplayAssignmentEdit(PhysicalAssignmentReceipt receipt)
        {
            InvalidateHullPreview(Selected);
            project=VehicleProject.Load(project.FilePath);
            RefreshLists();
            var changed=project.Components.Single(c=>c.Id==receipt.ComponentId);
            components.SelectedItem=changed;
            assignmentInspection.Appearance=false;
            log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
            ProjectChanged?.Invoke();
            return changed;
        }

        private Task AddFrame()
        {
            LastSavedFrame=null;
            selection.ValidateDocument();
            var receipt=SavedFrame.Assign(app,selection.Document,savedFrame?.Configuration,model.GetUpdateStamp(),
                savedFrame?.Id,savedFrameRevision,project.FilePath,project.Identity.Id,project.OpenedRevision,cancel.Token);
            LastSavedFrame=receipt;
            InvalidateHullPreview(Selected);
            project=VehicleProject.Load(project.FilePath);
            RefreshLists();
            components.SelectedItem=project.Components.Single(c=>c.Id==receipt.ComponentId);
            assignmentInspection.Appearance=false;
            log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
            RefreshFrameDefinition();status.Text="Frame CAD assignment saved in this project; it will reload after restarting SolidWorks. Fresh calibration is required before a physical package is generated.";return Task.CompletedTask;
        }
        private Task RemoveGeometry(bool clear)
        {
            var component=Required();
            if(component.Template=="calibrated_frame"||component.MvpRole=="frame")
                throw new InvalidOperationException("Edit the saved frame selection in the Frame workflow.");

            if(!clear && CompanionAssemblyLink.TrySourceBodyRemoval(project,component,out var receiptPath,out _,out _))
            {
                RemoveCopiedBodies(component,receiptPath);
                return Task.CompletedTask;
            }
            var receipt=BeginPhysicalEdit(clear?"clear":"remove",component).Commit();
            DisplayAssignmentEdit(receipt);
            var removed=receipt.PreviousBodyIds.Length-receipt.BodyIds.Length;
            status.Text=clear?"Cleared saved CAD bodies from "+component.Name+".":
                removed==0?"Select bodies assigned to "+component.Name+" to remove them.":
                "Removed "+removed+(removed==1?" body from ":" bodies from ")+component.Name+".";
            return Task.CompletedTask;
        }
        private void RequireSourceAssignment()
        {
            if(CompanionAssemblyLink.IsWorkingCopy(project))
                throw new InvalidOperationException("Add groups and assign source bodies in the source project, then update the working copy.");
        }
        private void RefreshFrameDefinition()
        {
            savedFrame=null;savedFrameRevision=null;savedFrameError=null;otherFrameConfigurations=Array.Empty<string>();
            try
            {
                var definition=PreparationFile.Read(selection.Document,false);
                savedFrame=definition.Frame(selection.Configuration);
                savedFrameRevision=definition.Revision;
                otherFrameConfigurations=definition.Assignments.Where(a=>a.Role=="frame"&&a.Configuration!=selection.Configuration).Select(a=>a.Configuration).Distinct().ToArray();
            }
            catch(Exception e){savedFrameError=e.Message;}
            UpdateFrameActions();
        }
        private void UpdateFrameActions()
        {
            var isFrame=Selected?.Template=="calibrated_frame" || (mvpRole.SelectedItem as MvpRole)?.Id=="frame";
            newCadGroup.Enabled=!workingCopyCad;sourceAssignmentHint.Visible=workingCopyCad;
            bool canAssignBodies = Selected != null && !isFrame && !workingCopyCad;
            assignSelection.Enabled = canAssignBodies;
            addToGroup.Enabled = canAssignBodies;
            assignComponents.Enabled = canAssignBodies;
            removeSelectedBodies.Enabled=!isFrame&&Selected!=null&&
                (Selected.Selections?.Count>0||copiedBodyRemovalGroups.Contains(Selected.Id));
            clearBodies.Enabled=!isFrame&&Selected!=null&&!copiedBodyRemovalGroups.Contains(Selected.Id)&&
                (Selected.Selections?.Count>0||Selected.BodyIds?.Count>0||!string.IsNullOrEmpty(Selected.GeometryDirectory));
            var component=project.Components.FirstOrDefault(c=>c.Template=="calibrated_frame");
            var state=component==null?"missing":ComponentAssignments.State(project,component,false);
            if(state=="saved"&&component.Configuration!=selection.Configuration)state="saved for configuration '"+component.Configuration+"'";
            frameAssignment.SetState(isFrame,selection.Configuration,savedFrame,state,otherFrameConfigurations,savedFrameError,!workingCopyCad);
        }
        private Task OpenFrameDefinition()
        {
            if(NavigationRequested!=null){BeginInvoke(new Action(()=>NavigationRequested("Frame")));return Task.CompletedTask;}
            var existing=System.Windows.Forms.Application.OpenForms.OfType<FrameWorkflow>().FirstOrDefault(f=>f.IsForDocument(selection.Document));
            if(existing!=null){existing.Activate();return Task.CompletedTask;}
            new FrameWorkflow(app,model).Show(this);return Task.CompletedTask;
        }
        internal ProjectRemovalReceipt LastRemoval { get; private set; }

        // Saving a draft can refilter the lists and select a different row.
        // Bind the click to the original project, group and selected owners.
        private void RunRemoval(Func<Task> action,Func<string[]> targets)
        {
            if(cancel!=null)return;
            LastRemoval=null;
            if(project?.Identity==null)
            {
                status.Text="Open a saved project before removing an item.";
                return;
            }
            var path=project.FilePath;
            var identity=project.Identity.Id;
            var vehicle=project.Identity.Namespace;
            var owner=Selected?.Id;
            var requested=targets();
            if(requested.Length==0 || string.IsNullOrEmpty(requested[0]))
            {
                status.Text="Select the saved item to remove.";
                return;
            }
            Run(()=>{
                if(project.FilePath!=path || project.Identity.Id!=identity || project.Identity.Namespace!=vehicle ||
                    Selected?.Id!=owner || !requested.SequenceEqual(targets()))
                    throw new InvalidOperationException("changed_selection: the draft changed the selection. Select the intended item and remove it again.");
                return action();
            });
        }

        private string[] ConnectionTarget() => connections.SelectedItem is MountConnection connection
            ? new[]{connection.Id,connection.AnchorA,connection.AnchorB} : Array.Empty<string>();

        private string[] MountTargets() => anchors.SelectedItems.Cast<MountAnchor>()
            .SelectMany(point=>new[]{point.Id,point.ComponentId}).ToArray();

        private Task RemoveComponent()
        {
            LastRemoval=null;
            var selected=Required();
            RemoveSaved("component",new[] {selected.Id});
            InvalidateHullPreview(selected);
            return Task.CompletedTask;
        }

        private void RemoveSaved(string kind,string[] selected)
        {
            var review=SavedProjectOpening.Open(project.FilePath,project.Identity.Id,project.OpenedRevision,
                requiredDocument:selection.Document,expectedNamespace:project.Identity.Namespace);
            LastRemoval=ProjectRemoval.Apply(review,kind,selected,cancel.Token);
            project=LastRemoval.Saved;
            RefreshLists();
            if(LastRemoval.CleanupPending.Length!=0)
                Report("Check retained files "+string.Join(", ",LastRemoval.CleanupPending));
        }

        private async Task Export(ComponentDefinition c)
        {
            await ExportSnapshot(c,project);
            if(c==Selected)UpdatePanelMethod(c);
        }

        private Task ExportSnapshot(ComponentDefinition c,VehicleProject input)=>
            ExportComponentGeometryAsync(selection,c,input,settings,cancel.Token,Report);


        private void ResolveAnchors(bool includeDormant=true)
        {
            var service=new MountAnchors(app,model);var errors=new List<string>();
            var active=project.ActiveMountAnchors();
            var points=includeDormant
                ?project.Anchors.Where(a=>!project.IsRackAxisPoint(a.Id)).Concat(active.Where(a=>project.IsRackAxisPoint(a.Id)))
                :active;
            foreach(var a in points)try{service.Update(a);}catch(Exception e){a.Status="needs_repair";errors.Add(a.Name+": "+e.Message);}
            Save();if(errors.Count>0)throw new InvalidOperationException(string.Join(Environment.NewLine,errors));
        }
        private void SelectMountOwner(ComponentDefinition component)
        {
            if(component==null)return;
            refreshingComponents=true;
            try
            {
                if(!components.Items.Contains(component))componentSearch.Clear();
                components.ShowComponents(project.Components,componentSearch.Text,component.Id);
            }
            finally {refreshingComponents=false;}
            componentCount.Text=components.Items.Count+" of "+project.Components.Count+" groups";
            LoadParameters();
        }
        private void RefreshMountAnchors()
        {
            var ownerId=Selected?.Id;
            var sameOwner=anchors.Items.Count>0&&((MountAnchor)anchors.Items[0]).ComponentId==ownerId;
            var previous=new HashSet<string>(anchors.SelectedItems.Cast<MountAnchor>().Select(a=>a.Id));
            var top=anchors.TopIndex;
            var points=project.Anchors.Where(a=>a.ComponentId==ownerId&&!project.IsRackAxisPoint(a.Id)).ToArray();
            refreshingMountAnchors=true;
            anchors.BeginUpdate();
            try
            {
                anchors.Items.Clear();
                anchors.Items.AddRange(points);
                if(sameOwner)
                {
                    for(var i=0;i<points.Length;i++)
                        if(previous.Contains(points[i].Id))anchors.SetSelected(i,true);
                    if(points.Length>0)anchors.TopIndex=Math.Max(0,Math.Min(top,points.Length-1));
                }
                else if(points.Length>0)anchors.SetSelected(0,true);
            }
            finally
            {
                anchors.EndUpdate();
                refreshingMountAnchors=false;
            }
            RefreshMountAnchorSelection();
        }
        private void RepairMountPoint()
        {
            var selected=SelectedMountPoint??throw new InvalidOperationException("Select one CAD point to repair.");
            var owner=project.Components.Single(c=>c.Id==selected.ComponentId);
            var service=new MountAnchors(app,model);
            var replacement=service.Capture(owner,anchorName.Text.Trim());
            replacement.Id=selected.Id;
            replacement.Offset=offsets.Select(v=>(double)v.Value/1000).ToArray();
            service.Update(replacement);
            PersistMountEdit(selected,replacement,false);RefreshLists();
        }
        private void SaveOffsets()
        {
            var previous=SelectedMountPoint??throw new InvalidOperationException("Select one CAD point to edit.");
            var a=previous.CopyForResolution();
            a.Name=anchorName.Text.Trim();a.Offset=offsets.Select(v=>(double)v.Value/1000).ToArray();
            new MountAnchors(app,model).Update(a);
            PersistMountEdit(previous,a,true);
            status.Text="Mount resolved in BeamNG metres: "+string.Join(", ",a.Position.Select(v=>v.ToString("F4",CultureInfo.InvariantCulture)));RefreshLists();
        }

        private void PersistMountEdit(MountAnchor previous,MountAnchor replacement,bool markConnections)
        {
            var index=project.Anchors.IndexOf(previous);
            if(index<0)throw new InvalidOperationException("The selected mount changed. Select it again.");
            var connections=project.Connections.Where(c=>markConnections&&(c.AnchorA==previous.Id||c.AnchorB==previous.Id)).ToArray();
            var edited=connections.Select(c=>c.UserEdited).ToArray();
            project.Anchors[index]=replacement;
            try
            {
                foreach(var connection in connections)connection.UserEdited=true;
                PersistProject();
            }
            catch
            {
                project.Anchors[index]=previous;
                for(var i=0;i<connections.Length;i++)connections[i].UserEdited=edited[i];
                throw;
            }
            ProjectChanged?.Invoke();
        }
        private Task WorkerRun(string action,string output,string component=null,VehicleProject input=null)
        {
            input=input??project;
            if(action=="joint-definition")
            {
                input=input.Snapshot();
                input.JointWorkspace=JointWorkspace.ForCurrentAssembly(input);
            }
            return RunWorkerAsync(action,output,component,input,project.FilePath,settings,cancel.Token,new Progress<string>(Report));
        }


        private void Report(string value)
        {
            if(IsDisposed)return;
            if(value.StartsWith("CAD_PROGRESS "))
            {
                if(cancel==null)return;
                var data=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(value.Substring(13));
                if((string)data["phase"]=="Test batch")batchDetail=Convert.ToString(data["detail"]);
                status.Text=(string)data["phase"]+(batchDetail.Length==0?"":" | "+batchDetail);
                if(data.ContainsKey("completed")&&data["completed"]!=null&&data.ContainsKey("total")&&data["total"]!=null){progress.Style=ProgressBarStyle.Continuous;progress.Value=Math.Max(0,Math.Min(100,(int)(100*Convert.ToDouble(data["completed"])/Math.Max(1,Convert.ToDouble(data["total"])))));}
                else progress.Style=ProgressBarStyle.Marquee;
            }
            else log.AppendText(value+Environment.NewLine);
        }
        private async Task Suggest()
        {
            var component = Required();
            var path = project.FilePath;
            var receipt = await ComponentEstimateApi.EstimateAsync(app, path, ModPackage.Hash(path), selection.Document,
                selection.Configuration, component.Id, cancel.Token, settings, new Progress<string>(Report),
                HasComponentDraft ? (Action<ComponentDefinition>)WriteParameters : null);
            project = VehicleProject.Load(path);
            RefreshLists();
            ProjectChanged?.Invoke();
            log.AppendText(receipt.Operation + " / " + component.Name + " / " + receipt.Configuration + Environment.NewLine +
                receipt.ReceiptPath + Environment.NewLine + File.ReadAllText(receipt.Estimate) + Environment.NewLine);
            status.Text = "Geometry estimates for " + component.Name + " are in the log. Zero-valued parameters use these estimates automatically.";
        }
        private VehicleCadIntake CadIntake() => new VehicleCadIntake(app,model,selection,project,settings,cancel.Token,
            new Progress<string>(Report), () => { ProjectChanged?.Invoke(); RefreshLists(); });

        private async Task Build()
        {
            if(Selected!=null)SaveParameters();
            var vehicle=project.Driveline!=null||project.JointWorkspace.Mode=="authored"||!string.IsNullOrWhiteSpace(project.TemplateDefinitionPath);
            if(!vehicle&&project.VehicleCalibration!=null)
                throw new InvalidOperationException("Vehicle calibration requires a full vehicle definition. Review Joints or clear the selected calibration in Build.");
            var configuration=selection.Configuration;
            var (snapshot,stamp,steeringAppearances)=await CadIntake().Prepare();
            await ReviewAttachmentFallbacks(snapshot);
            if(vehicle)await EnsureCurrentFrame(snapshot);
            else if(!File.Exists(snapshot.FrameBuildReceipt))throw new InvalidOperationException("Package the calibrated frame for this project before packaging components.");
            var path=NewFolder(vehicle?"vehicle":"components");
            await WorkerRun(vehicle?"vehicle":"build",path,input:snapshot);
            selection.ValidateDocument();
            if(model.GetUpdateStamp()!=stamp||selection.Configuration!=configuration)
                throw new InvalidOperationException("CAD changed while generating the package. Regenerate before installing.");
            var receipt=Path.Combine(path,"static_frame_build.json");project.SelectBuild(receipt);settings.LastBuildReceipt=receipt;settings.Save();
            foreach(var captured in steeringAppearances)
                StorePackagedSteeringAppearance(project.Components.Single(c=>c.Id==captured.Id),captured);
            project.PhysicsBuildReceipt=receipt;Save();
            if(steeringAppearances.Count>0)RefreshLists();
            RefreshVehicleCalibration(snapshot.VehicleCalibration!=null);
            var fallbackCount=AttachmentBuildReport.WriteToLog(Path.Combine(path,"manifest.json"),Report);
            status.Text=(vehicle?"Vehicle":"Component")+" physics generated as a new package. "+
                (fallbackCount==0?"":fallbackCount+" attachment fallbacks are listed in the log. ")+"Open Manage project mod to customize or install.";
        }

        private async Task ReviewAttachmentFallbacks(VehicleProject snapshot,bool interactive=true)
        {
            var output=NewFolder("attachment-review")+".json";
            await WorkerRun("attachment-review",output,input:snapshot);
            var review=JsonFile.Read<AttachmentBuildReport>(output);
            var pending=review.PendingFallbacks??new List<AttachmentFallback>();
            if(pending.Count>0)
            {
                AttachmentBuildReport.WriteToLog(output,Report);
                if(!interactive)throw new InvalidOperationException("attachment_review_required: review optional attachments in the add-in before capture.");
                var groups=pending.GroupBy(row=>row.Treatment).Select(group=>
                    (group.Key=="omitted"?"Omitted from the package":"Appearance only (no mass, collision or breakaway)")+Environment.NewLine+
                    string.Join(", ",group.Select(row=>row.Name)));
                var message=string.Join(Environment.NewLine+Environment.NewLine,groups)+Environment.NewLine+Environment.NewLine+
                    "Approve these optional treatments and continue? The build log lists each reason.";
                if(MessageBox.Show(this,message,"Review optional attachments",MessageBoxButtons.YesNo,MessageBoxIcon.Question,
                    MessageBoxDefaultButton.Button2)!=DialogResult.Yes)
                    throw new OperationCanceledException("Optional attachment review declined. Revise these groups in Components or Materials.");
            }
            var previous=project.AttachmentFallbackApprovals;
            var approved=review.AttachmentFallbacks.Where(row=>!string.IsNullOrEmpty(row.ApprovalKey))
                .Select(row=>row.ApprovalKey).Distinct().ToList();
            if(new HashSet<string>(previous??Enumerable.Empty<string>()).SetEquals(approved))return;
            project.AttachmentFallbackApprovals=approved;
            try{Save();}
            catch{project.AttachmentFallbackApprovals=previous;throw;}
            snapshot.AttachmentFallbackApprovals=project.AttachmentFallbackApprovals;
        }


        private Task RemoveConnection()
        {
            LastRemoval=null;
            if(connections.SelectedItem is MountConnection connection)
                RemoveSaved("connection",new[]{connection.Id});
            return Task.CompletedTask;
        }

        private Task ReplaceAppearance()
        {
            var component=Required();
            selection.ValidateDocument();
            var receipt=VisualAssignmentEdit.Begin(app,project.FilePath,ModPackage.Hash(project.FilePath),
                selection.Document,selection.Configuration,component.Id,cancel.Token).Commit();
            project=VehicleProject.Load(project.FilePath);
            RefreshLists();
            component=project.Components.Single(c=>c.Id==receipt.ComponentId);
            components.SelectedItem=component;
            assignmentInspection.Appearance=true;
            status.Text="Visual assignment saved: "+component.Name+" ("+receipt.SelectionNames.Length+" selections). You can inspect/zoom now. Package saved appearances updates the mod separately.";
            log.AppendText(status.Text+Environment.NewLine+string.Join(Environment.NewLine,receipt.SelectionNames)+Environment.NewLine);
            log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
            ProjectChanged?.Invoke();
            return Task.CompletedTask;
        }
        private async Task PackageAppearances()
        {
            selection.ValidateDocument();
            var path=project.FilePath;
            var pin=ModPackage.Hash(path);
            var baseline=VehicleProject.Load(path).LastBuildReceipt;
            AppearancePackageReceipt receipt;
            try
            {
                receipt=await AppearancePackaging.PackageAsync(app,path,pin,File.Exists(baseline)?ModPackage.Hash(baseline):null,
                    selection.Document,selection.Configuration,cancel.Token,settings,new Progress<string>(Report));
            }
            catch(Exception error) when (!(error is OperationCanceledException))
            {
                throw new InvalidOperationException("Visual assignments are saved, but the package was not updated: "+error.Message,error);
            }
            project=VehicleProject.Load(path);
            settings.LastBuildReceipt=receipt.BuildReceipt;
            settings.Save();
            RefreshLists();
            log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
            status.Text="Packaged "+receipt.ComponentIds.Length+" saved visual groups. Physical nodes, mass and hardpoints are unchanged. Review the rendered result.";
        }

        private Task UpdateGeneratedSprings(ComponentDefinition owner,bool restore)
        {
            selection.ValidateDocument();
            var receipt=CompanionAssemblyLink.IsWorkingCopy(project)?CompanionReceipt():null;
            IReadOnlyList<CoiloverNativeSpring> replacements=Array.Empty<CoiloverNativeSpring>();
            if(!restore)
            {
                if(!CoiloverAppearance.IsProcedural(owner))
                    throw new InvalidOperationException("Enable Generate spring geometry in Coilover appearance.");
                var corner=owner.MvpRole.Substring(0,2).ToUpperInvariant();
                var top=CoiloverAppearance.IsDual(owner)?null:ReviewedSpringEye(corner,"shock_top");
                var bottom=CoiloverAppearance.IsDual(owner)?null:ReviewedSpringEye(corner,"shock_bottom");
                replacements=CoiloverSeatGeometry.NativeSprings(app,model,owner,JointWorkspace.ForCurrentAssembly(project),top,bottom);
            }
            cancel.Token.ThrowIfCancellationRequested();
            var result=new AssociationAssembly(app,model).EditCoiloverSprings(project,owner.Id,replacements,receipt);
            var sameDocument=ComponentAssignments.SameDocument(selection.Document,result.Document.GetPathName());
            ShowCompanion(result,restore?"Model spring visibility restored.":"Generated springs updated in SolidWorks.");
            if(sameDocument)ProjectChanged?.Invoke();
            return Task.CompletedTask;
        }

        private double[] ReviewedSpringEye(string corner,string eye)
        {
            var workspace=JointWorkspace.ForCurrentAssembly(project);
            if(workspace.Mode=="authored")
            {
                var requests=mvpCatalog.JointRequests(project);
                var binding=workspace.Bindings.SingleOrDefault(value=>value.Request==corner+"."+eye);
                if(binding==null||!VehicleReadiness.BindingReviewed(project,workspace,requests,binding))return null;
                var mirrored=!string.IsNullOrEmpty(binding.MirrorRequest);
                if(mirrored)binding=workspace.Bindings.Single(value=>value.Request==binding.MirrorRequest);
                if(!string.IsNullOrEmpty(binding.JointId)&&binding.Point=="center")
                    return workspace.Joints.Single(value=>value.Id==binding.JointId).Center;
                var point=project.Snapshot().Anchors.Single(value=>value.Id==binding.AnchorId);
                if(point.References?.Count>0)new MountAnchors(app,model).Update(point);
                if(point.Status!="resolved"||point.Position?.Length!=3)return null;
                return mirrored?new[]{-point.Position[0],point.Position[1],point.Position[2]}:point.Position;
            }
            if(!File.Exists(project.TemplateDefinitionPath))return null;
            var template=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(project.TemplateDefinitionPath));
            if(template.TryGetValue("hardpoints",out var raw)&&raw is Dictionary<string,object> points&&
                points.TryGetValue(corner,out var perCorner)&&perCorner is Dictionary<string,object> values&&
                values.TryGetValue(eye,out var position)&&position is System.Collections.IEnumerable coordinates)
                return coordinates.Cast<object>().Select(value=>Convert.ToDouble(value,CultureInfo.InvariantCulture)).ToArray();
            return null;
        }
        private Task StartFreshProject()
        {
            selection.ValidateDocument();
            var creation=FreshProjectCreation.Review(selection.Document,project.FilePath);
            var choices=templateChoices.ToDictionary(p=>p.Key,p=>((MvpTemplateOption)p.Value.SelectedItem).Id);
            using(var dialog=new SaveFileDialog {Filter="CAD project (*.beamng-project.json)|*.beamng-project.json",Title="Save a new CAD project; current assignments will be kept separately",FileName=Path.GetFileNameWithoutExtension(selection.Document)+"-cad-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+".beamng-project.json",InitialDirectory=Path.GetDirectoryName(project.FilePath)})
                if(dialog.ShowDialog(this)==DialogResult.OK)
                {
                    selection.ValidateDocument();
                    var receipt=creation.Create(dialog.FileName,"layout",cancel.Token,choices);
                    SwitchProject(VehicleProject.Load(receipt.ProjectPath));
                    log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
                    status.Text="Fresh CAD project saved: "+project.FilePath+". Required groups are unassigned; no physics, meshes or hardpoints were imported.";
                }
            return Task.CompletedTask;
        }
        // A refused open must retain the selected project, including a replaced-path failure.
        internal void RequestOpenCompanion()=>Run(OpenCompanion,false,false);
        internal void RequestCompanionCopy()=>RequestCompanionCopy(DiagnosticSource.CompanionPanel);
        internal void RequestCompanionCopy(DiagnosticSource source)
        {
            var operation=DiagnosticLog.BeginOperation(DiagnosticOperationKind.CompanionCreation,source);
            operation.Stage(DiagnosticStage.CompanionRequested);
            var created=false;
            Run(async()=>{created=await CreateWorkingAssembly(operation);},true,true,operation,()=>created);
        }
        private async Task<bool> CreateWorkingAssembly(DiagnosticOperation operation)
        {
            var copyDetailedAppearances=companionPanel.CopyDetailedAppearances;
            operation.Native(DiagnosticStage.ValidateDocument,selection.ValidateDocument);
            using(var dialog=new FolderBrowserDialog {Description="Choose a writable parent folder. The add-in will create and open the companion copy in a new dated folder inside it.",SelectedPath=Path.GetDirectoryName(project.FilePath),ShowNewFolderButton=true})
            {
                operation.Stage(DiagnosticStage.ChooseCompanionFolder);
                if(dialog.ShowDialog(this)!=DialogResult.OK)return false;
                var folder=Path.Combine(dialog.SelectedPath,"working-assembly-"+DateTime.Now.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N").Substring(0,6));
                operation.Stage(DiagnosticStage.ConfirmCompanionCreation);
                if (!operation.Native(DiagnosticStage.ConfirmCompanionCreation,()=>CompanionAssemblyLink.ConfirmCreation(project, selection.Document, previous => MessageBox.Show(this, "The source currently opens:\n" + previous +
                    "\n\nCreate and select a new companion in:\n" + folder + "?", "Change the source project's companion",
                    MessageBoxButtons.YesNo, MessageBoxIcon.Question, MessageBoxDefaultButton.Button2) == DialogResult.Yes))) return false;
                operation.Native(DiagnosticStage.SaveSourceProject,()=>{if(Selected!=null)SaveParameters();else Save();});
                var result=await new AssociationAssembly(app,model,copyDetailedAppearances).Create(project,folder,(value,message)=>{
                    progress.Style=ProgressBarStyle.Continuous;progress.Value=value;status.Text=message;status.Refresh();
                },cancel.Token,operation);
                operation.Stage(DiagnosticStage.RegisterCompanion);
                operation.Native(DiagnosticStage.UpdateCompanionUi,()=>CompleteCompanionCopy(result));
                return true;
            }
        }

        private void CompleteCompanionCopy(AssociationAssembly.Result result)
        {
            CompanionAssemblyLink.Register(result.ReceiptPath);
            settings.SelectProject(result.Project);settings.LastBuildReceipt="";settings.Save();
            if(ContextChanged!=null)
            {
                status.Text="Companion copy saved. Use Native Mate command to add a mate, then Scan native mates.";
                ContextChanged(result.Project,result.Document);
                return;
            }
            var window=new ComponentWorkflow(app,result.Document,settings);
            window.status.Text="Working assembly saved. Add reference geometry to its copied parts or assembly; source CAD is unchanged. Recalibrate before building. Details: "+result.ReceiptPath;
            var incomplete=result.Project.Components.Where(c=>CoiloverAppearance.Active(c)&&!CoiloverAppearance.IsProcedural(c)&&AssociationAssembly.AssignedCoiloverMembers(c)==null).Select(c=>c.Name).ToArray();
            if(incomplete.Length>0)window.status.Text="Working assembly saved. These coilovers still need complete body classification in Moving members: "+string.Join(", ",incomplete)+". Source CAD is unchanged.";
            window.Show();closing=true;
        }

        private string CompanionReceipt() => CompanionAssemblyLink.Find(project) ??
            throw new InvalidOperationException("Create a companion or use Locate existing companion first.");

        private readonly ProjectLinkDialog companionLinks = new ProjectLinkDialog();
        private Task LocateCompanion()
        {
            var result = companionLinks.Locate(this, project);
            if (result == null) throw new OperationCanceledException();
            log.AppendText(new JavaScriptSerializer().Serialize(result) + Environment.NewLine);
            RefreshLists();
            return Task.CompletedTask;
        }
        private ModelDoc2 OpenCadAssembly(string path)
        {
            var document=app.GetOpenDocumentByName(path) as ModelDoc2;
            int error=0,warning=0;
            document=document??app.OpenDoc6(path,2,1,"",ref error,ref warning) as ModelDoc2;
            if(document==null)throw new IOException("Could not open "+path+" ("+error+").");
            app.ActivateDoc3(document.GetTitle(),false,0,ref error);
            return document;
        }
        private void ShowCompanion(AssociationAssembly.Result result,string message)
        {
            settings.SelectProject(result.Project);settings.LastBuildReceipt=result.Project.LastBuildReceipt??"";settings.Save();
            if(ComponentAssignments.SameDocument(model.GetPathName(),result.Document.GetPathName())){project=result.Project;RefreshLists();status.Text=message;return;}
            if(ContextChanged!=null){status.Text=message;ContextChanged(result.Project,result.Document);return;}
            var window=new ComponentWorkflow(app,result.Document,settings);
            var setupOwner=SelectedSuspensionSetupOwnerId;
            if(setupOwner!=null){window.ShowStage("Joints");window.SelectSuspensionSetup(setupOwner);}
            window.status.Text=message;window.Show();closing=true;
        }
        private Task OpenCompanion()
        {
            var pin=BitConverter.ToString(project.OpenedSha256()).Replace("-","").ToLowerInvariant();
            var receipt=CompanionOpening.Open(app,project.FilePath,pin,
                expectedProjectId:project.Identity.Id,expectedNamespace:project.Identity.Namespace);
            log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
            ShowCompanion(receipt.NativeResult,"Opened saved companion revision. "+CompanionAssemblyLink.Status(receipt.NativeResult.Project,receipt.ReceiptPath));
            return Task.CompletedTask;
        }
        private Task RefreshCompanionAppearances()=>RefreshCompanionAppearances(Required());
        private async Task RefreshCompanionAppearances(ComponentDefinition component)
        {
            Save();
            var path=CompanionReceipt();
            var backup=await new AssociationAssembly(app,model).RefreshAppearances(project,path,component.Id,(value,message)=>{
                progress.Style=ProgressBarStyle.Continuous;progress.Value=value;status.Text=message;
            },cancel.Token);
            RefreshLists();
            status.Text="Original source appearances restored for "+component.Name+". Geometry, folders and mates retained. Use Package saved appearances to update the mod. Part backups: "+backup;
        }
        private async Task UpdateWorkingAssembly()
        {
            var path=CompanionReceipt();var receipt=CompanionAssemblyLink.Read(path);
            var selected = CompanionAssemblyLink.SelectedReceipt(receipt.SourceProject);
            if (!ComponentAssignments.SameDocument(selected, path))
                throw new InvalidOperationException("Use Locate existing companion to select this copy for the source before applying changes.");
            if(!ComponentAssignments.SameDocument(project.FilePath,receipt.SourceProject)&&!ComponentAssignments.SameDocument(project.FilePath,receipt.Project))
                throw new InvalidOperationException("This is an earlier companion revision. Use Open companion to continue in the latest one; edits in earlier revisions are kept separately.");
            if(Selected!=null)SaveParameters();else Save();
            var sourceProject=VehicleProject.Load(receipt.SourceProject);var sourceModel=OpenCadAssembly(sourceProject.SourceDocument);
            try
            {
                var result=await SyncWorkingAssembly(sourceProject,sourceModel,path,companionPanel.RefreshGeometry);
                ShowCompanion(result,CompanionUpdateMessage(result,receipt));
            }
            catch {int error=0;app.ActivateDoc3(model.GetTitle(),false,0,ref error);throw;}
        }
        private Task OpenProject()
        {
            using(var dialog=new OpenFileDialog {Filter="CAD project (*.json)|*.json",Title="Open saved CAD assignments",InitialDirectory=Path.GetDirectoryName(project.FilePath)})
                if(dialog.ShowDialog(this)==DialogResult.OK)
                {
                    selection.ValidateDocument();
                    var opened=SavedProjectOpening.Open(dialog.FileName,requiredDocument:selection.Document);
                    SwitchProject(opened.Project);
                    log.AppendText(new JavaScriptSerializer().Serialize(opened)+Environment.NewLine);
                    status.Text="Opened saved project: "+project.FilePath;
                }
            return Task.CompletedTask;
        }
        private VehicleProject OpenSelectedProject()
        {
            try{return settings.ProjectForDocument(selection.Document);}
            catch(SelectedProjectUnavailableException error)
            {
                // A moved/deleted project must never silently expose an older
                // adjacent file. Let the user locate the saved work explicitly.
                using(var dialog=new OpenFileDialog {Filter="CAD project (*.json)|*.json",Title="Saved project unavailable - locate project for "+Path.GetFileName(selection.Document),
                    FileName=Path.GetFileName(error.ProjectPath),InitialDirectory=Path.GetDirectoryName(selection.Document)})
                {
                    if(dialog.ShowDialog()!=DialogResult.OK)throw;
                    var opened=VehicleProject.Load(dialog.FileName);
                    if(!ComponentAssignments.SameDocument(opened.SourceDocument,selection.Document))throw new InvalidOperationException("Activate the assembly belonging to this project: "+opened.SourceDocument);
                    settings.SelectProject(opened);settings.Save();return opened;
                }
            }
        }
        private void SwitchProject(VehicleProject value)
        {
            if (shaftEdit != null) ResetShaftMeasurement();
            InvalidateHullPreview(hullPreviewOwner);project=value;
            settings.SelectProject(project);settings.LastBuildReceipt=project.LastBuildReceipt;settings.Save();ProjectChanged?.Invoke();
            RefreshSuspensionChoices();
            RefreshLists();RefreshRoles(Selected);
        }
        private async Task ImportPhysicsTemplate()
        {
            if(project.Components.Count>0&&!string.IsNullOrWhiteSpace(project.PhysicsTemplateReceipt)){continueTemplate();return;}
            if(project.Components.Count>0)throw new InvalidOperationException("Import a physics template into an empty project so existing CAD assignments are preserved.");
            var path=project.FilePath;
            var projectPin=ModPackage.Hash(path);
            using(var dialog=new OpenFileDialog {Filter="Completed build receipt (static_frame_build.json)|static_frame_build.json",Title="Choose the completed template vehicle"})
            {
                if(dialog.ShowDialog(this)!=DialogResult.OK)return;
                var template=dialog.FileName;
                var snapshot=Path.Combine(Path.GetDirectoryName(template),"project.snapshot.json");
                var receipt=await PhysicsTemplateImport.ApplyAsync(path,projectPin,template,ModPackage.Hash(template),
                    File.Exists(snapshot)?ModPackage.Hash(snapshot):null,cancel.Token,settings,new Progress<string>(Report));
                project=VehicleProject.Load(path);
                settings.LastBuildReceipt=receipt.BuildReceipt;settings.Save();RefreshLists();RefreshRoles(Selected);
                log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
                RefreshSuspensionChoices();
                continueTemplate();
                status.Text="Template physics imported. Each row distinguishes its imported CAD from your saved visual selection. Select a group and Save visual assignment.";
            }
        }
        private async Task ResetPhysicsTemplate()
        {
            var path=project.FilePath;
            var projectPin=ModPackage.Hash(path);
            var template=VehicleProject.Load(path).PhysicsTemplateReceipt;
            var snapshot=string.IsNullOrWhiteSpace(template)?null:Path.Combine(Path.GetDirectoryName(Path.GetFullPath(template)),"project.snapshot.json");
            try
            {
                var reset=await ImportedTemplateReset.ApplyAsync(path,projectPin,File.Exists(template)?ModPackage.Hash(template):null,
                    File.Exists(snapshot)?ModPackage.Hash(snapshot):null,cancel.Token,settings,new Progress<string>(Report));
                project=VehicleProject.Load(path);
                settings.LastBuildReceipt=reset.BuildReceipt;settings.Save();
                log.AppendText(new JavaScriptSerializer().Serialize(reset)+Environment.NewLine);
                InvalidateHullPreview(hullPreviewOwner);
                RefreshLists();RefreshRoles(Selected);
                RefreshSuspensionChoices();
                continueTemplate();
                log.AppendText("Template reset backup: "+reset.BackupPath+Environment.NewLine);
                status.Text="Original template restored. Accidental CAD assignments and appearance edits were reset. Backup: "+reset.BackupPath;
            }
            catch
            {
                project=VehicleProject.Load(project.FilePath);RefreshLists();RefreshRoles(Selected);throw;
            }
        }
        private Task AlignAppearance()
        {
            var component=Required();
            var path=project.FilePath;
            var pin=ModPackage.Hash(path);
            using(var dialog=new HandbookForm {Text="Appearance alignment in BeamNG coordinates",Width=650,Height=250,StartPosition=FormStartPosition.CenterParent})
            {
                var fields=Flow();var values=Enumerable.Range(0,6).Select(i=>Number(-100000,100000,0)).ToArray();
                for(var i=0;i<values.Length;i++)values[i].Name=(i<3?"AppearanceOffset":"AppearanceRotation")+"XYZ"[i%3];
                for(var i=0;i<3;i++)Field(fields,"XYZ"[i]+" offset mm",values[i]);
                for(var i=0;i<3;i++)Field(fields,"XYZ"[i]+" rotation degrees",values[i+3]);
                fields.Controls.Add(new Label {AutoSize=true,Text="A fresh absolute transform about the assembly origin. X left, Y rear, Z up. Physics stays unchanged."});
                var apply=RegisteredButton.ApplyAlignment();fields.Controls.Add(apply);dialog.Controls.Add(fields);dialog.AcceptButton=apply;
                if(dialog.ShowDialog(this)!=DialogResult.OK)return Task.CompletedTask;
                // In the native host, closing the last WinForms modal loop
                // restores a generic context. Reestablish UI dispatch before
                // creating progress callbacks or awaiting the package worker.
                SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                var receipt=AppearanceAlignment.Apply(path,pin,component.Id,values.Take(3).Select(v=>(double)v.Value).ToArray(),
                    values.Skip(3).Select(v=>(double)v.Value).ToArray(),cancel.Token);
                project=VehicleProject.Load(path);
                RefreshLists();
                components.SelectedItem=project.Components.Single(c=>c.Id==receipt.ComponentId);
                log.AppendText(new JavaScriptSerializer().Serialize(receipt)+Environment.NewLine);
                ProjectChanged?.Invoke();
                status.Text="Appearance alignment saved. Package saved appearances applies it; physical nodes and mounts are unchanged.";
            }
            return Task.CompletedTask;
        }
        private async Task RecalibrateProperties()
        {
            var component=Required();
            if(component.Template=="calibrated_frame")throw new InvalidOperationException("Use the frame calibration workflow for the independent material/reference fit, then regenerate vehicle physics.");
            project.LastBuildReceipt=VehicleProject.Load(project.FilePath).LastBuildReceipt;ModPackage.ArchivePath(project.LastBuildReceipt);
            SaveParameters();var previous=File.ReadAllBytes(project.FilePath);var assignment=selection.Capture();var stamp=model.GetUpdateStamp();
            var geometryPath=NewFolder("property-cad");await selection.ExportAsync(assignment,geometryPath,cancel.Token);
            try
            {
                component.GeometryDirectory=geometryPath;component.Selections=assignment.Selections;component.Configuration=assignment.Configuration;component.BodyIds=selection.BodyIds(assignment);component.CadSourceDocument=selection.Document;Save();
                var output=NewFolder("properties");await WorkerRun("properties",output,component.Id);
                if(model.GetUpdateStamp()!=stamp)throw new InvalidOperationException("CAD changed during the property fit; the baseline remains selected.");
                var receipt=Path.Combine(output,"static_frame_build.json");project.SelectBuild(receipt);project.PhysicsBuildReceipt=receipt;Save();settings.LastBuildReceipt=receipt;settings.Save();
                status.Text="CAD mass, center and inertia fitted on the existing graph. Nodes and mounts are unchanged. Verify the new package; template stiffness and rupture remain provisional.";
            }
            catch{File.WriteAllBytes(project.FilePath,previous);project=VehicleProject.Load(project.FilePath);RefreshLists();throw;}
        }
        private async Task PublishCurrentCapture()
        {
            var output=NewFolder("vehicle-capture");
            var capture=await PublishVehicleCapture(project.SourceDocument,selection.Configuration,output);
            status.Text="Published vehicle capture "+capture+" at "+output;
        }

        private async Task RefreshTaggedCad()
        {
            var path = project.FilePath;
            var draft = HasComponentDraft ? draftOwner.Id : null;
            var receipt = await TaggedCadApi.RefreshAsync(app, path, ModPackage.Hash(path), selection.Document,
                selection.Configuration, cancel.Token, settings, new Progress<string>(Report), input =>
                {
                    if (draft != null) WriteParameters(input.Components.Single(c => c.Id == draft));
                });
            project = VehicleProject.Load(path);
            RefreshLists();
            ProjectChanged?.Invoke();
            log.AppendText("Inventory: " + receipt.Inventory + Environment.NewLine);
            foreach (var issue in receipt.Issues) log.AppendText(issue + Environment.NewLine);
            status.Text = receipt.Issues.Length == 0 ? "Tagged CAD refreshed. Review the inventory for missing roles." :
                "Tagged CAD refreshed with " + receipt.Issues.Length + " unresolved groups or points. See the inventory and log.";
        }
        private string ArchiveSpawnStore=>Path.Combine(settings.FrameOutput,"archive-spawn");

        private async Task CheckArchiveSpawn()
        {
            var receipt=VehicleProject.Load(project.FilePath).LastBuildReceipt;
            ModPackage.ArchivePath(receipt);
            var build=JsonFile.Read<ModBuildRecord>(receipt);
            var manifest=Path.Combine(Path.GetDirectoryName(receipt),"manifest.json");
            var cancelFile=NewFolder("spawn-cancel")+".flag";
            var arguments=OwnedWorker.Quote(manifest)+" --archive-sha256 "+build.zip_sha256+
                " --manifest-sha256 "+build.component_manifest_sha256+" --game "+OwnedWorker.Quote(settings.GameDirectory)+
                " --store "+OwnedWorker.Quote(ArchiveSpawnStore)+" --cancel-file "+OwnedWorker.Quote(cancelFile);
            var script=Path.Combine(Path.GetDirectoryName(Worker),"verification_receipts.py");
            try { await OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,script,arguments,
                new Progress<string>(Report),cancel.Token,cancelFile,settings.FrameOutput); }
            finally { File.Delete(cancelFile); UpdateVerificationState(receipt); }
            status.Text="Exact archive spawn passed for "+build.zip_sha256+".";
        }

        private static string ReadArchiveSpawn(string store,string archive,string manifest)
            =>ReadPackageCheck(store,archive,manifest,"latest-","archive_sha256","manifest_sha256","status");

        private static string ReadPackageCheck(string store,string archive,string manifest,string prefix,string zipKey,string manifestKey,string statusKey)
        {
            if(string.IsNullOrEmpty(archive)||string.IsNullOrEmpty(manifest))return null;
            using var sha=System.Security.Cryptography.SHA256.Create();
            var index=BitConverter.ToString(sha.ComputeHash(System.Text.Encoding.ASCII.GetBytes(archive+manifest))).Replace("-","").ToLowerInvariant();
            var pointer=Path.Combine(store,prefix+index+".json");
            if(!File.Exists(pointer))return null;
            var json=new JavaScriptSerializer {MaxJsonLength=int.MaxValue};
            var latest=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(pointer));
            if(!latest.TryGetValue("path",out var path)||!(path is string location)||!latest.TryGetValue("sha256",out var hash))
                return "Evidence unavailable";
            var file=Path.GetFullPath(Path.Combine(store,location));
            if(!file.StartsWith(Path.GetFullPath(store).TrimEnd(Path.DirectorySeparatorChar)+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase)||
                !File.Exists(file)||!Equals(hash,ModPackage.Hash(file)))return "Evidence unavailable";
            var evidence=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(file));
            return evidence.TryGetValue(zipKey,out var zip)&&Equals(zip,archive)&&
                evidence.TryGetValue(manifestKey,out var pin)&&Equals(pin,manifest)&&
                evidence.TryGetValue(statusKey,out var outcome)?Convert.ToString(outcome):"Evidence unavailable";
        }

        private void UpdateVerificationState(string receipt)
        {
            var spawn="Pending";
            var scenarios="Pending";
            string attachments=null;
            try
            {
                if(File.Exists(receipt))
                {
                    var record=new JavaScriptSerializer {MaxJsonLength=int.MaxValue}.Deserialize<Dictionary<string,object>>(File.ReadAllText(receipt));
                    if(record.TryGetValue("latest_archive_spawn",out var a)&&a is Dictionary<string,object> check&&
                        check.TryGetValue("archive_sha256",out var hash)&&record.TryGetValue("zip_sha256",out var archive)&&Equals(hash,archive)&&
                        check.TryGetValue("status",out var state))spawn=Convert.ToString(state);
                    if(record.TryGetValue("latest_native_verification",out var v)&&v is Dictionary<string,object> verification&&
                        verification.TryGetValue("kind",out var kind)&&Equals(kind,"acceptance")&&verification.TryGetValue("status",out var outcome))
                        scenarios=Convert.ToString(outcome);
                    if(record.TryGetValue("mounting_qualification_status",out var mounting))
                        attachments=attachments??Convert.ToString(mounting);
                    if(record.TryGetValue("zip_sha256",out var zip)&&record.TryGetValue("component_manifest_sha256",out var pin))
                    {
                        spawn=ReadArchiveSpawn(ArchiveSpawnStore,zip as string,pin as string)??
                            ReadArchiveSpawn(Path.Combine(Path.GetDirectoryName(receipt),"tests"),zip as string,pin as string)??spawn;
                        scenarios=ReadPackageCheck(Path.Combine(settings.FrameOutput,"scenario-tests"),zip as string,pin as string,
                            "latest-scenarios-","zipSha256","manifestSha256","suiteVerdict")??scenarios;
                        attachments=ReadPackageCheck(Path.Combine(settings.FrameOutput,"attachment-tests"),zip as string,pin as string,
                            "latest-attachments-","zipSha256","manifestSha256","protocolQualification")??attachments;
                    }
                }
            }
            catch(Exception error) when(error is InvalidOperationException||error is ArgumentException||error is IOException||error is UnauthorizedAccessException)
            {verificationState.Text="Package verification records are unavailable.";return;}
            verificationState.Text="Archive spawn  "+spawn+Environment.NewLine+"Scenario verification  "+scenarios+
                (attachments==null?"":Environment.NewLine+"Attachment verification  "+attachments.Replace('_',' '));
        }
        private void Run(Func<Task> action)=>Run(action,true);
        private void Run(Func<Task> action,bool requireActiveDocument,bool reloadProjectOnFailure=true)=>
            Run(action,requireActiveDocument,reloadProjectOnFailure,null,null);
        private async void Run(Func<Task> action,bool requireActiveDocument,bool reloadProjectOnFailure,DiagnosticOperation operation,Func<bool> operationCompleted)
        {
            using(operation)
            {
                try
                {
                    if(cancel!=null||!(operation==null?ResolveDraft():operation.Native(DiagnosticStage.ResolveDraft,ResolveDraft)))
                    {operation?.Cancel();return;}
                    cancel=new CancellationTokenSource();batchDetail="";status.ForeColor=System.Drawing.SystemColors.ControlText;editor.Enabled=false;stop.Visible=true;progress.Visible=true;progress.Style=ProgressBarStyle.Marquee;
                    UpdateFastenerEditorBusy();
                    var previous=SynchronizationContext.Current;
                    // SolidWorks owns the message loop. Establish the WinForms context
                    // explicitly so CAD calls and control updates stay on this UI thread.
                    if(!(previous is WindowsFormsSynchronizationContext))SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                    var completed=false;var actionCancelled=false;Exception actionError=null;
                    var notifyProjectChanged=reloadProjectOnFailure;
                    try
                    {
                        if(requireActiveDocument)
                        {
                            if(operation==null)selection.ValidateDocument();
                            else operation.Native(DiagnosticStage.ValidateDocument,selection.ValidateDocument);
                        }
                        settings=settings.Reload();await action();completed=true;notifyProjectChanged=true;
                    }
                    catch(OperationCanceledException){actionCancelled=true;status.Text="Cancelled. Completed evidence retained.";}
                    catch(Exception e){actionError=e;status.ForeColor=System.Drawing.Color.DarkRed;status.Text="Failed: "+e.Message;log.AppendText(e+Environment.NewLine);if(reloadProjectOnFailure&&!HasPendingChanges){project=VehicleProject.Load(project.FilePath);RefreshLists();}}
                    finally
                    {
                        void RestoreUi(){cancel.Dispose();cancel=null;progress.Visible=false;stop.Visible=false;editor.Enabled=true;UpdateFastenerEditorBusy();if(notifyProjectChanged)ProjectChanged?.Invoke();if(closing)Close();SynchronizationContext.SetSynchronizationContext(previous);}
                        if(operation==null)RestoreUi();else operation.Native(DiagnosticStage.RestoreWorkflowUi,RestoreUi);
                    }
                    // Cleanup is part of the operation. A terminal record must be
                    // emitted after its native return/error, including on failure.
                    if(actionError!=null)operation?.Fail(actionError);
                    else if(actionCancelled)operation?.Cancel();
                    else if(completed)
                    {
                        if(operationCompleted==null||operationCompleted())operation?.Complete();
                        else operation?.Cancel();
                    }
                }
                catch(OperationCanceledException){operation?.Cancel();throw;}
                catch(Exception error){operation?.Fail(error);throw;}
            }
        }
    }
}
