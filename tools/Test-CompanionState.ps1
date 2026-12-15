param([Parameter(Mandatory=$true)][string]$OutputDirectory,[Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Use -STA'}
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
$Destination=[IO.Path]::GetFullPath($Destination)
if(Test-Path -LiteralPath $Destination){throw 'Use a new test directory'}
[void][IO.Directory]::CreateDirectory($Destination)
$interop=(Resolve-Path (Join-Path $OutputDirectory 'SolidWorks.Interop.sldworks.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
$dll=Join-Path $OutputDirectory 'beamng.cad.dll'
[void][Reflection.Assembly]::LoadFrom($dll)
$refs=@($interop,$dll,'System.Core','System.Windows.Forms','System.Drawing','System.Runtime.Serialization','System.Web.Extensions')
Add-Type -Path @((Join-Path $PSScriptRoot 'HandbookAssemblyFixture.cs'),(Join-Path $PSScriptRoot 'api_campaign/CompanionOpeningCheck.cs')) -ReferencedAssemblies $refs
$stateTest=@'
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Drawing;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;
public static partial class CompanionStateTest {
 static object Get(object o,string n){return o.GetType().GetField(n).GetValue(o);}
 static void Set(object o,string n,object v){o.GetType().GetField(n).SetValue(o,v);}
 static void Check(bool ok,string label){if(!ok)throw new Exception(label);Console.WriteLine("PASS "+label);}
 static object New(Assembly code,string n){return Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation."+n),true);}
 static object Member(object value,string name){return value.GetType().GetField(name,BindingFlags.Instance|BindingFlags.NonPublic).GetValue(value);}
 static string Hash(string path){using(var stream=File.OpenRead(path))using(var sha=SHA256.Create())return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();}
 static Dictionary<string,string> Snapshot(string folder){return Directory.GetFiles(folder,"*",SearchOption.AllDirectories).ToDictionary(path=>path,Hash);}
 static void Preserved(string folder,Dictionary<string,string> before){Check(before.Count==Directory.GetFiles(folder,"*",SearchOption.AllDirectories).Length&&before.All(item=>Hash(item.Key)==item.Value),"linked opening preserves all saved fixture bytes");}
 static IDisposable Pin(Assembly code,object project,string hash,string receiptHash,string id,string space){
  var path=(string)project.GetType().GetProperty("FilePath").GetValue(project,null);
  return (IDisposable)Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation.CompanionOpening+PinnedLink"),BindingFlags.Instance|BindingFlags.NonPublic,null,new object[]{path,hash,receiptHash,id,space},null);
 }
 static void OpenSaved(Assembly code,string folder,object project,string association,object working,string receipt){
  var before=Snapshot(folder);var path=(string)project.GetType().GetProperty("FilePath").GetValue(project,null);var identity=Get(project,"Identity");
  using(var pinned=Pin(code,project,Hash(path),Hash(receipt),(string)Get(identity,"Id"),(string)Get(identity,"Namespace"))){
   Check((string)Member(pinned,"Association")==association&&String.Equals((string)Member(pinned,"Path"),receipt,StringComparison.OrdinalIgnoreCase),"linked saved-input association "+association);
   var actual=Member(pinned,"Working");var expected=(string)working.GetType().GetProperty("FilePath").GetValue(working,null);
   Check((string)actual.GetType().GetProperty("ProjectPath").GetValue(actual,null)==expected&&
    (string)actual.GetType().GetProperty("ProjectSha256").GetValue(actual,null)==Hash(expected),"linked opening returns the actual loaded working revision");
   foreach(var locked in new[]{path,receipt,expected}.Distinct()){
    bool refused=false;try{using(var write=File.Open(locked,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){} }catch(IOException){refused=true;}
    Check(refused,"linked input stays read-locked until activation: "+Path.GetFileName(locked));
   }
  }
  Preserved(folder,before);
 }
 static void RejectSaved(string folder,Action attempt,string error){
  var before=Snapshot(folder);bool refused=false;
  try{attempt();}catch(TargetInvocationException ex){refused=ex.InnerException.Message.Contains(error);}
  Check(refused,"linked saved-input refusal "+error);Preserved(folder,before);
 }
 static void CheckCallers(Type fixture,string folder,string path,string receipt,string target,string role){
  var output=Directory.CreateDirectory(Path.Combine(folder,"managed-"+role)).FullName;
  var before=Snapshot(folder);
  var request=SavedProjectOpening.Open(path);var expected=SavedProjectOpening.Open(target);
  var button=fixture.Assembly.GetType("CompanionOpeningCheck").GetMethod("Button",BindingFlags.NonPublic|BindingFlags.Static);
  var refusal=role=="unrelated"?"unrelated_link":role=="configuration"||role=="loading"?"missing_configuration":null;
  using(var host=new Control()){
   Func<ISldWorks> start=()=>(ISldWorks)fixture.GetMethod("CreateHost").Invoke(null,new object[]{request.SourceDocument,host.Handle,
    refusal=="missing_configuration"?expected.SourceDocument:null,role=="loading"});
   var client=start();var ui=start();CompanionOpening opened=null;
   try{opened=CompanionOpening.Open(client,path,Hash(path),Hash(receipt));}
   catch(InvalidDataException error){if(refusal==null||!error.Message.Contains(refusal))throw;}
   Preserved(folder,before);
   string selected=null;
   Action<object,object> change=(project,document)=>{selected=(string)project.GetType().GetProperty("FilePath").GetValue(project,null);};
   var row=(string)button.Invoke(null,new object[]{ui,path,ui.ActiveDoc,output,change,refusal});
   var actual=(ModelDoc2)ui.ActiveDoc;var other=(ModelDoc2)client.ActiveDoc;
   if(refusal!=null){
    Check(opened==null&&row==null&&selected==null&&actual.GetPathName()==request.SourceDocument&&other.GetPathName()==request.SourceDocument,
     "managed callers retain the original document and project on "+refusal);
   }else{
    Check(opened.Association==role&&opened.RequestProjectSha256==Hash(path)&&opened.ReceiptSha256==Hash(receipt)&&
     opened.WorkingProject.ProjectId==expected.ProjectId&&opened.WorkingProject.ProjectSha256==Hash(target)&&selected==target&&
     opened.ActiveAssembly==expected.SourceDocument&&actual.GetPathName()==expected.SourceDocument&&other.GetPathName()==expected.SourceDocument&&
     opened.ActiveConfiguration=="Default"&&actual.ConfigurationManager.ActiveConfiguration.Name=="Default"&&other.ConfigurationManager.ActiveConfiguration.Name=="Default",
     "managed "+role+" callers activate the expected working project and configuration");
    var api=new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(opened);
    File.WriteAllText(Path.Combine(output,"button.json"),row);
    File.WriteAllText(Path.Combine(output,"api.json"),api);
    Check(row==api,"managed "+role+" button matches the public client receipt");
   }
   Check(before.All(item=>Hash(item.Key)==item.Value)&&Snapshot(folder).Keys.All(file=>before.ContainsKey(file)||Path.GetDirectoryName(file)==output),
    "managed "+role+" preserves all fixture inputs");
  }
 }
 // Serializer reflection order can change when a caller inspects a property before serialization.
 static bool SameValue(object left,object right){
  if(left==null||right==null)return left==right;
  if(left.GetType()!=right.GetType())return false;
  var map=left as IDictionary<string,object>;
  if(map!=null){
   var other=(IDictionary<string,object>)right;
   return map.Count==other.Count&&map.All(item=>other.ContainsKey(item.Key)&&SameValue(item.Value,other[item.Key]));
  }
  var array=left as object[];
  if(array!=null){
   var other=(object[])right;
   return array.Length==other.Length&&array.Zip(other,SameValue).All(same=>same);
  }
  return left.Equals(right);
 }
 static void RetainWorkspaceInputs(string folder,WorkspaceLinkReview review,Dictionary<string,string> before){
  var archive=Directory.CreateDirectory(Path.Combine(folder,"workspace-inputs")).FullName;
  Action<string,string> retain=(file,digest)=>{
   string original;
   if(file==null||!before.TryGetValue(file,out original)||original!=digest)
    throw new Exception("Workspace receipt does not identify an original fixture input: "+file);
   var copy=Path.Combine(archive,original);
   if(!File.Exists(copy))File.Copy(file,copy);
   if(Hash(copy)!=original)throw new Exception("Changed workspace evidence: "+file);
  };
  foreach(var project in new[]{review.Request,review.Source,review.Target}){
   if(project==null)continue;
   retain(project.ProjectPath,project.ProjectSha256);
   if(project.ProfileSource=="saved")retain(project.ProfilePath,project.ProfileSha256);
  }
  if(review.FamilyReceipt!=null)retain(review.FamilyReceipt,review.FamilySha256);
  if(review.SelectedReceipt!=null)retain(review.SelectedReceipt,review.SelectedSha256);
 }
 static void WorkspacePair(Type fixture,Assembly code,string folder,string path,string buttonName,string target,
  string scenario,string refusal=null,Action change=null,Action restore=null){
  var output=Directory.CreateDirectory(Path.Combine(folder,"workspace-"+scenario)).FullName;
  var request=SavedProjectOpening.Open(path);
  var destination=buttonName=="OpenSourceProject"?"source":"current";
  var settingsFile=Path.Combine(output,"settings.xml");
  var preferences=Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{settingsFile});
  var type=code.GetType("BeamNG.Cad.UI.ProjectWorkspace");
  var flags=BindingFlags.NonPublic|BindingFlags.Instance;
  using(var form=new Form {Width=800,Height=720}){
   var initial=scenario=="unlinked"?Path.Combine(folder,"other.SLDASM"):request.SourceDocument;
   var unavailable=refusal=="missing_configuration"?SavedProjectOpening.Open(target).SourceDocument:null;
   Func<ISldWorks> start=()=>(ISldWorks)fixture.GetMethod("CreateHost").Invoke(null,new object[]{initial,form.Handle,unavailable,scenario=="loading"});
   var ui=start();var api=start();
   var preloaded=scenario=="preloaded";
   if(preloaded)foreach(var host in new[]{ui,api}){
    int error=0,warning=0;
    Check(host.OpenDoc6(unavailable,2,1,"",ref error,ref warning)!=null,"workspace preloads an inactive target");
   }
   var view=(Control)Activator.CreateInstance(type,flags,null,new object[]{ui,preferences},null);
   form.Controls.Add(view);form.Show();
   var project=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
   type.GetMethod("SelectProject",flags).Invoke(view,new object[]{project,scenario=="unlinked"?null:ui.ActiveDoc});
   type.GetMethod("Navigate",flags).Invoke(view,new object[]{"Project"});Application.DoEvents();
   if(scenario=="stale"){
    Check((bool)type.GetMethod("Navigate",flags).Invoke(view,new object[]{"Delivery"})&&Member(view,"delivery")!=null,
     "workspace tests a stale header away from Project");
   }
   if(scenario=="editor"){
    Check((bool)type.GetMethod("Navigate",flags).Invoke(view,new object[]{"Components"})&&Member(view,"components")!=null,
     "workspace tests later validation on Components");
   }
   var button=(Button)view.Controls.Find(buttonName,true).Single();
   var initialSession=Member(view,"session");
   var initialSelection=initialSession.GetType().GetProperty("Project").GetValue(initialSession,null);
   Check((string)initialSelection.GetType().GetProperty("FilePath").GetValue(initialSelection,null)==path,
    "workspace "+scenario+" starts with the requested project after navigation");
   Check(button.Visible&&button.Enabled,"workspace "+scenario+" exposes "+buttonName);
   WorkspaceLinkReview review=null;string failure=null;
   try{review=CompanionOpening.ReviewWorkspace(path,Hash(path),destination,request.ProjectId,request.VehicleNamespace);}
   catch(InvalidDataException e){failure=e.Message;}
   try{
    if(change!=null)change();
    var before=Snapshot(folder);
    WorkspaceLinkOpening opened=null;
    if(review!=null)try{opened=CompanionOpening.OpenWorkspace(api,review);}catch(InvalidDataException e){failure=e.Message;}
    Preserved(folder,before);
    button.PerformClick();Application.DoEvents();
    var session=Member(view,"session");
    var selected=session.GetType().GetProperty("Project").GetValue(session,null);
    var log=(string)Member(view,"creationLog");
    if(refusal!=null){
     if(scenario=="stale"){
      type.GetMethod("UpdateTask",flags).Invoke(view,null);
      Check(((Control)Member(view,"header")).Text.Contains("reopen the Project page"),"header refusal survives a Delivery timer update");
     }
     Check(failure!=null&&failure.Contains(refusal)&&((Control)Member(view,"header")).Text.Contains(refusal)&&
      opened==null&&log==""&&ReferenceEquals(selected,initialSelection)&&((ModelDoc2)api.ActiveDoc).GetPathName()==initial&&
      ((ModelDoc2)ui.ActiveDoc).GetPathName()==initial,"workspace "+scenario+" rejects "+refusal+" without switching. API "+failure+" UI "+((Control)Member(view,"header")).Text);
     if(unavailable!=null)Check((api.GetOpenDocumentByName(unavailable)!=null)==preloaded&&
      (ui.GetOpenDocumentByName(unavailable)!=null)==preloaded,"workspace failed activation releases only newly opened documents");
     Preserved(folder,before);
     if(scenario=="editor"){
      var editor=Member(view,"components");
      var name=(TextBox)Member(editor,"componentName");
      var old=name.Text;
      name.Text="";
      ((Button)Member(editor,"applyComponentDraft")).PerformClick();
      type.GetMethod("UpdateTask",flags).Invoke(view,null);
      Check(((Control)Member(view,"task")).Text.Contains("Name the component.")&&
       ((Control)Member(view,"header")).Text.Contains("stale_link"),"header refusal leaves later component validation visible");
      name.Text=old;
      Preserved(folder,before);
     }
     if(scenario=="changed-request"){
      Check(failure.Contains("Open saved project")&&((Control)Member(view,"header")).Text.Contains("Open saved project"),
       "both routes identify the reload action for a changed requesting project");
      var reload=SavedProjectOpening.Open(path);
      type.GetMethod("SelectOpenedProject",flags).Invoke(view,new object[]{reload,ui.ActiveDoc});
      type.GetMethod("Navigate",flags).Invoke(view,new object[]{"Project"});
      var fresh=CompanionOpening.ReviewWorkspace(path,reload.ProjectSha256,destination,reload.ProjectId,reload.VehicleNamespace);
      var recovered=CompanionOpening.OpenWorkspace(api,fresh);
      ((Button)view.Controls.Find(buttonName,true).Single()).PerformClick();Application.DoEvents();
      var serializer=new System.Web.Script.Serialization.JavaScriptSerializer();
      Check(recovered.Review.Target.ProjectPath==target&&recovered.Review.Request.ProjectSha256==Hash(path)&&
       SameValue(serializer.DeserializeObject((string)Member(view,"creationLog")),serializer.DeserializeObject(serializer.Serialize(recovered))),
       "Open saved project refreshes the pin and both routes open the reviewed target");
     }
    }else{
     var expected=SavedProjectOpening.Open(target);
     var serializer=new System.Web.Script.Serialization.JavaScriptSerializer();
     var client=serializer.Serialize(opened);
     var current=preferences.GetType().GetMethod("Reload").Invoke(preferences,null);
     Check(opened!=null&&opened.Operation=="companion.openWorkspace"&&opened.Version==1&&opened.Review.Destination==destination&&
      opened.Review.Request.ProjectSha256==Hash(path)&&opened.Review.Target.ProjectId==expected.ProjectId&&
      opened.Review.Target.VehicleNamespace==expected.VehicleNamespace&&opened.Review.Target.ProjectSha256==Hash(target)&&
      opened.ActiveAssembly==expected.SourceDocument&&opened.ActiveConfiguration=="Default"&&
      ((ModelDoc2)ui.ActiveDoc).GetPathName()==expected.SourceDocument&&((ModelDoc2)api.ActiveDoc).GetPathName()==expected.SourceDocument&&
      (string)selected.GetType().GetProperty("FilePath").GetValue(selected,null)==target&&
      (string)current.GetType().GetProperty("LastProjectPath").GetValue(current,null)==target,
      "workspace "+scenario+" selected the reviewed assembly, configuration, identity and revision");
     Check(before.Where(kv=>Path.GetDirectoryName(kv.Key)!=output).All(kv=>Hash(kv.Key)==kv.Value)&&
      Snapshot(folder).Keys.All(file=>before.ContainsKey(file)||Path.GetDirectoryName(file)==output),"workspace "+scenario+" only settings may change");
     File.WriteAllText(Path.Combine(output,"button.json"),log);File.WriteAllText(Path.Combine(output,"api.json"),client);
     Check(SameValue(serializer.DeserializeObject(log),serializer.DeserializeObject(client)),
      "workspace "+scenario+" complete receipts agree");
     RetainWorkspaceInputs(folder,opened.Review,before);
    }
   }finally{if(restore!=null)restore();}
  }
 }
 public static void Run(string dll,string folder,string guide,Type appFixture){
  var code=Assembly.LoadFrom(dll);var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");var link=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink");
  Func<string,object> make=name=>{var path=Path.Combine(folder,name+".SLDASM");File.WriteAllText(path,"Test placeholder; never opened in CAD");return projectType.GetMethod("Open").Invoke(null,new object[]{path});};
  Func<object,string> pathOf=p=>(string)projectType.GetProperty("FilePath").GetValue(p,null);
  Action<object> save=p=>projectType.GetMethod("Save").Invoke(p,null);
  Func<string,object> load=p=>projectType.GetMethod("Load").Invoke(null,new object[]{p});
  var source=make("source");var companion=make("companion");var group=New(code,"ComponentDefinition");var groups=(IList)Get(source,"Components");groups.Add(group);save(source);save(companion);
  var receipt=New(code,"AssociationAssembly+Receipt");Set(receipt,"Status","completed");Set(receipt,"SourceProject",pathOf(source));Set(receipt,"SourceDocument",Get(source,"SourceDocument"));Set(receipt,"Project",pathOf(companion));Set(receipt,"Assembly",Get(companion,"SourceDocument"));
  var receiptPath=Path.Combine(folder,"working-assembly.json");
  Action baseline=()=>{var saved=load(pathOf(source));Set(receipt,"SourceComponents",Get(saved,"Components"));Set(receipt,"SourceTemplates",Get(saved,"MvpTemplates"));code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)receiptPath,receipt});};
  baseline();link.GetMethod("Register").Invoke(null,new[]{(object)receiptPath});
  Func<object,string> status=p=>(string)link.GetMethod("Status").Invoke(null,new[]{p,(object)receiptPath});
  Action pending=()=>{save(source);Check(status(source).Contains("updates pending"),"saved assignment change is pending");baseline();Check(status(source).StartsWith("Saved assignments are synchronized"),"updated baseline clears pending state");};
  Check((string)link.GetMethod("Find").Invoke(null,new[]{load(pathOf(source))})==receiptPath&&(string)link.GetMethod("Find").Invoke(null,new[]{load(pathOf(companion))})==receiptPath,"links survive independent project reload");
  Check(status(source).StartsWith("Saved assignments are synchronized"),"unchanged source starts synchronized");
  OpenSaved(code,folder,source,"source",companion,receiptPath);OpenSaved(code,folder,companion,"current",companion,receiptPath);
  var sourceIdentity=Get(source,"Identity");var sourceId=(string)Get(sourceIdentity,"Id");var sourceSpace=(string)Get(sourceIdentity,"Namespace");
  var reviewBefore=Snapshot(folder);
  foreach(var codeName in new[]{"invalid_request","missing_project_pin","wrong_identity","stale_project"}){
   bool blocked=false;
   try{
    CompanionOpening.ReviewWorkspace(pathOf(source),codeName=="missing_project_pin"?null:codeName=="stale_project"?new string('0',64):Hash(pathOf(source)),
     "current",sourceId,codeName=="wrong_identity"?sourceSpace+"_other":sourceSpace,codeName=="invalid_request"?2:1);
   }catch(InvalidDataException e){blocked=e.Message.Contains(codeName);}
   Check(blocked,"workspace review refuses "+codeName);
  }
  Preserved(folder,reviewBefore);
  Action<string,string,string,string> rejectPin=(projectHash,receiptHash,id,space)=>{using(var pin=Pin(code,source,projectHash,receiptHash,id,space)){} };
  RejectSaved(folder,()=>rejectPin(null,Hash(receiptPath),sourceId,sourceSpace),"missing_project_pin");
  RejectSaved(folder,()=>rejectPin(new string('0',64),Hash(receiptPath),sourceId,sourceSpace),"stale_project");
  RejectSaved(folder,()=>rejectPin(Hash(pathOf(source)),new string('0',64),sourceId,sourceSpace),"stale_receipt");
  RejectSaved(folder,()=>rejectPin(Hash(pathOf(source)),Hash(receiptPath),new string('0',32),sourceSpace),"wrong_identity");
  RejectSaved(folder,()=>rejectPin(Hash(pathOf(source)),Hash(receiptPath),sourceId,sourceSpace+"_replaced"),"wrong_identity");
  foreach(var path in new[]{pathOf(source),pathOf(companion),receiptPath})using(var released=File.Open(path,FileMode.Open,FileAccess.ReadWrite,FileShare.None)){}
  var companionBytes=File.ReadAllBytes(pathOf(companion));Set(companion,"SourceDocument",Get(source,"SourceDocument"));save(companion);
  RejectSaved(folder,()=>rejectPin(Hash(pathOf(source)),Hash(receiptPath),sourceId,sourceSpace),"wrong_document");
  File.WriteAllBytes(pathOf(companion),companionBytes);companion=load(pathOf(companion));
  Set(group,"Name","Renamed");pending();
  Set(group,"Thickness",.003);pending();
  var reference=New(code,"SelectionReference");Set(reference,"Kind","body");Set(reference,"Reference","durable body reference");((IList)Get(group,"Selections")).Add(reference);
  var copied=New(code,"ComponentDefinition");Set(copied,"Id",Get(group,"Id"));((IList)Get(copied,"Selections")).Add(reference);
  ((IList)Get(companion,"Components")).Add(copied);save(companion);
  var mapping=New(code,"AssociationAssembly+Group");Set(mapping,"Id",Get(group,"Id"));((IDictionary)Get(mapping,"Scopes"))["cad"]=new[]{"copied-body"};
  ((IList)Get(receipt,"Groups")).Add(mapping);pending();
  Set(group,"Configuration","Variant");pending();
  Set(group,"SurfaceMassMode","ignore");pending();
  var added=New(code,"ComponentDefinition");Set(added,"Name","RL number Panel");groups.Add(added);save(source);Check(status(companion).Contains("1 added")&&status(companion).Contains("RL number Panel")&&status(companion).Contains("Use Update companion assembly"),"companion names uncopied groups and the action needed, including changes saved by another workflow");baseline();
  groups.RemoveAt(0);groups.Add(group);save(source);Check(status(source).Contains("order changed"),"order-only edits are pending");baseline();
  groups.Remove(added);save(source);Check(status(source).Contains("1 removed"),"removed source groups are pending");baseline();
  var choices=(IList)Get(source,"MvpTemplates");var choice=New(code,"MvpTemplateChoice");Set(choice,"Category","rear_suspension");Set(choice,"Template","trailing_radius_toe");choices.Add(choice);save(source);Check(status(source).Contains("vehicle layout changed"),"template configuration changes are pending");baseline();
  Set(group,"GeometryDirectory","generated-cache");Set(group,"AppearanceDirectory","generated-appearance");Set(group,"AppearancePackageState","failed");Set(group,"AppearancePackageError","worker diagnostic");save(source);Check(status(source).StartsWith("Saved assignments are synchronized"),"export cache and packaging statuses do not trigger geometry changes");
  var older=make("older");save(older);Check(status(older).Contains("earlier companion revision"),"older revisions direct the user to the latest companion");
  Action openOlder=()=>{using(var pin=Pin(code,older,Hash(pathOf(older)),Hash(receiptPath),null,null)){} };
  RejectSaved(folder,openOlder,"missing_link");
  WorkspacePair(appFixture,code,folder,pathOf(older),"OpenSourceProject",pathOf(older),"unlinked");
  File.Copy(pathOf(source)+".companion.json",pathOf(older)+".companion.json");
  WorkspacePair(appFixture,code,folder,pathOf(older),"OpenSourceProject",null,"copied","unrelated_link");
  RejectSaved(folder,openOlder,"unrelated_link");File.Delete(pathOf(older)+".companion.json");
  bool refused=false;try{Attach(pathOf(older),receiptPath);}catch(InvalidOperationException e){refused=e.Message.Contains("unrelated_link");}Check(refused,"unrelated project cannot claim a companion link");
  Set(receipt,"SourceComponents",null);code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)receiptPath,receipt});Check(status(source).Contains("First update"),"legacy receipt offers tracking upgrade");baseline();
  var original=File.ReadAllBytes(receiptPath);var next=make("next");save(next);Set(receipt,"Project",pathOf(next));Set(receipt,"Assembly",Get(next,"SourceDocument"));
  Directory.CreateDirectory(pathOf(next)+".companion.json");refused=false;try{link.GetMethod("Promote",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new[]{(object)receiptPath,receipt});}catch(TargetInvocationException){refused=true;}
  Check(refused&&original.SequenceEqual(File.ReadAllBytes(receiptPath)),"failed sidecar write cannot promote new assembly revision");
  Directory.Delete(pathOf(next)+".companion.json");
  var session=Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.ProjectSession"),true);
  Func<object,string> edition=p=>{session.GetType().GetMethod("Select").Invoke(session,new object[]{p,null});return (string)session.GetType().GetProperty("Edition").GetValue(session,null);};
  Check(edition(source)=="Editing Source"&&edition(companion)=="Editing current companion","source and current copy have separate persistent header labels");
  File.WriteAllBytes(Path.Combine(folder,"previous-working-assembly.json"),original);
  Set(receipt,"PreviousAssembly",Get(companion,"SourceDocument"));
  link.GetMethod("Promote",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new[]{(object)receiptPath,receipt});
  Check(edition(companion).Contains("earlier companion revision")&&edition(next)=="Editing current companion","opening a superseded project identifies the historical revision");
  CheckCallers(appFixture,folder,pathOf(source),receiptPath,pathOf(next),"source");
  CheckCallers(appFixture,folder,pathOf(companion),receiptPath,pathOf(next),"previous");
  CheckCallers(appFixture,folder,pathOf(source),receiptPath,pathOf(next),"configuration");
  CheckCallers(appFixture,folder,pathOf(source),receiptPath,pathOf(next),"loading");
  File.Copy(pathOf(source)+".companion.json",pathOf(older)+".companion.json");
  CheckCallers(appFixture,folder,pathOf(older),receiptPath,pathOf(next),"unrelated");
  File.Delete(pathOf(older)+".companion.json");
  var otherFolder=Directory.CreateDirectory(Path.Combine(folder,"alternative")).FullName;
  var alternate=make(Path.Combine("alternative","alternate"));save(alternate);
  Set(receipt,"PreviousAssembly",null);Set(receipt,"Project",pathOf(alternate));Set(receipt,"Assembly",Get(alternate,"SourceDocument"));
  var alternatePath=Path.Combine(otherFolder,"working-assembly.json");
  code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)alternatePath,receipt});
  var alternateReplacement=make(Path.Combine("alternative","replacement"));save(alternateReplacement);
  CheckAttachment(appFixture,code,folder,pathOf(source),pathOf(alternate),alternatePath,pathOf(alternateReplacement));
  var originalChoice=File.ReadAllBytes(pathOf(source)+".companion.json");
  WorkspacePair(appFixture,code,folder,pathOf(companion),"OpenCurrentCompanion",null,"editor","stale_link",
   ()=>Attach(pathOf(source),alternatePath),
   ()=>File.WriteAllBytes(pathOf(source)+".companion.json",originalChoice));
  WorkspacePair(appFixture,code,folder,pathOf(companion),"OpenCurrentCompanion",null,"stale","stale_link",
   ()=>Attach(pathOf(source),alternatePath),
   ()=>File.WriteAllBytes(pathOf(source)+".companion.json",originalChoice));
  Attach(pathOf(source),alternatePath);
  WorkspacePair(appFixture,code,folder,pathOf(companion),"OpenCurrentCompanion",pathOf(alternate),"header");
  WorkspacePair(appFixture,code,folder,pathOf(next),"OpenSelectedCompanion",pathOf(alternate),"alternate");
  WorkspacePair(appFixture,code,folder,pathOf(source),"OpenSelectedCompanion",pathOf(alternate),"source");
  WorkspacePair(appFixture,code,folder,pathOf(source),"OpenSelectedCompanion",pathOf(alternate),"configuration","missing_configuration");
  WorkspacePair(appFixture,code,folder,pathOf(source),"OpenSelectedCompanion",pathOf(alternate),"loading","missing_configuration");
  var requestBytes=File.ReadAllBytes(pathOf(next));
  WorkspacePair(appFixture,code,folder,pathOf(next),"OpenSelectedCompanion",pathOf(alternate),"changed-request","stale_project",
   ()=>File.AppendAllText(pathOf(next)," "),()=>File.WriteAllBytes(pathOf(next),requestBytes));
  var recordedSource=Get(receipt,"SourceDocument");var intactReceipt=File.ReadAllBytes(alternatePath);
  try{
   Set(receipt,"SourceDocument",null);
   code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)alternatePath,receipt});
   WorkspacePair(appFixture,code,folder,pathOf(alternate),"OpenSourceProject",null,"missing-association","missing_association");
  }finally{Set(receipt,"SourceDocument",recordedSource);File.WriteAllBytes(alternatePath,intactReceipt);}
  WorkspacePair(appFixture,code,folder,pathOf(source),"OpenSelectedCompanion",pathOf(alternate),"preloaded","missing_configuration");
  var targetBytes=File.ReadAllBytes(pathOf(alternate));
  WorkspacePair(appFixture,code,folder,pathOf(next),"OpenSelectedCompanion",null,"changed-target","stale_link",
   ()=>File.AppendAllText(pathOf(alternate)," "),()=>File.WriteAllBytes(pathOf(alternate),targetBytes));
  var profilePath=pathOf(alternate)+".profile.json";
  var profileBytes=File.Exists(profilePath)?File.ReadAllBytes(profilePath):null;
  WorkspacePair(appFixture,code,folder,pathOf(next),"OpenCurrentCompanion",null,"changed-profile","stale_link",
   ()=>File.AppendAllText(profilePath,profileBytes==null?"{}":" "),
   ()=>{if(profileBytes==null)File.Delete(profilePath);else File.WriteAllBytes(profilePath,profileBytes);});
  var sourceCad=(string)Get(source,"SourceDocument");var sourceCadBytes=File.ReadAllBytes(sourceCad);
  File.Delete(sourceCad);
  try{WorkspacePair(appFixture,code,folder,pathOf(next),"OpenCurrentCompanion",pathOf(alternate),"missing-source-cad");}
  finally{File.WriteAllBytes(sourceCad,sourceCadBytes);}
  Check(edition(next).Contains("source opens another companion"),"a previously selected family identifies the source's different choice");
  Check(Get(session.GetType().GetProperty("SourceChoice").GetValue(session,null),"Project").Equals(pathOf(alternate)),"open current companion targets the source-selected project");
  var inactiveReceipt=link.GetMethod("Read").Invoke(null,new object[]{receiptPath});
  link.GetMethod("Promote",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{receiptPath,inactiveReceipt});
  Check((string)link.GetMethod("Find").Invoke(null,new[]{source})==alternatePath,"editing an alternate companion revision preserves the source's explicit choice");
  OpenSaved(code,folder,source,"source",alternate,alternatePath);OpenSaved(code,folder,next,"current",next,receiptPath);
  var priorLink=File.ReadAllBytes(pathOf(next)+".companion.json");File.Copy(pathOf(source)+".companion.json",pathOf(next)+".companion.json",true);
  RejectSaved(folder,()=>{using(var pin=Pin(code,next,Hash(pathOf(next)),Hash(alternatePath),null,null)){} },"unrelated_link");
  File.WriteAllBytes(pathOf(next)+".companion.json",priorLink);
  var rev=Directory.CreateDirectory(Path.Combine(otherFolder,"r-example")).FullName;
  var historic=make(Path.Combine("alternative","r-example","snapshot"));save(historic);
  Set(receipt,"PreviousAssembly",Get(alternate,"SourceDocument"));Set(receipt,"Project",pathOf(historic));Set(receipt,"Assembly",Get(historic,"SourceDocument"));
  var snapshotPath=Path.Combine(rev,"working-assembly.json");
  code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)snapshotPath,receipt});
  refused=false;try{Attach(pathOf(source),snapshotPath);}catch(InvalidDataException e){refused=e.Message.Contains(alternatePath);}
  Check(refused&&(string)link.GetMethod("Find").Invoke(null,new[]{source})==alternatePath,"historical receipt cannot redirect the source and names the canonical receipt");
  File.Delete((string)Get(alternate,"SourceDocument"));
  WorkspacePair(appFixture,code,folder,pathOf(alternate),"OpenSourceProject",pathOf(source),"missing-working");
  refused=false;try{link.GetMethod("Read").Invoke(null,new[]{(object)alternatePath});}catch(TargetInvocationException e){refused=e.InnerException.Message.Contains((string)Get(alternate,"SourceDocument"));}
  Check(refused,"missing companion CAD reports the exact path");
  Action<string,object> writeReceipt=(path,value)=>code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)path,value});
  var originalCopy=link.GetMethod("ReadIdentity",BindingFlags.NonPublic|BindingFlags.Static).Invoke(null,new object[]{alternatePath});
  writeReceipt(Path.Combine(rev,"previous-working-assembly.json"),originalCopy);
  var nestedDir=Directory.CreateDirectory(Path.Combine(rev,"coilover-example")).FullName;
  var nested=make(Path.Combine("alternative","r-example","coilover-example","nested"));save(nested);
  writeReceipt(Path.Combine(nestedDir,"previous-working-assembly.json"),receipt);
  Set(receipt,"PreviousAssembly",Get(historic,"SourceDocument"));Set(receipt,"Assembly",Get(nested,"SourceDocument"));Set(receipt,"Project",pathOf(nested));
  var nestedPath=Path.Combine(nestedDir,"working-assembly.json");writeReceipt(nestedPath,receipt);writeReceipt(alternatePath,receipt);
  File.Delete(pathOf(source)+".companion.json");
  Attach(pathOf(source),alternatePath);
  Check((string)link.GetMethod("Find").Invoke(null,new[]{source})==alternatePath,"Locate restores the original working folder after an update and nested coilover edit");
  refused=false;try{Attach(pathOf(source),nestedPath);}catch(InvalidDataException e){refused=e.Message.Contains(alternatePath);}
  Check(refused,"nested revision snapshot points back to the original root");
  OpenSaved(code,folder,historic,"previous",nested,alternatePath);OpenSaved(code,folder,nested,"current",nested,alternatePath);
  object earlierSplit=nested;
  // Historical SplitMembers created siblings under the original working folder and left no previous receipt file.
  foreach(var name in new[]{"members-first","members-again"}){
   var splitDir=Directory.CreateDirectory(Path.Combine(otherFolder,name)).FullName;
   var split=make(Path.Combine("alternative",name,"split"));save(split);
   Set(receipt,"PreviousAssembly",Get(receipt,"Assembly"));Set(receipt,"Assembly",Get(split,"SourceDocument"));Set(receipt,"Project",pathOf(split));
   var splitSnapshot=Path.Combine(splitDir,"working-assembly.json");
   writeReceipt(splitSnapshot,receipt);writeReceipt(alternatePath,receipt);File.Delete(pathOf(source)+".companion.json");
   Attach(pathOf(source),alternatePath);
   Check((string)link.GetMethod("Find").Invoke(null,new[]{source})==alternatePath,"legacy split restores the original receipt: "+name);
   refused=false;try{Attach(pathOf(source),splitSnapshot);}catch(InvalidDataException e){refused=e.Message.Contains(alternatePath);}
   Check(refused,"legacy split cannot attach its per-revision snapshot: "+name);
   OpenSaved(code,folder,earlierSplit,"previous",split,alternatePath);OpenSaved(code,folder,split,"current",split,alternatePath);earlierSplit=split;
  }
  var freshFolder=Directory.CreateDirectory(Path.Combine(otherFolder,"members-new")).FullName;
  var fresh=make(Path.Combine("alternative","members-new","new-split"));save(fresh);
  var beforeSplit=File.ReadAllBytes(alternatePath);
  var splitReceipt=link.GetMethod("Read").Invoke(null,new object[]{alternatePath});
  var splitGroup=((IList)Get(splitReceipt,"Groups"))[0];
  var priorPart=Get(splitGroup,"Part");var priorMembers=((IList)Get(splitGroup,"Members")).Count;
  var replacement=New(code,"AssociationAssembly+Group");Set(replacement,"Part","split-part.SLDPRT");
  ((IList)Get(splitGroup,"Members")).Add(replacement);Set(splitGroup,"Part","split-part.SLDPRT");
  Set(splitReceipt,"PreviousAssembly",Get(splitReceipt,"Assembly"));Set(splitReceipt,"Assembly",Get(fresh,"SourceDocument"));Set(splitReceipt,"Project",pathOf(fresh));
  code.GetType("BeamNG.Cad.Preparation.AssociationAssembly").GetMethod("PublishMemberRevision",BindingFlags.NonPublic|BindingFlags.Static).Invoke(null,new object[]{alternatePath,freshFolder,splitReceipt});
  var backup=link.GetMethod("PreviousRevision",BindingFlags.NonPublic|BindingFlags.Static).Invoke(null,new[]{splitReceipt});
  var oldGroup=((IList)Get(backup,"Groups"))[0];
  Check(beforeSplit.SequenceEqual(File.ReadAllBytes(Path.Combine(freshFolder,"previous-working-assembly.json")))&&Object.Equals(Get(oldGroup,"Part"),priorPart)&&((IList)Get(oldGroup,"Members")).Count==priorMembers,"member history preserves the exact pre-split receipt and part references");
  foreach(var publishedPath in new[]{alternatePath,Path.Combine(freshFolder,"working-assembly.json")}){
   var published=link.GetMethod("Read").Invoke(null,new object[]{publishedPath});
   var publishedGroup=((IList)Get(published,"Groups"))[0];
   Check((string)Get(publishedGroup,"Part")=="split-part.SLDPRT"&&((IList)Get(publishedGroup,"Members")).Count==priorMembers+1,"the promoted receipt and revision snapshot contain the replacement members");
  }
  File.Delete(alternatePath);
  var confirm=link.GetMethod("ConfirmCreation",BindingFlags.NonPublic|BindingFlags.Static);
  Func<bool,bool> create=accept=>(bool)confirm.Invoke(null,new object[]{source,Get(source,"SourceDocument"),new Func<string,bool>(target=>{Check(target.Contains(alternatePath),"replacement confirmation includes the missing destination");return accept;})});
  var sidecar=File.ReadAllBytes(pathOf(source)+".companion.json");
  Check(!create(false)&&sidecar.SequenceEqual(File.ReadAllBytes(pathOf(source)+".companion.json")),"cancelling replacement preserves the missing link");
  Check(create(true),"confirmed replacement can proceed from the verified source");
  refused=false;try{confirm.Invoke(null,new object[]{nested,Get(nested,"SourceDocument"),new Func<string,bool>(target=>true)});}catch(TargetInvocationException e){refused=e.InnerException.Message.Contains("source project");}
  Check(refused,"a working copy cannot replace its own missing source link");
  link.GetMethod("Register").Invoke(null,new object[]{receiptPath});
  Check((string)link.GetMethod("Find").Invoke(null,new[]{source})==receiptPath,"successful replacement registers the new destination");
  var panelType=code.GetType("BeamNG.Cad.UI.CompanionAssemblyPanel");
  using(var form=new Form {Width=650,Height=320})using(var panel=(Control)Activator.CreateInstance(panelType,true)){
   form.Controls.Add(panel);form.Show();Application.DoEvents();
   var opens=0;var updates=0;panelType.GetEvent("OpenRequested").AddEventHandler(panel,new Action(()=>opens++));panelType.GetEvent("UpdateRequested").AddEventHandler(panel,new Action(()=>updates++));
   var open=(Button)panel.Controls.Find("OpenCompanion",true).Single();var update=(Button)panel.Controls.Find("UpdateCompanion",true).Single();var geometry=(CheckBox)panel.Controls.Find("RefreshCompanionGeometry",true).Single();
   panelType.GetMethod("SetState").Invoke(panel,new object[]{false,"No companion linked"});var locate=(Button)panel.Controls.Find("LocateCompanion",true).Single();
   Check(!open.Enabled&&!update.Enabled&&locate.Enabled,"unlinked project can locate a companion separately from applying changes");
   int locates=0;panelType.GetEvent("LocateRequested").AddEventHandler(panel,new Action(()=>locates++));locate.PerformClick();
   Check(locates==1&&updates==0,"locating a receipt never dispatches an assignment update");
   Check(!(bool)panelType.GetProperty("RefreshGeometry").GetValue(panel,null),"geometry replacement is opt-in");
   var detailed=(CheckBox)panel.Controls.Find("CopyDetailedAppearances",true).Single();
   Check(detailed.Checked&&(bool)panelType.GetProperty("CopyDetailedAppearances").GetValue(panel,null),"new copies retain detailed finishes by default");
   detailed.Checked=false;Check(!(bool)panelType.GetProperty("CopyDetailedAppearances").GetValue(panel,null),"basic-colour recovery choice reaches the creation caller");
   Check(detailed.Enabled,"basic-colour recovery remains available without a linked companion");
   panelType.GetMethod("SetState").Invoke(panel,new object[]{true,"Companion updates pending: 1 added, 1 removed, 2 changed."});open.PerformClick();update.PerformClick();Check(opens==1&&updates==1,"open and update actions dispatch separately");
   geometry.Checked=true;Check((bool)panelType.GetProperty("RefreshGeometry").GetValue(panel,null),"explicit geometry refresh choice reaches caller");
   geometry.Checked=false;
   Check(!(bool)panelType.GetProperty("RefreshGeometry").GetValue(panel,null)&&updates==1&&opens==1&&locates==1,
    "toggling geometry alone dispatches no companion action");
   geometry.Checked=true;
   Application.DoEvents();Check(panel.Width<form.ClientSize.Width&&panel.Height<form.ClientSize.Height,"companion controls fit compact workflow width");
   using(var bitmap=new Bitmap(form.Width,form.Height)){form.DrawToBitmap(bitmap,new Rectangle(0,0,bitmap.Width,bitmap.Height));bitmap.Save(Path.Combine(folder,"companion-controls.png"));}
  }
  var guideText=File.ReadAllText(guide);
  using(var panel=(Control)Activator.CreateInstance(panelType,true)){
   foreach(var name in new[]{"OpenCompanion","UpdateCompanion","LocateCompanion","CreateCompanion"}){
    var button=panel.Controls.Find(name,true).Single();
    Check(guideText.Contains(button.Text),"companion guide includes compiled action "+button.Text);
   }
  }
  // A failed readonly open must neither reload another identity nor notify a
  // docked owner that would reload the saved path from its ProjectChanged event.
  var uiProject=make("ui-open-source");save(uiProject);var replacementProject=make("ui-open-other");save(replacementProject);
  var uiBytes=File.ReadAllBytes(pathOf(uiProject));
  var preferences=Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{Path.Combine(folder,"ui-open-settings.xml")});
  preferences.GetType().GetMethod("SelectProject").Invoke(preferences,new[]{uiProject});preferences.GetType().GetMethod("Save").Invoke(preferences,null);
  var factory=appFixture.GetMethod("Create");var native=factory.Invoke(null,new object[]{Get(uiProject,"SourceDocument")});
  var model=factory.ReturnType.GetProperty("ActiveDoc").GetValue(native,null);
  var workflow=code.GetType("BeamNG.Cad.UI.ComponentWorkflow");var flags=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
  using(var form=(Form)Activator.CreateInstance(workflow,flags,null,new object[]{native,model,preferences,true},null)){
   form.Show();Application.DoEvents();var selected=workflow.GetField("project",flags).GetValue(form);int changes=0;
   workflow.GetEvent("ProjectChanged",flags).GetAddMethod(true).Invoke(form,new object[]{new Action(()=>changes++)});
   File.WriteAllBytes(pathOf(uiProject),File.ReadAllBytes(pathOf(replacementProject)));var beforeFailure=Snapshot(folder);
   var run=workflow.GetMethod("Run",flags,null,new[]{typeof(Func<Task>),typeof(bool),typeof(bool)},null);
   Func<Task> refusal=()=>{throw new InvalidDataException("wrong_identity: synthetic replacement refusal");};
   run.Invoke(form,new object[]{refusal,false,false});Application.DoEvents();
   Check(ReferenceEquals(workflow.GetField("project",flags).GetValue(form),selected)&&changes==0,"failed open preserves selected identity and suppresses owner reload");
   Check(((Label)workflow.GetField("status",flags).GetValue(form)).Text.Contains("wrong_identity"),"failed open retains its refusal diagnosis");
   Preserved(folder,beforeFailure);
   run.Invoke(form,new object[]{new Func<Task>(()=>Task.CompletedTask),false,false});Application.DoEvents();
   Check(changes==1,"successful readonly action still notifies the owning workspace");
  }
  File.WriteAllBytes(pathOf(uiProject),uiBytes);
  File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS companion state, promotion, pinned opening and UI checks");
 }
}
'@
$attachmentTest=Get-Content -Raw -LiteralPath (Join-Path $PSScriptRoot 'api_campaign/CompanionAttachmentCheck.cs')
Add-Type -ReferencedAssemblies $refs -TypeDefinition ($stateTest+"`n"+$attachmentTest)
$guide=(Get-Item (Join-Path $PSScriptRoot '../website/src/content/docs/guides/companion.md*')).FullName
[CompanionStateTest]::Run((Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination,$guide,[HandbookAssemblyFixture])
