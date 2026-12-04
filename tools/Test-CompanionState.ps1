param([Parameter(Mandatory=$true)][string]$OutputDirectory,[Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Use -STA'}
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
$Destination=[IO.Path]::GetFullPath($Destination)
if(Test-Path -LiteralPath $Destination){throw 'Use a new test directory'}
[void][IO.Directory]::CreateDirectory($Destination)
Add-Type -ReferencedAssemblies 'System.Core','System.Windows.Forms','System.Drawing','System.Runtime.Serialization' -TypeDefinition @'
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections;
using System.Windows.Forms;
using System.Drawing;
public static class CompanionStateTest {
 static object Get(object o,string n){return o.GetType().GetField(n).GetValue(o);}
 static void Set(object o,string n,object v){o.GetType().GetField(n).SetValue(o,v);}
 static void Check(bool ok,string label){if(!ok)throw new Exception(label);Console.WriteLine("PASS "+label);}
 static object New(Assembly code,string n){return Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation."+n),true);}
 public static void Run(string dll,string folder,string guide){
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
  bool refused=false;try{link.GetMethod("Attach").Invoke(null,new[]{older,(object)receiptPath});}catch(TargetInvocationException e){refused=e.InnerException is InvalidOperationException;}Check(refused,"unrelated project cannot claim a companion link");
  Set(receipt,"SourceComponents",null);code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)receiptPath,receipt});Check(status(source).Contains("First update"),"legacy receipt offers tracking upgrade");baseline();
  var original=File.ReadAllBytes(receiptPath);var next=make("next");save(next);Set(receipt,"Project",pathOf(next));Set(receipt,"Assembly",Get(next,"SourceDocument"));
  Directory.CreateDirectory(pathOf(next)+".companion.json");refused=false;try{link.GetMethod("Promote",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new[]{(object)receiptPath,receipt});}catch(TargetInvocationException){refused=true;}
  Check(refused&&original.SequenceEqual(File.ReadAllBytes(receiptPath)),"failed sidecar write cannot promote new assembly revision");
  Directory.Delete(pathOf(next)+".companion.json");
  var session=Activator.CreateInstance(code.GetType("BeamNG.Cad.UI.ProjectSession"),true);
  Func<object,string> edition=p=>{session.GetType().GetMethod("Select").Invoke(session,new object[]{p,null});return (string)session.GetType().GetProperty("Edition").GetValue(session,null);};
  Check(edition(source)=="Editing Source"&&edition(companion)=="Editing current companion","source and current copy have separate persistent header labels");
  Set(receipt,"PreviousAssembly",Get(companion,"SourceDocument"));
  link.GetMethod("Promote",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new[]{(object)receiptPath,receipt});
  Check(edition(companion).Contains("earlier companion revision")&&edition(next)=="Editing current companion","opening a superseded project identifies the historical revision");
  var otherFolder=Directory.CreateDirectory(Path.Combine(folder,"alternative")).FullName;
  var alternate=make(Path.Combine("alternative","alternate"));save(alternate);
  Set(receipt,"PreviousAssembly",null);Set(receipt,"Project",pathOf(alternate));Set(receipt,"Assembly",Get(alternate,"SourceDocument"));
  var alternatePath=Path.Combine(otherFolder,"working-assembly.json");
  code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)alternatePath,receipt});
  link.GetMethod("Attach").Invoke(null,new[]{(object)source,alternatePath});
  Check(edition(next).Contains("source opens another companion"),"a previously selected family identifies the source's different choice");
  Check(Get(session.GetType().GetProperty("SourceChoice").GetValue(session,null),"Project").Equals(pathOf(alternate)),"open current companion targets the source-selected project");
  var inactiveReceipt=link.GetMethod("Read").Invoke(null,new object[]{receiptPath});
  link.GetMethod("Promote",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{receiptPath,inactiveReceipt});
  Check((string)link.GetMethod("Find").Invoke(null,new[]{source})==alternatePath,"editing an alternate companion revision preserves the source's explicit choice");
  var rev=Directory.CreateDirectory(Path.Combine(otherFolder,"r-example")).FullName;
  var historic=make(Path.Combine("alternative","r-example","snapshot"));save(historic);
  Set(receipt,"PreviousAssembly",Get(alternate,"SourceDocument"));Set(receipt,"Project",pathOf(historic));Set(receipt,"Assembly",Get(historic,"SourceDocument"));
  var snapshotPath=Path.Combine(rev,"working-assembly.json");
  code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(receipt.GetType()).Invoke(null,new[]{(object)snapshotPath,receipt});
  refused=false;try{link.GetMethod("Attach").Invoke(null,new[]{(object)source,snapshotPath});}catch(TargetInvocationException e){refused=e.InnerException.Message.Contains(alternatePath);}
  Check(refused&&(string)link.GetMethod("Find").Invoke(null,new[]{source})==alternatePath,"historical receipt cannot redirect the source and names the canonical receipt");
  File.Delete((string)Get(alternate,"SourceDocument"));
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
  link.GetMethod("Attach").Invoke(null,new object[]{source,alternatePath});
  Check((string)link.GetMethod("Find").Invoke(null,new[]{source})==alternatePath,"Locate restores the original working folder after an update and nested coilover edit");
  refused=false;try{link.GetMethod("Attach").Invoke(null,new object[]{source,nestedPath});}catch(TargetInvocationException e){refused=e.InnerException.Message.Contains(alternatePath);}
  Check(refused,"nested revision snapshot points back to the original root");
  // Historical SplitMembers created siblings under the original working folder and left no previous receipt file.
  foreach(var name in new[]{"members-first","members-again"}){
   var splitDir=Directory.CreateDirectory(Path.Combine(otherFolder,name)).FullName;
   var split=make(Path.Combine("alternative",name,"split"));save(split);
   Set(receipt,"PreviousAssembly",Get(receipt,"Assembly"));Set(receipt,"Assembly",Get(split,"SourceDocument"));Set(receipt,"Project",pathOf(split));
   var splitSnapshot=Path.Combine(splitDir,"working-assembly.json");
   writeReceipt(splitSnapshot,receipt);writeReceipt(alternatePath,receipt);File.Delete(pathOf(source)+".companion.json");
   link.GetMethod("Attach").Invoke(null,new object[]{source,alternatePath});
   Check((string)link.GetMethod("Find").Invoke(null,new[]{source})==alternatePath,"legacy split restores the original receipt: "+name);
   refused=false;try{link.GetMethod("Attach").Invoke(null,new object[]{source,splitSnapshot});}catch(TargetInvocationException e){refused=e.InnerException.Message.Contains(alternatePath);}
   Check(refused,"legacy split cannot attach its per-revision snapshot: "+name);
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
   panelType.GetMethod("SetState").Invoke(panel,new object[]{true,"Companion updates pending: 1 added, 1 removed, 2 changed."});open.PerformClick();update.PerformClick();Check(opens==1&&updates==1,"open and update actions dispatch separately");
   geometry.Checked=true;Check((bool)panelType.GetProperty("RefreshGeometry").GetValue(panel,null),"explicit geometry refresh choice reaches caller");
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
  File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS companion state, promotion and UI checks");
 }
}
'@
$guide=(Get-Item (Join-Path $PSScriptRoot '../website/src/content/docs/guides/companion.md*')).FullName
[CompanionStateTest]::Run((Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination,$guide)
