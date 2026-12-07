param([Parameter(Mandatory=$true)][string]$OutputDirectory,[Parameter(Mandatory=$true)][string]$Destination,[string]$ReviewFixture,[switch]$SyncTest,[string]$SyncFixture,[string]$Python,[switch]$WorkspaceHandoffOnly,[switch]$BodyRemovalTest,[switch]$BodyRemovalRecoveryTest,[switch]$AssignmentRecoveryTest,[ValidateSet('button','api')][string]$BodyRemovalClient='button')
$ErrorActionPreference='Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $OutputDirectory
try {
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Use -STA'}
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
$Destination=[IO.Path]::GetFullPath($Destination)
if(Test-Path -LiteralPath $Destination){throw 'Use a new owned test directory'}
[void][IO.Directory]::CreateDirectory($Destination)
$refs=@('System.Core','System.Web.Extensions','System.Windows.Forms','System.Drawing','System.Runtime.Serialization',(Join-Path $OutputDirectory 'SolidWorks.Interop.sldworks.dll'),(Join-Path $OutputDirectory 'SolidWorks.Interop.swconst.dll'))
foreach($ref in $refs[5..6]){[void][Reflection.Assembly]::LoadFrom($ref)}
# Reuse only the owned-process ROT lookup / prompt guard and primitive builder.
$helper=Get-Content -Raw (Join-Path $PSScriptRoot 'New-SyntheticVehicle.ps1')
$start=$helper.IndexOf("using System;")
$end=$helper.IndexOf("'@",$start)
$source=$helper.Substring($start,$end-$start)+@'

public static class WorkingAssemblyTest {
 sealed class CadContext : System.Threading.SynchronizationContext {
  readonly System.Collections.Concurrent.ConcurrentQueue<Action> queue=new System.Collections.Concurrent.ConcurrentQueue<Action>();
  public override void Post(System.Threading.SendOrPostCallback action,object state){queue.Enqueue(()=>action(state));}
  public void Drain(){Action action;while(queue.TryDequeue(out action)){System.Threading.SynchronizationContext.SetSynchronizationContext(this);action();}}
 }
 static object Get(object o,string n){return o.GetType().GetField(n).GetValue(o);}
 static void Set(object o,string n,object v){o.GetType().GetField(n).SetValue(o,v);}
 static object Call(object o,string n,params object[] a){return o.GetType().GetMethod(n).Invoke(o,a);}
 static object Create(Assembly a,string n,params object[] args){return Activator.CreateInstance(a.GetType("BeamNG.Cad."+n),BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic,null,args,null);}
 static void Check(bool ok,string label){if(!ok)throw new Exception(label);Console.WriteLine("PASS "+label);}
 static string Hash(string path){return (string)typeof(SyntheticNativeCad).GetMethod("Hash",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{path});}
 static void Save(ModelDoc2 doc,string path){int e=0,w=0;if(!doc.Extension.SaveAs(path,0,1,null,ref e,ref w))throw new Exception("Native save "+e);}
 static string PathOf(object p){return (string)p.GetType().GetProperty("FilePath").GetValue(p,null);}
 static object Wait(object task){var context=System.Threading.SynchronizationContext.Current;var t=(System.Threading.Tasks.Task)task;try{while(!t.IsCompleted){var cad=context as CadContext;if(cad!=null)cad.Drain();Application.DoEvents();System.Threading.SynchronizationContext.SetSynchronizationContext(context);System.Threading.Thread.Sleep(10);}t.GetAwaiter().GetResult();var result=t.GetType().GetProperty("Result");return result==null?null:result.GetValue(t,null);}finally{System.Threading.SynchronizationContext.SetSynchronizationContext(context);}}
 static double[] Properties(Body2 body,Component2 instance){var b=(Body2)body.Copy();try{if(instance.Transform2!=null)b.ApplyTransform(instance.Transform2);return (double[])b.GetMassProperties(1);}finally{Marshal.ReleaseComObject(b);}}
 static void Near(double[] a,double[] b,string label){Check(a.Length==b.Length&&a.Zip(b,(x,y)=>Math.Abs(x-y)).Max()<1e-7,label);}
 static List<Tuple<Component2,Body2>> Bodies(object selection,object group){var f=Create(selection.GetType().Assembly,"Preparation.FrameAssignment");Set(f,"Configuration",Get(group,"Configuration"));Set(f,"Selections",Get(group,"Selections"));return (List<Tuple<Component2,Body2>>)Call(selection,"SnapshotBodies",f);}
 static IEnumerable<Control> Descendants(Control root){
  foreach(Control child in root.Controls){yield return child;foreach(var descendant in Descendants(child))yield return descendant;}
 }
 static object LoadProject(Assembly code,string path){
  return code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
 }
 static object GroupById(object project,string id){
  return ((IList)Get(project,"Components")).Cast<object>().Single(c=>(string)Get(c,"Id")==id);
 }
 static void ShowWorkflowTab(Form window,string label){
  var tabs=(TabControl)window.Controls.Find("WorkflowPages",true).Single();
  tabs.SelectedTab=tabs.TabPages.Cast<TabPage>().Single(page=>page.Text==label);
 }
 static void ShowCompanion(Form window){
  ShowWorkflowTab(window,"Vehicle setup");
  var tools=(TabControl)window.Controls.Find("VehicleSetupPages",true).Single();
  tools.SelectedTab=tools.TabPages.Cast<TabPage>().Single(p=>p.Text=="Companion");
 }
 static string ClickWorkflow(Form window,string button,DialogResult? confirm=null){
  var cancel=window.GetType().GetField("cancel",BindingFlags.Instance|BindingFlags.NonPublic);
  var context=System.Threading.SynchronizationContext.Current as CadContext;
  var summary="";var shown=false;
  using(var timer=new System.Windows.Forms.Timer {Interval=20}){
   timer.Tick+=(s,e)=>{
    var dialog=Application.OpenForms.Cast<Form>().FirstOrDefault(form=>form.Name=="ConfirmCompanionBodyRemoval"||(form.Modal&&form.Owner==window));
    if(dialog==null)return;
    timer.Stop();shown=true;
    var confirmation=dialog.Controls.Find("CompanionBodyRemovalSummary",true).SingleOrDefault();
    summary=confirmation==null?"":confirmation.Text;
    var choice=confirm==DialogResult.OK&&summary.Length>0?dialog.AcceptButton:dialog.CancelButton;
    if(choice==null)dialog.Close();else choice.PerformClick();
   };
   timer.Start();
   ((Button)window.Controls.Find(button,true).Single()).PerformClick();
   var until=DateTime.UtcNow.AddMinutes(4);
   while(!window.IsDisposed&&cancel.GetValue(window)!=null&&DateTime.UtcNow<until){
    if(context!=null)context.Drain();
    Application.DoEvents();System.Threading.Thread.Sleep(10);
   }
   Check(window.IsDisposed||cancel.GetValue(window)==null,"workflow command "+button+
    " finished"+(window.IsDisposed?"":" at status "+window.Controls.Find("ComponentStatus",true).Single().Text));
   if(confirm.HasValue)Check(summary.Length>0,"companion body removal displayed a confirmation");
   else Check(!shown,"workflow command "+button+" did not open a confirmation");
  }
  return summary;
 }
 static void PickFace(ModelDoc2 model,Body2 body,bool append){
  if(!append)model.ClearSelection2(true);
  var face=(Entity)((object[])body.GetFaces())[0];
  Check(face.Select4(append,((SelectionMgr)model.SelectionManager).CreateSelectData()),"selected a face on "+body.Name);
 }
 const string ReferenceSketchName="Removal fixture external 3D sketch";
 static byte[] NativeReference(ModelDoc2 document,object value){
  var bytes=document.Extension.GetPersistReference3(value) as byte[];
  if(bytes==null||bytes.Length==0)throw new Exception("Native fixture did not supply a durable reference");
  return bytes;
 }
 static object ResolveNative(ModelDoc2 document,byte[] reference){
  int status;var item=document.Extension.GetObjectByPersistReference3(reference,out status);
  return status==0?item:null;
 }
 static Feature[] NativeMates(ModelDoc2 model){
  var mates=new List<Feature>();
  for(var group=(Feature)model.FirstFeature();group!=null;group=(Feature)group.GetNextFeature())
   if(group.GetTypeName2()=="MateGroup")
    for(var feature=(Feature)group.GetFirstSubFeature();feature!=null;feature=(Feature)feature.GetNextSubFeature())
     if(feature.GetSpecificFeature2() is Mate2)mates.Add(feature);
  return mates.ToArray();
 }
 static Face2 BottomFace(Body2 body){
  return ((object[])body.GetFaces()).Cast<Face2>().Where(face=>((Surface)face.GetSurface()).IsPlane()&&
    Math.Abs(((double[])face.Normal)[2])>.9).OrderBy(face=>((double[])face.GetBox())[2]).First();
 }
 static Tuple<byte[],string> AddRemovalReferenceWork(ModelDoc2 working,Body2 omitted,Body2 retained,Tuple<Component2,Body2> other){
  working.ClearSelection2(true);
  working.SketchManager.Insert3DSketch(true);
  var sketch=working.SketchManager.ActiveSketch;
  foreach(var body in new[]{omitted,retained}){
   working.ClearSelection2(true);
   var edge=(Entity)((object[])body.GetEdges())[0];
   Check(edge.Select4(false,((SelectionMgr)working.SelectionManager).CreateSelectData())&&
    working.SketchManager.SketchUseEdge3(false,false),"convert an external edge from "+body.Name+" into the 3D sketch");
  }
  Check(sketch.RelationManager.GetRelationsCount((int)swSketchRelationFilterType_e.swExternal)>=2,
   "3D sketch really depends on both native bodies");
  working.SketchManager.Insert3DSketch(true);
  Feature sketchFeature=null;
  for(var feature=(Feature)working.FirstFeature();feature!=null;feature=(Feature)feature.GetNextFeature())
   if(feature.GetTypeName2()=="3DProfileFeature")sketchFeature=feature;
  Check(sketchFeature!=null,"find the native 3D sketch feature");
  sketchFeature.Name=ReferenceSketchName;
  working.ClearSelection2(true);
  Check(other.Item1.Select4(false,null,false),"select the second component to allow the mate to solve");
  ((AssemblyDoc)working).UnfixComponent();
  working.ClearSelection2(true);
  var mateSelection=((SelectionMgr)working.SelectionManager).CreateSelectData();mateSelection.Mark=1;
  Check(((Entity)BottomFace(omitted)).Select4(false,mateSelection)&&((Entity)BottomFace(other.Item2)).Select4(true,mateSelection),
   "select mate faces on the omitted body and the other component");
  int error;var mate=((AssemblyDoc)working).AddMate5((int)swMateType_e.swMateCOINCIDENT,0,false,0,0,0,0,0,0,0,0,false,false,0,out error);
  Check(mate!=null&&error==(int)swAddMateError_e.swAddMateError_NoError,"create a native mate to the body that will be hidden");
  working.ClearSelection2(true);
  working.EditRebuild3();
  var savedMate=NativeMates(working).Single();
  ValidateRemovalReferences(working,savedMate.Name);
  Save(working,working.GetPathName());
  return Tuple.Create(NativeReference(working,savedMate),savedMate.Name);
 }
 static void ValidateRemovalReferences(ModelDoc2 model,string mateName){
  var feature=((AssemblyDoc)model).FeatureByName(ReferenceSketchName) as Feature;
  var sketch=feature==null?null:feature.GetSpecificFeature2() as Sketch;
  Check(sketch!=null&&sketch.RelationManager.GetRelationsCount((int)swSketchRelationFilterType_e.swExternal)>=2&&
   sketch.RelationManager.GetRelationsCount((int)swSketchRelationFilterType_e.swDangling)==0,
   "native 3D sketch relations stay external and resolved");
  var mate=NativeMates(model).SingleOrDefault(item=>item.Name==mateName);
  bool warning;
  Check(mate!=null&&mate.GetErrorCode2(out warning)==(int)swFeatureError_e.swFeatureErrorNone&&
   ((Mate2)mate.GetSpecificFeature2()).GetMateEntityCount()==2,"native mate stays solved with both entities");
 }
 static Body2[] NativeBodies(Component2 instance){
  object info;
  return (instance.GetBodies3((int)swBodyType_e.swAllBodies,out info) as object[]??new object[0]).Cast<Body2>().ToArray();
 }
 static double[] ReadBodyColor(Assembly code,ISldWorks app,Component2 instance,Body2 body){
  var reader=Create(code,"Preparation.SolidWorksAppearances",app,instance,body);
  return (double[])Get(Call(reader,"Read",BottomFace(body)),"BaseColor");
 }
 static Dictionary<string,string> CreateEarlierRemovalRevision(Assembly code,ISldWorks app,ModelDoc2 source,
  object sourceProject,object sourceSelection,object sourceTabs,Type assignments,string receiptPath,string omittedName){
  var links=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink");
  var receipt=links.GetMethod("Read").Invoke(null,new object[]{receiptPath});
  var copiedTabs=((IList)Get(receipt,"Groups")).Cast<object>().Single(group=>Equals(Get(group,"Id"),Get(sourceTabs,"Id")));
  var copiedNames=(IList)Get(copiedTabs,"CopiedBodies");var sourceKeys=(IList)Get(copiedTabs,"SourceBodies");
  var sourceKey=(string)sourceKeys[copiedNames.IndexOf(omittedName)];
  int error=0;app.ActivateDoc3(source.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error);
  var frame=Create(code,"Preparation.FrameAssignment");
  Set(frame,"Configuration",Get(sourceTabs,"Configuration"));Set(frame,"Selections",Get(sourceTabs,"Selections"));
  var sourceBodies=(IDictionary)Call(sourceSelection,"BodyReferences",frame);
  var bodyId=sourceBodies.Keys.Cast<string>().Single(id=>
   (string)Get(sourceBodies[id],"ComponentReference")+"|"+(string)Get(sourceBodies[id],"Reference")==sourceKey);
  assignments.GetMethod("RemovePhysical").Invoke(null,new[]{sourceProject,sourceTabs,sourceBodies,new[]{bodyId},source.GetPathName()});
  Call(sourceProject,"Save");
  // Reproduce the saved prior update metadata independently of running a geometry recopy.
  // The later files are sentinels for verifying that recovery only edits the previous working copy.
  var laterDirectory=System.IO.Path.Combine(System.IO.Path.GetDirectoryName(receiptPath),"previous-removal-fixture");
  Directory.CreateDirectory(laterDirectory);
  File.Copy(receiptPath,System.IO.Path.Combine(laterDirectory,"previous-working-assembly.json"));
  var previousPath=(string)Get(receipt,"Assembly");
  var laterAssembly=System.IO.Path.Combine(laterDirectory,"Companion_fixture_after_removal.SLDASM");
  var laterProject=laterAssembly+".beamng-project.json";
  var laterPart=System.IO.Path.Combine(laterDirectory,"Tabs_fixture_after_removal.SLDPRT");
  File.Copy(previousPath,laterAssembly);
  File.Copy((string)Get(receipt,"Project"),laterProject);
  File.Copy((string)Get(copiedTabs,"Part"),laterPart);
  var copiedIndex=copiedNames.IndexOf(omittedName);copiedNames.RemoveAt(copiedIndex);sourceKeys.RemoveAt(copiedIndex);
  var scopes=(IDictionary)Get(copiedTabs,"Scopes");
  scopes["cad"]=((string[])scopes["cad"]).Where(key=>key!=sourceKey).ToArray();
  Set(copiedTabs,"Part",laterPart);
  Set(receipt,"PreviousAssembly",previousPath);Set(receipt,"Assembly",laterAssembly);Set(receipt,"Project",laterProject);
  Set(receipt,"SourceComponents",Get(sourceProject,"Components"));
  code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType())
   .Invoke(null,new[]{receiptPath,receipt});
  var laterFiles=new[]{laterAssembly,laterProject,laterPart};
  Check(laterFiles.All(File.Exists)&&((IList)Get(copiedTabs,"CopiedBodies")).Count==1,
   "fixture represents a previously promoted update with one removed body");
  return laterFiles.ToDictionary(path=>path,Hash);
 }
 static void SaveDirtyFixtureCad(ISldWorks app,ModelDoc2 working){
  int error=0;
  var parts=((object[])((AssemblyDoc)working).GetComponents(false)).Cast<Component2>()
   .Select(instance=>instance.GetModelDoc2() as ModelDoc2).Where(part=>part!=null).ToArray();
  foreach(var part in parts.Where(part=>part.GetSaveFlag())){
   app.ActivateDoc3(part.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error);
   Save(part,part.GetPathName());
  }
  app.ActivateDoc3(working.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error);
  if(working.GetSaveFlag())Save(working,working.GetPathName());
 }
 public static void FinishOwned(object app){
  // Closing an isolated native fixture can block in COM after its last document closes.
  var thread=new System.Threading.Thread(()=>{try{SyntheticNativeCad.Finish(app);}catch(Exception e){Console.Error.WriteLine(e.Message);}});
  thread.IsBackground=true;
  thread.SetApartmentState(System.Threading.ApartmentState.STA);
  thread.Start();
  thread.Join(10000);
 }
 static void SaveExclusionReceipt(Form window,string folder){
  var field=window.GetType().GetField("log",BindingFlags.Instance|BindingFlags.NonPublic);
  var receipt=((Control)field.GetValue(window)).Text.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries)
   .Last(line=>line.StartsWith("{")&&line.Contains("component.excludeCopiedBodies"));
  SaveCommitEvidence(folder,receipt);
 }
 static void SaveCommitEvidence(string folder,string receipt){
  var rootReceipt=System.IO.Path.Combine(folder,"working","working-assembly.json");
  var root=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(rootReceipt));
  var result=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(receipt);
  var paths=new[]{rootReceipt,(string)root["Project"],(string)root["SourceProject"]};
  var keys=new[]{"SavedReceiptSha256","SavedWorkingProjectSha256","SavedSourceProjectSha256"};
  var copies=new[]{"companion-after.json","working-after.json","source-after.json"};
  for(int i=0;i<paths.Length;i++){
   Check(Hash(paths[i])==(string)result[keys[i]],"receipt pins "+copies[i]);
   File.Copy(paths[i],System.IO.Path.Combine(folder,copies[i]));
  }
  File.WriteAllText(System.IO.Path.Combine(folder,"exclusion-receipt.json"),receipt);
 }
 public static void BodyRemoval(object application,string dll,string folder,bool recovery){
  var app=(ISldWorks)application;app.CommandInProgress=true;var code=Assembly.LoadFrom(dll);int error=0;
  System.Threading.SynchronizationContext.SetSynchronizationContext(new CadContext());
  var source=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
  var sourcePath=System.IO.Path.Combine(folder,"body-removal.SLDASM");Save(source,sourcePath);
  var instances=new List<Component2>();var sourceFiles=new List<string>{sourcePath};
  for(int i=0;i<3;i++){
   var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
   var shape=new Dictionary<string,object>{{"kind","box"},{"center",new[]{0d,0,0}},{"size",new[]{.2,.1,.05}}};
   typeof(SyntheticNativeCad).GetMethod("MakeShape",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{app,part,shape,true});
   if(i==0)part.MaterialPropertyValues=new[]{.2,.6,.8,.3,.8,.3,.0,.0,0};
   var path=System.IO.Path.Combine(folder,"body-removal-source-"+i+".SLDPRT");Save(part,path);
   sourceFiles.Add(path);
   app.ActivateDoc3(source.GetTitle(),false,0,ref error);
   var instance=((AssemblyDoc)source).AddComponent5(path,0,"",false,"",0,0,0);
   instance.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(new[]{1d,0,0,0,1,0,0,0,1,.3*i,0d,0,1,0,0,0});
   instances.Add(instance);app.CloseDoc(part.GetTitle());
  }
  Save(source,sourcePath);var sourceHashes=sourceFiles.ToDictionary(path=>path,Hash);
  var sourceProject=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Open").Invoke(null,new object[]{sourcePath});
  var sourceProjectPath=PathOf(sourceProject);var assignments=code.GetType("BeamNG.Cad.Preparation.ComponentAssignments");
  var sourceSelection=Create(code,"Preparation.FrameSelection",app,source,true);
  var tabs=Create(code,"Preparation.ComponentDefinition");Set(tabs,"Name","Tabs");Set(tabs,"Template","bulk");
  var other=Create(code,"Preparation.ComponentDefinition");Set(other,"Name","Other group");Set(other,"Template","bulk");
  var tabsId=(string)Get(tabs,"Id");var otherId=(string)Get(other,"Id");
  source.ClearSelection2(true);instances[0].Select4(false,null,false);instances[1].Select4(true,null,false);
  var frame=Call(sourceSelection,"Capture");
  assignments.GetMethod("Physical").Invoke(null,new[]{sourceProject,tabs,frame,Call(sourceSelection,"BodyIds",frame),(object)sourcePath});
  source.ClearSelection2(true);instances[2].Select4(false,null,false);
  frame=Call(sourceSelection,"Capture");
  assignments.GetMethod("Physical").Invoke(null,new[]{sourceProject,other,frame,Call(sourceSelection,"BodyIds",frame),(object)sourcePath});
  var configuration=(string)Get(other,"Configuration");
  var groups=(IList)Get(sourceProject,"Components");groups.Add(tabs);groups.Add(other);Call(sourceProject,"Save");
  var service=Create(code,"Preparation.AssociationAssembly",app,source);
  var created=Wait(Call(service,"Create",sourceProject,System.IO.Path.Combine(folder,"working"),null,System.Threading.CancellationToken.None));
  var rootReceipt=(string)Get(created,"ReceiptPath");var links=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink");
  links.GetMethod("Register").Invoke(null,new object[]{rootReceipt});
  var working=(ModelDoc2)Get(created,"Document");var workingPath=working.GetPathName();
  var local=Get(created,"Project");var localPath=PathOf(local);var localTabs=GroupById(local,tabsId);
  var selector=Create(code,"Preparation.FrameSelection",app,working,true);
  var copied=Bodies(selector,localTabs).OrderBy(b=>b.Item2.Name).ToArray();
  Check(copied.Length==2&&app.IsSame(copied[0].Item1,copied[1].Item1)==(int)swObjectEquality.swObjectSame,"fixture has two source bodies in one copied part");
  var omitted=copied[1].Item2;
  var omittedName=omitted.Name;
  var tabsPartPath=copied[0].Item1.GetPathName();
  var initialDisplayState=copied[0].Item1.ReferencedDisplayState2;
  var instanceReference=NativeReference(working,copied[0].Item1);
  var retainedBody=Properties(copied[0].Item2,copied[0].Item1);
  var retainedAppearance=ReadBodyColor(code,app,copied[0].Item1,copied[0].Item2);
  var laterRecoveryFiles=recovery
   ?CreateEarlierRemovalRevision(code,app,source,sourceProject,sourceSelection,tabs,assignments,rootReceipt,omittedName):null;
  app.ActivateDoc3(working.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error);
  var nativeMate=AddRemovalReferenceWork(working,omitted,copied[0].Item2,Bodies(selector,GroupById(local,otherId)).Single());
  SaveDirtyFixtureCad(app,working);
  omitted=NativeBodies((Component2)ResolveNative(working,instanceReference)).Single(body=>body.Name==omittedName);
  var localFrame=Create(code,"Preparation.FrameAssignment");
  Set(localFrame,"Configuration",Get(localTabs,"Configuration"));Set(localFrame,"Selections",Get(localTabs,"Selections"));
  var bodyRefs=(IDictionary)Call(selector,"BodyReferences",localFrame);
  var omittedKey=bodyRefs.Keys.Cast<string>().Single(key=>((string)Get(bodyRefs[key],"Name")).EndsWith(" / "+omitted.Name,StringComparison.Ordinal));
  assignments.GetMethod("RemovePhysical").Invoke(null,new object[]{local,localTabs,bodyRefs,new[]{omittedKey},workingPath});
  Call(local,"Save");
  object bodyInfo;
  Check(Bodies(selector,localTabs).Count==1&&((object[])copied[0].Item1.GetBodies3(-1,out bodyInfo)).Length==2,
   "fixture reproduces a locally omitted assignment whose body is still in the copied part");
  var otherBody=Bodies(selector,GroupById(local,otherId)).Single().Item2;
  var unchangedReceipt=Hash(rootReceipt);var originalCompanion=Hash(workingPath);var originalLocalProject=Hash(localPath);
  var prefs=Create(code,"UI.ExporterSettings",System.IO.Path.Combine(folder,"body-removal-settings.xml"));
  Call(prefs,"SelectProject",local);Call(prefs,"Save");
  var workflowType=code.GetType("BeamNG.Cad.UI.ComponentWorkflow");
#if COMPANION_EXCLUSION_CHECK
  if(File.ReadAllText(System.IO.Path.Combine(folder,"exclusion-client.txt")).Trim()=="api"){
   if(!recovery){Set(GroupById(sourceProject,otherId),"Name","Pending fixture rename");Call(sourceProject,"Save");}
   var token=System.Threading.CancellationToken.None;
   Func<System.Threading.CancellationToken,BeamNG.Cad.Preparation.CompanionBodyExclusion> begin=t=>
    BeamNG.Cad.Preparation.CompanionBodyExclusion.Begin(app,localPath,Hash(localPath),workingPath,configuration,tabsId,t);
   var files=new[]{sourceProjectPath,localPath,rootReceipt,workingPath,tabsPartPath};
   var pins=files.ToDictionary(file=>file,Hash);
   PickFace(working,otherBody,false);
   try {begin(token);throw new Exception("Foreign owner accepted");}
   catch(InvalidOperationException failure){Check(failure.Message.Contains("copied part"),"foreign owner rejected");}
   PickFace(working,omitted,false);
   using(var cancelled=new System.Threading.CancellationTokenSource()){
    var pending=begin(cancelled.Token);cancelled.Cancel();
    try {pending.Commit();throw new Exception("Cancelled edit committed");} catch(OperationCanceledException){Check(true,"cancelled exclusion returned before saving");}
   }
   PickFace(working,omitted,false);
   var changedSelection=begin(token);
   PickFace(working,copied[0].Item2,false);
   try {changedSelection.Commit();throw new Exception("Different selected body accepted");}
   catch(InvalidOperationException failure){Check(failure.Message.Contains("stale_selection"),"different selected body rejected");}
   PickFace(working,omitted,false);
   var staleSource=begin(token);
   var originalSourceBytes=File.ReadAllBytes(sourceProjectPath);
   try {
    File.AppendAllText(sourceProjectPath," ");
    var changedSource=Hash(sourceProjectPath);
    try {staleSource.Commit();throw new Exception("Changed source project accepted");}
    catch(InvalidOperationException failure){Check(failure.Message.Contains("stale_companion")&&Hash(sourceProjectPath)==changedSource,"stale source project rejected");}
   } finally {File.WriteAllBytes(sourceProjectPath,originalSourceBytes);}
   PickFace(working,omitted,false);
   var stale=begin(token);
   var originalBytes=File.ReadAllBytes(rootReceipt);
   try {
    File.AppendAllText(rootReceipt," ");
    var changed=Hash(rootReceipt);
    try {stale.Commit();throw new Exception("Stale receipt accepted");}
    catch(InvalidOperationException failure){Check(failure.Message.Contains("stale_companion")&&Hash(rootReceipt)==changed,"stale companion rejected");}
   } finally {File.WriteAllBytes(rootReceipt,originalBytes);}
   Check(pins.All(p=>Hash(p.Key)==p.Value),"negative cases preserved source, working project, CAD and receipt");
   PickFace(working,omitted,false);
   var approve=begin(token);
   Check(approve.IsRecovery==recovery&&approve.SelectedSourceBodyIds.Length==1,"review identifies one selected source body");
   var result=approve.Commit();
   Check(result.SavedSourceProjectSha256==Hash(sourceProjectPath)&&result.SavedWorkingProjectSha256==Hash(localPath)
    &&result.SavedReceiptSha256==Hash(rootReceipt)&&result.RemovedSourceBodyIds.SequenceEqual(approve.SelectedSourceBodyIds),
    "receipt matches both saved projects and companion receipt");
   SaveCommitEvidence(folder,new JavaScriptSerializer().Serialize(result));
   if(recovery)Check(pins[sourceProjectPath]==Hash(sourceProjectPath)&&laterRecoveryFiles.All(p=>Hash(p.Key)==p.Value),"recovery kept source and newer revision");
  } else
#endif
  if(recovery){
   using(var window=(Form)Create(code,"UI.ComponentWorkflow",app,working,prefs)){
    window.Show();Application.DoEvents();ShowWorkflowTab(window,"Components");
    var list=(ListBox)window.Controls.Find("Components",true).Single();
    list.SelectedItem=list.Items.Cast<object>().Single(group=>(string)Get(group,"Id")==tabsId);
    var originalSourceProject=Hash(sourceProjectPath);
    PickFace(working,omitted,false);
    var summary=ClickWorkflow(window,"RemoveSelectedBodies",DialogResult.OK);
    SaveExclusionReceipt(window,folder);
    var recovered=links.GetMethod("Read").Invoke(null,new object[]{rootReceipt});
    var instance=ResolveNative(working,instanceReference) as Component2;
    Check(summary.Contains("Recover the previous working copy")&&(string)Get(recovered,"Assembly")==workingPath&&
     instance!=null&&!NativeBodies(instance).Single(body=>body.Name==omittedName).Visible&&
     Hash(sourceProjectPath)==originalSourceProject&&laterRecoveryFiles.All(file=>Hash(file.Key)==file.Value),
     "recovery relinks the original working copy and hides its omitted body while preserving the newer revision and source assignment");
    ValidateRemovalReferences(working,nativeMate.Item2);
   }
  }
  else using(var window=(Form)Create(code,"UI.ComponentWorkflow",app,working,prefs)){
   window.Show();Application.DoEvents();ShowWorkflowTab(window,"Components");
   var list=(ListBox)window.Controls.Find("Components",true).Single();
   list.SelectedItem=list.Items.Cast<object>().Single(group=>(string)Get(group,"Id")==tabsId);
   var addCaptions=new[]{"New component","Set to selected","Add to component","Assign whole components"};
   Check(!Descendants(window).OfType<Button>().Any(button=>addCaptions.Contains(button.Text)&&button.Visible&&button.Enabled),
    "new groups and source-body additions are unavailable in the working copy");
   var status=window.Controls.Find("ComponentStatus",true).Single();
   var unchangedSource=Hash(sourceProjectPath);
   PickFace(working,omitted,false);PickFace(working,otherBody,true);
   ClickWorkflow(window,"RemoveSelectedBodies");
   Check(status.Text.Contains("Select bodies from the copied part for")&&Hash(sourceProjectPath)==unchangedSource&&Hash(rootReceipt)==unchangedReceipt,
    "a mixed selection leaves source and companion intact");

   var appearanceSource=LoadProject(code,sourceProjectPath);var appearanceTabs=GroupById(appearanceSource,tabsId);
   Set(appearanceTabs,"AppearanceSelections",Get(appearanceTabs,"Selections"));Set(appearanceTabs,"AppearanceConfiguration",configuration);
   Set(appearanceTabs,"AppearanceSourceDocument",sourcePath);Call(appearanceSource,"Save");
   var appearanceSourceHash=Hash(sourceProjectPath);
   PickFace(working,omitted,false);ClickWorkflow(window,"RemoveSelectedBodies");
   Check(status.Text.Contains("still used by the saved appearance assignment")&&Hash(sourceProjectPath)==appearanceSourceHash&&Hash(rootReceipt)==unchangedReceipt,
    "a separate appearance using the body blocks the physical removal");
   Call(sourceProject,"Save");

   var pending=GroupById(sourceProject,otherId);
   Set(pending,"Name","Pending fixture rename");Call(sourceProject,"Save");
   unchangedSource=Hash(sourceProjectPath);
   PickFace(working,omitted,false);
   var summary=ClickWorkflow(window,"RemoveSelectedBodies",DialogResult.Cancel);
   Check(summary.Contains("Tabs")&&Hash(sourceProjectPath)==unchangedSource&&Hash(rootReceipt)==unchangedReceipt&&
    Hash(workingPath)==originalCompanion&&Hash(localPath)==originalLocalProject,"Cancel preserves the source, working copy, and link");
   PickFace(working,omitted,false);
   ClickWorkflow(window,"RemoveSelectedBodies",DialogResult.OK);
   SaveExclusionReceipt(window,folder);
   var saved=LoadProject(code,sourceProjectPath);
   var currentReceipt=links.GetMethod("Read").Invoke(null,new object[]{rootReceipt});
   var actual=(ModelDoc2)app.ActiveDoc;
   var actualInstance=ResolveNative(actual,instanceReference) as Component2;
   Check(status.Text.StartsWith("Removed 1 body",StringComparison.Ordinal)&&actual.GetPathName()==workingPath&&
    (string)Get(currentReceipt,"Assembly")==workingPath&&actualInstance!=null&&actualInstance.GetPathName()==tabsPartPath&&
    ResolveNative(actual,nativeMate.Item1)!=null,"quick removal keeps the assembly, original copied instance, and native mate");
   var hiddenBodies=NativeBodies(actualInstance);
   Check(hiddenBodies.Length==2&&!hiddenBodies.Single(body=>body.Name==omittedName).Visible&&
    hiddenBodies.Single(body=>body.Name!=omittedName).Visible,"only the excluded native body is hidden");
   Check(actualInstance.ReferencedDisplayState2!=initialDisplayState,"the working instance uses a distinct display state for exclusions");
   Near(ReadBodyColor(code,app,actualInstance,hiddenBodies.Single(body=>body.Name!=omittedName)),retainedAppearance,
    "the alternate display state keeps the retained body's authored color");
   ValidateRemovalReferences(actual,nativeMate.Item2);

   var activeProject=LoadProject(code,localPath);
   var sourceChange=(string)links.GetMethod("Status").Invoke(null,new[]{activeProject,(object)rootReceipt});
   Check(((IList)Get(GroupById(saved,tabsId),"BodyIds")).Count==1&&
    ((IList)Get(GroupById(activeProject,tabsId),"BodyIds")).Count==1&&
    (string)Get(GroupById(activeProject,otherId),"Name")=="Other group"&&
    sourceChange.Contains("1 changed"),"the body leaves both assignments and unrelated source edits stay pending");
   Check(sourceHashes.All(file=>Hash(file.Key)==file.Value),"quick removal preserves the original source CAD");
  }
  app.CloseDoc(working.GetTitle());
  var tabsPart=app.GetOpenDocumentByName(tabsPartPath) as ModelDoc2;
  if(tabsPart!=null)app.CloseDoc(tabsPart.GetTitle());
  int openError=0,openWarning=0;
  working=app.OpenDoc6(workingPath,(int)swDocumentTypes_e.swDocASSEMBLY,(int)swOpenDocOptions_e.swOpenDocOptions_Silent,"",ref openError,ref openWarning) as ModelDoc2;
  Check(working!=null,"reopen the saved working copy");
  app.ActivateDoc3(working.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error);
  var reopenedInstance=ResolveNative(working,instanceReference) as Component2;
  Check(reopenedInstance!=null&&reopenedInstance.GetPathName()==tabsPartPath&&
   !NativeBodies(reopenedInstance).Single(body=>body.Name==omittedName).Visible&&
   ResolveNative(working,nativeMate.Item1)!=null,"hidden body and native identities persist after reopening");
  ValidateRemovalReferences(working,nativeMate.Item2);
  selector=Create(code,"Preparation.FrameSelection",app,working,true);
  var reopenedProject=LoadProject(code,localPath);var reopenedTabs=GroupById(reopenedProject,tabsId);
  var visibleBody=Bodies(selector,reopenedTabs).Single();
  Near(Properties(visibleBody.Item2,visibleBody.Item1),retainedBody,"quick removal retained the other body's exact geometry and placement");
  var reducedFrame=Create(code,"Preparation.FrameAssignment");
  Set(reducedFrame,"Configuration",Get(reopenedTabs,"Configuration"));Set(reducedFrame,"Selections",Get(reopenedTabs,"Selections"));
  var export=Call(selector,"ExportDisplay",reducedFrame,System.IO.Path.Combine(folder,"focused-removal-export"));
  var meshes=(IList)Get(export,"Meshes");
  Check(meshes.Count==1&&(string)Get(meshes[0],"Body")==visibleBody.Item2.Name,"physical export contains only the retained body");

  if(recovery){
   File.WriteAllText(System.IO.Path.Combine(folder,"body-removal-result.txt"),"PASS earlier companion recovery with native references");
   return;
  }
  var sourceNoOp=LoadProject(code,sourceProjectPath);
  Set(GroupById(sourceNoOp,otherId),"Name","Other group");Call(sourceNoOp,"Save");
  SaveDirtyFixtureCad(app,working);
  using(var current=(Form)Create(code,"UI.ComponentWorkflow",app,working,prefs)){
   current.Show();Application.DoEvents();ShowCompanion(current);
   ClickWorkflow(current,"UpdateCompanion");
   Check(!current.IsDisposed&&current.Controls.Find("ComponentStatus",true).Single().Text=="Companion already up to date.",
    "normal update does not recopy or revive an excluded native body");
  }

  app.ActivateDoc3(source.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error);
  source.ClearSelection2(true);instances[0].Select4(false,null,false);instances[1].Select4(true,null,false);
  frame=Call(sourceSelection,"Capture");
  var restoredSource=LoadProject(code,sourceProjectPath);
  Set(GroupById(restoredSource,otherId),"Name","Pending fixture rename");
  assignments.GetMethod("Physical").Invoke(null,new[]{restoredSource,GroupById(restoredSource,tabsId),frame,Call(sourceSelection,"BodyIds",frame),(object)sourcePath});
  Call(restoredSource,"Save");
  SaveDirtyFixtureCad(app,working);
  using(var latest=(Form)Create(code,"UI.ComponentWorkflow",app,working,prefs)){
   latest.Show();Application.DoEvents();ShowCompanion(latest);
   ClickWorkflow(latest,"UpdateCompanion");
   var restoredReceipt=links.GetMethod("Read").Invoke(null,new object[]{rootReceipt});
   var restoredPath=(string)Get(restoredReceipt,"Assembly");
   var restored=(ModelDoc2)app.GetOpenDocumentByName(restoredPath);
   var restoredProject=LoadProject(code,(string)Get(restoredReceipt,"Project"));
   var restoredTabs=GroupById(restoredProject,tabsId);
   var restoredBodies=Bodies(Create(code,"Preparation.FrameSelection",app,restored,true),restoredTabs).ToArray();
   Check(restoredBodies.Length==2&&restoredBodies.All(pair=>pair.Item1.GetPathName()==tabsPartPath)&&
    restoredBodies.Single(pair=>pair.Item2.Name==omittedName).Item2.Visible&&
    (string)Get(GroupById(restoredProject,otherId),"Name")=="Pending fixture rename",
    "normal source update restores the body and its visibility in the existing part, and applies the pending rename");
   ValidateRemovalReferences(restored,nativeMate.Item2);
   app.ActivateDoc3(working.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error);
   Check(!NativeBodies(reopenedInstance).Single(body=>body.Name==omittedName).Visible,
    "restoring from source preserves the previous working copy's display state");
   Check(sourceHashes.All(file=>Hash(file.Key)==file.Value),"restoration preserves original source CAD files");
  }
  File.WriteAllText(System.IO.Path.Combine(folder,"body-removal-result.txt"),"PASS focused removal, native reference preservation, and source restoration");
 }
 static void CheckCompanionHandoff(Assembly code,ISldWorks app,ModelDoc2 source,object project,object result,string folder){
  const BindingFlags flags=BindingFlags.Instance|BindingFlags.NonPublic;
  var prefs=Create(code,"UI.ExporterSettings",System.IO.Path.Combine(folder,"handoff-settings.xml"));
  using(var host=new Form {ClientSize=new System.Drawing.Size(320,800),StartPosition=FormStartPosition.Manual,Location=new System.Drawing.Point(-20000,-20000),ShowInTaskbar=false}){
   var workspace=(Control)Create(code,"UI.ProjectWorkspace",app,prefs);var type=workspace.GetType();
   host.Controls.Add(workspace);host.Show();
   int activation=0;app.ActivateDoc3(source.GetTitle(),false,0,ref activation);
   type.GetMethod("SelectProject",flags).Invoke(workspace,new[]{project,(object)source});
   Check((bool)type.GetMethod("Navigate",flags).Invoke(workspace,new object[]{"Components"}),"docked workspace shows the source before the copy handoff");
   ((System.Windows.Forms.Timer)type.GetField("timer",flags).GetValue(workspace)).Stop();
   var editor=type.GetField("components",flags).GetValue(workspace);var editorType=editor.GetType();
   var status=workspace.Controls.Find("WorkspaceTask",true).Single();var progress=workspace.Controls.Find("WorkspaceProgress",true).Single();
   var stop=(Button)workspace.Controls.Find("WorkspaceStop",true).Single();var details=(Button)workspace.Controls.Find("WorkspaceTaskDetails",true).Single();
   var log=workspace.Controls.Find("WorkspaceLog",true).Single();
   ((Control)editorType.GetField("status",flags).GetValue(editor)).Text="Copying the companion assembly and matching appearances for the current tagged component group.";
   ((Control)editorType.GetField("log",flags).GetValue(editor)).Text="Fixture task log";
   var cancelField=editorType.GetField("cancel",flags);
   using(var cancellation=new System.Threading.CancellationTokenSource()){
    cancelField.SetValue(editor,cancellation);
    try{
     type.GetMethod("UpdateTaskFooter",flags).Invoke(workspace,null);
     foreach(var width in new[]{300,320}){
      host.ClientSize=new System.Drawing.Size(width,800);Application.DoEvents();
      Check(status.Visible&&status.Height>status.Font.Height&&status.Parent.ClientRectangle.Contains(status.Bounds)&&
       progress.Visible&&progress.Top>=status.Bottom&&new[]{stop,details}.All(button=>button.Visible&&button.Enabled&&
        button.Parent.ClientRectangle.Contains(button.Bounds)&&workspace.ClientRectangle.Contains(workspace.RectangleToClient(button.RectangleToScreen(button.ClientRectangle)))),
       "docked status wraps and task actions fit at "+width+" px");
     }
     details.PerformClick();Check(log.Visible&&log.Text=="Fixture task log","Task details opens a populated log");
     stop.PerformClick();Check(cancellation.IsCancellationRequested,"visible Stop still requests task cancellation");
    }finally{cancelField.SetValue(editor,null);}
   }
   app.ActivateDoc3(((ModelDoc2)Get(result,"Document")).GetTitle(),false,0,ref activation);
   editorType.GetMethod("CompleteCompanionCopy",flags).Invoke(editor,new[]{result});Application.DoEvents();
   var stage=(string)type.GetProperty("CurrentStage",flags).GetValue(workspace,null);
   Check(stage=="Joints"&&status.Visible&&status.Text.Contains("Companion copy saved")&&status.Text.Contains("Native Mate command")&&status.Text.Contains("Scan native mates"),"the saved companion opens Joints with a completion message before the timer runs");
   Check(!progress.Visible&&!stop.Visible&&!details.Visible&&!log.Visible,"the companion handoff clears stale progress and empty task controls");
   var commands=Descendants(workspace.Controls.Find("JointWorkspace",true).Single()).OfType<Button>().Where(b=>b.Text=="Scan native mates"||b.Text=="Native Mate command").ToArray();
   Check(commands.Length==2&&commands.All(b=>b.Visible&&b.Enabled),"Joints mate commands are available after the handoff");
  }
 }
 public static void AssignmentRecovery(object application,string dll,string folder){
  var app=(ISldWorks)application;app.CommandInProgress=true;var code=Assembly.LoadFrom(dll);int error=0;
  System.Threading.SynchronizationContext.SetSynchronizationContext(new CadContext());
  var source=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
  var sourcePath=System.IO.Path.Combine(folder,"source-recovery.SLDASM");Save(source,sourcePath);
  var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  var shape=new Dictionary<string,object>{{"kind","box"},{"center",new[]{0d,0,0}},{"size",new[]{.2,.05,.05}}};
  typeof(SyntheticNativeCad).GetMethod("MakeShape",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{app,part,shape,true});
  var partPath=System.IO.Path.Combine(folder,"shaft.SLDPRT");Save(part,partPath);
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);
  var sourceInstance=((AssemblyDoc)source).AddComponent5(partPath,0,"",false,"",0,0,0);
  app.CloseDoc(part.GetTitle());Save(source,sourcePath);
  var sourceProject=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Open").Invoke(null,new object[]{sourcePath});
  var shaft=Create(code,"Preparation.ComponentDefinition");Set(shaft,"Name","Front Propshaft");Set(shaft,"MvpRole","front_propshaft");
  var shaftId=(string)Get(shaft,"Id");
  var selection=Create(code,"Preparation.FrameSelection",app,source,true);
  source.ClearSelection2(true);Check(sourceInstance.Select4(false,null,false),"select the source propshaft");
  var assignment=Call(selection,"Capture");
  code.GetType("BeamNG.Cad.Preparation.ComponentAssignments").GetMethod("Physical").Invoke(null,
   new[]{sourceProject,shaft,assignment,Call(selection,"BodyIds",assignment),(object)sourcePath});
  ((IList)Get(sourceProject,"Components")).Add(shaft);Call(sourceProject,"Save");
  var service=Create(code,"Preparation.AssociationAssembly",app,source);
  var created=Wait(Call(service,"Create",sourceProject,System.IO.Path.Combine(folder,"working"),null,System.Threading.CancellationToken.None));
  var rootReceipt=(string)Get(created,"ReceiptPath");
  var links=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink");var read=links.GetMethod("Read");
  var register=links.GetMethod("Register");register.Invoke(null,new object[]{rootReceipt});
  var working=(ModelDoc2)Get(created,"Document");var copy=Get(created,"Project");
  app.ActivateDoc3(working.GetTitle(),false,0,ref error);
  var copiedBody=Bodies(Create(code,"Preparation.FrameSelection",app,working,true),GroupById(copy,shaftId)).Single();
  var copiedPart=copiedBody.Item1.GetPathName();
  working.ClearSelection2(true);working.SketchManager.Insert3DSketch(true);
  var edge=(Entity)((object[])copiedBody.Item2.GetEdges())[0];
  Check(edge.Select4(false,((SelectionMgr)working.SelectionManager).CreateSelectData())&&
   working.SketchManager.SketchUseEdge3(false,false),"working sketch references the retained shaft");
  working.SketchManager.Insert3DSketch(true);
  Feature sketchFeature=null;
  for(var feature=(Feature)working.FirstFeature();feature!=null;feature=(Feature)feature.GetNextFeature())
   if(feature.GetTypeName2()=="3DProfileFeature")sketchFeature=feature;
  Check(sketchFeature!=null,"find the shaft reference sketch");
  var nativeSketch=NativeReference(working,sketchFeature);
  working.ClearSelection2(true);SaveDirtyFixtureCad(app,working);
  var copiedPartHash=Hash(copiedPart);
  Action<object,string> verify=(result,role)=>{
   var output=(ModelDoc2)Get(result,"Document");var project=Get(result,"Project");var group=GroupById(project,shaftId);
   Check((string)Get(group,"Name")=="Front Propshaft"&&(string)Get(group,"MvpRole")==role,"repair restores the source group name and role");
   var assigned=Bodies(Create(code,"Preparation.FrameSelection",app,output,true),group).Single();
   Check(string.Equals(assigned.Item1.GetPathName(),copiedPart,StringComparison.OrdinalIgnoreCase)&&
    ((object[])((AssemblyDoc)output).GetComponents(true)).Length==1&&Hash(copiedPart)==copiedPartHash,
    "repair reuses the copied shaft exactly once and preserves its part file");
   var savedFeature=ResolveNative(output,nativeSketch) as Feature;
   var savedSketch=savedFeature==null?null:savedFeature.GetSpecificFeature2() as Sketch;
   Check(savedSketch!=null&&savedSketch.RelationManager.GetRelationsCount((int)swSketchRelationFilterType_e.swExternal)>0&&
    savedSketch.RelationManager.GetRelationsCount((int)swSketchRelationFilterType_e.swDangling)==0,
    "native sketch reference stays resolved after assignment repair");
  };
  var groups=(IList)Get(copy,"Components");groups.Remove(GroupById(copy,shaftId));Call(copy,"Save");
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);
  var restored=Wait(Call(service,"Update",sourceProject,rootReceipt,false,null,System.Threading.CancellationToken.None));
  verify(restored,"front_propshaft");

  // Stage a new revision with the native copy intact and only its assignment metadata missing.
  // The source already records the new role, so an update cannot rely on a source edit being pending.
  const string savedGraph="{\"version\":3,\"endpoints\":[{\"id\":\"rear\",\"name\":\"Shared propshaft centre\"},{\"id\":\"front\",\"name\":\"Front differential input\"}],\"shafts\":[{\"id\":\"section\",\"name\":\"Front propshaft section\",\"a\":\"rear\",\"b\":\"front\",\"representation\":\"fixed_axis\"}]}";
  var graphType=code.GetType("BeamNG.Cad.Preparation.Driveline");
  var serialize=links.GetMethod("Serialized",BindingFlags.Static|BindingFlags.NonPublic);
  Func<object,string> graphState=project=>(string)serialize.Invoke(null,new[]{Get(project,"Driveline"),(object)graphType});
  Set(shaft,"MvpRole","drive_shaft");Call(sourceProject,"Save");
  Func<string,bool,object> breakAssignment=(name,retainPart)=>{
   var earlier=read.Invoke(null,new object[]{rootReceipt});
   var fixture=System.IO.Path.Combine(folder,"working","r-"+name);Directory.CreateDirectory(fixture);
   File.Copy(rootReceipt,System.IO.Path.Combine(fixture,"previous-working-assembly.json"));
   var priorAssembly=(string)Get(earlier,"Assembly");
   var candidate=System.IO.Path.Combine(fixture,"Companion_"+name+".SLDASM");
   if(retainPart)File.Copy(priorAssembly,candidate);
   else{
    var empty=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
    Save(empty,candidate);app.CloseDoc(empty.GetTitle());
   }
   var projectPath=candidate+".beamng-project.json";File.Copy((string)Get(earlier,"Project"),projectPath);
   var project=LoadProject(code,projectPath);Set(project,"SourceDocument",candidate);
   var components=(IList)Get(project,"Components");components.Remove(GroupById(project,shaftId));
   var placeholder=Create(code,"Preparation.ComponentDefinition");Set(placeholder,"Id",shaftId);Set(placeholder,"MvpRole","drive_shaft");
   components.Add(placeholder);
   Set(project,"Driveline",graphType.GetMethod("FromJson").Invoke(null,new object[]{savedGraph}));Call(project,"Save");
   Set(earlier,"PreviousAssembly",priorAssembly);Set(earlier,"Assembly",candidate);Set(earlier,"Project",projectPath);
   Set(earlier,"SourceComponents",Get(sourceProject,"Components"));
   var receiptGroups=(IList)Get(earlier,"Groups");receiptGroups.Remove(receiptGroups.Cast<object>().Single(g=>Equals(Get(g,"Id"),shaftId)));
   code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(earlier.GetType()).Invoke(null,new[]{rootReceipt,earlier});
   register.Invoke(null,new object[]{rootReceipt});
   app.ActivateDoc3(source.GetTitle(),false,0,ref error);
   return project;
  };
  var broken=breakAssignment("missing-assignment",true);
  var brokenAssembly=(string)Get(broken,"SourceDocument");var brokenProjectPath=PathOf(broken);
  var graphBefore=graphState(broken);
  var sourceHash=Hash(sourcePath);var brokenHash=Hash(brokenAssembly);var brokenProjectHash=Hash(brokenProjectPath);
  var status=(string)links.GetMethod("Status").Invoke(null,new[]{broken,(object)rootReceipt});
  Check(status.Contains("Front Propshaft")&&!status.StartsWith("Saved assignments are synchronized"),"companion status names the missing source assignment");
  var recovered=Wait(Call(service,"Update",sourceProject,rootReceipt,false,null,System.Threading.CancellationToken.None));
  verify(recovered,"drive_shaft");
  var projectAfter=LoadProject(code,PathOf(Get(recovered,"Project")));
  Check(graphState(projectAfter)==graphBefore,"repaired companion preserves the unassigned wire and the saved driveline graph");
  var repairedReceipt=read.Invoke(null,new object[]{rootReceipt});
  Check(((IList)Get(repairedReceipt,"Groups")).Cast<object>().Count(g=>Equals(Get(g,"Id"),shaftId))==1&&
   Hash(sourcePath)==sourceHash&&Hash(brokenAssembly)==brokenHash&&Hash(brokenProjectPath)==brokenProjectHash,
   "the promoted receipt records the restored group and retains the source and previous revision");
  breakAssignment("missing-instance",false);
  var recopied=Wait(Call(service,"Update",sourceProject,rootReceipt,false,null,System.Threading.CancellationToken.None));
  var newDocument=(ModelDoc2)Get(recopied,"Document");var recopyProject=Get(recopied,"Project");
  var newBody=Bodies(Create(code,"Preparation.FrameSelection",app,newDocument,true),GroupById(recopyProject,shaftId)).Single();
  Check(!string.Equals(newBody.Item1.GetPathName(),copiedPart,StringComparison.OrdinalIgnoreCase)&&
   ((object[])((AssemblyDoc)newDocument).GetComponents(true)).Length==1&&graphState(recopyProject)==graphBefore,
   "repair copies a single source body when the historical native instance is absent");
  File.WriteAllText(System.IO.Path.Combine(folder,"assignment-recovery-result.txt"),"PASS companion assignment recovery");
 }
 public static void Sync(object application,string dll,string folder){
  var app=(ISldWorks)application;app.CommandInProgress=true;var code=Assembly.LoadFrom(dll);int error=0,warning=0;
  System.Threading.SynchronizationContext.SetSynchronizationContext(new CadContext());
  var sourcePath=Directory.GetFiles(folder,"*.SLDASM").Where(p=>!System.IO.Path.GetFileName(p).StartsWith("~$")).Single();var source=(ModelDoc2)app.GetOpenDocumentByName(sourcePath);if(source==null)source=(ModelDoc2)app.OpenDoc6(sourcePath,2,1,"",ref error,ref warning);
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);
  var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");var links=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink");
  var sourceProject=projectType.GetMethod("Load").Invoke(null,new object[]{sourcePath+".beamng-project.json"});var sourceGroups=(IList)Get(sourceProject,"Components");
  var rootReceipt=System.IO.Path.Combine(folder,"working","working-assembly.json");links.GetMethod("Register").Invoke(null,new object[]{rootReceipt});
  var receipt=links.GetMethod("Read").Invoke(null,new object[]{rootReceipt});var workingPath=(string)Get(receipt,"Assembly");var workingProjectPath=(string)Get(receipt,"Project");
  var working=(ModelDoc2)app.GetOpenDocumentByName(workingPath);if(working==null)working=(ModelDoc2)app.OpenDoc6(workingPath,2,1,"",ref error,ref warning);
  var workingProject=projectType.GetMethod("Load").Invoke(null,new object[]{workingProjectPath});var workingGroups=(IList)Get(workingProject,"Components");
  Check((string)links.GetMethod("Find").Invoke(null,new[]{sourceProject})==rootReceipt&&(string)links.GetMethod("Find").Invoke(null,new[]{workingProject})==rootReceipt,"source and companion links persist independently of selected project");
  app.ActivateDoc3(working.GetTitle(),false,0,ref error);working.ClearSelection2(true);working.SketchManager.Insert3DSketch(true);var point=working.SketchManager.CreatePoint(.3,.4,.5);working.SketchManager.Insert3DSketch(true);
  working.ClearSelection2(true);var manager=(SelectionMgr)working.SelectionManager;manager.AddSelectionListObject(point,manager.CreateSelectData());var mounts=Create(code,"Preparation.MountAnchors",app,working);
  var kept=Call(mounts,"Capture",workingGroups[0],"Keep frame datum");var replaced=Call(mounts,"Capture",workingGroups[1],"Changed group datum");var removed=Call(mounts,"Capture",workingGroups[2],"Removed panel datum");
  foreach(var a in new[]{kept,replaced,removed})((IList)Get(workingProject,"Anchors")).Add(a);
  var local=Create(code,"Preparation.ComponentDefinition");Set(local,"Name","Companion-only reference group");workingGroups.Add(local);
  Set(Get(workingGroups[0],"Hull"),"Width",17);Set(Get(workingGroups[1],"AppearanceCoilover"),"HousingMount","bottom");Call(workingProject,"Save");
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);var service=Create(code,"Preparation.AssociationAssembly",app,source);bool blocked=false;
  try{Wait(Call(service,"Update",sourceProject,rootReceipt,false,null,System.Threading.CancellationToken.None));}catch(Exception ex){blocked=ex.ToString().Contains("Save the companion");}
  Check(blocked,"unsaved companion reference work blocks an update without discarding it");
  app.ActivateDoc3(working.GetTitle(),false,0,ref error);Save(working,workingPath);
  var selection=Create(code,"Preparation.FrameSelection",app,working,true);var framePair=Bodies(selection,workingGroups[0]).Single();var framePartPath=framePair.Item1.GetPathName();
  working.ClearSelection2(true);((Entity)((object[])framePair.Item2.GetVertices())[0]).Select4(false,null);
  var vertexMount=Call(mounts,"Capture",workingGroups[0],"Keep vertex mount");((IList)Get(workingProject,"Anchors")).Add(vertexMount);Call(workingProject,"Save");
  var part=(ModelDoc2)app.GetOpenDocumentByName(framePartPath);if(part==null)part=(ModelDoc2)app.OpenDoc6(framePartPath,1,1,"",ref error,ref warning);app.ActivateDoc3(part.GetTitle(),false,0,ref error);
  part.SketchManager.Insert3DSketch(true);part.SketchManager.CreatePoint(1,2,3);part.SketchManager.Insert3DSketch(true);Save(part,framePartPath);app.CloseDoc(part.GetTitle());
  app.ActivateDoc3(working.GetTitle(),false,0,ref error);Save(working,workingPath);
  var frameHash=Hash(framePartPath);var workingHash=Hash(workingPath);var workingProjectHash=Hash(workingProjectPath);var sourceHash=Hash(sourcePath);
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);
  Set(sourceGroups[0],"Name","Renamed frame");var dropped=sourceGroups[2];sourceGroups.RemoveAt(2);
  var sourceSelection=Create(code,"Preparation.FrameSelection",app,source,true);var instances=((object[])((AssemblyDoc)source).GetComponents(true)).Cast<Component2>().ToArray();
  source.ClearSelection2(true);instances.Single(c=>System.IO.Path.GetFileName(c.GetPathName())=="source_part_3.SLDPRT").Select4(false,null,false);var capture=Call(sourceSelection,"Capture");
  code.GetType("BeamNG.Cad.Preparation.ComponentAssignments").GetMethod("Physical").Invoke(null,new[]{sourceProject,sourceGroups[1],capture,Call(sourceSelection,"BodyIds",capture),(object)sourcePath});
  source.ClearSelection2(true);instances.Single(c=>System.IO.Path.GetFileName(c.GetPathName())=="source_part_2.SLDPRT").Select4(false,null,false);capture=Call(sourceSelection,"Capture");
  var added=Create(code,"Preparation.ComponentDefinition");Set(added,"Name","New surface panel");Set(added,"MvpRole","panel");Set(added,"Template","panel");Set(added,"SurfaceMassMode","ignore");
  code.GetType("BeamNG.Cad.Preparation.ComponentAssignments").GetMethod("Physical").Invoke(null,new[]{sourceProject,added,capture,Call(sourceSelection,"BodyIds",capture),(object)sourcePath});sourceGroups.Add(added);Call(sourceProject,"Save");
  var pending=(string)links.GetMethod("Status").Invoke(null,new[]{sourceProject,(object)rootReceipt});Check(pending.Contains("1 added")&&pending.Contains("1 removed")&&pending.Contains("2 changed"),"all source list edits are visible as pending");
  // Reproduce the modeless UI failure: source workflow, companion active in CAD.
  var prefs=Create(code,"UI.ExporterSettings",System.IO.Path.Combine(folder,"sync-ui-settings.xml"));Call(prefs,"SelectProject",sourceProject);Call(prefs,"Save");
  var workflowType=code.GetType("BeamNG.Cad.UI.ComponentWorkflow");var values=new List<int>();
  var sourceProjectHash=Hash(PathOf(sourceProject));var originalReceiptHash=Hash(rootReceipt);
  using(var window=(Form)Create(code,"UI.ComponentWorkflow",app,source,prefs)){
   window.Show();Application.DoEvents();app.ActivateDoc3(working.GetTitle(),false,0,ref error);
   var tabs=(TabControl)window.Controls.Find("WorkflowPages",true).Single();tabs.SelectedTab=tabs.TabPages.Cast<TabPage>().Single(p=>p.Text=="Components");
   var list=(ListBox)window.Controls.Find("Components",true).Single();list.SelectedItem=list.Items.Cast<object>().Single(c=>(string)Get(c,"Name")=="New surface panel");
   ((Button)window.Controls.Find("AssignCurrentSelection",true).Single()).PerformClick();Application.DoEvents();
   Check(window.Controls.Find("ComponentStatus",true).Single().Text.Contains("Activate the assembly")&&Hash(PathOf(sourceProject))==sourceProjectHash,"selection capture still rejects another active document without changing assignments");
   ShowCompanion(window);
   ((Button)window.Controls.Find("OpenCompanion",true).Single()).PerformClick();Application.DoEvents();
   var opened=Application.OpenForms.Cast<Form>().Single(f=>f.GetType()==workflowType);
   var message=opened.Controls.Find("ComponentStatus",true).Single().Text;
   Check(message.StartsWith("Opened saved companion revision.")&&message.Contains("New surface panel")&&message.Contains("updates pending"),"Open companion from an inactive source reports the uncopied panel explicitly");
   Check(Hash(rootReceipt)==originalReceiptHash&&Hash(PathOf(sourceProject))==sourceProjectHash,"opening the companion does not copy or discard pending assignments");opened.Close();
  }
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);
  using(var window=(Form)Create(code,"UI.ComponentWorkflow",app,source,prefs)){
   window.Show();Application.DoEvents();app.ActivateDoc3(working.GetTitle(),false,0,ref error);
   var bar=(ProgressBar)workflowType.GetField("progress",BindingFlags.Instance|BindingFlags.NonPublic).GetValue(window);
   var context=System.Threading.SynchronizationContext.Current as CadContext;
   var tabs=(TabControl)window.Controls.Find("WorkflowPages",true).Single();ShowCompanion(window);
   ((Button)window.Controls.Find("UpdateCompanion",true).Single()).PerformClick();
   var until=DateTime.UtcNow.AddMinutes(5);
   while(!window.IsDisposed&&workflowType.GetField("cancel",BindingFlags.Instance|BindingFlags.NonPublic).GetValue(window)!=null&&DateTime.UtcNow<until){if(context!=null)context.Drain();Application.DoEvents();values.Add(bar.Value);System.Threading.Thread.Sleep(10);}
   values.Add(bar.Value);
   Check(window.IsDisposed,"Update companion completes from inactive source workflow: "+(window.IsDisposed?"completed":window.Controls.Find("ComponentStatus",true).Single().Text));
   foreach(var opened in Application.OpenForms.Cast<Form>().Where(f=>f.GetType()==workflowType).ToArray())opened.Close();
  }
  receipt=links.GetMethod("Read").Invoke(null,new object[]{rootReceipt});
  var output=(ModelDoc2)app.GetOpenDocumentByName((string)Get(receipt,"Assembly"));var revised=projectType.GetMethod("Load").Invoke(null,new object[]{(string)Get(receipt,"Project")});var groups=((IEnumerable)Get(revised,"Components")).Cast<object>().ToArray();
  Check(output.GetPathName()!=workingPath&&Hash(workingPath)==workingHash&&Hash(workingProjectPath)==workingProjectHash,"update creates a revision without altering prior assembly or project");
  Check(Hash(sourcePath)==sourceHash,"source CAD remains unchanged by synchronization");
  Check(((object[])((AssemblyDoc)output).GetComponents(true)).Length==3,"updated native assembly contains exactly its three assigned groups");
  Check(Hash(framePartPath)==frameHash,"unchanged frame part including its added reference sketch is not rewritten");
  Check(groups.Any(c=>(string)Get(c,"Id")== (string)Get(added,"Id"))&&!groups.Any(c=>(string)Get(c,"Id")== (string)Get(dropped,"Id")),"added and removed source groups synchronize");
  Check(groups.Any(c=>(string)Get(c,"Id")== (string)Get(local,"Id")),"companion-only group is retained");
  Check((string)Get(Get(groups.Single(c=>(string)Get(c,"Id")== (string)Get(sourceGroups[1],"Id")),"AppearanceCoilover"),"HousingMount")=="bottom","unchanged companion coilover settings survive geometry reassignment");
  var frame=groups.Single(c=>(string)Get(c,"Id")== (string)Get(sourceGroups[0],"Id"));Check((string)Get(frame,"Name")=="Renamed frame"&&(int)Get(Get(frame,"Hull"),"Width")==17,"source rename applies without overwriting unchanged companion tuning");
  var newSelection=Create(code,"Preparation.FrameSelection",app,output,true);var frameBody=Bodies(newSelection,frame).Single();Check(frameBody.Item1.ComponentReference=="Renamed frame"&&string.Equals(frameBody.Item1.GetPathName(),framePartPath,StringComparison.OrdinalIgnoreCase),"native component reference label updates while reusing its existing part");
  var anchors=((IEnumerable)Get(revised,"Anchors")).Cast<object>().ToArray();
  Check((string)Get(anchors.Single(a=>(string)Get(a,"Id")== (string)Get(kept,"Id")),"Status")=="resolved","unchanged mounting reference survives revision copy");
  Check((string)Get(anchors.Single(a=>(string)Get(a,"Id")== (string)Get(vertexMount,"Id")),"Status")=="resolved","unchanged component vertex mount is rebound to the new assembly context");
  Check((string)Get(anchors.Single(a=>(string)Get(a,"Id")== (string)Get(replaced,"Id")),"Status")=="needs_repair","replaced geometry explicitly invalidates its mounting references");
  Check(!anchors.Any(a=>(string)Get(a,"Id")== (string)Get(removed,"Id")),"removed group mounts are removed only from new revision");
  Check(values.Last()==100&&values.Zip(values.Skip(1),(a,b)=>b>=a).All(x=>x),"update progress is monotonic and completes");
  Check((string)Get(Get(revised,"Identity"),"Id")== (string)Get(Get(workingProject,"Identity"),"Id"),"companion mod identity survives updates");
  Check(new[]{"LastBuildReceipt","FrameBuildReceipt","PhysicsBuildReceipt","PhysicsTemplateReceipt"}.All(n=>string.IsNullOrEmpty((string)Get(revised,n))),"updated revision cannot inherit old build qualification");
  Check(((string)links.GetMethod("Status").Invoke(null,new[]{sourceProject,(object)rootReceipt})).StartsWith("Saved assignments are synchronized"),"pending indicator clears after successful update");
  var revisedPath=output.GetPathName();var revisedProjectPath=PathOf(revised);app.CloseDoc(output.GetTitle());output=(ModelDoc2)app.OpenDoc6(revisedPath,2,1,"",ref error,ref warning);app.ActivateDoc3(output.GetTitle(),false,0,ref error);
  revised=projectType.GetMethod("Load").Invoke(null,new object[]{revisedProjectPath});newSelection=Create(code,"Preparation.FrameSelection",app,output,true);
  Check(((IEnumerable)Get(revised,"Components")).Cast<object>().Where(c=>((IList)Get(c,"Selections")).Count>0).All(c=>Bodies(newSelection,c).Count>0),"all updated CAD groups resolve after native reopen");
  foreach(var c in ((IEnumerable)Get(revised,"Components")).Cast<object>().Where(c=>((IList)Get(c,"Selections")).Count>0)){var f=Create(code,"Preparation.FrameAssignment");Set(f,"Configuration",Get(c,"Configuration"));Set(f,"Selections",Get(c,"Selections"));Check(((IEnumerable)Get(c,"BodyIds")).Cast<string>().SequenceEqual(((IEnumerable)Call(newSelection,"BodyIds",f)).Cast<string>()),"stored body IDs survive reopen for "+Get(c,"Name"));}
  var reopenedMounts=Create(code,"Preparation.MountAnchors",app,output);foreach(var id in new[]{(string)Get(kept,"Id"),(string)Get(vertexMount,"Id")})Call(reopenedMounts,"Update",((IEnumerable)Get(revised,"Anchors")).Cast<object>().Single(a=>(string)Get(a,"Id")==id));
  Check(true,"unchanged assembly datum and component vertex mount resolve after reopen");
  var vertexSaved=((IEnumerable)Get(revised,"Anchors")).Cast<object>().Single(a=>(string)Get(a,"Id")== (string)Get(vertexMount,"Id"));var bodyRefs=(IList)Get(vertexSaved,"BodyReferences");var originalBodyRef=bodyRefs[0];
  var otherGroup=((IEnumerable)Get(revised,"Components")).Cast<object>().Single(c=>(string)Get(c,"Id")== (string)Get(sourceGroups[1],"Id"));bodyRefs[0]=Get(((IList)Get(otherGroup,"Selections"))[0],"Reference");
  blocked=false;try{Call(reopenedMounts,"Update",vertexSaved);}catch{blocked=true;}Check(blocked,"mount ownership check still rejects a reference to another body");bodyRefs[0]=originalBodyRef;Call(reopenedMounts,"Update",vertexSaved);
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);var receiptHash=Hash(rootReceipt);var noop=Wait(Call(service,"Update",sourceProject,rootReceipt,false,null,System.Threading.CancellationToken.None));
  Check(((ModelDoc2)Get(noop,"Document")).GetPathName()==revisedPath&&Hash(rootReceipt)==receiptHash,"no-op update creates no extra revision or rewritten receipt");
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);blocked=false;try{Wait(Call(service,"Update",sourceProject,rootReceipt,false,null,new System.Threading.CancellationToken(true)));}catch{blocked=true;}Check(blocked&&Hash(rootReceipt)==receiptHash,"cancelled update cannot promote an incomplete revision");
  // Force refresh is explicit; it also tests replacing geometry with the same durable selections.
  var moved=instances.Single(c=>System.IO.Path.GetFileName(c.GetPathName())=="source_part_0.SLDPRT");var data=(double[])moved.Transform2.ArrayData;data[9]+=.25;moved.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(data);Save(source,sourcePath);
  var expected=Bodies(sourceSelection,sourceGroups[0]).Select(p=>Properties(p.Item2,p.Item1)).Single();
  var refreshed=Wait(Call(service,"Update",sourceProject,rootReceipt,true,null,System.Threading.CancellationToken.None));var refreshDoc=(ModelDoc2)Get(refreshed,"Document");var refreshProject=Get(refreshed,"Project");
  var refreshFrame=((IEnumerable)Get(refreshProject,"Components")).Cast<object>().Single(c=>(string)Get(c,"Id")== (string)Get(sourceGroups[0],"Id"));
  var refreshedBody=Bodies(Create(code,"Preparation.FrameSelection",app,refreshDoc,true),refreshFrame).Single();Near(Properties(refreshedBody.Item2,refreshedBody.Item1),expected,"explicit geometry refresh copies changed CAD placement with unchanged assignment IDs");
  Check(Hash(framePartPath)==frameHash&&refreshedBody.Item1.GetPathName()!=framePartPath,"forced refresh retains the former part and its sketches for recovery");
  Check((string)Get(((IEnumerable)Get(refreshProject,"Anchors")).Cast<object>().Single(a=>(string)Get(a,"Id")== (string)Get(kept,"Id")),"Status")=="needs_repair","forced refresh flags former mounting references for repair");
  File.WriteAllText(System.IO.Path.Combine(folder,"sync-result.txt"),"PASS companion update, preservation, dirty-state, no-op and cancellation checks");
 }
 public static void Review(object application,string dll,string folder,string fixture){
  var app=(ISldWorks)application;app.CommandInProgress=true;var code=Assembly.LoadFrom(dll);int e=0,w=0;
  var path=Directory.GetFiles(System.IO.Path.Combine(fixture,"working"),"*.SLDASM").Single();
  var document=(ModelDoc2)app.OpenDoc6(path,2,1,"",ref e,ref w);if(document==null)throw new Exception("Open fixture "+e);
  app.ActivateDoc3(document.GetTitle(),false,0,ref e);
  var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");var projectPath=path+".beamng-project.json";var project=projectType.GetMethod("Load").Invoke(null,new object[]{projectPath});
  var originalPath=Directory.GetFiles(fixture,"*.SLDASM").Single();var original=(ModelDoc2)app.OpenDoc6(originalPath,2,1,"",ref e,ref w);
  var originalProject=projectType.GetMethod("Load").Invoke(null,new object[]{originalPath+".beamng-project.json"});var originalGroups=((IEnumerable)Get(originalProject,"Components")).Cast<object>().ToArray();
  var expectedColors=new Dictionary<string,string[]>();
  var originalSelection=Create(code,"Preparation.FrameSelection",app,original,true);app.ActivateDoc3(original.GetTitle(),false,0,ref e);
  foreach(var group in originalGroups.Take(3)){
   var pair=Bodies(originalSelection,group).Single();var reader=Create(code,"Preparation.SolidWorksAppearances",app,pair.Item1,pair.Item2);
   expectedColors[(string)Get(group,"Id")]=((object[])pair.Item2.GetFaces()).Cast<Face2>().Select(f=>string.Join(",",((double[])Get(Call(reader,"Read",f),"BaseColor")).Select(x=>Math.Round(x,3).ToString(System.Globalization.CultureInfo.InvariantCulture)))).OrderBy(x=>x).ToArray();
  }
  app.ActivateDoc3(document.GetTitle(),false,0,ref e);
  var groups=((IEnumerable)Get(project,"Components")).Cast<object>().ToArray();var selection=Create(code,"Preparation.FrameSelection",app,document,true);
  foreach(var group in groups.Take(3)){
   var pair=Bodies(selection,group).Single();var reader=Create(code,"Preparation.SolidWorksAppearances",app,pair.Item1,pair.Item2);
   var colors=((object[])pair.Item2.GetFaces()).Cast<Face2>().Select(f=>(double[])Get(Call(reader,"Read",f),"BaseColor")).ToArray();
   var actual=colors.Select(c=>string.Join(",",c.Select(x=>Math.Round(x,3).ToString(System.Globalization.CultureInfo.InvariantCulture)))).OrderBy(x=>x).ToArray();var expected=expectedColors[(string)Get(group,"Id")];
   Check(actual.SequenceEqual(expected),"copied "+Get(group,"Name")+" face colors match source: expected "+string.Join(";",expected)+" / actual "+string.Join(";",actual));
  }
  var prefs=Create(code,"UI.ExporterSettings",System.IO.Path.Combine(folder,"isolated-settings.xml"));prefs.GetType().GetProperty("LastProjectPath").SetValue(prefs,projectPath,null);
  var before=Hash(projectPath);
  using(var window=(Form)Create(code,"UI.ComponentWorkflow",app,document,prefs)){
   window.Show();Application.DoEvents();var tabs=(TabControl)window.Controls.Find("WorkflowPages",true).Single();tabs.SelectedTab=tabs.TabPages.Cast<TabPage>().Single(p=>p.Text=="Mounting points");
   var companionUpdate=(Button)window.Controls.Find("UpdateCompanion",true).Single();var companionOpen=(Button)window.Controls.Find("OpenCompanion",true).Single();
   Check(companionUpdate.Enabled&&companionOpen.Enabled&&window.Controls.Find("CompanionStatus",true).Single().Text.Contains("companion"),"native workflow discovers the companion receipt and exposes open/update controls");
   ShowCompanion(window);Application.DoEvents();
   using(var image=new System.Drawing.Bitmap(window.Width,window.Height)){window.DrawToBitmap(image,new System.Drawing.Rectangle(0,0,image.Width,image.Height));image.Save(System.IO.Path.Combine(folder,"companion-ui.png"));}
   tabs.SelectedTab=tabs.TabPages.Cast<TabPage>().Single(p=>p.Text=="Mounting points");
   var owner=(ComboBox)window.Controls.Find("MountOwner",true).Single();var mounts=(ListBox)window.Controls.Find("MountAnchors",true).Single();
   var search=(TextBox)window.Controls.Find("ComponentSearch",true).Single();search.Text="Frame";
   owner.SelectedItem=owner.Items.Cast<object>().Single(c=>(string)Get(c,"Name")=="Panel");Application.DoEvents();
   Check(tabs.SelectedTab.Text=="Mounting points"&&search.Text==""&&mounts.Items.Count==1&&(string)Get(mounts.Items[0],"Name")=="panel mount","mount selector switches owner in place, clears excluding filter and shows only its points");
   owner.SelectedItem=owner.Items.Cast<object>().Single(c=>(string)Get(c,"Name")=="Coilover");Check(mounts.Items.Count==0,"switching owner cannot retain another group's selected mounting point");
   tabs.SelectedTab=tabs.TabPages.Cast<TabPage>().Single(p=>p.Text=="Mounting points");owner.SelectedIndex=0;Application.DoEvents();
   using(var image=new System.Drawing.Bitmap(window.Width,window.Height)){window.DrawToBitmap(image,new System.Drawing.Rectangle(0,0,image.Width,image.Height));image.Save(System.IO.Path.Combine(folder,"mounting-ui.png"));}
   window.Close();
  }
  Check(Hash(projectPath)==before,"workflow navigation does not modify saved group assignments");
  var mountsService=Create(code,"Preparation.MountAnchors",app,document);
  document.ClearSelection2(true);document.SketchManager.Insert3DSketch(true);var point=document.SketchManager.CreatePoint(.1,.2,.3);document.SketchManager.Insert3DSketch(true);
  document.ClearSelection2(true);var manager=(SelectionMgr)document.SelectionManager;manager.AddSelectionListObject(point,manager.CreateSelectData());
  var mount=Call(mountsService,"Capture",groups[0],"Working reference "+Guid.NewGuid().ToString("N").Substring(0,6));Set(mount,"Offset",new[]{.01,.02,.03});Call(mountsService,"Update",mount);
  Near((double[])Get(mount,"Position"),new[]{.11,-.33,.22},"new assembly 3D datum offsets use assembly coordinates");
  ((IList)Get(project,"Anchors")).Add(mount);Call(project,"Save");Save(document,path);app.CloseDoc(document.GetTitle());document=(ModelDoc2)app.OpenDoc6(path,2,1,"",ref e,ref w);app.ActivateDoc3(document.GetTitle(),false,0,ref e);
  var reloaded=projectType.GetMethod("Load").Invoke(null,new object[]{projectPath});var saved=((IEnumerable)Get(reloaded,"Anchors")).Cast<object>().Single(a=>(string)Get(a,"Id")== (string)Get(mount,"Id"));
  Call(Create(code,"Preparation.MountAnchors",app,document),"Update",saved);Near((double[])Get(saved,"Position"),new[]{.11,-.33,.22},"new working assembly datum resolves after native save / reopen");
  File.WriteAllText(System.IO.Path.Combine(folder,"result.txt"),"PASS appearance, full mounting UI and persistent working datum checks");
 }
 public static void Run(object application,string dll,string folder,string python,bool workspaceHandoffOnly){
  var app=(ISldWorks)application;app.CommandInProgress=true;var code=Assembly.LoadFrom(dll);
  System.Threading.SynchronizationContext.SetSynchronizationContext(new CadContext());
  int error=0;var source=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
  var sourcePath=System.IO.Path.Combine(folder,"source_"+Guid.NewGuid().ToString("N").Substring(0,8)+".SLDASM");Save(source,sourcePath);
  var db=((IEnumerable)app.GetMaterialDatabases()).Cast<string>().Single(p=>System.IO.Path.GetFileName(p).Equals("solidworks materials.sldmat",StringComparison.OrdinalIgnoreCase));
  var instances=new List<Component2>();var files=new List<string>{sourcePath};
  for(var i=0;i<4;i++){
   Console.WriteLine("Native fixture part "+(i+1)+" / 4");
   var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
   var shape=new Dictionary<string,object>{{"kind",i==2?"sheet":"box"},{"center",new[]{0d,0,0}},{"size",new[]{.2,.1,.05}}};
   typeof(SyntheticNativeCad).GetMethod("MakeShape",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{app,part,shape,true});
   if(i<3){
    ((PartDoc)part).SetMaterialPropertyName2("",db,"AISI 4130 Steel, normalized at 870C");
    part.MaterialPropertyValues=new[]{.2,.6,.3,.3,.8,.3,.4,0d,0};
    var body=((object[])((PartDoc)part).GetBodies2(-1,false)).Cast<Body2>().Single();
    ((Face2)((object[])body.GetFaces())[0]).MaterialPropertyValues=new[]{.9,.1,.2,.3,.8,.3,.4,0d,0};
   }
   part.SketchManager.Insert3DSketch(true);part.SketchManager.CreatePoint(9,8,7);part.SketchManager.Insert3DSketch(true);
   var path=System.IO.Path.Combine(folder,"source_part_"+i+".SLDPRT");Save(part,path);files.Add(path);
   app.ActivateDoc3(source.GetTitle(),false,0,ref error);
   var instance=((AssemblyDoc)source).AddComponent5(path,0,"",false,"",0,0,0);
   instance.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(new[]{0d,0,1,0,1,0,-1,0,0,i*.4,.3,-.2,1,0,0,0});instances.Add(instance);app.CloseDoc(part.GetTitle());
  }
  // Native render overrides deliberately disagree with the legacy RGB arrays.
  // Real imported assemblies retain both, and assembly display finishes must win.
  var texturePath=System.IO.Path.Combine(folder,"test-texture.png");
  using(var texture=new System.Drawing.Bitmap(8,8)){for(var x=0;x<8;x++)for(var y=0;y<8;y++)texture.SetPixel(x,y,(x+y)%2==0?System.Drawing.Color.Black:System.Drawing.Color.White);texture.Save(texturePath);}
  foreach(var index in new[]{0,2}){
   var materialFile=System.IO.Path.Combine(folder,"source-finish-"+index+".p2m");
   var materialText=File.ReadAllText(System.IO.Path.Combine(System.Environment.GetFolderPath(System.Environment.SpecialFolder.ProgramFiles),@"SOLIDWORKS Corp\SOLIDWORKS\data\graphics\materials\color.p2m"));
   File.WriteAllText(materialFile,System.Text.RegularExpressions.Regex.Replace(materialText,"(?m)^\"col1\"[^\\r\\n]*","\"col1\" "+(index==0?"0.2 0.4 0.2":"1 1 1")));
   var finish=source.Extension.CreateRenderMaterial(materialFile);
   Check(finish.AddEntity(instances[index]),"native appearance attaches to source component "+index);
   finish.LinkToFile=false;finish.ColorForm=(int)(index==2?swRenderMaterialColorForms_e.swRenderMaterialColorFormsImage:swRenderMaterialColorForms_e.swRenderMaterialColorFormsOne_Color);finish.Diffuse=.8;finish.Roughness=.35;
   if(index==2){finish.TextureFilename=texturePath;finish.FixedAspectRatio=false;finish.Width=.03;finish.Height=.04;}
   finish.PrimaryColor=index==0?0x336633:0xffffff;
   int mat1,mat2;Check(source.Extension.AddDisplayStateSpecificRenderMaterial(finish,1,null,out mat1,out mat2),"source display-state appearance saved "+index);
  }
  source.Extension.UpdateRenderMaterialsInSceneGraph(true);
  Save(source,sourcePath);
  var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");var project=projectType.GetMethod("Open").Invoke(null,new object[]{sourcePath});
  var selection=Create(code,"Preparation.FrameSelection",app,source,true);var assignments=code.GetType("BeamNG.Cad.Preparation.ComponentAssignments");
  var groups=(IList)Get(project,"Components");
  for(var i=0;i<3;i++){
   source.ClearSelection2(true);instances[i].Select4(false,null,false);var frame=Call(selection,"Capture");
   var c=Create(code,"Preparation.ComponentDefinition");Set(c,"Name",i==0?"Frame":i==1?"Coilover":"Panel");Set(c,"MvpRole",i==0?"frame":i==1?"fl_spring_damper":"panel");Set(c,"Template",i==0?"calibrated_frame":i==2?"panel":"bulk");
   assignments.GetMethod("Physical").Invoke(null,new[]{project,c,frame,Call(selection,"BodyIds",frame),(object)sourcePath});groups.Add(c);
   Set(c,"Thickness",.002);Set(c,"SurfaceMassMode","ignore");
   if(i==0){Set(c,"AppearanceSelections",Get(frame,"Selections"));Set(c,"AppearanceConfiguration",Get(frame,"Configuration"));Set(c,"AppearanceSourceDocument",sourcePath);}
   if(i==1){code.GetType("BeamNG.Cad.Preparation.CoiloverAppearance").GetMethod("Assign").Invoke(null,new[]{c,(object)"housing",frame,Call(selection,"BodyIds",frame),(object)sourcePath});var spring=Create(code,"Preparation.CoiloverSpring");Set(spring,"Mode","dual");Set(c,"CoiloverSpring",spring);}
  }
  groups.Add(Create(code,"Preparation.ComponentDefinition"));
  // Root assembly datums must work without creating anything in a source part.
  source.ClearSelection2(true);source.SketchManager.Insert3DSketch(true);var datum=source.SketchManager.CreatePoint(.7,.8,.9);source.SketchManager.Insert3DSketch(true);
  source.ClearSelection2(true);var manager=(SelectionMgr)source.SelectionManager;manager.AddSelectionListObject(datum,manager.CreateSelectData());
  var mounts=Create(code,"Preparation.MountAnchors",app,source);var anchor=Call(mounts,"Capture",groups[0],"assembly mount");
  Check((string)Get(anchor,"CoordinateSpace")=="assembly"&&(string)Get(anchor,"Status")=="resolved","assembly 3D datum binds explicitly to selected group");
  Near((double[])Get(anchor,"Position"),new[]{.7,-.9,.8},"assembly datum uses CAD-to-BeamNG mapping");((IList)Get(project,"Anchors")).Add(anchor);
  var anchor2=Call(mounts,"Capture",groups[2],"panel mount");((IList)Get(project,"Anchors")).Add(anchor2);
  var link=Create(code,"Preparation.MountConnection");Set(link,"AnchorA",Get(anchor,"Id"));Set(link,"AnchorB",Get(anchor2,"Id"));((IList)Get(project,"Connections")).Add(link);
  var sourceWorkspace=Get(project,"JointWorkspace");
  var inherited=Create(code,"Preparation.JointDefinition");Set(inherited,"Source","mates");Set(inherited,"Name","Source-only mate");((IList)Get(sourceWorkspace,"Joints")).Add(inherited);
  ((IList)Get(sourceWorkspace,"Mates")).Add(Create(code,"Preparation.NativeMateRecord"));
  ((IList)Get(sourceWorkspace,"Placements")).Add(Create(code,"Preparation.NativePlacement"));
  ((IDictionary)Get(sourceWorkspace,"Parameters")).Add("rack.travel",.03);
  Set(sourceWorkspace,"ScanDocument",sourcePath);Set(sourceWorkspace,"ScanConfiguration",source.ConfigurationManager.ActiveConfiguration.Name);
  Set(sourceWorkspace,"ScanHash","source-hash");Set(sourceWorkspace,"ScanStamp",123);
  var pivotBinding=Create(code,"Preparation.HardpointBinding");Set(pivotBinding,"Request","kept-pivot");Set(pivotBinding,"ComponentId",Get(groups[0],"Id"));
  Set(pivotBinding,"AnchorId",Get(anchor,"Id"));Set(pivotBinding,"Point","anchor");Set(pivotBinding,"JointId",Get(inherited,"Id"));((IList)Get(sourceWorkspace,"Bindings")).Add(pivotBinding);
  var centerBinding=Create(code,"Preparation.HardpointBinding");Set(centerBinding,"Request","discarded-centre");Set(centerBinding,"JointId",Get(inherited,"Id"));((IList)Get(sourceWorkspace,"Bindings")).Add(centerBinding);
  Set(project,"FrameBuildReceipt","old-frame");Set(project,"LastBuildReceipt","old-package");Set(project,"PhysicsBuildReceipt","old-physics");Set(project,"PhysicsTemplateReceipt","old-template");
  Call(project,"Save");Save(source,sourcePath);files.Add(PathOf(project));
  // A body saved inside a lightweight component must resolve before selection.
  var highlight=Create(code,"Preparation.FrameAssignment");Set(highlight,"Configuration",source.ConfigurationManager.ActiveConfiguration.Name);
  var highlightRef=Create(code,"Preparation.SelectionReference");object bodyInfo;var highlightBody=((object[])instances[1].GetBodies3(-1,out bodyInfo))[0];
  Set(highlightRef,"Kind","body");Set(highlightRef,"Name","Lightweight saved body");Set(highlightRef,"Reference",Convert.ToBase64String((byte[])source.Extension.GetPersistReference3(highlightBody)));Set(highlightRef,"ComponentReference",Convert.ToBase64String((byte[])source.Extension.GetPersistReference3(instances[1])));((IList)Get(highlight,"Selections")).Add(highlightRef);
  instances[1].SetSuppression2((int)swComponentSuppressionState_e.swComponentLightweight);
  Check(instances[1].GetSuppression2()==(int)swComponentSuppressionState_e.swComponentLightweight,"saved-body fixture is genuinely lightweight");
  Call(selection,"Show",highlight);Check(((SelectionMgr)source.SelectionManager).GetSelectedObjectCount2(-1)==1,"highlight loads a saved lightweight body's owner before resolving the body");
  source.ClearSelection2(true);Save(source,sourcePath);
  var before=files.ToDictionary(x=>x,Hash);var expected=((IEnumerable)groups).Cast<object>().Take(3).Select(g=>Bodies(selection,g).Select(b=>Properties(b.Item2,b.Item1)).ToArray()).ToArray();
  var sourceTextureScale=new Dictionary<int,double[]>();
  foreach(var index in new[]{0,2}){
   var pair=Bodies(selection,groups[index]).Single();var reader=Create(code,"Preparation.SolidWorksAppearances",app,pair.Item1,pair.Item2);
   var material=(RenderMaterial)Call(reader,"ReadNative",((object[])pair.Item2.GetFaces()).Cast<Face2>().First());
   Check(material!=null&&material.PrimaryColor==(index==0?0x336633:0xffffff),"source render fixture has intended colour before copy "+index+"; actual="+(material==null?"missing":material.PrimaryColor.ToString()));
   sourceTextureScale[index]=new[]{material.Width,material.Height};
   if(index==2)Check(File.Exists(material.TextureFilename)&&Hash(material.TextureFilename)==Hash(texturePath)&&material.Width>0&&material.Height>0,"source fixture has a saved texture and positive mapping size");
  }
  var service=Create(code,"Preparation.AssociationAssembly",app,source);var destination=System.IO.Path.Combine(folder,"working");
  var values=new List<int>();var messages=new List<string>();
  var result=Wait(Call(service,"Create",project,destination,new Action<int,string>((p,s)=>{values.Add(p);messages.Add(s);Console.WriteLine(p+"% "+s);}),System.Threading.CancellationToken.None));
  var output=(ModelDoc2)Get(result,"Document");var copy=Get(result,"Project");var copied=((IEnumerable)Get(copy,"Components")).Cast<object>().ToArray();
  Check(before.All(p=>Hash(p.Key)==p.Value),"source CAD and source project bytes unchanged");
  Check(!source.GetSaveFlag(),"source document not dirtied by snapshot");
  Check(copied.Length==4&&copied.Select(c=>(string)Get(c,"Id")).SequenceEqual(((IEnumerable)groups).Cast<object>().Select(c=>(string)Get(c,"Id"))),"all group IDs preserved including unassigned group");
  Check((string)Get(Get(copy,"Identity"),"Id")!=(string)Get(Get(project,"Identity"),"Id"),"working project gets independent mod identity");
  var copiedWorkspace=Get(copy,"JointWorkspace");var keptBinding=((IList)Get(copiedWorkspace,"Bindings")).Cast<object>().Single();
  Check(new[]{"Mates","Joints","Placements"}.All(key=>((IList)Get(copiedWorkspace,key)).Count==0)&&
   new[]{"ScanHash","ScanDocument","ScanConfiguration"}.All(key=>Get(copiedWorkspace,key)==null)&&(int)Get(copiedWorkspace,"ScanStamp")==0,
   "new companion opens with an empty native mate workspace");
  Check(Get(keptBinding,"JointId")==null&&(string)Get(keptBinding,"Status")=="needs_repair"&&
   (string)Get(keptBinding,"AnchorId")== (string)Get(anchor,"Id")&&((IDictionary)Get(copiedWorkspace,"Parameters")).Contains("rack.travel"),
   "copied manual point remains available for repair, with physical parameters retained");
  Check(new[]{"LastBuildReceipt","FrameBuildReceipt","PhysicsBuildReceipt","PhysicsTemplateReceipt"}.All(n=>string.IsNullOrEmpty((string)Get(copy,n))),"old build qualification is not carried across new native identities");
  Check(values.Last()==100&&values.Zip(values.Skip(1),(a,b)=>b>=a).All(v=>v),"progress reaches completion monotonically");
  var framePrefix="Frame \u00b7 ";
  var frameStages=new[]{"capturing appearances \u00b7 body 1 of 1 \u00b7 face 1 of 6","matching appearances \u00b7 body 1 of 1 \u00b7 face 1 of 6",
   "preparing appearance 1 of 1","applying appearance 1 of 1 \u00b7 face 1 of 6","applying appearance 1 of 1 \u00b7 face 6 of 6",
   "registering appearance 1 of 1","refreshing graphics","saving appearances","inserting group 1 of 3","rebinding group 1 of 3"};
  var stagePositions=frameStages.Select(stage=>messages.IndexOf(framePrefix+stage)).ToArray();
  Check(stagePositions[0]>=0&&stagePositions.Zip(stagePositions.Skip(1),(a,b)=>b>a).All(v=>v),"companion reports counted capture, matching, attachment and assembly stages in order");
  CheckCompanionHandoff(code,app,source,project,result,folder);
  if(workspaceHandoffOnly){File.WriteAllText(System.IO.Path.Combine(folder,"workspace-handoff.txt"),"PASS native companion workspace handoff and footer layout");return;}
  // The first three parts exercise material and appearance preservation. Copy the fourth, unpainted part separately.
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);
  var unpaintedProject=Call(project,"Fork",System.IO.Path.Combine(folder,"unpainted.beamng-project.json"));
  var unpaintedGroups=(IList)Get(unpaintedProject,"Components");unpaintedGroups.Clear();
  ((IList)Get(unpaintedProject,"Anchors")).Clear();((IList)Get(unpaintedProject,"Connections")).Clear();
  var unpainted=Create(code,"Preparation.ComponentDefinition");Set(unpainted,"Name","Unpainted");unpaintedGroups.Add(unpainted);
  source.ClearSelection2(true);instances[3].Select4(false,null,false);var unpaintedAssignment=Call(selection,"Capture");
  assignments.GetMethod("Physical").Invoke(null,new[]{unpaintedProject,unpainted,unpaintedAssignment,Call(selection,"BodyIds",unpaintedAssignment),(object)sourcePath});
  Call(unpaintedProject,"Save");source.ClearSelection2(true);messages.Clear();
  var partCopier=Create(code,"Preparation.AssociationAssembly",app,source);
  partCopier.GetType().GetField("copyPartsOnly",BindingFlags.Instance|BindingFlags.NonPublic).SetValue(partCopier,true);
  Wait(Call(partCopier,"Create",unpaintedProject,System.IO.Path.Combine(folder,"unpainted"),
   new Action<int,string>((p,s)=>messages.Add(s)),System.Threading.CancellationToken.None));
  Check(messages.Contains("Unpainted \u00b7 saving appearances")&&!messages.Any(message=>message.Contains("applying appearance")||message.Contains("registering appearance")),
   "an assigned group with no native finish skips native appearance counters");
  app.ActivateDoc3(output.GetTitle(),false,0,ref error);
  var outputSelection=Create(code,"Preparation.FrameSelection",app,output,true);
  for(var i=0;i<3;i++){
   var bodies=Bodies(outputSelection,copied[i]);Check(bodies.Count==1,"group "+i+" imports only its tagged body without duplicate appearances");Near(Properties(bodies[0].Item2,bodies[0].Item1),expected[i][0],"group "+i+" preserves placed geometry properties");
   var part=(PartDoc)bodies[0].Item1.GetModelDoc2();var native=((object[])part.GetBodies2(-1,false)).Cast<Body2>().Single();string materialDb;
   Check(native.GetMaterialPropertyName(bodies[0].Item1.ReferencedConfiguration,out materialDb)=="AISI 4130 Steel, normalized at 870C","group "+i+" preserves native physical material");
   var features=new List<string>();for(var f=(Feature)((ModelDoc2)part).FirstFeature();f!=null;f=(Feature)f.GetNextFeature())features.Add(f.GetTypeName2());
   Check(!features.Contains("3DProfileFeature"),"group "+i+" excludes source reference sketches");
  }
  Check((double)Get(copied[2],"Thickness")==.002&&(string)Get(copied[2],"SurfaceMassMode")=="ignore","surface mass settings retained");
  var pieces=(IList)Get(Get(copied[1],"AppearanceCoilover"),"Pieces");Check(pieces.Count==1&&(string)Get(pieces[0],"SourceDocument")==output.GetPathName(),"incomplete coilover assignment preserved and rebound without inventing pieces");
  Check((string)Get(Get(copied[1],"CoiloverSpring"),"Mode")=="dual","coilover settings retained");
  var prep=code.GetType("BeamNG.Cad.Preparation.PreparationFile").GetMethod("Load").Invoke(null,new object[]{output.GetPathName()});Check(Call(prep,"Frame",output.ConfigurationManager.ActiveConfiguration.Name)!=null,"frame definition rebound and saved for native frame workflow");
  Check(((IEnumerable)Get(copy,"Anchors")).Cast<object>().All(a=>(string)Get(a,"Status")=="needs_repair")&&((IList)Get(copy,"Connections")).Count==1,"existing mounts and connection topology retained with explicit repair status");
  Check(((object[])((AssemblyDoc)output).GetComponents(true)).Length==3,"assembly contains only assigned groups");
  var outputPath=output.GetPathName();var projectPath=PathOf(copy);app.CloseDoc(output.GetTitle());int e=0,w=0;
  output=(ModelDoc2)app.OpenDoc6(outputPath,2,1,"",ref e,ref w);app.ActivateDoc3(output.GetTitle(),false,0,ref error);
  copy=projectType.GetMethod("Load").Invoke(null,new object[]{projectPath});copied=((IEnumerable)Get(copy,"Components")).Cast<object>().ToArray();outputSelection=Create(code,"Preparation.FrameSelection",app,output,true);
  Check(copied.Take(3).All(c=>Bodies(outputSelection,c).Count==1),"native associations resolve after document close / reopen");
  foreach(var index in new[]{0,2}){
   var pair=Bodies(outputSelection,copied[index]).Single();var reader=Create(code,"Preparation.SolidWorksAppearances",app,pair.Item1,pair.Item2);var face=((object[])pair.Item2.GetFaces()).Cast<Face2>().First();
   var material=(RenderMaterial)Call(reader,"ReadNative",face);Check(material!=null,"working group "+index+" retains a native render appearance after reopen");
   Check(material.PrimaryColor==(index==0?0x336633:0xffffff),"assembly render override colour survives copy "+index+"; actual="+material.PrimaryColor);
   if(index==2){Check(File.Exists(material.TextureFilename)&&Hash(material.TextureFilename)==Hash(texturePath)&&material.TextureFilename.StartsWith(destination,StringComparison.OrdinalIgnoreCase),"texture asset is copied beside the working CAD with identical bytes");Check(Math.Abs(material.Width-sourceTextureScale[index][0])<1e-9&&Math.Abs(material.Height-sourceTextureScale[index][1])<1e-9,"texture scale survives native save and reopen; source="+string.Join(",",sourceTextureScale[index])+" copied="+material.Width+","+material.Height);}
  }
  var bitmap=System.IO.Path.Combine(folder,"working-assembly.bmp");output.ShowNamedView2("*Isometric",7);output.ViewZoomtofit2();output.GraphicsRedraw2();Application.DoEvents();if(output.SaveBMP(bitmap,0,0)){using(var image=new System.Drawing.Bitmap(bitmap))image.Save(System.IO.Path.Combine(folder,"working-assembly.png"),System.Drawing.Imaging.ImageFormat.Png);File.Delete(bitmap);}
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);bool refused=false;try{Wait(Call(service,"Create",project,destination,null,System.Threading.CancellationToken.None));}catch(Exception){refused=true;}Check(refused,"existing destination cannot be overwritten");
  var cancelled=System.IO.Path.Combine(folder,"cancelled");var token=new System.Threading.CancellationToken(true);refused=false;try{Wait(Call(service,"Create",project,cancelled,null,token));}catch(Exception){refused=true;}Check(refused&&app.IsSame(app.ActiveDoc,source)==(int)swObjectEquality.swObjectSame,"cancellation restores source document and does not alter associations");
  Check(before.All(p=>Hash(p.Key)==p.Value),"source files unchanged after failure and cancellation checks");
  if(!string.IsNullOrEmpty(python)){
   app.ActivateDoc3(output.GetTitle(),false,0,ref error);
   var importer=code.GetType("BeamNG.Cad.FramePipeline.JointReview").GetMethod("Refresh");
   var prefs=Create(code,"UI.ExporterSettings",System.IO.Path.Combine(folder,"scan-settings.xml"));
   prefs.GetType().GetProperty("CalibrationPythonExecutable").SetValue(prefs,python,null);
   prefs.GetType().GetProperty("FrameOutput").SetValue(prefs,System.IO.Path.Combine(folder,"scan"),null);
   var workspace=Get(copy,"JointWorkspace");
   foreach(var name in new[]{"Joints","Mates","Placements","ScanDocument","ScanConfiguration","ScanStamp","ScanHash"})Set(workspace,name,Get(sourceWorkspace,name));
   Call(copy,"Save");var oldHash=Hash(projectPath);
   Action<System.Threading.CancellationToken> scan=cancel=>Wait(importer.Invoke(null,new[]{(object)app,output,copy,prefs,null,cancel}));
   var cancelledScan=false;
   try{scan(new System.Threading.CancellationToken(true));}catch(OperationCanceledException){cancelledScan=true;}
   Check(cancelledScan&&object.ReferenceEquals(Get(copy,"JointWorkspace"),workspace)&&Hash(projectPath)==oldHash,
    "cancelling a scan preserves the old companion workspace and saved project");
   scan(System.Threading.CancellationToken.None);
   copy=projectType.GetMethod("Load").Invoke(null,new object[]{projectPath});workspace=Get(copy,"JointWorkspace");
   var placements=(IList)Get(workspace,"Placements");
   Check(((IList)Get(workspace,"Mates")).Count==0&&((IList)Get(workspace,"Joints")).Count==0&&
    (string)Get(workspace,"ScanDocument")==outputPath&&placements.Count==3&&placements.Cast<object>().All(p=>(bool)Get(p,"Fixed")),
    "fresh native scan replaces the inherited proposals and captures only the companion's fixed placements");
   Check(before.All(p=>Hash(p.Key)==p.Value),"companion rescan preserves source files");
  }
  File.WriteAllText(System.IO.Path.Combine(folder,"result.txt"),"PASS native working assembly, mounting datum and workspace handoff checks");
 }
}
'@
Add-Type -ReferencedAssemblies $refs -TypeDefinition $source
$existing=@(Get-Process SLDWORKS -ErrorAction SilentlyContinue | ForEach-Object Id)
$ownedPid=$null
try {
 $process=Start-OwnedSolidWorks
 $ownedPid=$process.Id
 if($existing -contains $ownedPid){throw 'Refusing existing user process'}
 $until=(Get-Date).AddSeconds(120)
 do {$app=[SyntheticNativeCad]::Find($ownedPid);if(-not $app){Start-Sleep -Milliseconds 500}}while(-not $app -and (Get-Date) -lt $until)
 if(-not $app){throw 'Owned SolidWorks did not register'}
 Write-Output "OWNED_CAD_PROCESS=$ownedPid"
 [SyntheticNativeCad]::GuardOwnedPrompt($ownedPid)
 if($AssignmentRecoveryTest){
  [WorkingAssemblyTest]::AssignmentRecovery($app,(Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination)
 }
 elseif($BodyRemovalTest -or $BodyRemovalRecoveryTest){
  Set-Content -LiteralPath (Join-Path $Destination 'WorkingAssemblyTest.cs') -Value $source -Encoding UTF8
  Set-Content -LiteralPath (Join-Path $Destination 'exclusion-client.txt') -Value $BodyRemovalClient -Encoding Ascii
  $mode=if($BodyRemovalRecoveryTest){'recovery'}else{'exclusion'}
  & (Join-Path $PSScriptRoot 'api_campaign/Invoke-NativeCaptureMacro.ps1') -Application $app -BuildDirectory $OutputDirectory -Document $Destination -Configuration $mode -RunDirectory $Destination
 }
 elseif($SyncFixture){
  if(-not (Test-Path -LiteralPath (Join-Path $SyncFixture 'result.txt'))){throw 'SyncFixture must be an owned completed native fixture'}
  [WorkingAssemblyTest]::Sync($app,(Join-Path $OutputDirectory 'beamng.cad.dll'),(Resolve-Path -LiteralPath $SyncFixture).Path)
 }
 elseif($ReviewFixture){[WorkingAssemblyTest]::Review($app,(Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination,(Resolve-Path -LiteralPath $ReviewFixture).Path)}
 else {[WorkingAssemblyTest]::Run($app,(Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination,$Python,[bool]$WorkspaceHandoffOnly); if($SyncTest -and -not $WorkspaceHandoffOnly){[WorkingAssemblyTest]::Sync($app,(Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination)}}
 } catch {
 Write-Output $_.Exception.ToString()
 throw
 } finally {
 if($ownedPid -and $existing -notcontains $ownedPid){
  try {
   if($app -and !$process.HasExited){
    if($BodyRemovalTest -or $BodyRemovalRecoveryTest){[WorkingAssemblyTest]::FinishOwned($app)}
    else{[SyntheticNativeCad]::Finish($app)}
   }
  } catch {Write-Warning ('Owned test cleanup: '+$_.Exception.Message)}
  if(!$process.HasExited -and !$process.WaitForExit(10000)){$process.Kill();$process.WaitForExit()}
 }
}
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
