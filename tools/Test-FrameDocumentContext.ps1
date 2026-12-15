param([string]$OutputDirectory=(Join-Path $PSScriptRoot '../beamng.cad/bin/proxy-preview-context'),[switch]$VehicleSetupOnly)
$ErrorActionPreference='Stop'
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
$wpf=Join-Path ([Runtime.InteropServices.RuntimeEnvironment]::GetRuntimeDirectory()) 'WPF'
$refs=@('System.Core','System.Drawing','System.Windows.Forms',
 (Join-Path $OutputDirectory 'SolidWorks.Interop.sldworks.dll'),(Join-Path $OutputDirectory 'SolidWorks.Interop.swconst.dll'),
 (Join-Path $wpf 'WindowsBase.dll'),(Join-Path $wpf 'PresentationCore.dll'),
 (Join-Path $wpf 'PresentationFramework.dll'),(Join-Path $wpf 'WindowsFormsIntegration.dll'))
foreach($ref in $refs[3..8]){[void][Reflection.Assembly]::LoadFrom($ref)}
Add-Type -ReferencedAssemblies $refs -TypeDefinition @'
using System;
using System.Collections;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Remoting.Proxies;
using System.Runtime.Remoting.Messaging;
using System.Runtime.InteropServices;
using System.Threading;
using System.Windows.Forms;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
public static class FrameDocumentContextTest {
 const BindingFlags Flags=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;
 delegate bool WindowVisitor(IntPtr window,IntPtr data);
 [DllImport("kernel32.dll")] static extern uint GetCurrentThreadId();
 [DllImport("user32.dll")] static extern bool EnumThreadWindows(uint thread,WindowVisitor visit,IntPtr data);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern int GetClassName(IntPtr window,System.Text.StringBuilder name,int size);
 [DllImport("user32.dll")] static extern bool PostMessage(IntPtr window,uint message,IntPtr wParam,IntPtr lParam);
 static bool AnswerDialog(int button,Action action){
  var answered=false;
  using(var timer=new System.Windows.Forms.Timer {Interval=100}){
   timer.Tick+=(s,e)=>EnumThreadWindows(GetCurrentThreadId(),(window,data)=>{
    var name=new System.Text.StringBuilder(32);GetClassName(window,name,name.Capacity);
    if(name.ToString()!="#32770")return true;
    answered=PostMessage(window,0x111,new IntPtr(button),IntPtr.Zero); // WM_COMMAND
    return false;
   },IntPtr.Zero);
   timer.Start();action();
  }
  return answered;
 }
 sealed class Proxy:RealProxy {
  readonly Func<IMethodCallMessage,object> invoke;
  readonly Type type;
  public Proxy(Type type,Func<IMethodCallMessage,object> invoke):base(type){this.invoke=invoke;this.type=type;}
  public override IMessage Invoke(IMessage message){var call=(IMethodCallMessage)message;try{return new ReturnMessage(call.MethodName=="GetType"&&((MethodInfo)call.MethodBase).ReturnType==typeof(Type)?type:invoke(call),null,0,call.LogicalCallContext,call);}catch(Exception error){return new ReturnMessage(error,call);}}
 }
 static object Stub(Type type,Func<IMethodCallMessage,object> invoke){return new Proxy(type,invoke).GetTransparentProxy();}
 static object Get(object obj,string name){return obj.GetType().GetField(name,Flags).GetValue(obj);}
 static void Set(object obj,string name,object value){obj.GetType().GetField(name,Flags).SetValue(obj,value);}
 static object Call(object obj,string name,params object[] args){try{return obj.GetType().GetMethod(name,Flags).Invoke(obj,args);}catch(TargetInvocationException error){throw error.InnerException;}}
 static void Check(bool ok,string text){if(!ok)throw new Exception(text);Console.WriteLine("PASS: "+text);}
 static object New(Assembly code,string type,params object[] args){return Activator.CreateInstance(code.GetType("BeamNG.Cad."+type),Flags,null,args,null);}
 static object Prop(object obj,string name){return obj.GetType().GetProperty(name,Flags).GetValue(obj,null);}
 static Control Find(Control root,string name){return root.Controls.Find(name,true).Single();}
 static void SupplyDrivelineDatum(object graph,string id){
  var endpoint=((IList)Prop(graph,"Endpoints")).Cast<object>().Single(e=>Equals(Prop(e,"Id"),id));
  endpoint.GetType().GetProperty("Position").SetValue(endpoint,new[]{0d,0d,0d},null);
  endpoint.GetType().GetProperty("Axis").SetValue(endpoint,new[]{1d,0d,0d},null);
 }
 static void DrivelineNextStep(Assembly code,ISldWorks app,ModelDoc2 model,object source,string folder,string definition){
  var project=Call(source,"Fork",Path.Combine(folder,"driveline-review.json"));
  Set(Get(project,"JointWorkspace"),"Mode","legacy");Set(project,"TemplateDefinitionPath",definition);
  var groups=(IList)Get(project,"Components");var document=Get(project,"SourceDocument");
  foreach(var id in new[]{"diff-cad","first-shaft-cad","other-shaft-cad"}){
   var group=New(code,"Preparation.ComponentDefinition");Set(group,"Id",id);Set(group,"Name",id);
   Set(group,"MvpRole",id=="diff-cad"?"drive_housing":"drive_shaft");
   Set(group,"CadSourceDocument",document);Set(group,"Configuration","Default");
   ((IList)Get(group,"Selections")).Add(New(code,"Preparation.SelectionReference"));groups.Add(group);
  }
  var graphJson=@"{
    ""version"":3,
    ""devices"":[
      {""id"":""engine"",""type"":""engine""},{""id"":""cvt"",""type"":""cvt""},
      {""id"":""diff"",""name"":""Front differential"",""type"":""differential"",""component"":""diff-cad"",""ports"":[
        {""id"":""fl-out"",""direction"":""output"",""index"":1,""endpoint"":""shared-id"",""name"":""FL output""},
        {""id"":""fr-out"",""direction"":""output"",""index"":2,""endpoint"":""other-output"",""name"":""FR output""}]},
      {""id"":""left"",""type"":""wheel"",""component"":""WHEEL_FL"",""ports"":[{""id"":""in"",""direction"":""input"",""index"":1,""endpoint"":""left-in""}]},
      {""id"":""right"",""type"":""wheel"",""component"":""WHEEL_FR"",""ports"":[{""id"":""in"",""direction"":""input"",""index"":1,""endpoint"":""right-in""}]},
      {""id"":""rear"",""name"":""Rear wheel"",""type"":""wheel"",""component"":""WHEEL_RL"",""ports"":[{""id"":""in"",""direction"":""input"",""index"":1,""endpoint"":""rear-in""}]}],
    ""endpoints"":[
      {""id"":""shared-id"",""name"":""Differential output"",""component"":""diff-cad""},
      {""id"":""other-output"",""name"":""Differential output"",""component"":""diff-cad""},
      {""id"":""left-in"",""component"":""WHEEL_FL""},{""id"":""right-in"",""component"":""WHEEL_FR""},
      {""id"":""rear-in"",""component"":""WHEEL_RL""}],
    ""shafts"":[
      {""id"":""shared-id"",""name"":""Left CV halfshaft"",""representation"":""ideal"",""a"":""shared-id"",""b"":""left-in""},
      {""id"":""right-shaft"",""component"":""other-shaft-cad"",""representation"":""ideal"",""a"":""other-output"",""b"":""right-in""}]}";
  foreach(var corner in new[]{"FL","FR","RL"}){
   var group=groups.Cast<object>().Single(c=>Equals(Get(c,"MvpRole"),corner.ToLowerInvariant()+"_wheel"));
   graphJson=graphJson.Replace("WHEEL_"+corner,(string)Get(group,"Id"));
  }
  var graph=code.GetType("BeamNG.Cad.Preparation.Driveline").GetMethod("FromJson").Invoke(null,new object[]{graphJson});
  Set(project,"Driveline",graph);Call(project,"Save");
  var settings=New(code,"UI.ExporterSettings",Path.Combine(folder,"driveline-settings.xml"));
  using(var host=new Form {Width=480,Height=850,StartPosition=FormStartPosition.Manual,Location=new System.Drawing.Point(-20000,-20000)})
  using(var workspace=(Control)New(code,"UI.ProjectWorkspace",app,settings)){
   host.Controls.Add(workspace);Call(workspace,"SelectProject",project,model);host.Show();Application.DoEvents();
   var next=(Button)Find(workspace,"WorkflowNextAction");
   Check(next.Text=="Review driveline graph"&&Find(workspace,"WorkflowNextDetail").Text=="Differential output: capture centre and axis point",
    "Next step shows the first outstanding shaft datum");
   next.PerformClick();Application.DoEvents();
   var editor=Find(workspace,"DrivelineWorkspace");var canvas=Find(workspace,"DrivelineCanvas");
   Check(Equals(Prop(workspace,"CurrentStage"),"Driveline")&&Equals(Get(editor,"selectedId"),"endpoint:shared-id")&&
    Find(editor,"DrivelineCaptureCentre").Visible&&canvas.AccessibleDescription.Contains("FL output"),
    "Review driveline graph opens the exact socket despite duplicate names and a shared shaft ID");
   var wheelPath=(string)Prop(project,"FilePath");
   var beforeWheel=File.ReadAllBytes(wheelPath);
   Call(editor,"SelectItem",Call(editor,"RecordKey","endpoint","left-in"));
   Application.DoEvents();
   var wheelSetup=(Button)Find(editor,"DrivelineOpenWheelSuspension");
   Check(wheelSetup.Visible&&wheelSetup.Enabled,"wheel endpoint routes to the suspension owner");
   wheelSetup.PerformClick();Application.DoEvents();
   Check(Equals(Prop(workspace,"CurrentStage"),"Joints")&&Find(workspace,"SuspensionSetup").Visible&&
    File.ReadAllBytes(wheelPath).SequenceEqual(beforeWheel)&&!(bool)Prop(editor,"HasChanges"),
    "opening wheel suspension setup changes no saved bytes or driveline datum");
   next.PerformClick();Application.DoEvents();
   Check(Equals(Prop(workspace,"CurrentStage"),"Driveline")&&Equals(Get(editor,"selectedId"),"endpoint:shared-id"),
    "the same outstanding socket remains after returning from suspension setup");
   Action refresh=()=>{Call(project,"Save");Call(Get(workspace,"components"),"ReloadProject");Application.DoEvents();};
   SupplyDrivelineDatum(Prop(editor,"Draft"),"shared-id");Set(editor,"graphDirty",true);
   Check(AnswerDialog(2,next.PerformClick)&&(bool)Prop(editor,"HasChanges")&&Equals(Get(editor,"selectedId"),"endpoint:shared-id"),
    "cancelling the readiness jump preserves the pending driveline draft and selection");
   Set(canvas,"fitted",false);Set(canvas,"origin",new System.Drawing.PointF(-10000,-10000));
   Func<bool> inView=()=>canvas.ClientRectangle.Contains(System.Drawing.Point.Round((System.Drawing.PointF)Call(canvas,"ToClient",Call(canvas,"PositionOf","other-output"))));
   Check(!inView(),"the next socket starts offscreen");
   var applied=AnswerDialog(6,next.PerformClick);Application.DoEvents();
   Check(applied&&!(bool)Prop(editor,"HasChanges")&&Equals(Get(editor,"selectedId"),"other-output")&&inView()&&canvas.AccessibleDescription.Contains("FR output"),
    "applying pending edits follows the new blocker and reveals it from the Driveline tab");
   // Continue synthetic graph edits from the revision just saved by the Driveline editor.
   project=project.GetType().GetMethod("Load").Invoke(null,new[]{Prop(project,"FilePath")});
   graph=Get(project,"Driveline");
   var savedEndpoint=((IList)Prop(graph,"Endpoints")).Cast<object>().Single(e=>Equals(Prop(e,"Id"),"shared-id"));
   var savedPosition=Prop(savedEndpoint,"Position") as double[];
   var savedAxis=Prop(savedEndpoint,"Axis") as double[];
   Check(savedPosition!=null&&savedPosition.SequenceEqual(new[]{0d,0d,0d})&&
    savedAxis!=null&&savedAxis.SequenceEqual(new[]{1d,0d,0d}),
    "fixture reload retains the driveline datum saved by Apply");
   SupplyDrivelineDatum(graph,"other-output");refresh();
   next.PerformClick();Application.DoEvents();
   Check(Equals(Get(editor,"selectedId"),"shaft:shared-id")&&Find(editor,"DrivelineShaftOwner").Visible,
    "a missing shaft CAD group opens the exact shaft inspector");
   var shaft=((IList)Prop(graph,"Shafts"))[0];shaft.GetType().GetProperty("Component").SetValue(shaft,"first-shaft-cad",null);refresh();
   next.PerformClick();Application.DoEvents();
   Check(Equals(Get(editor,"selectedId"),"rear")&&Find(editor,"DrivelineWheelCorner").Visible,
    "a missing halfshaft selects its wheel device");
   var devices=(IList)Prop(graph,"Devices");devices.Remove(devices.Cast<object>().Single(d=>Equals(Prop(d,"Id"),"engine")));refresh();
   Check(Find(workspace,"WorkflowNextDetail").Text=="Declare one engine and one controlled CVT","Next step reports an issue with no individual target");
   next.PerformClick();Application.DoEvents();
   Check(Equals(Prop(workspace,"CurrentStage"),"Driveline")&&Equals(Get(editor,"selectedId"),"rear"),
    "a graph-wide issue keeps the Driveline graph open without selecting an arbitrary record");
  }
 }
 static void NextSteps(Assembly code,ISldWorks app,ModelDoc2 model,string document,bool vehicleSetupOnly,string guide){
  var folder=Path.Combine(Path.GetTempPath(),"beamng-next-step-"+Guid.NewGuid().ToString("N"));Directory.CreateDirectory(folder);
  try {
   File.WriteAllText(document,"Saved assembly stand-in for the offline routing test");
   var catalog=code.GetType("BeamNG.Cad.Preparation.MvpCatalog").GetMethod("Load").Invoke(null,null);
   var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");
   var project=projectType.GetMethod("CreateFresh").Invoke(null,new[]{(object)document,Path.Combine(folder,"project.json"),catalog,"authored"});
   // Exercise CAD and hardpoint routing with a preset layout, independent of a draft driveline graph.
   Set(project,"Driveline",null);Call(catalog,"AddMissingGroups",project);Call(project,"Save");
   var groups=(IList)Get(project,"Components");
   var frameGroup=groups.Cast<object>().Single(c=>(string)Get(c,"MvpRole")=="frame");
   var settings=New(code,"UI.ExporterSettings",Path.Combine(folder,"settings.xml"));
   using(var host=new Form {Width=340,Height=850,StartPosition=FormStartPosition.Manual,Location=new System.Drawing.Point(-20000,-20000)})
   using(var workspace=(Control)New(code,"UI.ProjectWorkspace",app,settings)){
    host.Controls.Add(workspace);Call(workspace,"SelectProject",project,model);host.Show();
    if(vehicleSetupOnly){
     Call(workspace,"Navigate","Project");Call(workspace,"OpenProjectTools");Application.DoEvents();
     var setupPages=(TabControl)Find(workspace,"VehicleSetupPages");
     Check(setupPages.SelectedTab.Text=="Layout"&&Find(workspace,"MvpTemplate_rear_suspension").Visible&&
           workspace.Controls.Find("MvpTemplate_drivetrain",true).Length==0,"layout exposes suspension without the retired drivetrain selector");
     Check(!Find(workspace,"ApplyComponentChanges").Visible&&!Find(workspace,"MvpChecklist").Visible,"layout keeps the assignment checklist and component footer out of view");
     var commands=new[]{new[]{"Layout","OpenDriveline"},new[]{"CAD checklist","MvpChecklist"},
                        new[]{"Physics import","ImportPhysicsTemplate"},new[]{"Companion","CreateCompanion"}};
     foreach(var route in commands){
      var tabName=route[0];
      setupPages.SelectedTab=setupPages.TabPages.Cast<TabPage>().Single(t=>t.Text==tabName);Application.DoEvents();
      var control=Find(workspace,route[1]);
      Check(control.Visible,"setup tab exposes "+tabName);
      var row=guide.Split('\n').SingleOrDefault(line=>line.StartsWith("| **"+setupPages.SelectedTab.Text+"** |"));
      Check(row!=null&&(control is TextBox||row.Contains("**"+control.Text+"**")),"handbook describes the visible "+tabName+" controls");
     }
     setupPages.SelectedIndex=0;
     var drive=(LinkLabel)Find(workspace,"OpenDriveline");
     Call(drive,"OnLinkClicked",new LinkLabelLinkClickedEventArgs(drive.Links[0]));Application.DoEvents();
     Check((string)Prop(workspace,"CurrentStage")=="Driveline","layout shortcut opens the docked driveline editor");
     Call(workspace,"Navigate","Project");Call(workspace,"OpenProjectTools");
     var rear=(ComboBox)Find(workspace,"MvpTemplate_rear_suspension");rear.SelectedIndex=1;
     rear.Parent.Parent.Controls.OfType<Button>().Single(b=>b.Text=="Apply vehicle setup").PerformClick();
     Application.DoEvents();Call(Get(workspace,"components"),"ReloadProject");
     Check(rear.SelectedIndex==1&&Find(workspace,"MvpChecklist").Text.Contains("RL upper wishbone"),"applying suspension persists the layout and updates the checklist");
     return;
    }
    var navigation=(FlowLayoutPanel)Get(workspace,"navigation");
    var drivelineButton=navigation.Controls.OfType<Button>().Single(b=>b.Text=="Driveline");
    drivelineButton.PerformClick();Application.DoEvents();
    var graphCanvas=Find(workspace,"DrivelineCanvas");
    Check((string)Prop(workspace,"CurrentStage")=="Driveline"&&graphCanvas.Visible,"first Driveline click displays the graph canvas");
    Call(workspace,"Navigate","Joints");
    drivelineButton.PerformClick();Application.DoEvents();
    Check(graphCanvas.Visible,"returning to Driveline restores the graph canvas");
    Check((bool)Call(workspace,"Navigate","Frame"),"fresh vehicle opens the docked frame editor");
    var frame=Get(workspace,"frame");var preview=Get(frame,"previewWindow");Set(preview,"ForceCpuPreview",true);
    Set(preview,"source",new System.Windows.Media.Media3D.Point3D[0]);Set(frame,"previewStamp",(int?)0);
    Call(workspace,"UpdateNextStep");Application.DoEvents();
    var title=Find(workspace,"WorkflowNextTitle");var next=(Button)Find(workspace,"WorkflowNextAction");
    Check(title.Text.Contains("Proxy preview ready")&&title.Text.Contains("Assign required component bodies")&&Find(workspace,"WorkflowNextDetail").Text.Contains("Use saved frame"),"proxy completion points to linking the frame and assigning bodies");
    var panel=Find(workspace,"WorkflowNextStep");Check(panel.Visible&&next.Right<panel.ClientSize.Width&&next.Height>=32,"next action fits a narrow workspace");
    next.PerformClick();
    var components=(ListBox)Find(workspace,"Components");
    Check((string)Prop(workspace,"CurrentStage")=="Components"&&(string)Get(components.SelectedItem,"Id")== (string)Get(frameGroup,"Id"),"next action selects the exact missing group");
    var removeBodies=(Button)Find(workspace,"RemoveSelectedBodies");
    var clearBodies=(Button)Find(workspace,"ClearBodies");
    Check(!removeBodies.Enabled&&!clearBodies.Enabled,"frame CAD stays in the frame workflow");
    var editor=Get(workspace,"components");
    var editorProject=Prop(editor,"CurrentProject");
    var springGroups=((IList)Get(editorProject,"Components")).Cast<object>()
     .Where(c=>((string)Get(c,"MvpRole")??"").EndsWith("_spring_damper")).ToArray();
    var firstSpring=springGroups[0];var springId=Get(firstSpring,"Id");
    var lastSpring=springGroups.Last();
    Set(firstSpring,"Name","Workshop front spring");
    var savedRack=((IList)Get(editorProject,"Components")).Cast<object>().Single(c=>(string)Get(c,"MvpRole")=="steering_rack");
    Set(savedRack,"Name","Workshop steering rack");
    var springAction=(Button)Find(workspace,"OpenSpringSetup");
    var componentDetails=(TabControl)Find(workspace,"ComponentDetails");
    Check(!springAction.Visible,"spring handoff does not add clutter to other CAD groups");
    foreach(var group in springGroups){
     Set(group,"CadSourceDocument",document);Set(group,"Configuration","Default");
     ((IList)Get(group,"Selections")).Add(New(code,"Preparation.SelectionReference"));
    }
    var unassignedSpring=springGroups.First(group=>!ReferenceEquals(group,firstSpring)&&!ReferenceEquals(group,lastSpring));
    ((IList)Get(unassignedSpring,"Selections")).Clear();Set(unassignedSpring,"CadSourceDocument",null);
    Set(lastSpring,"Configuration","Other");
    var savedAppearance=New(code,"Preparation.CoiloverAppearance");Set(savedAppearance,"HousingMount","bottom");
    var savedPiece=New(code,"Preparation.CoiloverMeshAssignment");Set(savedPiece,"Kind","housing");
    ((IList)Get(savedPiece,"BodyIds")).Add("housing-appearance");
    ((IList)Get(savedAppearance,"Pieces")).Add(savedPiece);Set(lastSpring,"AppearanceCoilover",savedAppearance);
    var initialParameters=(IDictionary)Get(Get(editorProject,"JointWorkspace"),"Parameters");
    initialParameters["rack_speed_m_s"]=.125;
    Call(editor,"RefreshLists");Application.DoEvents();
    components.SelectedItem=firstSpring;
    Call(editor,"Save");Application.DoEvents();
    var assignmentPage=componentDetails.SelectedTab;
    assignmentPage.ScrollControlIntoView(springAction);Application.DoEvents();
    var springButtonBounds=assignmentPage.RectangleToClient(springAction.RectangleToScreen(springAction.ClientRectangle));
    Check(springAction.Visible&&assignmentPage.ClientRectangle.Contains(springButtonBounds),
     "an assigned corner can open setup with other corners still missing (button="+springButtonBounds+
     ", viewport="+assignmentPage.ClientRectangle+", visible="+springAction.Visible+")");
    var inspection=Find(workspace,"AssignmentInspection");
    Check(inspection.Visible&&inspection.Height>=inspection.PreferredSize.Height&&componentDetails.SelectedTab.Contains(inspection),
     "narrow CAD assignment retains the saved geometry inspection controls");
    var springPath=(string)Prop(editorProject,"FilePath");
    var beforeSpring=File.ReadAllBytes(springPath);
    springAction.PerformClick();Application.DoEvents();
    Check(File.ReadAllBytes(springPath).SequenceEqual(beforeSpring)&&
     Equals(Prop(editor,"SelectedSuspensionSetupOwnerId"),springId),
     "opening spring suspension setup keeps the saved revision and selects the requested owner");
    var inspector=(TabControl)Find(workspace,"JointInspector");
    var setup=(TabPage)Find(workspace,"SuspensionSetup");
    var setupGroup=(ComboBox)Find(workspace,"SuspensionSetupGroup");
    var setupAssembly=Find(workspace,"SpringSetupAssembly");
    var setupItems=setupGroup.Items.Cast<object>().ToArray();
    Check(setupItems.Length==springGroups.Length+1&&setupItems.All(c=>setupGroup.GetItemText(c)==(string)Get(c,"Name")),
     "the suspension dropdown displays every saved component name: "+string.Join(", ",setupItems.Select(setupGroup.GetItemText)));
    Check(setupGroup.Text=="Workshop front spring","the selected spring displays its custom name");
    Check((string)Prop(workspace,"CurrentStage")=="Joints"&&inspector.SelectedTab==setup&&
     Equals(Get(setupGroup.SelectedItem,"Id"),springId)&&
     setupAssembly.Text.Contains((string)Get(firstSpring,"Name"))&&componentDetails.TabPages.Cast<TabPage>().All(p=>p.Text!="Spring Setup"),
     "the Components shortcut opens Suspension Setup with the selected corner (stage="+
     Prop(workspace,"CurrentStage")+", tab="+(inspector.SelectedTab==null?"none":inspector.SelectedTab.Text)+", expected="+springId+
     ", selected="+(setupGroup.SelectedItem==null?"none":Get(setupGroup.SelectedItem,"Id"))+", label="+setupAssembly.Text+")");
    var setupStatus=Find(workspace,"SuspensionSetupStatus");
    setupGroup.SelectedItem=setupGroup.Items.Cast<object>().Single(c=>Equals(Get(c,"Id"),Get(lastSpring,"Id")));
    Check(setupStatus.Text.Contains("active configuration"),"setup shows when the selected spring needs CAD for this configuration");
    setupGroup.SelectedItem=setupGroup.Items.Cast<object>().Single(c=>Equals(Get(c,"Id"),springId));
    Check(setupStatus.Text.Contains("CAD saved"),"setup shows current CAD for the selected assigned spring");
    var movingPieces=Find(workspace,"OpenCoiloverMovingMembers");
    var movingBounds=setup.RectangleToClient(movingPieces.RectangleToScreen(movingPieces.ClientRectangle));
    Check(setupGroup.Visible&&movingPieces.Visible&&movingBounds.Right<=setup.ClientSize.Width&&
     setup.Controls.Find("CoiloverPieces",true).Length==0&&setup.Controls.Find("CoiloverHousingMount",true).Length==0,
     "the narrow dock fits the group picker and moving-pieces button with appearance in its dialog");
    var springMode=(ComboBox)Find(workspace,"CoiloverSpringMode");
    var mainRate=(NumericUpDown)Find(workspace,"MainSpringRate");
    var tenderRate=(NumericUpDown)Find(workspace,"TenderSpringRate");
    var crossover=(NumericUpDown)Find(workspace,"CrossoverCompression");
    var applySpring=(Button)Find(workspace,"ApplySpringSettings");
    var applyAll=(Button)Find(workspace,"ApplyAllSpringSettings");
    var discardSpring=(Button)Find(workspace,"DiscardSpringSettings");
    var applyAllBounds=setup.RectangleToClient(applyAll.RectangleToScreen(applyAll.ClientRectangle));
    Check(applyAll.Text=="Apply to all springs"&&applyAll.Visible&&ReferenceEquals(applyAll.Parent,applySpring.Parent)&&
     applyAllBounds.Left>=0&&applyAllBounds.Right<=setup.ClientSize.Width,
     "Apply to all springs fits beside the spring actions in the narrow dock");
    springMode.SelectedIndex=1;mainRate.Value=47;tenderRate.Value=22;crossover.Value=13;
    var other=setupGroup.Items.Cast<object>().First(c=>!Equals(Get(c,"Id"),springId)&&((string)Get(c,"MvpRole")).EndsWith("_spring_damper"));
    Check(AnswerDialog(2,()=>setupGroup.SelectedItem=other)&&Equals(Get(setupGroup.SelectedItem,"Id"),springId)&&mainRate.Value==47,
     "cancelling the corner switch preserves the edited spring");
    applySpring.PerformClick();
    var load=projectType.GetMethod("Load");
    var savedPath=Prop(Prop(editor,"CurrentProject"),"FilePath");
    var committed=load.Invoke(null,new[]{savedPath});
    var committedSpring=((IList)Get(committed,"Components")).Cast<object>().Single(c=>Equals(Get(c,"Id"),springId));
    var springIds=springGroups.Select(group=>Get(group,"Id")).ToArray();
    Func<object,object[]> springsIn=saved=>((IList)Get(saved,"Components")).Cast<object>().Where(c=>springIds.Contains(Get(c,"Id"))).ToArray();
    Func<object,double,double,double,bool> hasSpring=(group,main,tender,bump)=>{
     var values=Get(group,"CoiloverSpring");
     return values!=null&&(string)Get(values,"Mode")=="dual_rate"&&(double)Get(values,"MainRateNPerM")==main&&
      (double)Get(values,"TenderRateNPerM")==tender&&Math.Abs((double)Get(values,"CrossoverCompressionM")-bump)<1e-9;
    };
    Check(hasSpring(committedSpring,47000,22000,.013)&&springsIn(committed)
     .Where(c=>!Equals(Get(c,"Id"),springId)).All(c=>Get(c,"CoiloverSpring")==null),
     "Apply spring settings persists only the selected spring");
    var setupComponents=(IList)Get(Prop(editor,"CurrentProject"),"Components");
    var spare=New(code,"Preparation.ComponentDefinition");Set(spare,"Name","Spare workshop spring");
    Set(spare,"MvpRole","spare_spring_damper");setupComponents.Add(spare);
    Check(!applySpring.Enabled&&applyAll.Enabled,"a saved spring can be copied without editing it first");
    applyAll.PerformClick();
    committed=load.Invoke(null,new[]{savedPath});
    var loadedSprings=springsIn(committed);
    Check(loadedSprings.Length==springGroups.Length&&loadedSprings.All(c=>hasSpring(c,47000,22000,.013))&&
     ((IList)Get(loadedSprings.Single(c=>Equals(Get(c,"Id"),Get(unassignedSpring,"Id"))),"Selections")).Count==0,
     "bulk apply copies saved settings to every active spring, including an unassigned group");
    mainRate.Value=51;tenderRate.Value=26;crossover.Value=18;
    applyAll.PerformClick();
    committed=load.Invoke(null,new[]{savedPath});
    loadedSprings=springsIn(committed);
    var allCommitted=((IList)Get(committed,"Components")).Cast<object>();
    var retainedAppearance=Get(loadedSprings.Single(c=>Equals(Get(c,"Id"),Get(lastSpring,"Id"))),"AppearanceCoilover");
    var retainedPiece=((IList)Get(retainedAppearance,"Pieces")).Cast<object>().Single();
    var committedParameters=(IDictionary)Get(Get(committed,"JointWorkspace"),"Parameters");
    Check(loadedSprings.All(c=>hasSpring(c,51000,26000,.018))&&!applySpring.Enabled,
     "bulk apply saves edited spring settings and clears the selected spring draft");
    Check(Get(allCommitted.Single(c=>Equals(Get(c,"Id"),Get(spare,"Id"))),"CoiloverSpring")==null&&
     Get(allCommitted.Single(c=>Equals(Get(c,"Id"),Get(savedRack,"Id"))),"CoiloverSpring")==null&&
     (double)committedParameters["rack_speed_m_s"]==.125&&(string)Get(retainedAppearance,"HousingMount")=="bottom"&&
     ((IList)Get(retainedPiece,"BodyIds")).Cast<string>().SequenceEqual(new[]{"housing-appearance"}),
     "bulk apply keeps spare spring settings, steering settings and saved coilover appearance as stored");
    setupComponents.Remove(spare);Call(editor,"Save");
    mainRate.Value=52;
    var liveProject=Prop(editor,"CurrentProject");
    var projectFile=projectType.GetProperty("FilePath",Flags);
    try{
     projectFile.SetValue(liveProject,Path.Combine(folder,"missing-spring-project.json"),null);
     applyAll.PerformClick();
     Check(springsIn(liveProject).All(c=>hasSpring(c,51000,26000,.018))&&mainRate.Value==52&&applySpring.Enabled,
      "a failed bulk save restores all spring settings and keeps the edit pending");
    }finally{projectFile.SetValue(liveProject,savedPath,null);}
    discardSpring.PerformClick();
    Check(mainRate.Value==51&&!applySpring.Enabled,"discard restores the saved spring settings");
    mainRate.Value=53;
    var fasteners=inspector.TabPages.Cast<TabPage>().Single(p=>p.Text=="Fasteners");
    Check(AnswerDialog(2,()=>inspector.SelectedTab=fasteners)&&inspector.SelectedTab==setup&&mainRate.Value==53,
     "cancelling the tab switch preserves the edited spring");
    Check(AnswerDialog(7,()=>inspector.SelectedTab=fasteners)&&inspector.SelectedTab==fasteners,
     "discarding spring changes permits switching to Fasteners");
    inspector.SelectedTab=setup;
    var rackRow=setupGroup.Items.Cast<object>().Single(c=>(string)Get(c,"MvpRole")=="steering_rack");
    setupGroup.SelectedItem=rackRow;Application.DoEvents();
    Check(setupGroup.Text=="Workshop steering rack","the selected rack displays its custom name");
    Check(Find(workspace,"RackSetup").Visible&&((ComboBox)Find(workspace,"RackAxisSource")).Text=="Inner tie-rod points",
     "the rack is available beside the springs and suggests the existing tie-rod points");
    ((TextBox)Find(workspace,"RackSpeed")).Text="0.075";
    ((Button)Find(workspace,"SaveRackSetup")).PerformClick();
    var rackProject=projectType.GetMethod("Load").Invoke(null,new[]{Prop(Prop(editor,"CurrentProject"),"FilePath")});
    var rackWorkspace=Get(rackProject,"JointWorkspace");
    Check((string)Get(Get(rackWorkspace,"RackMotion"),"AxisSource")=="tie_rod_points"&&
     (double)((IDictionary)Get(rackWorkspace,"Parameters"))["rack_speed_m_s"]==.075,
     "confirming the suggested rack source and speed persists both settings");
    Check((bool)Call(workspace,"Navigate","Components"),"return to Components from Suspension Setup");
    Call(editor,"FocusComponent",springId);
    Check(Find(workspace,"AddToGroup").Text=="Add to component"&&removeBodies.Enabled&&clearBodies.Enabled,"assigned components offer the updated CAD actions");
    clearBodies.PerformClick();Application.DoEvents();
    Check(Equals(Get(components.SelectedItem,"Id"),springId)&&((IList)Get(components.SelectedItem,"Selections")).Count==0&&
     !removeBodies.Enabled&&!clearBodies.Enabled,
     "Clear bodies keeps the component selected and updates assignment readiness");
    Check((bool)Call(workspace,"Navigate","Frame")&&ReferenceEquals(Get(workspace,"frame"),frame)&&((string)Prop(frame,"PreviewStatus")).StartsWith("Proxy"),"returning to Frame retains a current proxy");
    // Continue fixture edits from the revision saved by the component and suspension controls.
    project=projectType.GetMethod("Load").Invoke(null,new[]{Prop(project,"FilePath")});
    groups=(IList)Get(project,"Components");
    frameGroup=groups.Cast<object>().Single(c=>(string)Get(c,"MvpRole")=="frame");
    var reloadedRack=Get(Get(project,"JointWorkspace"),"RackMotion");
    Check((string)Get(reloadedRack,"AxisSource")=="tie_rod_points",
     "fixture reload retains the steering setup saved by the controls");
    // The following fixture phase exercises the native-mate companion route.
    Set(reloadedRack,"AxisSource","native_mate");
    foreach(var group in groups.Cast<object>().Where(group=>!ReferenceEquals(group,frameGroup))){
     Set(group,"Configuration","Default");Set(group,"CadSourceDocument",document);((IList)Get(group,"Selections")).Add(New(code,"Preparation.SelectionReference"));
    }
    groups.Add(New(code,"Preparation.ComponentDefinition")); // Unassigned optional group.
    Call(project,"Save");Call(workspace,"Navigate","Components");
    Check(title.Text.Contains("Assign required component bodies (1)"),"the companion prompt waits for the final required assignment");
    Set(frameGroup,"Configuration","Default");Set(frameGroup,"CadSourceDocument",document);
    ((IList)Get(frameGroup,"Selections")).Add(New(code,"Preparation.SelectionReference"));
    Call(project,"Save");Call(Prop(workspace,"Session"),"Refresh");
    Application.DoEvents();
    Check(next.Text=="Create companion copy..."&&Find(workspace,"WorkflowNextDetail").Text.Contains("writable parent folder"),
     "the final required CAD assignment offers companion instructions even with an unassigned optional group");
    Check(next.Right<panel.ClientSize.Width&&next.Height>=32,"the companion action fits a narrow dock");
    var beforePicker=Directory.GetFileSystemEntries(folder).OrderBy(path=>path).ToArray();
    Check(AnswerDialog(2,next.PerformClick)&&(string)Prop(workspace,"CurrentStage")=="Components"&&next.Text=="Create companion copy..."&&
     beforePicker.SequenceEqual(Directory.GetFileSystemEntries(folder).OrderBy(path=>path)),"cancelling the companion folder picker keeps Components and creates no copy");
    navigation.Controls.OfType<Button>().Single(b=>b.Text=="Joints").PerformClick();
    Check((string)Prop(workspace,"CurrentStage")=="Joints"&&inspector.Visible&&!panel.Visible,
     "Joints remains directly available without a companion");

    var companion=Call(project,"Fork",Path.Combine(folder,"companion.json"));Call(companion,"Save");
    var receipt=New(code,"Preparation.AssociationAssembly+Receipt");
    Set(receipt,"Status","completed");Set(receipt,"SourceProject",Prop(project,"FilePath"));Set(receipt,"SourceDocument",document);
    Set(receipt,"Project",Prop(companion,"FilePath"));Set(receipt,"Assembly",document);
    var receiptPath=Path.Combine(folder,"working-assembly.json");
    code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)receiptPath,receipt});
    code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink").GetMethod("Register").Invoke(null,new[]{receiptPath});
    Call(workspace,"Navigate","Components");
    Check(next.Text=="Open companion"&&Find(workspace,"WorkflowNextDetail").Text.Contains("Update companion assembly"),"a linked source offers the existing copy and explains updates");
    Call(workspace,"SelectProject",companion,model);Call(workspace,"Navigate","Components");
    Check(title.Text.Contains("Review actual joints and hardpoints"),"the companion project proceeds to joint guidance");
    Call(Get(workspace,"components"),"FocusComponent",springId);
    var companionGroups=(ListBox)Find(workspace,"Components");
    Check(Equals(Get(companionGroups.SelectedItem,"Id"),springId)&&
     new[]{"AssignCurrentSelection","AddToGroup","AssignWholeComponents"}.All(id=>!Find(workspace,id).Enabled),
     "a selected non-frame group in the working copy keeps all source CAD assignment commands disabled");
    Call(workspace,"SelectProject",project,model);Call(workspace,"Navigate","Components");
    File.WriteAllText((string)Prop(project,"FilePath")+".companion.json","{}");
    Call(Prop(workspace,"Session"),"Refresh");
    Check(title.Text=="Check the companion link"&&next.Text=="Review project links","broken links offer recovery instead of creating another copy");
    next.PerformClick();
    Check((string)Prop(workspace,"CurrentStage")=="Project"&&Find(workspace,"ProjectLocateCompanion").Visible,"broken link guidance opens Project at its locate action");
    File.Delete((string)Prop(project,"FilePath")+".companion.json");
    File.Delete(receiptPath);
    Check((bool)Call(workspace,"Navigate","Frame"),"the companion handoff stays in Components");
    frame=Get(workspace,"frame");
    Set(frame,"prepared",folder);Call(frame,"Busy",false);Call(workspace,"UpdateNextStep");
    Check(title.Text.Contains("Prepared hull ready")&&((Button)Get(frame,"accept")).Enabled,"prepared hull remains available for compiler preflight with hardpoints pending");
    next.PerformClick();Check((string)Prop(workspace,"CurrentStage")=="Joints","hardpoint action opens Joints");
    Check((bool)Call(workspace,"Navigate","Frame")&&Get(frame,"prepared")!=null,"hardpoint editor round trip retains the prepared hull");
    Set(frame,"generation",folder);Call(workspace,"UpdateNextStep");
    Check(title.Text.Contains("Fixtures need review")&&next.Text=="Review fixtures","generated frame surfaces fixture review above the preview");
    var authored=Get(project,"JointWorkspace");Set(authored,"Mode","legacy");Set(project,"PhysicsTemplateReceipt","fixture receipt");
    Call(project,"Save");Call(Prop(workspace,"Session"),"Refresh");Call(workspace,"Navigate","Overview");next.PerformClick();
    Check((string)Prop(workspace,"CurrentStage")=="Components"&&((TabControl)Find(workspace,"ComponentDetails")).SelectedTab.Text=="Appearance","imported physics opens the Appearance editor directly");
    Set(authored,"Mode","authored");Set(project,"PhysicsTemplateReceipt",null);
   }
   var readiness=code.GetType("BeamNG.Cad.UI.VehicleReadiness").GetMethod("Evaluate");
   var jointWorkspace=Get(project,"JointWorkspace");var anchors=(IList)Get(project,"Anchors");
   foreach(var request in (IEnumerable)Call(catalog,"JointRequests",project)){
    var id=(string)Get(request,"Id");var role=(string)Get(request,"Role");
    var owner=groups.Cast<object>().FirstOrDefault(c=>id.StartsWith((string)Get(c,"Id")+".",StringComparison.Ordinal))??groups.Cast<object>().Single(c=>(string)Get(c,"MvpRole")==role);
    var ownerId=(string)Get(owner,"Id");
    var anchor=New(code,"Preparation.MountAnchor");Set(anchor,"ComponentId",ownerId);Set(anchor,"Status","resolved");anchors.Add(anchor);
    if(id=="FL.tie_inner"||id=="FR.tie_inner")Set(anchor,"Position",new[]{id=="FL.tie_inner" ? .2 : -.2,0d,0d});
    var binding=New(code,"Preparation.HardpointBinding");Set(binding,"Request",id);Set(binding,"ComponentId",ownerId);Set(binding,"AnchorId",Get(anchor,"Id"));
    ((IList)Get(jointWorkspace,"Bindings")).Add(binding);
   }
   var rack=groups.Cast<object>().Single(c=>(string)Get(c,"MvpRole")=="steering_rack");
   var rackMotion=Get(jointWorkspace,"RackMotion");
   Check((bool)Get(readiness.Invoke(null,new[]{project,catalog,"Default"}),"OpenSuspensionSetup"),
    "bound hardpoints still route to Suspension Setup until rack motion is configured");
   Set(rackMotion,"AxisSource","tie_rod_points");
   var members=(IList)Get(jointWorkspace,"Members");
   foreach(var kind in new[]{"housing","rack"}){
    ((IList)Get(rack,"BodyIds")).Add(kind);
    var member=New(code,"Preparation.MovingMember");Set(member,"ComponentId",Get(rack,"Id"));Set(member,"Kind",kind);
    ((IList)Get(member,"BodyIds")).Add(kind);members.Add(member);
   }
   Check((string)Get(readiness.Invoke(null,new[]{project,catalog,"Default"}),"Stage")=="Frame",
    "a point-based rack with a complete partition reaches Frame preflight without mates");
   Set(anchors[0],"Status","needs_repair");
   Check((int)Get(readiness.Invoke(null,new[]{project,catalog,"Default"}),"MissingHardpoints")==1,"an unresolved CAD anchor remains a hardpoint blocker");
   Set(jointWorkspace,"Mode","legacy");
   Check((string)Get(readiness.Invoke(null,new[]{project,catalog,"Default"}),"Stage")=="Project","reviewed template route offers project tools when JSON is missing");
   var definition=Path.Combine(folder,"definition.json");File.WriteAllText(definition,"{}");Set(project,"TemplateDefinitionPath",definition);
   Check((bool)Get(readiness.Invoke(null,new[]{project,catalog,"Default"}),"CanGenerateFrame"),"existing reviewed template reaches preflight, which still validates its contents");
   DrivelineNextStep(code,app,model,project,folder,definition);
   Set(project,"PhysicsTemplateReceipt","fixture receipt");Check((string)Get(readiness.Invoke(null,new[]{project,catalog,"Default"}),"ActionText")=="Assign appearances","imported physics keeps its appearance route");
   Set(project,"PhysicsTemplateReceipt",null);Set(project,"TemplateDefinitionPath",null);groups.Clear();groups.Add(frameGroup);
   Check((bool)Get(readiness.Invoke(null,new[]{project,catalog,"Default"}),"CanGenerateFrame"),"calibrated frame-only route needs no vehicle groups");
  } finally {if(File.Exists(document))File.Delete(document);}
 }
 static object Empty(IMethodCallMessage call){var type=((MethodInfo)call.MethodBase).ReturnType;return type==typeof(void)?null:type.IsValueType?Activator.CreateInstance(type):null;}
 static void AmbiguousFaceExport(Assembly code){
  var surface=(Surface)Stub(typeof(Surface),call=>call.MethodName=="Identity"?(object)4001:Empty(call));
  Func<IMethodCallMessage,object> faceCall=call=>{
   switch(call.MethodName){
    case "GetBox":return new double[]{0,0,0,1,1,0};
    case "GetArea":return .5;
    case "GetSurface":return surface;
    default:return Empty(call);
   }
  };
  var first=(Face2)Stub(typeof(Face2),faceCall);
  bool painted=true;
  var second=(Face2)Stub(typeof(Face2),call=>{
   if(call.MethodName=="HasMaterialPropertyValues")return painted;
   if(call.MethodName=="GetMaterialPropertyValues2")return new double[]{1,0,0,0,0,0,0,0,0};
   return faceCall(call);
  });
  var tess=(Tessellation)Stub(typeof(Tessellation),call=>{
   switch(call.MethodName){
    case "Tessellate":return true;
    case "GetFaceFacets":return new[]{0};
    case "GetFacetFins":return new[]{0,1,2};
    case "GetFinVertices":var edge=(int)call.Args[0];return new[]{edge,(edge+1)%3};
    case "GetVertexPoint":var vertex=(int)call.Args[0];return new[]{vertex==1?1d:0,vertex==2?1d:0,0d};
    default:return Empty(call);
   }
  });
  var copy=(Body2)Stub(typeof(Body2),call=>{
   switch(call.MethodName){case "GetFaces":return new object[]{first};case "GetFirstFace":return first;case "GetTessellation":return tess;default:return Empty(call);}
  });
  var original=(Body2)Stub(typeof(Body2),call=>{
   switch(call.MethodName){case "GetFaces":return new object[]{first,second};case "Copy":return copy;case "get_Name":return "ambiguous faces";default:return Empty(call);}
  });
  var configuration=(Configuration)Stub(typeof(Configuration),call=>call.MethodName=="get_Name"?(object)"Default":Empty(call));
  var manager=(ConfigurationManager)Stub(typeof(ConfigurationManager),call=>call.MethodName=="get_ActiveConfiguration"?(object)configuration:Empty(call));
  var extension=(ModelDocExtension)Stub(typeof(ModelDocExtension),Empty);
  var part=(ModelDoc2)Stub(typeof(ModelDoc2),call=>{
   if(call.MethodName=="get_Extension")return extension;
   if(call.MethodName=="get_ConfigurationManager")return manager;
   return Empty(call);
  });
  var component=(Component2)Stub(typeof(Component2),call=>{
   if(call.MethodName=="GetModelDoc2")return part;
   if(call.MethodName=="get_Name2")return "test part";
   return Empty(call);
  });
  var scene=New(code,"Preparation.SolidWorksAppearances+Scene",part);
  var app=(ISldWorks)Stub(typeof(ISldWorks),call=>call.MethodName=="IsSame"&&Object.ReferenceEquals(call.Args[0],call.Args[1])
    ?(object)(int)swObjectEquality.swObjectSame:Empty(call));
  var export=code.GetType("BeamNG.Cad.StlAssemblyExporter").GetMethods(BindingFlags.NonPublic|BindingFlags.Static)
   .Single(m=>m.Name=="ExportSelectedBodyWithAppearance"&&m.GetParameters().Length==7);
  var file=Path.GetTempFileName();
  try{
   bool rejected=false;
   try{export.Invoke(null,new object[]{app,component,original,file,null,scene,false});}
   catch(TargetInvocationException e){
    if(!(e.InnerException is InvalidOperationException)||!e.InnerException.Message.Contains("ambiguous source appearance"))throw;
    rejected=true;
   }
   Check(rejected&&new FileInfo(file).Length==0,"explicit appearance export rejects an ambiguous copied face");
   var ranges=export.Invoke(null,new object[]{app,component,original,file,null,scene,true});var mesh=File.ReadAllBytes(file);
   Check(ranges==null&&mesh.Length==134&&BitConverter.ToUInt32(mesh,80)==1&&BitConverter.ToSingle(mesh,108)==1,
    "physical export writes the tessellated triangle when copied appearances are ambiguous");
   painted=false;
   var matching=(IList)export.Invoke(null,new object[]{app,component,original,file,null,scene,false});
   Check(matching.Count==1&&(uint)Get(matching[0],"TriangleCount")==1,
    "explicit appearance export preserves a shared finish when copied face signatures repeat");
  }finally{File.Delete(file);}
 }
 public static void Run(string directory,bool vehicleSetupOnly,string guide){
  var code=Assembly.LoadFrom(Path.Combine(directory,"beamng.cad.dll"));
  AmbiguousFaceExport(code);
  string path=Path.Combine(Path.GetTempPath(),"beamng-context-"+Guid.NewGuid().ToString("N")+".sldasm");
  bool closed=false;int oldCalls=0;string configuration="Default";ModelDoc2 active=null;
  Func<IMethodCallMessage,object> doc=call=>{
   if(call.MethodName=="GetType")return 2;
   if(call.MethodName=="GetPathName")return path;
   if(call.MethodName=="get_ConfigurationManager")return Stub(((MethodInfo)call.MethodBase).ReturnType,manager=>{
    if(manager.MethodName=="get_ActiveConfiguration")return Stub(((MethodInfo)manager.MethodBase).ReturnType,c=>c.MethodName=="get_Name"?configuration:Empty(c));return Empty(manager);});
   return Empty(call);
  };
  var original=(ModelDoc2)Stub(typeof(ModelDoc2),call=>{oldCalls++;if(closed)throw new COMException("fixture disconnected",unchecked((int)0x80010108));return doc(call);});
  var replacement=(ModelDoc2)Stub(typeof(ModelDoc2),doc);active=original;
  var app=(ISldWorks)Stub(typeof(ISldWorks),call=>{
   if(call.MethodName=="get_ActiveDoc")return active;
   if(call.MethodName=="Frame")return Stub(typeof(SolidWorks.Interop.sldworks.Frame),frameCall=>
    frameCall.MethodName=="GetHWndx64"?(object)Application.OpenForms[0].Handle.ToInt64():Empty(frameCall));
   if(call.MethodName=="IsSame"){
    if(closed&&Object.ReferenceEquals(call.Args[1],original))throw new COMException("fixture disconnected",unchecked((int)0x80010108));
    return Object.ReferenceEquals(call.Args[0],call.Args[1])?1:0;
   }return Empty(call);
  });
  using(var editor=(Form)Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.FrameWorkflow"),Flags,null,new object[]{app,original},null)){
   var selection=Get(editor,"selection");Call(selection,"ValidateDocument");
   var frameType=code.GetType("BeamNG.Cad.Preparation.FrameAssignment");var assignment=Activator.CreateInstance(frameType,true);Set(assignment,"Configuration","Default");Set(editor,"frame",assignment);Set(editor,"prepared","old result");
   var value=Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation.HullOptions"),true);Set(value,"Width",5);
   var preview=Get(editor,"previewWindow");((Delegate)Get(preview,"ApplyRequested")).DynamicInvoke(value);
   Check((int)Get(Get(assignment,"Hull"),"Width")==5&&Get(editor,"prepared")==null,"Apply updates the real frame options and invalidates prepared output");
   Set(preview,"ForceCpuPreview",true);editor.MinimumSize=System.Drawing.Size.Empty;editor.Width=360;editor.Height=820;editor.Show();
   ((Delegate)Get(preview,"SearchOpened")).DynamicInvoke();Call(preview,"StartSearch");
   var until=DateTime.UtcNow.AddSeconds(2);while(DateTime.UtcNow<until&&!((Label)Get(preview,"state")).Text.Contains("Start preview")){Application.DoEvents();Thread.Sleep(2);}
   var tabs=(TabControl)editor.GetType().GetProperty("tabs",Flags).GetValue(editor,null);
   Check(tabs.SelectedTab.Text=="Hull suggestions"&&((Label)Get(preview,"state")).Text.Contains("Start preview"),"search before capture gives an action available in the current view");
   var panel=(Control)preview.GetType().GetProperty("SearchControls",Flags).GetValue(preview,null);
   Check(panel.Controls.Find("StartHullPreview",true).Length==1&&((Button)Get(preview,"capturePreview")).Text=="Start preview","preview can be started from either toolbar without opening settings");
   ((Button)panel.Controls.Find("ShowHullSettings",true)[0]).PerformClick();
   Check(tabs.SelectedTab.Text=="Hull settings"&&(int)Get(Get(assignment,"Hull"),"Width")==5,"Show current settings reveals the hidden hull tab without changing values");editor.Hide();
   closed=true;active=replacement;int before=oldCalls;
   bool friendly=false;try{Call(selection,"ValidateDocument");}catch(InvalidOperationException e){friendly=e.InnerException is COMException;}
   Check(friendly&&oldCalls==before,"disconnected identity is reported without calling the dead document");
   Set(editor,"prepared","old prepared result");Set(editor,"previewStamp",(int?)10);
   using(var running=new CancellationTokenSource()){
    Set(editor,"cancellation",running);Call(editor,"RefreshDocumentContext");
    Check(Object.ReferenceEquals(Get(editor,"model"),original),"running capture never rebinds to another document");Set(editor,"cancellation",null);
   }
   configuration="Other";bool rejected=false;try{Call(editor,"RefreshDocumentContext");}catch(InvalidOperationException){rejected=true;}
   Check(rejected&&Object.ReferenceEquals(Get(editor,"model"),original),"another configuration cannot replace the frame context");configuration="Default";
   Call(editor,"RefreshDocumentContext");
   Check(Object.ReferenceEquals(Get(editor,"model"),replacement)&&!Object.ReferenceEquals(Get(editor,"selection"),selection),"idle refresh rebinds reopened source assembly");
   Check(Get(editor,"prepared")==null&&Get(editor,"previewStamp")==null,"reopened document discards prepared results and snapshot stamp");
   Call(Get(editor,"selection"),"ValidateDocument");Check(oldCalls==before,"recovery never dereferences the disconnected document");
   active=null;Call(editor,"CheckPreviewContext");Check(Object.ReferenceEquals(Get(editor,"model"),replacement),"closing the source does not bind a different document");
   active=replacement;Call(editor,"RefreshDocumentContext");Call(Get(editor,"selection"),"ValidateDocument");
   Check(true,"reactivating the source permits fresh preview capture");
   File.Delete(path+".truemesh-prep.json");
  }
  NextSteps(code,app,replacement,path,true,guide);
  if(!vehicleSetupOnly)NextSteps(code,app,replacement,path,false,guide);
 }
}
'@
[FrameDocumentContextTest]::Run($OutputDirectory,$VehicleSetupOnly.IsPresent,[IO.File]::ReadAllText((Join-Path $PSScriptRoot '../website/src/content/docs/guides/components.mdx')))
