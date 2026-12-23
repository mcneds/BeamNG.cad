param([string]$OutputDirectory=(Join-Path $PSScriptRoot '..\beamng.cad\bin\bulk-material'),[switch]$TestPicker,[switch]$PickerOnly,[string]$FixtureDirectory,[string]$Gate,[switch]$CompileOnly)
$ErrorActionPreference='Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = if (!$CompileOnly) { Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -AttachSingle }
try {
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
$existing=@(Get-Process SLDWORKS -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
$root=if($FixtureDirectory){(Resolve-Path -LiteralPath $FixtureDirectory).Path}else{Join-Path $OutputDirectory ('bulk-material-test-'+[Guid]::NewGuid().ToString('N'))}
[void][IO.Directory]::CreateDirectory($root)
$refs=@('System.Core','System.Windows.Forms','System.Drawing',(Join-Path $OutputDirectory 'SolidWorks.Interop.sldworks.dll'),(Join-Path $OutputDirectory 'SolidWorks.Interop.swconst.dll'))
foreach($file in @('SolidWorks.Interop.sldworks.dll','SolidWorks.Interop.swconst.dll')){[void][Reflection.Assembly]::LoadFrom((Join-Path $OutputDirectory $file))}
$source=@'
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections;
using System.Collections.Generic;
using System.Diagnostics;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
public static class BulkMaterialsSmoke {
 static ISldWorks currentApp;
 static bool isolated;
 [DllImport("user32.dll")] static extern bool IsWindowVisible(IntPtr window);
 [DllImport("user32.dll")] static extern bool ShowWindow(IntPtr window,int command);
 [DllImport("user32.dll",CharSet=CharSet.Unicode)] static extern IntPtr GetProp(IntPtr window,string name);
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);Console.WriteLine("PASS "+message);}
 static void Box(ModelDoc2 part,double x){
  part.ClearSelection2(true);Check(part.Extension.SelectByID2("Front Plane","PLANE",0,0,0,false,0,null,0),"sketch plane");
  part.SketchManager.InsertSketch(true);part.SketchManager.CreateCornerRectangle(x,0,0,x+.1,.1,0);part.SketchManager.InsertSketch(true);
  Check(part.FeatureManager.FeatureExtrusion2(true,false,false,0,0,.1,.1,false,false,false,false,0,0,false,false,false,false,false,true,true,0,0,false)!=null,"fixture body");
 }
 static void Sheet(ModelDoc2 part,double x){
  part.ClearSelection2(true);
  Check(part.Extension.SelectByID2("Front Plane","PLANE",0,0,0,false,0,null,0),"sheet plane");
  part.SketchManager.InsertSketch(true);part.SketchManager.CreateCornerRectangle(x,0,0,x+.2,.3,0);
  var name=((Feature)part.GetActiveSketch2()).Name;
  part.SketchManager.InsertSketch(true);part.ClearSelection2(true);
  Check(part.Extension.SelectByID2(name,"SKETCH",0,0,0,false,1,null,0)&&part.InsertPlanarRefSurface(),"native planar sheet");
 }
 static void Save(ModelDoc2 doc,string path){int e=0,w=0;Check(doc.Extension.SaveAs(path,0,1,null,ref e,ref w),"fixture saved");}
 static void Activate(ISldWorks app,ModelDoc2 doc){int e=0;Check(app.ActivateDoc3(doc.GetTitle(),false,0,ref e)!=null,"activate fixture");}
 static string Material(Body2 body,string config){string db;return body.GetMaterialPropertyName(config,out db);}
 static object Invoke(object instance,string method,params object[] args){return instance.GetType().GetMethod(method).Invoke(instance,args);}
 static object Apply(object service,object choice,Action<int,int,string> progress,CancellationToken token,bool expectWrites=true){
  var app=currentApp;var doc=(ModelDoc2)app.ActiveDoc;
  var frame=new IntPtr(((Frame)app.Frame()).GetHWndx64());
  // Fixture construction can hide a newly launched frame while closing its
  // source part. A material button is normally invoked from a visible GUI.
  if(isolated)ShowWindow(frame,5);
  var visible=IsWindowVisible(frame);var redraw=GetProp(frame,"SysSetRedraw");var command=app.CommandInProgress;
  var oldTree=doc.FeatureManager.EnableFeatureTree;var oldTreeWindow=doc.FeatureManager.EnableFeatureTreeWindow;var oldGraphics=((ModelView)doc.ActiveView).EnableGraphicsUpdate;
  Action<int,int,string> checkedProgress=(done,total,label)=>{
   if(expectWrites && done==1){
    Check(GetProp(frame,"SysSetRedraw")!=IntPtr.Zero,"automated assignment holds frame redraw (initial visible="+visible+", redraw="+redraw+")");
    var active=(ModelDoc2)app.ActiveDoc;
    var tree=active.FeatureManager.EnableFeatureTree;var treeWindow=active.FeatureManager.EnableFeatureTreeWindow;var graphics=((ModelView)active.ActiveView).EnableGraphicsUpdate;
    Check(!tree && !treeWindow && !graphics,"part updates paused (tree="+tree+", window="+treeWindow+", graphics="+graphics+")");
    Check(Application.OpenForms.Cast<Form>().Any(f=>f.Text=="beamng.cad material update" && IsWindowVisible(f.Handle)),"workspace cover hides native document transitions");
   }
   if(progress!=null)progress(done,total,label);
  };
  var task=(Task)Invoke(service,"ApplyAsync",choice,checkedProgress,token);
  while(!task.IsCompleted){Application.DoEvents();Thread.Sleep(5);}
  task.GetAwaiter().GetResult();
  var appliedResult=task.GetType().GetProperty("Result").GetValue(task,null);
  Console.WriteLine("UI_RESTORE_RESULT="+appliedResult.GetType().GetProperty("Summary").GetValue(appliedResult,null));
  foreach(var detail in (IEnumerable)Field(appliedResult,"Diagnostics"))Console.WriteLine(detail);
  Check(IsWindowVisible(frame)==visible && GetProp(frame,"SysSetRedraw")==redraw && app.CommandInProgress==command,"frame visibility, redraw and command state restored (visible="+visible+"/"+IsWindowVisible(frame)+", redraw="+redraw+"/"+GetProp(frame,"SysSetRedraw")+", command="+command+"/"+app.CommandInProgress+")");
  Check(app.ActiveDoc==doc && doc.FeatureManager.EnableFeatureTree==oldTree && doc.FeatureManager.EnableFeatureTreeWindow==oldTreeWindow && ((ModelView)doc.ActiveView).EnableGraphicsUpdate==oldGraphics,
   "assembly display restored (active="+(app.ActiveDoc==doc)+", tree="+oldTree+"/"+doc.FeatureManager.EnableFeatureTree+", window="+oldTreeWindow+"/"+doc.FeatureManager.EnableFeatureTreeWindow+", graphics="+oldGraphics+"/"+((ModelView)doc.ActiveView).EnableGraphicsUpdate+")");
  Check(!Application.OpenForms.Cast<Form>().Any(f=>f.Text=="beamng.cad material update"),"workspace cover removed after assignment or failure");
  return appliedResult;
 }
 static object Field(object o,string name){return o.GetType().GetField(name).GetValue(o);}
 static string Ref(ModelDoc2 doc,object item){return Convert.ToBase64String((byte[])doc.Extension.GetPersistReference3(item));}
 static object Resolve(ModelDoc2 doc,string reference){int error;var item=doc.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out error);Check(item!=null && error==0,"persistent fixture reference resolves");return item;}
 static void ComponentTargets(Type selectionType,ISldWorks app,ModelDoc2 assembly,Body2[] bodies,object saved){
  var selection=Activator.CreateInstance(selectionType,app,assembly,true);
  var resolve=selectionType.GetMethod("ComponentMaterialBodies",BindingFlags.Instance|BindingFlags.NonPublic);
  var ids=(System.Collections.Generic.List<string>)Invoke(selection,"BodyIds",saved);
  Check(bodies[0].Select2(false,null),"select one owned body");
  var targets=(IList)resolve.Invoke(selection,new object[]{saved,ids,true});
  Check(targets.Count==1 && ((Tuple<Component2,Body2>)targets[0]).Item2.Name==bodies[0].Name,"component current-selection action targets only the selected owned body");
  Check(((IList)resolve.Invoke(selection,new object[]{saved,ids,false})).Count==2,"component saved action targets all owned solids");
  Check(((SelectionMgr)assembly.SelectionManager).GetSelectedObjectCount2(-1)==1,"component preflight preserves current CAD selection");
  try {resolve.Invoke(selection,new object[]{saved,ids.Take(1).ToList(),false});throw new Exception("Expected changed ownership to be rejected");}
  catch(TargetInvocationException e){Check(e.InnerException.Message.Contains("ownership changed"),"component action rejects stale saved body IDs");}
  Check(bodies[2].Select2(true,null),"add an unowned body to CAD selection");
  try {resolve.Invoke(selection,new object[]{saved,ids,true});throw new Exception("Expected unowned body to be rejected");}
  catch(TargetInvocationException e){Check(e.InnerException.Message.Contains("belonging to this component"),"component action rejects mixed owned and unowned selections");}
  Check(bodies[0].Select2(false,null) && bodies[1].Select2(true,null),"restore the fixture's two-body selection");
 }
 static void Normalization(object selection,ModelDoc2 assembly,Component2 component,Component2 duplicate,Component2 unrelated){
  object info;var bodies=((object[])component.GetBodies3(0,out info)).Cast<Body2>().ToArray();
  assembly.ClearSelection2(true);
  var faces=((object[])bodies[0].GetFaces()).Cast<Face2>().Take(2).ToArray();
  Check(((Entity)faces[0]).Select4(false,null) && ((Entity)faces[1]).Select4(true,null) && bodies[0].Select2(true,null),"overlapping faces and body selected");
  var captured=Invoke(selection,"Capture");
  Check(((IList)Field(captured,"Selections")).Count==1 && ((IList)Invoke(selection,"MaterialBodies",captured)).Count==1,"faces select exactly their owning body and overlaps deduplicate");
  var faceReference=Ref(assembly,faces[0]);
  Feature folder=null;
  for(var feature=component.FirstFeature() as Feature;feature!=null;feature=feature.GetNextFeature() as Feature)
   if(feature.GetTypeName2()=="SolidBodyFolder"){folder=feature;break;}
  Check(folder!=null && folder.Select2(false,0),"component body folder selected");
  Check(((Entity)faces[0]).Select4(true,null),"overlapping face added to folder");
  captured=Invoke(selection,"Capture");
  Check(((IList)Field(captured,"Selections")).Count==3 && ((IList)Invoke(selection,"MaterialBodies",captured)).Count==3,"body folder retains its three bodies without duplicate face");
  // Component references survive loading state changes; the face reference must
  // also survive so a lightweight pick cannot silently expand to the whole part.
  component.Select4(false,null,false);var componentFrame=Invoke(selection,"Capture");
  var reference=Ref(assembly,component);var otherReference=Ref(assembly,unrelated);
  assembly.ClearSelection2(true);
  var loadingResult=component.SetSuppression2(1);component=(Component2)Resolve(assembly,reference);
  Check(component.GetSuppression2()==1 || component.GetSuppression2()==4,"fixture is genuinely lightweight (native result "+loadingResult+", state "+component.GetSuppression2()+")");
  bool rejected=false;try{Invoke(selection,"ReadMaterials",componentFrame);}catch(TargetInvocationException e){rejected=e.InnerException.Message.Contains("lightweight (not suppressed)");}
  Check(rejected && (component.GetSuppression2()==1 || component.GetSuppression2()==4),"material refresh leaves lightweight component untouched and labels it accurately");
  unrelated=(Component2)Resolve(assembly,otherReference);unrelated.SetSuppression2(1);unrelated=(Component2)Resolve(assembly,otherReference);var otherState=unrelated.GetSuppression2();
  Check(otherState==1 || otherState==4,"unrelated control component is lightweight");
  Check(((Entity)Resolve(assembly,faceReference)).Select4(false,null),"lightweight face selected");
  captured=Invoke(selection,"Capture");
  Check(((SelectionMgr)assembly.SelectionManager).GetSelectedObjectCount2(-1)==1,"loading preserves the original face selection");
  Check(((IList)Field(captured,"Selections")).Count==1 && ((IList)Invoke(selection,"MaterialBodies",captured)).Count==1,"lightweight face resolves to only its original body");
  component=(Component2)Resolve(assembly,reference);unrelated=(Component2)Resolve(assembly,otherReference);
  Check(component.GetSuppression2()==2 || component.GetSuppression2()==3,"selected lightweight component resolved");
  Check(unrelated.GetSuppression2()==otherState,"unrelated component loading state preserved");
  assembly.ClearSelection2(true);component.SetSuppression2(0);
  rejected=false;try{Invoke(selection,"MaterialBodies",componentFrame);}catch(TargetInvocationException e){rejected=e.InnerException.Message.Contains("genuinely suppressed");}
  Check(rejected && component.GetSuppression2()==0,"explicitly suppressed target rejected without unsuppressing");
  component.SetSuppression2(3);assembly.ClearSelection2(true);
 }
 static T PickerControl<T>(Form picker,string name) where T:Control {
  var control=picker.Controls.Find(name,true).SingleOrDefault() as T;
  Check(control!=null,"picker exposes "+name);
  return control;
 }
 static void ExercisePicker(ISldWorks app,ModelDoc2 assembly,string material,string action,Action open,Func<string> diagnostics=null,Action<Form> inspect=null){
  var documents=app.GetDocumentCount();
  var created=0;
  var events=(DSldWorksEvents_Event)app;
  DSldWorksEvents_FileNewNotify2EventHandler onNew=(doc,type,template)=>{created++;return 0;};
  var seen=false;
  Exception automationError=null;
  using(var timer=new System.Windows.Forms.Timer {Interval=25}){
   timer.Tick+=(sender,args)=>{
    var picker=Application.OpenForms.Cast<Form>().SingleOrDefault(form=>form.Name=="MaterialPicker" && form.Visible);
    if(picker==null)return;
    timer.Stop();
    seen=true;
    try{
     Check(app.ActiveDoc==assembly && app.GetDocumentCount()==documents,"picker leaves the active assembly and document count alone");
     if(inspect!=null)inspect(picker);
     var search=PickerControl<TextBox>(picker,"MaterialPickerSearch");
     var choices=PickerControl<ListView>(picker,"MaterialPickerChoices");
     var all=choices.Items.Count;
     search.Text=material;
     Check(choices.Items.Count>0 && choices.Items.Count<all,"search narrows the registered catalogue");
     var choice=choices.Items.Cast<ListViewItem>().Single(row=>row.Text==material &&
      row.SubItems[2].Text.IndexOf("solidworks materials",StringComparison.OrdinalIgnoreCase)>=0);
     choice.Selected=true;
     if(action=="apply"){
      var apply=PickerControl<Button>(picker,"MaterialPickerApply");
      Check(apply.Enabled,"selecting a material enables Apply");
      apply.PerformClick();
     }else if(action=="cancel"){
      PickerControl<Button>(picker,"MaterialPickerCancel").PerformClick();
     }else picker.Close();
    }catch(Exception error){automationError=error;picker.Close();}
   };
   events.FileNewNotify2+=onNew;
   try{
    timer.Start();
    open();
    var deadline=DateTime.UtcNow.AddSeconds(15);
    while(!seen && DateTime.UtcNow<deadline){Application.DoEvents();Thread.Sleep(10);}
   }finally{events.FileNewNotify2-=onNew;}
  }
  if(automationError!=null)throw automationError;
  if(!seen)throw new InvalidOperationException("Add-in picker did not open."+(diagnostics==null?"":System.Environment.NewLine+diagnostics()));
  Check(seen,"add-in picker opened");
  Check(created==0,"picker created no SolidWorks documents");
 }
 static void Workflow(Assembly code,ISldWorks app,ModelDoc2 assembly,object selection){
  var saved=Invoke(selection,"Capture");
  assembly.ClearSelection2(true);
  var type=code.GetType("BeamNG.Cad.UI.FrameWorkflow");
  using(var form=(Form)Activator.CreateInstance(type,app,assembly)){
   var handle=form.Handle;var flags=BindingFlags.Instance|BindingFlags.NonPublic;
   var open=type.GetMethod("SetMaterials",flags);
   type.GetField("frame",flags).SetValue(form,saved);
   type.GetField("generation",flags).SetValue(form,"saved-generation-sentinel");
   var before=Invoke(selection,"ReadMaterials",saved);
   var fingerprint=(string)Invoke(before,"Fingerprint");
   var target=(Tuple<Component2,Body2>)((IList)Invoke(selection,"MaterialBodies",saved))[0];
   var document=target.Item1.GetPathName().ToUpperInvariant();
   var configuration=target.Item1.ReferencedConfiguration;
   var bodyName=target.Item2.Name;
   var notify=type.GetMethod("OnComponentMaterialsChanged",flags);
   notify.Invoke(form,new object[]{
    new[]{Tuple.Create(document,configuration,bodyName).ToValueTuple()},assembly.GetUpdateStamp()});
   Check(type.GetField("generation",flags).GetValue(form)==null,"Components material change to a saved frame body invalidates its generation");
   type.GetField("generation",flags).SetValue(form,"saved-generation-sentinel");
   notify.Invoke(form,new object[]{
    new[]{Tuple.Create(document,configuration,"unrelated-fixture-body").ToValueTuple()},assembly.GetUpdateStamp()});
   Check((string)type.GetField("generation",flags).GetValue(form)=="saved-generation-sentinel",
    "Components material change outside the saved frame preserves its generation");
   ExercisePicker(app,assembly,"Plain Carbon Steel","cancel",
    ()=>open.Invoke(form,null));
   var after=Invoke(selection,"ReadMaterials",saved);
   Check(fingerprint==(string)Invoke(after,"Fingerprint") &&
    (string)type.GetField("generation",flags).GetValue(form)=="saved-generation-sentinel",
    "saved-frame picker Cancel preserves native assignments and the existing generation");
   ExercisePicker(app,assembly,"Plain Carbon Steel","apply",
    ()=>open.Invoke(form,null));
   var deadline=DateTime.UtcNow.AddSeconds(60);
   while(type.GetField("cancellation",flags).GetValue(form)!=null && DateTime.UtcNow<deadline){Application.DoEvents();Thread.Sleep(10);}
   Check(type.GetField("cancellation",flags).GetValue(form)==null && (string)type.GetField("taskResult",flags).GetValue(form)=="Finished",
    "saved-frame assignment finishes with no current CAD selection");
   Check(type.GetField("generation",flags).GetValue(form)==null,"material changes invalidate the saved frame generation");
   after=Invoke(selection,"ReadMaterials",saved);
   var assigned=((IEnumerable)Field(after,"Bodies")).Cast<object>().ToArray();
   Check(assigned.Length==2 && assigned.All(body=>Equals(Field(body,"Name"),"Plain Carbon Steel") && Equals(Field(body,"Assignment"),"body")),
    "native readback confirms the two saved frame bodies were assigned");
  }
 }
 static void SetField(object item,string name,object value){item.GetType().GetField(name).SetValue(item,value);}
 static Body2[] SolidBodies(Component2 occurrence){
  object info;
  return ((object[])occurrence.GetBodies3(0,out info)).Cast<Body2>().ToArray();
 }
 static Body2[] SheetBodies(Component2 occurrence){
  object info;
  return ((object[])occurrence.GetBodies3((int)swBodyType_e.swSheetBody,out info)).Cast<Body2>().ToArray();
 }
 static string PartMaterial(PartDoc part,string config){
  string database;
  return part.GetMaterialPropertyName2(config,out database);
 }
 static string ReadPartConfiguration(ISldWorks app,ModelDoc2 assembly,PartDoc part,string configuration){
  var model=(ModelDoc2)part;
  var original=model.ConfigurationManager.ActiveConfiguration.Name;
  var visible=model.Visible;
  Activate(app,model);
  try{
   if(original!=configuration)Check(model.ShowConfiguration2(configuration),"activate "+configuration+" for material readback");
   return PartMaterial(part,configuration);
  }finally{
   if(model.ConfigurationManager.ActiveConfiguration.Name!=original)Check(model.ShowConfiguration2(original),"restore "+original+" after material readback");
   Activate(app,assembly);
   model.Visible=visible;
  }
 }
 static IEnumerable<Control> Descendants(Control root){
  foreach(Control child in root.Controls){yield return child;foreach(var nested in Descendants(child))yield return nested;}
 }
 static object MaterialGroup(Assembly code,ModelDoc2 assembly,object selection,object project,Component2 occurrence,Body2 body,string name,string folder){
  Check(body.Select2(false,null),"select CAD for "+name);
  var saved=Invoke(selection,"Capture");
  var group=Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation.ComponentDefinition"),true);
  SetField(group,"Name",name);
  SetField(group,"Configuration",Field(saved,"Configuration"));
  SetField(group,"Selections",Field(saved,"Selections"));
  SetField(group,"CadSourceDocument",assembly.GetPathName());
  var ids=(IList)Invoke(selection,"BodyIds",saved);
  SetField(group,"BodyIds",ids);
  var directory=Path.Combine(folder,name);
  Directory.CreateDirectory(directory);
  SetField(group,"GeometryDirectory",directory);
  SetField(group,"MassAcknowledgement","fixture acknowledgement");
  var package=Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation.GeometryPackage"),true);
  SetField(package,"SourceDocument",assembly.GetPathName());
  SetField(package,"Configuration",Field(saved,"Configuration"));
  var mesh=Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation.MeshRecord"),true);
  SetField(mesh,"Id",ids[0]);
  SetField(mesh,"SourceDocument",occurrence.GetPathName());
  SetField(mesh,"Configuration",occurrence.ReferencedConfiguration);
  SetField(mesh,"Body",body.Name);
  ((IList)Field(package,"Meshes")).Add(mesh);
  code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(package.GetType())
   .Invoke(null,new[]{Path.Combine(directory,"geometry.json"),package});
  ((IList)Field(project,"Components")).Add(group);
  return group;
 }
 static void MixedComponentWorkflow(Assembly code,ISldWorks app,ModelDoc2 assembly,object selection,
  Component2 component,Component2 duplicate,string folder,System.Collections.Generic.List<ModelDoc2> opened){
  var extra=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  opened.Add(extra);
  Box(extra,0);
  Sheet(extra,.2);
  Sheet(extra,.5);
  var db=((IEnumerable)app.GetMaterialDatabases()).Cast<string>().First(path=>
   Path.GetFileName(path).Equals("solidworks materials.sldmat",StringComparison.OrdinalIgnoreCase));
  var extraConfig=extra.ConfigurationManager.ActiveConfiguration.Name;
  ((PartDoc)extra).SetMaterialPropertyName2(extraConfig,"","");
  Check(extra.ConfigurationManager.AddConfiguration2("SurfaceAlternate","","",0,"","",false)!=null,"alternate sheet configuration created");
  if(extra.ConfigurationManager.ActiveConfiguration.Name!="SurfaceAlternate")
   Check(extra.ShowConfiguration2("SurfaceAlternate"),"activate the alternate sheet configuration");
  ((PartDoc)extra).SetMaterialPropertyName2("SurfaceAlternate",db,"Plain Carbon Steel");
  Check(PartMaterial((PartDoc)extra,"SurfaceAlternate")=="Plain Carbon Steel","the alternate sheet configuration has its own material");
  if(extra.ConfigurationManager.ActiveConfiguration.Name!=extraConfig)Check(extra.ShowConfiguration2(extraConfig),"restore the default sheet configuration");
  var extraPath=Path.Combine(folder,"materials-untagged.SLDPRT");
  Save(extra,extraPath);
  Activate(app,assembly);
  var untagged=((AssemblyDoc)assembly).AddComponent5(extraPath,0,"",false,"",2,0,0);
  Check(untagged!=null,"insert a separate untagged SolidWorks part");
  var sheetOccurrence=((AssemblyDoc)assembly).AddComponent5(extraPath,0,"",false,"",3,0,0);
  Check(sheetOccurrence!=null,"insert a second occurrence of the sheet part");
  var bodies=SolidBodies(component);
  var aliases=SolidBodies(duplicate);
  var aName=bodies[0].Name;
  var bName=bodies[1].Name;
  var unselectedName=bodies[2].Name;
  var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");
  var catalog=code.GetType("BeamNG.Cad.Preparation.MvpCatalog").GetMethod("Load").Invoke(null,null);
  var projectPath=Path.Combine(folder,"mixed-material-project.json");
  var project=projectType.GetMethod("CreateFresh").Invoke(null,new[]{assembly.GetPathName(),projectPath,catalog,"legacy"});
  var groups=new[]{
   MaterialGroup(code,assembly,selection,project,component,bodies[0],"Tagged A",folder),
   MaterialGroup(code,assembly,selection,project,component,bodies[1],"Tagged B",folder),
   MaterialGroup(code,assembly,selection,project,duplicate,aliases.Single(body=>body.Name==bName),"Shared body in another occurrence",folder),
   MaterialGroup(code,assembly,selection,project,component,bodies[2],"Unselected body",folder)
  };
  var sheets=SheetBodies(untagged);
  Check(sheets.Length==2,"the native sheet part has two distinct surfaces");
  var sheet=sheets[0];
  var sheetSelection=Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation.FrameSelection"),app,assembly,true);
  var sheetGroup=MaterialGroup(code,assembly,sheetSelection,project,untagged,sheet,"Welded sheet",folder);
  SetField(sheetGroup,"FrameAttachment","welded");
  MaterialGroup(code,assembly,sheetSelection,project,sheetOccurrence,SheetBodies(sheetOccurrence)
   .Single(body=>body.Name==sheet.Name),"Shared sheet",folder);
  var inheritedGroup=MaterialGroup(code,assembly,sheetSelection,project,untagged,sheets[1],"Unselected inheriting sheet",folder);
  Invoke(project,"Save");
  var settings=Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.ExporterSettings"),Path.Combine(folder,"mixed-material-settings.xml"));
  Invoke(settings,"SelectProject",project);
  Invoke(settings,"Save");
  var type=code.GetType("BeamNG.Cad.UI.ComponentWorkflow");
  var flags=BindingFlags.Instance|BindingFlags.NonPublic;
  using(var form=(Form)Activator.CreateInstance(type,flags,null,new[]{app,assembly,settings},null)){
   form.ShowInTaskbar=false;
   form.Show();
   type.GetMethod("ShowStage",flags).Invoke(form,new[]{"Components"});
   var details=(TabControl)Descendants(form).Single(control=>control.Name=="ComponentDetails");
   details.SelectedTab=details.TabPages.Cast<TabPage>().Single(page=>page.Text=="Physical properties");
   var list=(ListBox)Descendants(form).Single(control=>control.Name=="Components");
   list.ClearSelected();
   var button=Descendants(form).OfType<Button>().Single(control=>control.Name=="SetMaterialForCurrentSelection");
   Check(button.Visible && button.Enabled && list.SelectedItem==null,"Components current selection action is available with no tagged group highlighted");
   var material="1060 Alloy";
   Check(bodies[0].Select2(false,null) && bodies[1].Select2(true,null) &&
    aliases.Single(body=>body.Name==aName).Select2(true,null) &&
    SolidBodies(untagged).Single().Select2(true,null),"select multiple tagged bodies, a duplicate occurrence and an untagged body");
   var picked=Invoke(selection,"Capture");
   var buttonClicks=0;
   button.Click+=(sender,args)=>buttonClicks++;
   ExercisePicker(app,assembly,material,"apply",()=>button.PerformClick(),()=>{
    var active=app.ActiveDoc as ModelDoc2;
    var log=(string)type.GetProperty("TaskLog",flags).GetValue(form,null);
    var liveSettings=type.GetField("settings",flags).GetValue(form);
    var liveProject=type.GetProperty("CurrentProject",flags).GetValue(form,null);
    return "Components status: "+type.GetProperty("TaskMessage",flags).GetValue(form,null)+System.Environment.NewLine+
     "Button clicks="+buttonClicks+", visible="+button.Visible+", enabled="+button.Enabled+", selectable="+button.CanSelect+
     ", busy="+type.GetProperty("IsBusy",flags).GetValue(form,null)+", pending changes="+
     type.GetProperty("HasPendingChanges",flags).GetValue(form,null)+System.Environment.NewLine+
     "Active CAD: "+(active==null?"<none>":active.GetPathName())+
     ", selected CAD items="+((SelectionMgr)assembly.SelectionManager).GetSelectedObjectCount2(-1)+System.Environment.NewLine+
     "Selected project: "+liveProject.GetType().GetProperty("FilePath").GetValue(liveProject,null)+
     ", settings error="+liveSettings.GetType().GetProperty("LoadError").GetValue(liveSettings,null)+System.Environment.NewLine+
     "Components task log: "+log.Substring(Math.Max(0,log.Length-4000));
   });
   var busy=type.GetField("cancel",flags);
   var deadline=DateTime.UtcNow.AddSeconds(60);
   while(busy.GetValue(form)!=null && DateTime.UtcNow<deadline){Application.DoEvents();Thread.Sleep(10);}
   Check(busy.GetValue(form)==null,"Components material assignment finishes");
   var status=(Control)type.GetField("status",flags).GetValue(form);
   Check(status.Text.IndexOf("3 bodies assigned",StringComparison.Ordinal)>=0,"three distinct native bodies assigned across four selected occurrences: "+status.Text);
   var after=Invoke(selection,"ReadMaterials",picked);
   var assigned=((IEnumerable)Field(after,"Bodies")).Cast<object>().ToArray();
   Check(assigned.Length==4 && assigned.All(body=>Equals(Field(body,"Name"),material) && Equals(Field(body,"Assignment"),"body")),
    "native readback confirms all selected bodies and shared occurrences");
   var part=(PartDoc)component.GetModelDoc2();
   var unselected=((object[])part.GetBodies2(0,false)).Cast<Body2>().Single(body=>body.Name==unselectedName);
   Check(string.IsNullOrEmpty(Material(unselected,component.ReferencedConfiguration)),
    "unselected native body keeps its inherited material");
   var saved=projectType.GetMethod("Load").Invoke(null,new[]{projectPath});
   var savedGroups=((IList)Field(saved,"Components")).Cast<object>().ToArray();
   for(var i=0;i<groups.Length;i++){
    var name=Field(groups[i],"Name");
    var group=savedGroups.Single(item=>Equals(Field(item,"Id"),Field(groups[i],"Id")));
    Check(((IList)Field(group,"Selections")).Count==1 && ((IList)Field(group,"BodyIds")).Cast<string>()
     .SequenceEqual(((IList)Field(groups[i],"BodyIds")).Cast<string>()),"material assignment preserves ownership for "+name);
    if(i<3)Check(Field(group,"GeometryDirectory")==null && Equals(Field(group,"MassAcknowledgement"),""),
     "material assignment invalidates cached physical inputs for "+name);
    else Check(Field(group,"GeometryDirectory")!=null && Equals(Field(group,"MassAcknowledgement"),"fixture acknowledgement"),
     "material assignment preserves unrelated physical inputs");
   }
  }
  ProjectMaterialsWorkflow(code,app,assembly,selection,component,untagged,settings,project,groups,sheetGroup,inheritedGroup,aName,bName,unselectedName);
 }
 static void ProjectMaterialsWorkflow(Assembly code,ISldWorks app,ModelDoc2 assembly,object selection,Component2 component,
  Component2 untagged,object settings,object project,object[] groups,object sheetGroup,object inheritedGroup,string aName,string bName,string unselectedName){
  var flags=BindingFlags.Instance|BindingFlags.NonPublic;
  var currentProject=project.GetType().GetMethod("Load").Invoke(null,new[]{project.GetType().GetProperty("FilePath").GetValue(project,null)});
  var liveGroup=((IList)Field(currentProject,"Components")).Cast<object>().Single(item=>Equals(Field(item,"Id"),Field(groups[0],"Id")));
  SetField(liveGroup,"FrameAttachment","welded");
  Invoke(currentProject,"Save");
  var groupId=(string)Field(liveGroup,"Id");
  var part=(PartDoc)component.GetModelDoc2();
  var partWithSheets=(PartDoc)untagged.GetModelDoc2();
  var oldAlternate=ReadPartConfiguration(app,assembly,partWithSheets,"SurfaceAlternate");
  Check(oldAlternate=="Plain Carbon Steel","the other configuration has its own material before applying: "+oldAlternate);
  var config=component.ReferencedConfiguration;
  Func<string,string> read=name=>Material(((object[])part.GetBodies2(0,false)).Cast<Body2>().Single(body=>body.Name==name),config);
  var type=code.GetType("BeamNG.Cad.UI.ProjectWorkspace");
  using(var form=new Form{ShowInTaskbar=false,Width=730,Height=590})
  using(var workspace=(UserControl)Activator.CreateInstance(type,flags,null,new[]{app,settings},null)){
   form.Controls.Add(workspace);form.Show();
   type.GetMethod("SelectProject",flags).Invoke(workspace,new[]{currentProject,assembly});
   Check((bool)type.GetMethod("Navigate",flags).Invoke(workspace,new[]{"Frame"}),"navigate to Frame in an isolated project");
   var frame=type.GetField("frame",flags).GetValue(workspace);
   var frameType=frame.GetType();
   Check(SolidBodies(untagged).Single().Select2(false,null),"select a separate fixture body as the base frame");
   frameType.GetField("frame",flags).SetValue(frame,Invoke(selection,"Capture"));
   frameType.GetField("settings",flags).SetValue(frame,settings);
   frameType.GetField("generation",flags).SetValue(frame,"weld-generation-sentinel");
   var review=Descendants(workspace).OfType<Button>().Single(button=>button.Name=="ReviewFrameMaterials");
   review.PerformClick();
   var task=type.GetField("materialTask",flags);
   Action wait=()=>{
    var deadline=DateTime.UtcNow.AddSeconds(60);
    while(task.GetValue(workspace)!=null && DateTime.UtcNow<deadline){Application.DoEvents();Thread.Sleep(10);}
    Check(task.GetValue(workspace)==null,"project material task finishes");
   };
   wait();
   var page=Descendants(workspace).Single(control=>control.Name=="MaterialsPage");
   page.GetType().GetMethod("FocusScope").Invoke(page,new object[]{groupId});
   var rows=(ListView)Descendants(page).Single(control=>control.Name=="MaterialsRows");
   Check(rows.Items.Count==1 && rows.Items[0].Text=="Tagged A" &&
    rows.Items[0].SubItems[3].Text=="1060 Alloy","welded body shows the actual assigned material");
   rows.Items[0].Selected=true;
   var assign=Descendants(page).OfType<Button>().Single(button=>button.Name=="AssignMaterialToSelectedRows");
   Check(assign.Enabled,"one saved body can be targeted from the project material list");
   var fingerprint=read(aName);
   var bBefore=read(bName);
   ExercisePicker(app,assembly,"Alloy Steel","cancel",()=>assign.PerformClick());
   wait();
   Check(read(aName)==fingerprint && (string)frameType.GetField("generation",flags).GetValue(frame)=="weld-generation-sentinel",
    "project picker Cancel preserves the welded material and prepared generation");
   var originalSelection=Invoke(selection,"Capture");
   ExercisePicker(app,assembly,"Alloy Steel","apply",()=>assign.PerformClick());
   wait();
   Check(read(aName)=="Alloy Steel" && read(bName)==bBefore && string.IsNullOrEmpty(read(unselectedName)),
    "project picker changes only the selected source body");
   Check(rows.Items.Count==1 && rows.Items[0].SubItems[3].Text=="Alloy Steel",
    "project material list refreshes after assignment");
   Check(frameType.GetField("generation",flags).GetValue(frame)==null,
    "a welded panel material write invalidates frame generation");
   var restored=Invoke(selection,"Capture");
   var selectedBefore=((IList)Field(originalSelection,"Selections")).Cast<object>().Select(item=>Field(item,"Reference"));
   var selectedAfter=((IList)Field(restored,"Selections")).Cast<object>().Select(item=>Field(item,"Reference"));
   Check(app.ActiveDoc==assembly && selectedBefore.SequenceEqual(selectedAfter),
    "assignment restores the active assembly and its CAD selection");
   var scope=(ComboBox)Descendants(page).Single(control=>control.Name=="MaterialsScope");
   scope.SelectedIndex=1;
   ((ComboBox)Descendants(page).Single(control=>control.Name=="MaterialsStatusFilter")).SelectedIndex=1;
   foreach(ListViewItem row in rows.Items)row.Selected=row.Text=="Tagged A" || row.Text=="Tagged B";
   var workspaceTask=Descendants(workspace).Single(control=>control.Name=="WorkspaceTask");
   var stopped=false;
   EventHandler stopAfterOne=(sender,args)=>{
    if(stopped || !workspaceTask.Text.Contains("(1 / 2 bodies)"))return;
    stopped=true;
    type.GetMethod("StopTask",flags).Invoke(workspace,null);
   };
   workspaceTask.TextChanged+=stopAfterOne;
   try{
    ExercisePicker(app,assembly,"Plain Carbon Steel","apply",()=>assign.PerformClick());
    wait();
   }finally{workspaceTask.TextChanged-=stopAfterOne;}
   var updated=new[]{read(aName),read(bName)};
   Check(stopped && updated.Count(name=>name=="Plain Carbon Steel")==1,
    "stopping a project assignment after the first write leaves one confirmed change");
   var displayed=rows.Items.Cast<ListViewItem>().Where(row=>row.Text=="Tagged A"||row.Text=="Tagged B")
    .OrderBy(row=>row.Text).Select(row=>row.SubItems[3].Text);
   Check(displayed.SequenceEqual(updated),"the project material list reads back an interrupted assignment");
   var sheetId=Field(sheetGroup,"Id");
   var sheetConfig=untagged.ReferencedConfiguration;
   Func<string> readSheetSolid=()=>Material(((object[])partWithSheets.GetBodies2(0,false)).Cast<Body2>().Single(),sheetConfig);
   var oldSheetSolidOverride=readSheetSolid();
   Check(oldSheetSolidOverride=="1060 Alloy","the selected part has an explicit solid override before applying: "+oldSheetSolidOverride);
   var originalVisual=partWithSheets.GetMaterialVisualProperties();
   var appliedAppearance=originalVisual!=null&&originalVisual.ApplyAppearance;
   var appliedColor=originalVisual!=null&&originalVisual.ApplyMaterialColorToPart;
   var mixedMaterial="AISI 4130 Steel, annealed at 865C";
   var inheritedName=SheetBodies(untagged)[1].Name;
   foreach(ListViewItem row in rows.Items)row.Selected=row.Text=="Tagged A"||row.Text=="Welded sheet"||row.Text=="Shared sheet";
   Check(assign.Enabled,"one selection can include a solid and two occurrences of the same surface");
   Action<Form> checkScope=picker=>{
    var preview=PickerControl<TextBox>(picker,"MaterialPickerTargetScope");
    Check(preview.Text.Contains("materials-untagged")&&preview.Text.Contains(sheetConfig)&&preview.Text.Contains(inheritedName),
     "the picker discloses the part configuration and unselected inheriting sheet");
    Check(preview.Text.Contains("need a thickness"),"missing thickness is shown before Apply");
   };
   ExercisePicker(app,assembly,mixedMaterial,"cancel",()=>assign.PerformClick(),inspect:checkScope);
   wait();
   Check(string.IsNullOrEmpty(PartMaterial(partWithSheets,sheetConfig)),"cancelling the mixed picker preserves the sheet's blank assignment");
   ExercisePicker(app,assembly,mixedMaterial,"apply",()=>assign.PerformClick(),inspect:checkScope);
   wait();
   var feedback=Descendants(page).Single(control=>control.Name=="MaterialsFeedback");
   var actualSolid=read(aName);
   var actualPart=PartMaterial(partWithSheets,sheetConfig);
   if(actualSolid!=mixedMaterial||actualPart!=mixedMaterial){
    Console.WriteLine(type.GetField("materialTaskLog",flags).GetValue(workspace));
    throw new Exception("Mixed assignment readback. Solid: '"+actualSolid+"'. Part: '"+actualPart+"'. "+feedback.Text);
   }
   Console.WriteLine("PASS one Apply writes both the solid body override and the sheet part configuration");
   Check(feedback.Text.Contains("2 material assignments applied"),"shared sheet occurrences are deduplicated to one part assignment");
   var overrideAfter=readSheetSolid();
   Check(overrideAfter==oldSheetSolidOverride,"the part assignment preserves the explicit solid override: "+overrideAfter);
   var readVisual=partWithSheets.GetMaterialVisualProperties();
   Check((readVisual!=null&&readVisual.ApplyAppearance)==appliedAppearance&&
    (readVisual!=null&&readVisual.ApplyMaterialColorToPart)==appliedColor,
    "the owning part keeps its original material appearance settings: "+feedback.Text);
   var projectPath=(string)project.GetType().GetProperty("FilePath").GetValue(project,null);
   var refreshed=project.GetType().GetMethod("Load").Invoke(null,new object[]{projectPath});
   var sibling=((IList)Field(refreshed,"Components")).Cast<object>().Single(item=>Equals(Field(item,"Id"),Field(inheritedGroup,"Id")));
   Check(Field(sibling,"GeometryDirectory")==null,"the unselected inheriting sheet's cached inputs are invalidated");
   Check(rows.Items.Cast<ListViewItem>().Count(row=>(row.Text=="Shared sheet"||row.Text=="Unselected inheriting sheet")&&
    row.SubItems[3].Text==mixedMaterial)==2,"both shared and unselected surfaces read back the inherited material");

   Check(SolidBodies(component).Single(body=>body.Name==aName).Select2(false,null)&&SheetBodies(untagged)[0].Select2(true,null),
    "select a solid and surface in the CAD viewport");
   var assignCad=Descendants(page).OfType<Button>().Single(button=>button.Name=="AssignMaterialToCadSelection");
   stopped=false;
   EventHandler stopMixedAfterOne=(sender,args)=>{
    if(stopped||!workspaceTask.Text.Contains("(1 / 2 targets)"))return;
    stopped=true;
    type.GetMethod("StopTask",flags).Invoke(workspace,null);
   };
   workspaceTask.TextChanged+=stopMixedAfterOne;
   try{
    ExercisePicker(app,assembly,"Alloy Steel","apply",()=>assignCad.PerformClick());
    wait();
   }finally{workspaceTask.TextChanged-=stopMixedAfterOne;}
   Check(stopped&&new[]{read(aName),PartMaterial(partWithSheets,sheetConfig)}.Count(name=>name=="Alloy Steel")==1,
    "the viewport action supports mixed targets and reports an interrupted write");
   page.GetType().GetMethod("FocusScope").Invoke(page,new[]{sheetId});
   Check(rows.Items.Count==1&&rows.Items[0].SubItems[2].Text=="Needs thickness"&&
    rows.Items[0].SubItems[3].Text==PartMaterial(partWithSheets,sheetConfig),
    "the sheet has its read-back material and remains flagged for missing thickness");
   rows.Items[0].Selected=true;
   var setThickness=Descendants(page).OfType<Button>().Single(button=>button.Name=="SetMaterialSheetThickness");
   setThickness.PerformClick();Application.DoEvents();
   var materialTabs=(TabControl)Descendants(page).Single(control=>control.Name=="MaterialTabs");
   var thickness=(NumericUpDown)Descendants(page).Single(control=>control.Name=="SurfaceThickness");
   Check(materialTabs.SelectedTab.Text=="Physical properties"&&thickness.ContainsFocus,
    "the sheet shortcut focuses thickness in Materials");
   var apply=Descendants(page).OfType<Button>().Single(button=>button.Name=="ApplyPhysicalProperties");
   var discard=Descendants(page).OfType<Button>().Single(button=>button.Name=="DiscardPhysicalProperties");
   var previous=File.ReadAllBytes(projectPath);
   thickness.Value=4;discard.PerformClick();
   Check(thickness.Value==0&&previous.SequenceEqual(File.ReadAllBytes(projectPath)),
    "Discard restores the sheet thickness without saving");
   frameType.GetField("generation",flags).SetValue(frame,"sheet-thickness-generation");
   thickness.Value=3.2m;apply.PerformClick();wait();
   var modified=project.GetType().GetMethod("Load").Invoke(null,new object[]{projectPath});
   var modifiedGroups=((IList)Field(modified,"Components")).Cast<object>().ToArray();
   var modifiedSheet=modifiedGroups.Single(item=>Equals(Field(item,"Id"),sheetId));
   Check(Math.Abs((double)Field(modifiedSheet,"Thickness")-.0032)<1e-9&&
    modifiedGroups.Any(item=>Equals(Field(item,"Id"),groupId)&&Equals(Field(item,"Thickness"),0.0)),
    "Apply stores only the edited group's thickness in metres");
   Check(rows.Items.Count==1&&rows.Items[0].SubItems[2].Text=="Ready"&&
    frameType.GetField("generation",flags).GetValue(frame)==null,
    "saving welded sheet thickness refreshes the audit and invalidates frame generation");
   var alternateAfter=ReadPartConfiguration(app,assembly,partWithSheets,"SurfaceAlternate");
   Check(alternateAfter==oldAlternate,"the part assignment preserves the other configuration: "+alternateAfter);
  }
 }
 static void Picker(Assembly code,object service,ISldWorks app,ModelDoc2 assembly,string action){
  var elapsed=Stopwatch.StartNew();
  var catalogue=code.GetType("BeamNG.Cad.Preparation.MaterialDatabaseCatalog").GetMethod("Capture").Invoke(null,new object[]{app});
  var choices=Invoke(catalogue,"GetChoices");
  var warnings=catalogue.GetType().GetProperty("CatalogueWarnings").GetValue(catalogue,null);
  var pickerType=code.GetType("BeamNG.Cad.UI.MaterialPicker");
  var count=service.GetType().GetProperty("Count").GetValue(service,null);
  using(var picker=(Form)Activator.CreateInstance(pickerType,choices,warnings,count)){
   Console.WriteLine("PICKER_READY_MS="+elapsed.ElapsedMilliseconds+" COMMAND="+action);
   ExercisePicker(app,assembly,"Alloy Steel",action,()=>picker.ShowDialog());
   var choice=pickerType.GetProperty("Choice").GetValue(picker,null);
   if(action=="apply"){
    Check(choice!=null && (string)Field(choice,"Name")=="Alloy Steel" && !string.IsNullOrEmpty((string)Field(choice,"EntryHash")),"Apply returns the exact selected material entry");
    var result=Apply(service,choice,null,CancellationToken.None);
    Check(Field(result,"Error")==null && ((IList)Field(result,"Remaining")).Count==0,"picker choice applies to all captured targets");
   }else Check(choice==null,"closing without Apply cancels selection");
   Check(app.ActiveDoc==assembly,"material picker workflow leaves the assembly active");
  }
 }
 public static void Run(string dll,string folder,int[] existing,bool testPicker,bool pickerOnly,ISldWorks host=null,bool assignmentOnly=false,bool workflowOnly=false){
  var app=host??(ISldWorks)Marshal.GetActiveObject("SldWorks.Application");currentApp=app;isolated=host!=null;
  var original=app.ActiveDoc as ModelDoc2;
  if(original!=null && original.GetPathName().StartsWith(folder+Path.DirectorySeparatorChar,StringComparison.OrdinalIgnoreCase))original=null;
  var opened=new System.Collections.Generic.List<ModelDoc2>();
  try {
   SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
   var path=Path.Combine(folder,"bodies.SLDPRT");var assemblyPath=Path.Combine(folder,"fixture.SLDASM");int openError=0,openWarning=0;
   var reuse=File.Exists(path) && File.Exists(assemblyPath);
   var part=reuse?(ModelDoc2)app.OpenDoc6(path,1,1,"",ref openError,ref openWarning):(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
   opened.Add(part);
   if(!reuse){Box(part,0);Box(part,.3);Box(part,.6);}
   var config=part.ConfigurationManager.ActiveConfiguration.Name;
   var db=((IEnumerable)app.GetMaterialDatabases()).Cast<string>().First(p=>Path.GetFileName(p).Equals("solidworks materials.sldmat",StringComparison.OrdinalIgnoreCase));
   ((PartDoc)part).SetMaterialPropertyName2(config,db,"Plain Carbon Steel");
   if(!reuse)Save(part,path);
   var assembly=reuse?(ModelDoc2)app.OpenDoc6(assemblyPath,2,1,"",ref openError,ref openWarning):(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
   opened.Add(assembly);
   var components=reuse?((object[])((AssemblyDoc)assembly).GetComponents(true)).Cast<Component2>().ToArray():null;
   var component=reuse?components[0]:((AssemblyDoc)assembly).AddComponent5(path,0,"",false,"",0,0,0);
   var duplicate=reuse?components[1]:((AssemblyDoc)assembly).AddComponent5(path,0,"",false,"",1,0,0);
   if(!reuse)Save(assembly,assemblyPath);
   var code=Assembly.LoadFrom(dll);
   var selectionType=code.GetType("BeamNG.Cad.Preparation.FrameSelection");
   var serviceType=code.GetType("BeamNG.Cad.Preparation.BulkMaterialAssignment");
   var choiceType=code.GetType("BeamNG.Cad.Preparation.NativeMaterialChoice");
   var selection=Activator.CreateInstance(selectionType,app,assembly);
   if(!pickerOnly && !workflowOnly){
    var componentReference=Ref(assembly,component);var duplicateReference=Ref(assembly,duplicate);
    var control=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);opened.Add(control);
    Box(control,0);var controlPath=Path.Combine(folder,"unrelated.SLDPRT");Save(control,controlPath);Activate(app,assembly);
    var unrelated=((AssemblyDoc)assembly).AddComponent5(controlPath,0,"",false,"",3,0,0);
    app.CloseDoc(control.GetTitle());
    // SolidWorks will not make a component lightweight while its part window is open.
    app.CloseDoc(part.GetTitle());Activate(app,assembly);
    if(!assignmentOnly)Normalization(selection,assembly,component,duplicate,unrelated);
    component=(Component2)Resolve(assembly,componentReference);duplicate=(Component2)Resolve(assembly,duplicateReference);
    part=(ModelDoc2)component.GetModelDoc2();
   }
   object info;var bodies=((object[])component.GetBodies3(0,out info)).Cast<Body2>().ToArray();
   assembly.ClearSelection2(true);Check(bodies[0].Select2(false,null) && bodies[1].Select2(true,null),"select two bodies");
   if(workflowOnly){
    Workflow(code,app,assembly,selection);
    MixedComponentWorkflow(code,app,assembly,selection,component,duplicate,folder,opened);
    return;
   }
   var saved=Invoke(selection,"Capture");
   ComponentTargets(selectionType,app,assembly,bodies,saved);
   var originalNames=bodies.Take(2).Select(b=>b.Name).ToArray();
   var originalPartVisibility=part.Visible;
   var targetTime=Stopwatch.StartNew();
   var service=Activator.CreateInstance(serviceType,app,assembly,Invoke(selection,"MaterialBodies",new object[]{null}));
   Console.WriteLine("BULK TARGETS_MS="+targetTime.ElapsedMilliseconds);
   Check(part.Visible==originalPartVisibility && app.ActiveDoc==assembly,"preflight preserves source window visibility and active assembly");
   Check((int)serviceType.GetProperty("Count").GetValue(service,null)==2,"current selection contains only chosen bodies");
   if(pickerOnly){
    try{Picker(code,service,app,assembly,"cancel");Picker(code,service,app,assembly,"close");Picker(code,service,app,assembly,"apply");}
    finally{((IDisposable)service).Dispose();}
    Workflow(code,app,assembly,selection);return;
   }
   var choice=Activator.CreateInstance(choiceType,true);choiceType.GetField("Name").SetValue(choice,"1060 Alloy");choiceType.GetField("Database").SetValue(choice,db);
   var thread=Thread.CurrentThread.ManagedThreadId;
   var result=Apply(service,choice,(done,total,label)=>Check(thread==Thread.CurrentThread.ManagedThreadId,"assignment stays on STA thread"),CancellationToken.None);
   Console.WriteLine("ASSIGNMENT_RESULT="+result.GetType().GetProperty("Summary").GetValue(result,null));
   Check(Field(result,"Error")==null && ((IList)Field(result,"Applied")).Count==2,"bulk assignment succeeds with full database path");
   Check((int)Field(result,"RebuildCount")<=1,"at most one conditional rebuild per source configuration");
   Check(app.ActiveDoc==assembly && ((SelectionMgr)assembly.SelectionManager).GetSelectedObjectCount2(-1)==2,"assembly and selection restored");
   Check(part.Visible==originalPartVisibility,"assignment restores source window visibility (expected="+originalPartVisibility+", actual="+part.Visible+")");
   var source=((object[])((PartDoc)part).GetBodies2(0,false)).Cast<Body2>().ToArray();
   Check(source.Where(b=>originalNames.Contains(b.Name)).All(b=>Material(b,config)=="1060 Alloy"),"both targets read back chosen material");
   Check(source.Where(b=>!originalNames.Contains(b.Name)).All(b=>string.IsNullOrEmpty(Material(b,config))),"unselected body still inherits part material");
   string actualDb;Check(((PartDoc)part).GetMaterialPropertyName2(config,out actualDb)=="Plain Carbon Steel","part-level material unchanged");
   ((IDisposable)service).Dispose();
   assembly.ClearSelection2(true);
   service=Activator.CreateInstance(serviceType,app,assembly,Invoke(selection,"MaterialBodies",saved));
   Check((int)serviceType.GetProperty("Count").GetValue(service,null)==2,"saved selection works without current highlight");
   result=Apply(service,choice,null,CancellationToken.None,false);
   Check(Field(result,"Error")==null && ((IList)Field(result,"AlreadyAssigned")).Count==2 &&
    ((IList)Field(result,"Applied")).Count==0 && ((IList)Field(result,"Remaining")).Count==0 &&
    !(bool)Field(result,"MayHaveWritten") && (int)Field(result,"RebuildCount")==0,
    "exact existing overrides complete without setters or rebuilds");
   ((IDisposable)service).Dispose();
   bodies=((object[])component.GetBodies3(0,out info)).Cast<Body2>().ToArray();
   var inherited=bodies.Single(body=>!originalNames.Contains(body.Name));
   Check(inherited.Select2(false,null),"select the body inheriting the part material");
   service=Activator.CreateInstance(serviceType,app,assembly,Invoke(selection,"MaterialBodies",new object[]{null}));
   choiceType.GetField("Name").SetValue(choice,"Plain Carbon Steel");
   result=Apply(service,choice,null,CancellationToken.None);
   Check(Field(result,"Error")==null && ((IList)Field(result,"Applied")).Count==1 &&
    (bool)Field(result,"MayHaveWritten"),"same inherited material still writes an explicit body override");
   Check(((object[])((PartDoc)part).GetBodies2(0,false)).Cast<Body2>()
    .Single(body=>!originalNames.Contains(body.Name)).GetMaterialPropertyName(config,out actualDb)=="Plain Carbon Steel",
    "explicit override independently reads back on the previously inheriting body");
   ((IDisposable)service).Dispose();
   component.Select4(false,null,false);duplicate.Select4(true,null,false);
   service=Activator.CreateInstance(serviceType,app,assembly,Invoke(selection,"MaterialBodies",new object[]{null}));
   Check((int)serviceType.GetProperty("Count").GetValue(service,null)==3,"shared part instances deduplicated");
   var cancel=new CancellationTokenSource();choiceType.GetField("Name").SetValue(choice,"Alloy Steel");
   result=Apply(service,choice,(done,total,label)=>cancel.Cancel(),cancel.Token);
   Check((bool)Field(result,"Cancelled") && ((IList)Field(result,"Applied")).Count==1 && ((IList)Field(result,"Remaining")).Count==2,"cancellation reports partial assignment accurately");
   Check((int)Field(result,"RebuildCount")==0,"cancellation never triggers a cleanup rebuild");
   ((IDisposable)service).Dispose();cancel.Dispose();
   service=Activator.CreateInstance(serviceType,app,assembly,Invoke(selection,"MaterialBodies",saved));
   choiceType.GetField("Name").SetValue(choice,"Galvanized Steel");
   result=Apply(service,choice,(done,total,label)=>{throw new Exception("Injected progress failure");},CancellationToken.None);
   Check(((string)Field(result,"Error")).Contains("Injected progress failure") && ((IList)Field(result,"Applied")).Count==1 && ((IList)Field(result,"Remaining")).Count==1,"failure restores UI and retains verified partial results");
   Check(part.Visible==originalPartVisibility,"failure restores source window visibility");((IDisposable)service).Dispose();
   Activate(app,part);part.SetReadOnlyState(true);Activate(app,assembly);
   bool rejected=false;try{service=Activator.CreateInstance(serviceType,app,assembly,Invoke(selection,"MaterialBodies",saved));}catch(TargetInvocationException e){rejected=e.InnerException.Message.Contains("read-only");}
   Check(rejected,"read-only target rejected before assignment");
   Activate(app,part);part.SetReadOnlyState(false);Activate(app,assembly);
   // A source part in two configurations plus a different part nested below a
   // subassembly exercises the hierarchy that motivated the bulk action.
   Activate(app,part);
   Check(part.ConfigurationManager.AddConfiguration2("MaterialAlternate","","",0,"","",false)!=null,"alternate configuration created");
   part.ShowConfiguration2(config);
   var other=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);opened.Add(other);
   Box(other,0);var otherPath=Path.Combine(folder,"other.SLDPRT");Save(other,otherPath);
   var nested=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);opened.Add(nested);
   Check(((AssemblyDoc)nested).AddComponent5(otherPath,0,"",false,"",0,0,0)!=null,"nested part inserted");
   var nestedPath=Path.Combine(folder,"nested.SLDASM");Save(nested,nestedPath);
   Activate(app,assembly);
   var sub=((AssemblyDoc)assembly).AddComponent5(nestedPath,0,"",false,"",2,0,0);
   duplicate.ReferencedConfiguration="MaterialAlternate";assembly.EditRebuild3();
   assembly.ClearSelection2(true);component.Select4(false,null,false);duplicate.Select4(true,null,false);sub.Select4(true,null,false);
   service=Activator.CreateInstance(serviceType,app,assembly,Invoke(selection,"MaterialBodies",new object[]{null}));
   Check((int)serviceType.GetProperty("Count").GetValue(service,null)==7,"nested parts and distinct configurations expanded");
   choiceType.GetField("Name").SetValue(choice,"1060 Alloy");
   result=Apply(service,choice,null,CancellationToken.None);
   Check(Field(result,"Error")==null && ((IList)Field(result,"Remaining")).Count==0 &&
    ((IList)Field(result,"Applied")).Count+((IList)Field(result,"AlreadyAssigned")).Count==7,
    "all seven targets across hierarchies verified: "+Field(result,"Error"));
   Check((int)Field(result,"RebuildCount")<=3,"rebuild count bounded by distinct source configurations");
   Check(part.ConfigurationManager.ActiveConfiguration.Name==config && app.ActiveDoc==assembly,"original source configuration restored");
   ((IDisposable)service).Dispose();
   Activate(app,part);part.ShowConfiguration2("MaterialAlternate");
   Check(((object[])((PartDoc)part).GetBodies2(0,false)).Cast<Body2>().All(b=>Material(b,"MaterialAlternate")=="1060 Alloy"),"alternate configuration readback");
   part.ShowConfiguration2(config);Activate(app,assembly);
   Check(((object[])((PartDoc)other).GetBodies2(0,false)).Cast<Body2>().All(b=>Material(b,other.ConfigurationManager.ActiveConfiguration.Name)=="1060 Alloy"),"separate nested part readback");
   var snapshot=Invoke(selection,"ReadMaterials",saved);
   Check(((IEnumerable)Field(snapshot,"Bodies")).Cast<object>().All(b=>Field(b,"Error")==null && (string)Field(b,"Name")=="1060 Alloy"),"export material reader sees assigned native values");
   if(testPicker){
    service=Activator.CreateInstance(serviceType,app,assembly,Invoke(selection,"MaterialBodies",saved));
    try{Picker(code,service,app,assembly,"cancel");Picker(code,service,app,assembly,"close");Picker(code,service,app,assembly,"apply");}
    finally{((IDisposable)service).Dispose();}
    Invoke(selection,"Show",saved);Workflow(code,app,assembly,selection);
   }
   Console.WriteLine("BULK_MATERIAL_EVIDENCE="+folder);
  } catch(Exception e){Console.WriteLine(e.ToString());throw;}
  finally {foreach(var doc in opened.AsEnumerable().Reverse())try{app.CloseDoc(doc.GetTitle());}catch(COMException){}if(original!=null)Activate(app,original);}
 }
}
'@
if($CompileOnly){Add-Type -ReferencedAssemblies $refs -TypeDefinition $source -OutputAssembly (Join-Path $OutputDirectory 'BulkMaterialsSmoke.dll');return}
Add-Type -ReferencedAssemblies $refs -TypeDefinition $source
if($Gate){Write-Output "BULK_TEST_PID=$PID";while(-not (Test-Path -LiteralPath $Gate)){Start-Sleep -Milliseconds 250}}
[BulkMaterialsSmoke]::Run((Join-Path $OutputDirectory 'beamng.cad.dll'),$root,[int[]]$existing,$TestPicker.IsPresent,$PickerOnly.IsPresent)
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
