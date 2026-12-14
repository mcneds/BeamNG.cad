param([Parameter(Mandatory=$true)][string]$OutputDirectory,[Parameter(Mandatory=$true)][string]$Destination,[ValidateSet('point','cylinder','hinge','rack','rack_points','members','coilover','coilover_axis','coilover_measurement','coilover_sheet','moving_ui','appearance_read','appearance_recopy','appearance_source','appearance_missing','appearance_refresh')][string]$Kind='point',[string]$CompanionAssembly,[string]$SolidWorksExecutable)
$ErrorActionPreference='Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $OutputDirectory
try {
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Use -STA'}
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
$Destination=[IO.Path]::GetFullPath($Destination)
if(Test-Path -LiteralPath $Destination){throw 'Use a new owned fixture directory'}
[void][IO.Directory]::CreateDirectory($Destination)
if($Kind -in @('moving_ui','appearance_read','appearance_recopy','appearance_refresh')){
 if(-not $CompanionAssembly -or -not (Test-Path -LiteralPath $CompanionAssembly)){throw 'Provide an owned fixture companion assembly'}
 [IO.File]::WriteAllText((Join-Path $Destination 'companion-path.txt'),[IO.Path]::GetFullPath($CompanionAssembly))
}
$refs=@('System.Core','System.Web.Extensions','System.Windows.Forms','System.Drawing','System.Runtime.Serialization',(Join-Path $OutputDirectory 'SolidWorks.Interop.sldworks.dll'),(Join-Path $OutputDirectory 'SolidWorks.Interop.swconst.dll'))
foreach($ref in $refs[5..6]){[void][Reflection.Assembly]::LoadFrom($ref)}
$helper=Get-Content -Raw (Join-Path $PSScriptRoot 'New-SyntheticVehicle.ps1')
$start=$helper.IndexOf('using System;');$end=$helper.IndexOf("'@",$start)
$source=$helper.Substring($start,$end-$start)+@'

public static class NativeJointsTest {
 static string PartBytes(string path){using(var input=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))using(var output=new MemoryStream()){input.CopyTo(output);return Convert.ToBase64String(output.ToArray());}}
 static void MovingUi(Assembly code,ISldWorks app,string folder,bool appearanceOnly,bool recopy,bool refresh=false){
  var path=File.ReadAllText(Path.Combine(folder,"companion-path.txt"));int error=0,warning=0;
  var model=(ModelDoc2)app.OpenDoc6(path,2,1,"",ref error,ref warning);Check(model!=null,"open owned companion fixture");app.ActivateDoc3(model.GetTitle(),false,0,ref error);
  var project=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path+".beamng-project.json"});
  var component=((IList)Get(project,"Components"))[0];Set(component,"MvpRole","FL_spring_damper");
  if(recopy){
   var fork=Call(project,"Fork",Path.Combine(folder,"copy-input.json"));Call(fork,"Save");
   var result=Wait(Call(Create(code,"Preparation.AssociationAssembly",app,model),"Create",fork,Path.Combine(folder,"companion"),null,System.Threading.CancellationToken.None));
   model=(ModelDoc2)Get(result,"Document");project=Get(result,"Project");
  }
  if(refresh){
   component=((IList)Get(project,"Components"))[0];
   var physical="retained-physical-package";Set(project,"LastBuildReceipt",physical);Call(project,"Save");
   var nativeMembers=(IList)Get(Get(project,"JointWorkspace"),"Members");var faceRefs=new Dictionary<string,List<string>>();var instanceRefs=new List<string>();
   var geometry=new Dictionary<string,string>();var targetParts=new Dictionary<string,ModelDoc2>();
   model.ClearSelection2(true);
   foreach(var member in nativeMembers){int state;var reference=(string)Get(member,"ComponentReference");instanceRefs.Add(reference);var instance=(Component2)model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out state);instance.Select4(true,null,false);var part=(ModelDoc2)instance.GetModelDoc2();targetParts[part.GetPathName()]=part;
    foreach(Body2 body in (object[])((PartDoc)part).GetBodies2(0,false)){geometry[part.GetPathName()+"|"+body.Name]=string.Join(",",(double[])body.GetBodyBox());foreach(Face2 face in (object[])body.GetFaces()){List<string> refs;if(!faceRefs.TryGetValue(part.GetPathName(),out refs))faceRefs.Add(part.GetPathName(),refs=new List<string>());refs.Add(Convert.ToBase64String((byte[])part.Extension.GetPersistReference3(face)));}}
   }
   var folderFeature=(Feature)model.FeatureManager.InsertFeatureTreeFolder2((int)swFeatureTreeFolderType_e.swFeatureTreeFolder_Containing);Check(folderFeature!=null,"create native organization folder");folderFeature.Name="Organized coilover";
   var folderRef=Convert.ToBase64String((byte[])model.Extension.GetPersistReference3(folderFeature));model.ClearSelection2(true);Save(model,model.GetPathName());
   var mateData=((SelectionMgr)model.SelectionManager).CreateSelectData();mateData.Mark=1;
   for(int i=0;i<2;i++){int state;var instance=(Component2)model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(instanceRefs[i]),out state);if(i==1){model.ClearSelection2(true);instance.Select4(false,null,false);((AssemblyDoc)model).UnfixComponent();}model.ClearSelection2(true);}
   model.ClearSelection2(true);
   for(int i=0;i<2;i++){int state;object info;var instance=(Component2)model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(instanceRefs[i]),out state);var body=(Body2)((object[])instance.GetBodies3(0,out info))[0];var face=((object[])body.GetFaces()).Cast<Face2>().Where(f=>((Surface)f.GetSurface()).IsPlane()).OrderBy(f=>((double[])f.GetBox())[2]).First();Check(((Entity)face).Select4(i>0,mateData),"select existing member mate face");}
   int mateError;var mate=((AssemblyDoc)model).AddMate5((int)swMateType_e.swMateCOINCIDENT,0,false,0,0,0,0,0,0,0,0,false,false,0,out mateError);Check(mate!=null&&mateError==(int)swAddMateError_e.swAddMateError_NoError,"create actual companion mate");
   Feature mateFeature=null;for(var group=(Feature)model.FirstFeature();group!=null;group=(Feature)group.GetNextFeature())for(var feature=(Feature)group.GetFirstSubFeature();feature!=null;feature=(Feature)feature.GetNextSubFeature())if(feature.GetSpecificFeature2() is Mate2)mateFeature=feature;
   Check(mateFeature!=null,"find actual mate feature");var mateRef=Convert.ToBase64String((byte[])model.Extension.GetPersistReference3(mateFeature));model.ClearSelection2(true);Save(model,model.GetPathName());
   foreach(var part in targetParts.Values){
    foreach(RenderMaterial material in part.Extension.GetRenderMaterials2(1,null) as object[]??new object[0])if((material.GetEntities() as object[]??new object[0]).Any(e=>e is Face2)){int a,b;material.GetMaterialIds(out a,out b);Check(part.Extension.DeleteDisplayStateSpecificRenderMaterial(new[]{a},new[]{b}),"remove fixture face paint");}
    foreach(Body2 body in (object[])((PartDoc)part).GetBodies2(0,false))foreach(Face2 face in (object[])body.GetFaces())face.MaterialPropertyValues=new[]{.2,.2,.2,.3,.8,.3,.3,0.0,0.0};Save(part,part.GetPathName());
   }
   Save(model,model.GetPathName());
   var link=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink");var receipt=(string)link.GetMethod("Find").Invoke(null,new[]{project});
   var service=Create(code,"Preparation.AssociationAssembly",app,model);var beforeWorkspace=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink").GetMethod("Serialized",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new[]{Get(project,"JointWorkspace"),(object)Get(project,"JointWorkspace").GetType()});
   var backup=(string)Wait(Call(service,"RefreshAppearances",project,receipt,Get(component,"Id"),null,System.Threading.CancellationToken.None));Check(Directory.GetFiles(backup,"*.SLDPRT").Length==3,"back up only three affected parts");
   Check((string)Get(project,"LastBuildReceipt")==physical,"physical package receipt retained");Check((string)Get(component,"AppearancePackageState")=="pending","appearance packaging marked pending");
   Check((string)beforeWorkspace==(string)link.GetMethod("Serialized",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new[]{Get(project,"JointWorkspace"),(object)Get(project,"JointWorkspace").GetType()}),"moving member and joint definitions retained");
   int nativeState;Check(model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(folderRef),out nativeState)!=null&&nativeState==0,"native organization folder reference retained");
   Check(model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(mateRef),out nativeState)!=null&&nativeState==0,"actual native mate identity retained");
   Check(((FeatureFolder)folderFeature.GetSpecificFeature2()).GetFeatureCount()==3,"three components remain in organization folder");
   foreach(var reference in instanceRefs)Check(model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out nativeState)!=null&&nativeState==0,"native component identity retained");
   foreach(var item in faceRefs)foreach(var reference in item.Value)Check(targetParts[item.Key].Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out nativeState)!=null&&nativeState==0,"native face identity retained");
   foreach(var part in targetParts.Values)foreach(Body2 body in (object[])((PartDoc)part).GetBodies2(0,false))Check(geometry[part.GetPathName()+"|"+body.Name]==string.Join(",",(double[])body.GetBodyBox()),"body geometry unchanged");
   Check(app.IsSame(app.ActiveDoc,model)==(int)swObjectEquality.swObjectSame,"refresh restores companion activation");
   using(var form=(Form)Create(code,"UI.ComponentWorkflow",app,model,Create(code,"UI.ExporterSettings",Path.Combine(folder,"refresh-ui-settings.xml")))){Check(form.Controls.Find("RefreshCompanionAppearances",true).Length==1,"workflow exposes appearance-only source refresh");}
   using(var form=(Form)Create(code,"UI.MovingMembersPanel",app,model,project,component)){Check(form.Controls.Find("RefreshMovingAppearances",true).Length==1,"moving pieces dialog exposes colour refresh without splitting");}
   Save(model,model.GetPathName());
   var partBytes=targetParts.Keys.ToDictionary(p=>p,p=>PartBytes(p));
   var canceled=new System.Threading.CancellationTokenSource();canceled.Cancel();bool canceledSafely=false;
   try{Wait(Call(service,"RefreshAppearances",project,receipt,Get(component,"Id"),null,canceled.Token));}catch(Exception failure){canceledSafely=failure.ToString().Contains("canceled")||failure.ToString().Contains("cancelled");}
   Check(canceledSafely&&targetParts.Keys.All(p=>partBytes[p]==PartBytes(p)),"cancellation leaves saved parts unchanged");
   var receiptType=code.GetType("BeamNG.Cad.Preparation.AssociationAssembly+Receipt");var jsonType=code.GetType("BeamNG.Cad.Preparation.JsonFile");
   var readReceipt=jsonType.GetMethod("Read").MakeGenericMethod(receiptType);var writeReceipt=jsonType.GetMethod("Write").MakeGenericMethod(receiptType);
   var provenancePath=Path.Combine(folder,"companion","appearance-provenance.json");var provenanceBytes=File.ReadAllBytes(provenancePath);var provenance=readReceipt.Invoke(null,new object[]{provenancePath});Set(provenance,"SourceDocument",Path.Combine(folder,"missing-source.SLDASM"));writeReceipt.Invoke(null,new[]{(object)provenancePath,provenance});bool missingSafely=false;
   try{Wait(Call(service,"RefreshAppearances",project,receipt,Get(component,"Id"),null,System.Threading.CancellationToken.None));}catch(Exception failure){missingSafely=failure.ToString().Contains("Cannot open original appearance source");}finally{File.WriteAllBytes(provenancePath,provenanceBytes);}
   Check(missingSafely&&targetParts.Keys.All(p=>partBytes[p]==PartBytes(p)),"missing source leaves saved parts unchanged");
   var firstPart=targetParts.Keys.First();var memberProvenance=readReceipt.Invoke(null,new object[]{Path.Combine(Path.GetDirectoryName(firstPart),"appearance-provenance.json")});var combinedPath=(string)Get(memberProvenance,"SourceDocument");var combined=(ModelDoc2)app.GetOpenDocumentByName(combinedPath);Check(combined!=null,"owned intermediate source remains available");
   var sourceInstance=((object[])((AssemblyDoc)combined).GetComponents(true)).Cast<Component2>().Single();var savedTransform=(double[])sourceInstance.Transform2.ArrayData;var moved=(double[])savedTransform.Clone();moved[11]+=.001;sourceInstance.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(moved);app.ActivateDoc3(model.GetTitle(),false,0,ref error);bool changedSafely=false;
   try{Wait(Call(service,"RefreshAppearances",project,receipt,Get(component,"Id"),null,System.Threading.CancellationToken.None));}catch(Exception failure){changedSafely=failure.ToString().Contains("source geometry or placement changed");}finally{sourceInstance.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(savedTransform);Save(combined,combinedPath);app.ActivateDoc3(model.GetTitle(),false,0,ref error);}
   Check(changedSafely&&targetParts.Keys.All(p=>partBytes[p]==PartBytes(p)),"changed source placement rejected without changing saved parts");
   File.WriteAllText(model.GetPathName()+".appearance-contract.json",new JavaScriptSerializer().Serialize(new {folderRef,mateRef,instanceRefs,faceRefs,geometry}));
   File.WriteAllText(Path.Combine(folder,"refreshed-assembly.txt"),model.GetPathName());
  }
  if(appearanceOnly){
   var contractPath=model.GetPathName()+".appearance-contract.json";
   if(File.Exists(contractPath)){
    var contract=new JavaScriptSerializer().Deserialize<Dictionary<string,object>>(File.ReadAllText(contractPath));int state;
    var folderFeature=(Feature)model.Extension.GetObjectByPersistReference3(Convert.FromBase64String((string)contract["folderRef"]),out state);Check(folderFeature!=null&&state==0,"organization folder survives fresh reopen");Check(((FeatureFolder)folderFeature.GetSpecificFeature2()).GetFeatureCount()==3,"folder membership survives fresh reopen");
    Check(model.Extension.GetObjectByPersistReference3(Convert.FromBase64String((string)contract["mateRef"]),out state)!=null&&state==0,"actual native mate survives fresh reopen");
    foreach(string reference in (IEnumerable)contract["instanceRefs"])Check(model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out state)!=null&&state==0,"component identity survives fresh reopen");
    foreach(var entry in (Dictionary<string,object>)contract["faceRefs"]){var part=(ModelDoc2)app.GetOpenDocumentByName(entry.Key);Check(part!=null,"refreshed part loaded on reopen");foreach(string reference in (IEnumerable)entry.Value)Check(part.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out state)!=null&&state==0,"face identity survives fresh reopen");}
   }
   var members=(IList)Get(Get(project,"JointWorkspace"),"Members");
   foreach(var member in members){int state;var instance=(Component2)model.Extension.GetObjectByPersistReference3(Convert.FromBase64String((string)Get(member,"ComponentReference")),out state);object info;
    var start=(string)Get(member,"Kind")=="housing"?0:(string)Get(member,"Kind")=="shaft"?1:2;var index=0;
    foreach(var body in ((object[])instance.GetBodies3(0,out info)).Cast<Body2>().OrderBy(b=>b.Name)){
     var nativePart=(ModelDoc2)instance.GetModelDoc2();
     var nativeBody=((object[])((PartDoc)nativePart).GetBodies2(0,false)).Cast<Body2>().Single(b=>b.Name==body.Name);string materialDatabase;
     Check(nativeBody.GetMaterialPropertyName(nativePart.ConfigurationManager.ActiveConfiguration.Name,out materialDatabase)=="Plain Carbon Steel","physical material preserved: "+Get(member,"Kind")+" / "+body.Name);
     foreach(RenderMaterial appearance in nativePart.Extension.GetRenderMaterials2((int)swDisplayStateOpts_e.swThisDisplayState,null) as object[]??new object[0])
      Console.WriteLine("PART_APPEARANCE "+appearance.PrimaryColor+" "+appearance.FileName+" entities="+string.Join(",",(appearance.GetEntities() as object[]??new object[0]).Select(e=>e is Face2?"face":e is Body2?"body":"other")));
     var reader=Create(code,"Preparation.SolidWorksAppearances",app,instance,body);var expected=new[]{(start+index+1)/7.0,.1,.9-(start+index)*.1}.Select(x=>Math.Round(x*255)/255).ToArray();
     foreach(Face2 face in (object[])body.GetFaces()){var actual=(double[])Get(Call(reader,"Read",face),"BaseColor");Check(actual.Take(3).Zip(expected,(a,b)=>Math.Abs(a-b)).Max()<1e-6,"appearance "+Get(member,"Kind")+" / "+body.Name+" actual="+string.Join(",",actual)+" expected="+string.Join(",",expected));}index++;
    }
   }
   File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS preserved multi-body split appearances");return;
  }
  using(var form=(Form)Create(code,"UI.MovingMembersPanel",app,model,project,component)){
   form.Show();Application.DoEvents();var grid=(DataGridView)form.Controls.Find("MovingBodyRows",true).Single();
   Call(form,"OperationFeedback","Failed: Save companion CAD first.",true);
   var operation=(Label)form.Controls.Find("MovingOperationFeedback",true).Single();Check(operation.Visible&&operation.Text.Contains("Save companion CAD"),"operation failure is visible inside moving-pieces dialog");
   Check(grid.Columns[1] is DataGridViewComboBoxColumn,"moving-piece cells use dropdowns");
   var column=(DataGridViewComboBoxColumn)grid.Columns[1];Check(column.Items.Cast<object>().Select(v=>v.ToString()).Where(v=>v.Length>0).OrderBy(v=>v).SequenceEqual(new[]{"housing","separator","shaft","spring"}),"coilover dropdown includes the separator as a moving piece");
   grid.ClearSelection();grid.CurrentCell=grid.Rows[1].Cells[0];grid.Rows[1].Selected=true;Application.DoEvents();
   var manager=(SelectionMgr)model.SelectionManager;Check(manager.GetSelectedObjectCount2(-1)==1,"row change highlights one CAD body automatically");
   var body=manager.GetSelectedObject6(1,-1) as Body2;Check(body!=null,"automatic highlight selects physical body");
   grid.Rows[2].Selected=true;Application.DoEvents();Check(manager.GetSelectedObjectCount2(-1)==2,"multiple rows highlight both CAD bodies");
   Check(operation.Text.Contains("Save companion CAD")&&operation.ForeColor==System.Drawing.Color.DarkRed,"CAD row highlighting does not erase the operation error");
   var picker=(ComboBox)form.Controls.Find("MovingPieceChoice",true).Single();Check(picker.DropDownStyle==ComboBoxStyle.DropDownList,"bulk assignment prevents free-text input");
   picker.SelectedItem="separator";var assign=(Button)form.Controls.Find("AssignPhysicalMovingPieces",true).Single();assign.PerformClick();
   Check(grid.SelectedRows.Cast<DataGridViewRow>().All(r=>Convert.ToString(r.Cells[1].Value)=="separator"),"bulk assignment applies the separator classification to the selected rows");
   using(var bitmap=new System.Drawing.Bitmap(form.Width,form.Height)){form.DrawToBitmap(bitmap,new System.Drawing.Rectangle(0,0,bitmap.Width,bitmap.Height));bitmap.Save(Path.Combine(folder,"moving-pieces-ui.png"));}
  }
  File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS moving-piece dropdowns, native row highlighting and bulk assignment; no CAD or classification changes saved");
 }
 sealed class CadContext : System.Threading.SynchronizationContext {
  readonly System.Collections.Concurrent.ConcurrentQueue<Action> queue=new System.Collections.Concurrent.ConcurrentQueue<Action>();
  public override void Post(System.Threading.SendOrPostCallback action,object state){queue.Enqueue(()=>action(state));}
  public void Drain(){Action action;while(queue.TryDequeue(out action)){SetSynchronizationContext(this);action();}}
 }
 static object Get(object o,string n){return o.GetType().GetField(n).GetValue(o);}
 static void Set(object o,string n,object value){o.GetType().GetField(n).SetValue(o,value);}
 static object Call(object o,string n,params object[] args){return o.GetType().GetMethod(n).Invoke(o,args);}
 static object Create(Assembly code,string type,params object[] args){return Activator.CreateInstance(code.GetType("BeamNG.Cad."+type),BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic,null,args,null);}
 static void Check(bool ok,string label){if(!ok)throw new Exception(label);Console.WriteLine("PASS "+label);}
 static void Await(object value){var task=(System.Threading.Tasks.Task)value;var context=(CadContext)System.Threading.SynchronizationContext.Current;while(!task.IsCompleted){context.Drain();Application.DoEvents();System.Threading.SynchronizationContext.SetSynchronizationContext(context);System.Threading.Thread.Sleep(10);}task.GetAwaiter().GetResult();}
 static object Wait(object value){Await(value);return value.GetType().GetProperty("Result").GetValue(value,null);}
 static void Save(ModelDoc2 doc,string path){int error=0,warning=0;if(!doc.Extension.SaveAs(path,0,1,null,ref error,ref warning))throw new Exception("Save "+error);}
 static IList One(object value){var list=(IList)Activator.CreateInstance(typeof(List<>).MakeGenericType(value.GetType()));list.Add(value);return list;}
 static void Members(Assembly code,ISldWorks app,ModelDoc2 source,object project,string folder){
  var groups=(IList)Get(project,"Components");var owner=groups[0];var other=groups[1];
  foreach(var key in new[]{"Selections","BodyIds"})foreach(var value in (IList)Get(other,key))((IList)Get(owner,key)).Add(value);
  groups.RemoveAt(1);Set(owner,"Name","Native rack pair");Call(project,"Save");
  var sourceProject=File.ReadAllText(source.GetPathName()+".beamng-project.json");
  var sourceService=Create(code,"Preparation.AssociationAssembly",app,source);
  var result=Wait(Call(sourceService,"Create",project,Path.Combine(folder,"working"),null,System.Threading.CancellationToken.None));
  var working=(ModelDoc2)Get(result,"Document");var copy=Get(result,"Project");var receipt=(string)Get(result,"ReceiptPath");
  var group=((IList)Get(copy,"Components"))[0];var selections=(IList)Get(group,"Selections");var ids=(IList)Get(group,"BodyIds");
  Check(selections.Count==2&&ids.Count==2,"logical CAD group retains two native bodies");
  for(int i=0;i<2;i++){
   var member=Create(code,"Preparation.MovingMember");Set(member,"Id",i==0?"housing_member":"slider_member");Set(member,"Kind",i==0?"housing":"rack");
   Set(member,"Name",i==0?"Housing":"Rack");Set(member,"ComponentId",Get(group,"Id"));Set(member,"Selections",One(selections[i]));Set(member,"BodyIds",One(ids[i]));((IList)Get(Get(copy,"JointWorkspace"),"Members")).Add(member);
  }
  Call(copy,"Save");Save(working,working.GetPathName());
  result=Wait(Call(Create(code,"Preparation.AssociationAssembly",app,working),"SplitMembers",copy,receipt,Get(group,"Id"),null,System.Threading.CancellationToken.None));
  working=(ModelDoc2)Get(result,"Document");copy=Get(result,"Project");
  Check(((object[])((AssemblyDoc)working).GetComponents(true)).Length==2,"moving revision creates two native member instances");
  Check(((IList)Get(copy,"Components")).Count==1&&((IList)Get(((IList)Get(copy,"Components"))[0],"BodyIds")).Count==2,"logical owner and complete body partition survive splitting");
  Check(File.ReadAllText(source.GetPathName()+".beamng-project.json")==sourceProject,"splitting leaves the source project unchanged");
  var path=working.GetPathName();app.CloseDoc(working.GetTitle());int error=0,warning=0;working=(ModelDoc2)app.OpenDoc6(path,2,1,"",ref error,ref warning);Check(working!=null,"moving revision reopens");app.ActivateDoc3(working.GetTitle(),false,0,ref error);
  copy=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path+".beamng-project.json"});
  var selector=Create(code,"Preparation.FrameSelection",app,working,true);
  foreach(var member in (IList)Get(Get(copy,"JointWorkspace"),"Members")){
   var assignment=Create(code,"Preparation.FrameAssignment");Set(assignment,"Configuration",working.ConfigurationManager.ActiveConfiguration.Name);Set(assignment,"Selections",Get(member,"Selections"));
   Check(((IList)Call(selector,"BodyIds",assignment)).Count==1,"member reference resolves after reopen: "+Get(member,"Name"));
  }
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);Set(owner,"Name","Updated native rack");Call(project,"Save");
  result=Wait(Call(sourceService,"Update",project,receipt,true,null,System.Threading.CancellationToken.None));
  var updated=(ModelDoc2)Get(result,"Document");var updatedProject=Get(result,"Project");
  Check(((object[])((AssemblyDoc)updated).GetComponents(true)).Length==2&&((IList)Get(Get(updatedProject,"JointWorkspace"),"Members")).Count==2,"source geometry refresh preserves the native moving-member partition");
  // Reclassify the source bodies without changing their union. An ordinary
  // update must rebuild the member partition even without Refresh geometry.
  var sourceMembers=(IList)Get(Get(project,"JointWorkspace"),"Members");
  for(int i=0;i<2;i++){
   var member=Create(code,"Preparation.MovingMember");Set(member,"Id","source_"+i);Set(member,"ComponentId",Get(owner,"Id"));
   Set(member,"Kind",i==0?"housing":"rack");Set(member,"Name",i==0?"Housing":"Rack");
   Set(member,"Selections",One(((IList)Get(owner,"Selections"))[1-i]));Set(member,"BodyIds",One(((IList)Get(owner,"BodyIds"))[1-i]));sourceMembers.Add(member);
  }
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);Call(project,"Save");
  result=Wait(Call(sourceService,"Update",project,receipt,false,null,System.Threading.CancellationToken.None));
  updated=(ModelDoc2)Get(result,"Document");updatedProject=Get(result,"Project");
  Check(((object[])((AssemblyDoc)updated).GetComponents(true)).Length==2,"source reclassification creates exactly two member instances");
  var receiptText=File.ReadAllText(receipt);
  Check(receiptText.Contains("housing_member")&&receiptText.Contains("slider_member"),"member identity persists across source reclassification");
  var updatedSelector=Create(code,"Preparation.FrameSelection",app,updated,true);
  foreach(var member in (IList)Get(Get(updatedProject,"JointWorkspace"),"Members")){
   var assignment=Create(code,"Preparation.FrameAssignment");Set(assignment,"Configuration",updated.ConfigurationManager.ActiveConfiguration.Name);Set(assignment,"Selections",Get(member,"Selections"));
   Check(((IList)Call(updatedSelector,"BodyIds",assignment)).Count==1,"reclassified member body resolves: "+Get(member,"Kind"));
  }
  File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS native split, reopen, source refresh and source reclassification");
 }
 static object Scan(Assembly code,ISldWorks app,ModelDoc2 doc,object project,string path){
  var scan=Create(code,"Preparation.NativeMateScanner",app,doc,project);
  var mates=Wait(Call(scan,"Capture",(Action<string>)(s=>Console.WriteLine(s)),System.Threading.CancellationToken.None));
  var workspace=Get(project,"JointWorkspace");Set(workspace,"Mates",mates);Set(workspace,"ScanStamp",doc.GetUpdateStamp());
  var write=code.GetType("BeamNG.Cad.Preparation.JsonFile").GetMethod("Write").MakeGenericMethod(workspace.GetType());write.Invoke(null,new[]{(object)path,workspace});
  return mates;
 }
 static void RackPoints(Assembly code,ISldWorks app,ModelDoc2 doc,object project,List<Component2> instances,string folder){
  const BindingFlags members=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
  var path=doc.GetPathName();
  var groups=(IList)Get(project,"Components");var rack=groups[0];var slider=groups[1];
  foreach(var name in new[]{"Selections","BodyIds"})
   foreach(var value in (IList)Get(slider,name))((IList)Get(rack,name)).Add(value);
  groups.RemoveAt(1);
  Set(rack,"MvpRole","steering_rack");Set(rack,"Template","bulk");Set(rack,"Name","Steering rack");Set(rack,"CadSourceDocument",path);
  Set(Get(project,"JointWorkspace"),"Mode","authored");Call(project,"Save");

  using(var editor=(Form)Create(code,"UI.MovingMembersPanel",app,doc,project,rack)){
   var grid=(DataGridView)editor.Controls.Find("MovingBodyRows",true).Single();
   Check(grid.Rows.Count==2,"one steering group contains both mounted native bodies");
   foreach(DataGridViewRow row in grid.Rows){
    var label=(string)row.Cells[0].Value;
    row.Cells[1].Value=label.StartsWith(instances[0].Name2+" / ",StringComparison.Ordinal)?"housing":"rack";
   }
   editor.GetType().GetMethod("Save",members).Invoke(editor,null);
   Call(project,"Save");
  }
  var declarations=((IList)Get(Get(project,"JointWorkspace"),"Members")).Cast<object>().ToArray();
  Check(declarations.Length==2&&declarations.All(m=>Get(m,"ComponentReference")==null),"classifications store housing and rack without separate companion instances");

  doc.ClearSelection2(true);
  doc.SketchManager.Insert3DSketch(true);
  var first=doc.SketchManager.CreatePoint(-.09,.012,.034);
  var second=doc.SketchManager.CreatePoint(.11,.012,.034);
  doc.SketchManager.Insert3DSketch(true);
  doc.EditRebuild3();Save(doc,path);
  var preferences=Create(code,"UI.ExporterSettings",Path.Combine(folder,"rack-settings.xml"));
  preferences.GetType().GetProperty("FrameOutput").SetValue(preferences,Path.Combine(folder,"export"),null);
  Call(preferences,"Save");
  using(var workflow=(Form)Create(code,"UI.ComponentWorkflow",app,doc,preferences)){
   var type=workflow.GetType();
   type.GetMethod("ShowStage",members).Invoke(workflow,new object[]{"Joints"});
   type.GetMethod("SelectSuspensionSetup",members).Invoke(workflow,new[]{Get(rack,"Id")});
   var source=(ComboBox)workflow.Controls.Find("RackAxisSource",true).Single();
   source.SelectedItem=source.Items.Cast<object>().Single(item=>item.ToString()=="Separate axis points");
   Check((bool)type.GetMethod("TrySaveRackSetup",members).Invoke(workflow,null),"save the separate rack axis points source through Suspension Setup");
   doc.ClearSelection2(true);
   var manager=(SelectionMgr)doc.SelectionManager;
   manager.AddSelectionListObject(first,manager.CreateSelectData());
   manager.AddSelectionListObject(second,manager.CreateSelectData());
   Check(manager.GetSelectedObjectCount2(-1)==2,"select two assembly sketch points from the saved 3D sketch");
   Await(type.GetMethod("CaptureRackAxisPoints",members).Invoke(workflow,null));
   workflow.Close();
  }

  doc.ClearSelection2(true);app.CloseDoc(doc.GetTitle());int error=0,warning=0;
  doc=(ModelDoc2)app.OpenDoc6(path,2,1,"",ref error,ref warning);
  Check(doc!=null,"the unmated point-authoring assembly reopens");
  app.ActivateDoc3(doc.GetTitle(),false,0,ref error);
  project=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path+".beamng-project.json"});
  var workspace=Get(project,"JointWorkspace");var motion=Get(workspace,"RackMotion");
  var pointIds=new[]{(string)Get(motion,"AxisPointAId"),(string)Get(motion,"AxisPointBId")};
  var anchors=((IList)Get(project,"Anchors")).Cast<object>().Where(a=>pointIds.Contains((string)Get(a,"Id"))).ToArray();
  Check(Equals(Get(motion,"AxisSource"),"axis_points")&&anchors.Length==2,"both dedicated rack points and their source survive reopen");
  var anchorReader=Create(code,"Preparation.MountAnchors",app,doc);
  foreach(var anchor in anchors){
   Check(Equals(Get(anchor,"CoordinateSpace"),"assembly")&&Get(anchor,"ComponentReference")==null,"rack axis reference is an assembly datum");
   Set(anchor,"Position",new[]{9d,9d,9d});Call(anchorReader,"Update",anchor);
  }
  var positions=anchors.Select(a=>(double[])Get(a,"Position")).OrderBy(p=>p[0]).ToArray();
  Check(Math.Abs(positions[0][0]+.09)<1e-8&&Math.Abs(positions[1][0]-.11)<1e-8&&
   Math.Abs(positions[0][1]-positions[1][1])<1e-8&&Math.Abs(positions[0][2]-positions[1][2])<1e-8,
   "both live CAD references resolve at the saved lateral axis after reopen");
  Check(((IList)Scan(code,app,doc,project,Path.Combine(folder,"unmated-rack.json"))).Count==0,
   "no native mate is present in the point-authored fixture");

  using(var workflow=(Form)Create(code,"UI.ComponentWorkflow",app,doc,preferences)){
   var type=workflow.GetType();
   var input=type.GetProperty("CurrentProject",members).GetValue(workflow,null);
   rack=((IList)Get(input,"Components"))[0];
   var cancel=type.GetField("cancel",members);
   using(var token=new System.Threading.CancellationTokenSource()){
    cancel.SetValue(workflow,token);
    try{Await(type.GetMethod("ExportSnapshot",members).Invoke(workflow,new[]{rack,input}));}
    finally{cancel.SetValue(workflow,null);}
   }
   var exported=((IList)Get(Get(input,"JointWorkspace"),"Members")).Cast<object>().ToArray();
   Check(exported.Select(m=>(string)Get(m,"Kind")).OrderBy(s=>s).SequenceEqual(new[]{"housing","rack"})&&exported.All(m=>
    File.Exists(Path.Combine((string)Get(m,"GeometryDirectory"),"geometry.json"))&&((IList)Get(m,"BodyIds")).Count==1),
    "normal CAD intake exports one body for each rack member in the source assembly");
   var placements=((object[])((AssemblyDoc)doc).GetComponents(true)).Cast<Component2>().ToArray();
   Check(placements.Length==2&&placements.All(c=>c.IsFixed())&&
    !Directory.EnumerateFiles(folder,"working-assembly.json",SearchOption.AllDirectories).Any(),
    "the source instances stay fixed and no companion revision is created");
  }
  File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS native assembly rack points, reopen and unmated rack member export");
 }
 static ModelDoc2 SpringPart(Assembly code,ISldWorks app,string path,double mean,double wire,double turns,double rise,bool right){
  var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  Check(part!=null,"create empty spring fixture part");
  var spring=Create(code,"Preparation.CoiloverNativeSpring");
  var values=new Dictionary<string,object>{
   {"Role",Path.GetFileNameWithoutExtension(path)},{"Axis",new[]{0d,0d,1d}},{"Radial",new[]{1d,0d,0d}},{"StartM",new[]{0d,0d,0d}},
   {"MeanDiameterM",mean},{"WireDiameterM",wire},{"Turns",turns},{"RiseM",rise},{"Clockwise",right}
  };
  foreach(var value in values)spring.GetType().GetField(value.Key,BindingFlags.Instance|BindingFlags.NonPublic).SetValue(spring,value.Value);
  var body=(Body2)spring.GetType().GetMethod("CreateSolid",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new[]{(object)part,spring});
  Check(body!=null,"sweep "+Path.GetFileNameWithoutExtension(path));
  part.ClearSelection2(true);
  Save(part,path);
  return part;
 }
 static ModelDoc2 VariableSpringPart(ISldWorks app,double mean,double wire,double turns,double endPitch,double middlePitch){
  var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  Check(part is PartDoc,"create the variable-pitch fixture part");
  var scale=part.IGetUserUnit((int)swUserUnitsType_e.swLengthUnit).GetConversionFactor();
  Func<double,string> number=value=>value.ToString("0.#################",System.Globalization.CultureInfo.InvariantCulture);
  var radius=number(mean*scale/2);var phase=number(-2*Math.PI*turns)+"*t";
  var increase=turns*(middlePitch-endPitch)*scale;
  // dz/dt gives the specified positive end pitch and peaks at the middle pitch.
  var rise=number(turns*endPitch*scale)+"*t+"+number(2*increase)+"*t*t-("+number(4*increase/3)+")*t*t*t";
  var sketches=part.SketchManager;
  sketches.Insert3DSketch(true);
  var helix=sketches.CreateEquationSpline2(radius+"*cos("+phase+")",radius+"*sin("+phase+")",rise,
   "0","1",false,0,0,0,true,true) as SketchSegment;
  sketches.Insert3DSketch(true);
  part.ClearSelection2(true);
  var pathSelection=((SelectionMgr)part.SelectionManager).CreateSelectData();pathSelection.Mark=4;
  Check(helix!=null&&helix.Select4(false,pathSelection),"create the variable-pitch left-hand path");
  var sweep=part.FeatureManager.CreateDefinition((int)swFeatureNameID_e.swFmSweep) as SweepFeatureData;
  Check(sweep!=null,"initialize the variable-pitch sweep");
  sweep.CircularProfile=true;sweep.CircularProfileDiameter=wire;sweep.Merge=false;
  Check(part.FeatureManager.CreateFeature(sweep)!=null,"sweep the variable-pitch round wire");
  Check(((PartDoc)part).GetBodies2(0,false) is object[]&&((object[])((PartDoc)part).GetBodies2(0,false)).Length==1,
   "variable-pitch sweep forms one solid");
  return part;
 }
 static ModelDoc2 CopySpringPart(ISldWorks app,ModelDoc2 source,string label){
  var spring=(Body2)((object[])((PartDoc)source).GetBodies2(0,false)).Cast<Body2>().Single().Copy();
  var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  Check(part is PartDoc&&((PartDoc)part).CreateFeatureFromBody3(spring,false,(int)swCreateFeatureBodyOpts_e.swCreateFeatureBodyCheck)!=null,
   "copy the round-wire coil for "+label);
  return part;
 }
 static void CutSpring(ISldWorks app,ModelDoc2 part,Body2 tool,double x,double y,double z,string label){
  var mainName=((object[])((PartDoc)part).GetBodies2(0,false)).Cast<Body2>().Single().Name;
  var math=(MathUtility)app.GetMathUtility();
  var displacement=(MathTransform)math.CreateTransform(new[]{1d,0d,0d,0d,1d,0d,0d,0d,1d,x,y,z,1d,0d,0d,0d});
  Check(tool.ApplyTransform(displacement)&&((PartDoc)part).CreateFeatureFromBody3(tool,false,(int)swCreateFeatureBodyOpts_e.swCreateFeatureBodyCheck)!=null,
   "place the trimming block for "+label);
  var bodies=((object[])((PartDoc)part).GetBodies2(0,false)).Cast<Body2>().ToArray();
  part.ClearSelection2(true);
  var selection=(SelectionMgr)part.SelectionManager;
  var mainSelection=selection.CreateSelectData();mainSelection.Mark=1;
  var toolSelection=selection.CreateSelectData();toolSelection.Mark=2;
  Check(bodies.Single(body=>body.Name==mainName).Select2(false,mainSelection)&&
   bodies.Single(body=>body.Name!=mainName).Select2(true,toolSelection),"select the coil and trimming block for "+label);
  var trim=part.FeatureManager.InsertCombineFeature((int)swBodyOperationType_e.SWBODYCUT,null,null) as Feature;
  bool warning;
  Check(trim!=null&&trim.GetErrorCode2(out warning)==0,"cut the coil for "+label);
  part.ClearSelection2(true);
 }
 static ModelDoc2 GroundSpringPart(ISldWorks app,ModelDoc2 source,Body2 trimmingBlock,string path,double lower,double? upper){
  var part=CopySpringPart(app,source,Path.GetFileName(path));
  foreach(var cut in new[]{new[]{lower,-1d},upper.HasValue?new[]{upper.Value,1d}:null}.Where(cut=>cut!=null)){
   var tool=(Body2)trimmingBlock.Copy();
   double x,y,z;
   Check(tool.GetExtremePoint(0,0,-cut[1],out x,out y,out z),"read the trimming block face");
   CutSpring(app,part,tool,0,0,cut[0]-z,"the ground seat at "+cut[0]+" of "+Path.GetFileName(path));
  }
  var solid=((object[])((PartDoc)part).GetBodies2(0,false)).Cast<Body2>().Single();
  var axialPlanes=((object[])solid.GetFaces()).Cast<Face2>().Select(face=>(Surface)face.GetSurface()).Where(surface=>surface.IsPlane())
   .Select(surface=>(double[])surface.PlaneParams).Where(plane=>Math.Abs(plane[2])>.9999).Select(plane=>plane[5]).OrderBy(z=>z).ToArray();
  Check(axialPlanes.Length==(upper.HasValue?2:1)&&Math.Abs(axialPlanes[0]-lower)<.00001&&
   (!upper.HasValue||Math.Abs(axialPlanes[1]-upper.Value)<.00001),"verify the actual axial ground faces for "+Path.GetFileName(path));
  Save(part,path);
  return part;
 }
 static ModelDoc2 ImportSpringStep(ISldWorks app,ModelDoc2 source,string stepPath,string partPath){
  int error=0;
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);
  Save(source,stepPath);
  var imported=app.LoadFile4(stepPath,"r",app.GetImportFileData(stepPath),ref error) as ModelDoc2;
  Check(imported is PartDoc&&(((PartDoc)imported).GetBodies2(0,false) as object[]??new object[0]).Length==1,
   "round-trip "+Path.GetFileName(stepPath)+" supplies one solid body, error="+error);
  for(var feature=imported.FirstFeature() as Feature;feature!=null;feature=feature.GetNextFeature() as Feature)
   if(feature.GetTypeName2()=="Sweep")throw new Exception("STEP fixture retained native sweep history");
  imported.ClearSelection2(true);
  Save(imported,partPath);
  return imported;
 }
 static Body2 SpringCutter(ISldWorks app,double[] size){
  var tool=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  var shape=new Dictionary<string,object>{{"kind","box"},{"center",new[]{0d,0d,0d}},{"size",size}};
  typeof(SyntheticNativeCad).GetMethod("MakeShape",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{app,tool,shape,true});
  return ((object[])((PartDoc)tool).GetBodies2(0,false)).Cast<Body2>().Single();
 }
 static void CheckRetainedTips(ModelDoc2 part,double wire){
  var tips=((object[])((PartDoc)part).GetBodies2(0,false)).Cast<Body2>().Single();
  var planarTips=((object[])tips.GetFaces()).Cast<Face2>().Where(face=>{
   var surface=(Surface)face.GetSurface();
   return surface.IsPlane()&&Math.Abs(((double[])surface.PlaneParams)[2])<.2;
  }).ToArray();
  var wireArea=Math.PI*wire*wire/4;
  Check(planarTips.Length==2&&planarTips.All(face=>face.GetArea()>.35*wireArea&&face.GetArea()<.65*wireArea),
   "verify that "+part.GetTitle()+" retains two partial wire-tip faces");
 }
 static Component2 PlaceSpring(ISldWorks app,ModelDoc2 doc,string path,double station,int orientation){
  var assembly=(AssemblyDoc)doc;
  var instance=assembly.AddComponent5(path,0,"",false,"",0,0,0);
  Check(instance!=null,"insert "+Path.GetFileName(path));
  doc.ClearSelection2(true);
  instance.Select4(false,null,false);
  assembly.UnfixComponent();
  doc.ClearSelection2(true);
  var placement=orientation==1
   ?new[]{1d,0,0,0,0,1,0,-1,0,station,.02,.03,1,0,0,0}
   :new[]{1d,0,0,0,1,0,0,0,orientation==-1?-1:1,station,0,0,1,0,0,0};
  instance.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(placement);
  var applied=(double[])instance.Transform2.ArrayData;
  var determinant=applied[0]*(applied[4]*applied[8]-applied[5]*applied[7])-
   applied[1]*(applied[3]*applied[8]-applied[5]*applied[6])+applied[2]*(applied[3]*applied[7]-applied[4]*applied[6]);
  Check(Math.Abs(applied[9]-station)<1e-8&&Math.Sign(determinant*applied[12])==(orientation==-1?-1:1)&&
   (orientation!=1||Math.Abs(applied[7])>.99),"assign occurrence placement for "+Path.GetFileName(path)+" at "+station);
  return instance;
 }
 static void SelectMeasurementBody(ModelDoc2 doc,Component2 occurrence,bool face){
  doc.ClearSelection2(true);
  var select=((SelectionMgr)doc.SelectionManager).CreateSelectData();
  object info;
  var body=((object[])occurrence.GetBodies3(0,out info)).Cast<Body2>().Single();
  Check(face?((Entity)((object[])body.GetFaces())[0]).Select4(false,select):body.Select2(false,select),"select "+occurrence.Name2);
 }
 static void CoiloverMeasurement(Assembly code,ISldWorks app,string folder){
  const double rightMean=.062,rightWire=.007,rightTurns=6.375,rightRise=.130;
  const double leftMean=.052,leftWire=.005,leftTurns=2.625;
  const double variableMean=.074,variableWire=.0105,variableTurns=8,endPitch=.022,middlePitch=.035;
  const double variableRise=variableTurns*(endPitch+2*(middlePitch-endPitch)/3);
  const double lowerGrind=.012,upperGrind=.118;
  var rightPath=Path.Combine(folder,"right-hand.SLDPRT");
  var leftPath=Path.Combine(folder,"left-hand.SLDPRT");
  var importedPath=Path.Combine(folder,"imported-spring.SLDPRT");
  var groundOnePath=Path.Combine(folder,"one-ground-end.SLDPRT");
  var groundBothPath=Path.Combine(folder,"both-ground-ends.SLDPRT");
  var importedGroundPath=Path.Combine(folder,"imported-ground-spring.SLDPRT");
  var variablePath=Path.Combine(folder,"variable-pitch-spring.SLDPRT");
  var importedVariablePath=Path.Combine(folder,"imported-variable-pitch-spring.SLDPRT");
  var notchedVariablePath=Path.Combine(folder,"notched-variable-pitch-spring.SLDPRT");
  var cylinderPath=Path.Combine(folder,"plain-cylinder.SLDPRT");
  var right=SpringPart(code,app,rightPath,rightMean,rightWire,rightTurns,rightRise,true);
  ImportSpringStep(app,right,Path.Combine(folder,"spring-roundtrip.step"),importedPath);
  var trimmingBlock=SpringCutter(app,new[]{.2,.2,.2});
  GroundSpringPart(app,right,trimmingBlock,groundOnePath,lowerGrind,null);
  var groundBoth=GroundSpringPart(app,right,trimmingBlock,groundBothPath,lowerGrind,upperGrind);
  ImportSpringStep(app,groundBoth,Path.Combine(folder,"ground-spring-roundtrip.step"),importedGroundPath);
  var variable=VariableSpringPart(app,variableMean,variableWire,variableTurns,endPitch,middlePitch);
  // Trim through each tip center, leaving the remaining portion of the original wire-end face.
  var clippedVariable=GroundSpringPart(app,variable,trimmingBlock,variablePath,0,variableRise);
  CheckRetainedTips(clippedVariable,variableWire);
  var importedVariablePart=ImportSpringStep(app,clippedVariable,Path.Combine(folder,"variable-pitch-roundtrip.step"),importedVariablePath);
  CheckRetainedTips(importedVariablePart,variableWire);
  var notchBlock=(Body2)SpringCutter(app,new[]{.015,.016,.016}).Copy();
  var notched=CopySpringPart(app,clippedVariable,Path.GetFileName(notchedVariablePath));
  double notchX,notchY,notchZ;
  Check(notchBlock.GetExtremePoint(0,0,-1,out notchX,out notchY,out notchZ),"read the middle notch block face");
  CutSpring(app,notched,notchBlock,variableMean/2+.010,0,variableRise/2-.008-notchZ,"the middle notch");
  var notchedBody=((object[])((PartDoc)notched).GetBodies2(0,false)).Cast<Body2>().Single();
  Check(((object[])notchedBody.GetFaces()).Cast<Face2>().Any(face=>{
   var box=(double[])face.GetBox();
   return ((Surface)face.GetSurface()).IsPlane()&&box[2]>variableRise/2-.010&&box[5]<variableRise/2+.010;
  }),"verify the notch adds planar faces in the middle of the coil");
  Save(notched,notchedVariablePath);
  SpringPart(code,app,leftPath,leftMean,leftWire,leftTurns,.051,false);
  var cylinder=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  var shape=new Dictionary<string,object>{{"kind","cylinder"},{"a",new[]{0d,0d,0d}},{"b",new[]{0d,0d,.07}},{"radius",.0035}};
  typeof(SyntheticNativeCad).GetMethod("MakeShape",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{app,cylinder,shape,true});
  Save(cylinder,cylinderPath);
  var doc=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
  var assemblyPath=Path.Combine(folder,"SpringMeasurements.SLDASM");
  Save(doc,assemblyPath);
  var nativeRight=PlaceSpring(app,doc,rightPath,.10,0);
  var rotatedLeft=PlaceSpring(app,doc,leftPath,.30,1);
  var mirroredRight=PlaceSpring(app,doc,rightPath,.50,-1);
  var importedRight=PlaceSpring(app,doc,importedPath,.70,0);
  var unsupported=PlaceSpring(app,doc,cylinderPath,.90,0);
  var oneGround=PlaceSpring(app,doc,groundOnePath,1.10,0);
  var twoGround=PlaceSpring(app,doc,groundBothPath,1.30,0);
  var importedGround=PlaceSpring(app,doc,importedGroundPath,1.50,1);
  var nativeVariable=PlaceSpring(app,doc,variablePath,1.70,0);
  var importedVariable=PlaceSpring(app,doc,importedVariablePath,1.90,1);
  var notchedVariable=PlaceSpring(app,doc,notchedVariablePath,2.10,0);
  doc.EditRebuild3();
  Save(doc,assemblyPath);
  var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");
  var project=projectType.GetMethod("Open").Invoke(null,new object[]{assemblyPath});
  var selector=Create(code,"Preparation.FrameSelection",app,doc,true);
  doc.ClearSelection2(true);
  foreach(var occurrence in new[]{nativeRight,rotatedLeft,mirroredRight,importedRight,unsupported,oneGround,twoGround,importedGround,
   nativeVariable,importedVariable,notchedVariable})
   Check(occurrence.Select4(true,null,false),"select assigned fixture occurrence "+occurrence.Name2);
  var assignment=Call(selector,"Capture");
  var owner=Create(code,"Preparation.ComponentDefinition");
  Set(owner,"Id","measurement-shock");Set(owner,"Name","Native measurements");Set(owner,"MvpRole","fl_spring_damper");
  Set(owner,"Configuration",Get(assignment,"Configuration"));Set(owner,"Selections",Get(assignment,"Selections"));
  Set(owner,"BodyIds",Call(selector,"BodyIds",assignment));
  var physics=Create(code,"Preparation.CoiloverSpring");Set(physics,"Mode","dual_rate");Set(owner,"CoiloverSpring",physics);
  var appearance=Create(code,"Preparation.CoiloverAppearance");var procedure=Create(code,"Preparation.CoiloverProcedure");
  Set(procedure,"Enabled",true);Set(appearance,"Procedure",procedure);Set(owner,"AppearanceCoilover",appearance);
  ((IList)Get(project,"Components")).Add(owner);

  var workspace=Get(project,"JointWorkspace");
  var picks=(IDictionary)Get(procedure,"Picks");
  var geometry=code.GetType("BeamNG.Cad.Preparation.CoiloverSeatGeometry");
  var capture=geometry.GetMethod("Capture",BindingFlags.Static|BindingFlags.NonPublic);
  var measure=geometry.GetMethod("MeasureOriginal",BindingFlags.Static|BindingFlags.NonPublic);
  Check(measure!=null,"load native spring measurement API");
  Func<Component2,string,bool,object> captureBody=(occurrence,key,face)=>{
   SelectMeasurementBody(doc,occurrence,face);
   var args=new[]{(object)app,doc,owner,workspace,key};
   var pick=capture.Invoke(null,args);
   picks[key]=pick;
   Check(Get(pick,"Body")!=null&&Equals(Get(Get(pick,"Selection"),"Kind"),"body"),"capture a scoped spring body for "+occurrence.Name2);
   return measure.Invoke(null,args);
  };
  CheckMeasuredSpring(captureBody(nativeRight,"main_original",false),rightMean,rightWire,rightTurns,"right","native right-hand spring");
  CheckMeasuredSpring(captureBody(rotatedLeft,"tender_original",true),leftMean,leftWire,leftTurns,"left","rotated left-hand spring selected by face");
  CheckMeasuredSpring(captureBody(mirroredRight,"main_original",false),rightMean,rightWire,rightTurns,"left","mirrored right-hand occurrence");
  // A partial wire section still survives up to one projected wire radius beyond each cut.
  var tangentSlope=rightRise/(Math.PI*rightMean*rightTurns);
  var projectedWireRadius=rightWire/(2*Math.Sqrt(1+tangentSlope*tangentSlope));
  var oneGroundTurns=(rightRise-lowerGrind+projectedWireRadius)*rightTurns/rightRise;
  var bothGroundTurns=(upperGrind-lowerGrind+2*projectedWireRadius)*rightTurns/rightRise;
  CheckMeasuredSpring(captureBody(oneGround,"main_original",false),rightMean,rightWire,oneGroundTurns,"right","one ground end with surviving wire cap",true);
  CheckMeasuredSpring(captureBody(twoGround,"tender_original",true),rightMean,rightWire,bothGroundTurns,"right","two ground ends measured from side curvature",true);
  CheckMeasuredSpring(captureBody(importedGround,"main_original",false),rightMean,rightWire,bothGroundTurns,"right","rotated ground spring STEP round trip",true);
  CheckMeasuredSpring(captureBody(nativeVariable,"main_original",false),variableMean,variableWire,variableTurns,"left","variable-pitch spring with both wire tips",true,true);
  CheckMeasuredSpring(captureBody(importedVariable,"tender_original",true),variableMean,variableWire,variableTurns,"left","rotated variable-pitch spring STEP round trip",true,true);
  Check(captureBody(notchedVariable,"main_original",false)==null,"reject planar cuts in the middle of a variable-pitch coil");
  CheckMeasuredSpring(captureBody(importedRight,"main_original",false),rightMean,rightWire,rightTurns,"right","imported STEP spring");
  var importedPick=picks["main_original"];
  Check(captureBody(unsupported,"main_original",false)==null,"reject a plain cylinder with circular end faces");
  var unsupportedPick=picks["main_original"];
  picks["main_original"]=importedPick;
  var main=Get(procedure,"Main");
  Set(main,"MeanDiameterM",.062);Set(main,"WireDiameterM",.007);Set(main,"Turns",6.375d);
  Call(project,"Save");
  CaptureUnsupportedMeasurement(code,app,doc,unsupported,folder);
  var saved=projectType.GetMethod("Load").Invoke(null,new object[]{assemblyPath+".beamng-project.json"});
  var savedOwner=((IList)Get(saved,"Components"))[0];
  var savedProcedure=Get(Get(savedOwner,"AppearanceCoilover"),"Procedure");
  var savedPick=((IDictionary)Get(savedProcedure,"Picks"))["main_original"];
  Check(Equals(Get(Get(savedPick,"Body"),"Reference"),Get(Get(unsupportedPick,"Body"),"Reference"))&&
   (double)Get(Get(savedProcedure,"Main"),"MeanDiameterM")==.062,
   "unsupported fit still saves the scoped body pick and preserves saved dimensions");
  File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS intact, ground-end, and variable-pitch spring measurements in native and STEP solids, occurrence winding and unsupported body handling");
 }
 static void CaptureUnsupportedMeasurement(Assembly code,ISldWorks app,ModelDoc2 doc,Component2 unsupported,string folder){
  var preferences=Create(code,"UI.ExporterSettings",Path.Combine(folder,"spring-measurement-ui-settings.xml"));
  using(var workflow=(Form)Create(code,"UI.ComponentWorkflow",app,doc,preferences)){
   const BindingFlags members=BindingFlags.Instance|BindingFlags.NonPublic;
   workflow.Show();Application.DoEvents();
   var project=workflow.GetType().GetProperty("CurrentProject",members).GetValue(workflow,null);
   var owner=((IList)Get(project,"Components"))[0];
   Await(workflow.GetType().GetMethods(members).Single(m=>m.Name=="EditMovingMembers"&&m.GetParameters().Length==1)
    .Invoke(workflow,new[]{owner}));
   using(var dialog=workflow.OwnedForms.Single()){
    var tabs=(TabControl)dialog.Controls.Find("MovingMembersTabs",true).Single();
    var appearance=(TabPage)dialog.Controls.Find("CoiloverAppearance",true).Single();
    tabs.SelectedTab=appearance;Application.DoEvents();
    var picker=(ComboBox)appearance.Controls.Find("CoiloverGeometryReference",true).Single();
    picker.SelectedItem=picker.Items.Cast<object>().Single(item=>picker.GetItemText(item).StartsWith("Original main spring body",StringComparison.Ordinal));
    var mean=(NumericUpDown)appearance.Controls.Find("MainMeanDiameter",true).Single();
    var feedback=appearance.Controls.Find("CoiloverAppearanceFeedback",true).Single();
    Check(mean.Value==62,"open saved appearance geometry for the main stage");
    mean.Value=63;
    SelectMeasurementBody(doc,unsupported,false);
    ((Button)appearance.Controls.Find("CaptureCoiloverReference",true).Single()).PerformClick();
    var deadline=DateTime.UtcNow.AddSeconds(10);
    while(DateTime.UtcNow<deadline&&feedback.Text.IndexOf("manually",StringComparison.OrdinalIgnoreCase)<0){
     var context=(CadContext)System.Threading.SynchronizationContext.Current;
     context.Drain();Application.DoEvents();
     System.Threading.SynchronizationContext.SetSynchronizationContext(context);
     System.Threading.Thread.Sleep(10);
    }
    Check(mean.Value==63&&feedback.Text.IndexOf("manually",StringComparison.OrdinalIgnoreCase)>=0,
     "unsupported capture leaves the unsaved geometry edit in place and explains manual entry");
   }
  }
 }
 static void CheckMeasuredSpring(object measured,double mean,double wire,double turns,string winding,string label,bool estimated=false,bool variable=false){
  Check(measured!=null,"measure "+label);
  const BindingFlags members=BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
  var geometry=measured.GetType().GetProperty("Geometry",members).GetValue(measured,null);
  var estimatedTurns=(bool)measured.GetType().GetProperty("EstimatedTurns",members).GetValue(measured,null);
  Check(estimatedTurns==estimated,label+(estimated?" labels the turns as estimated":" preserves exact endpoint turns"));
  var variablePitch=(bool)measured.GetType().GetProperty("VariablePitch",members).GetValue(measured,null);
  Check(variablePitch==variable,label+(variable?" detects varying pitch":" detects even pitch"));
  var measuredMean=(double)Get(geometry,"MeanDiameterM");var measuredWire=(double)Get(geometry,"WireDiameterM");
  var measuredTurns=(double)Get(geometry,"Turns");var measuredWinding=(string)Get(geometry,"Winding");
  Check(Math.Abs(measuredMean-mean)<.00015&&Math.Abs(measuredWire-wire)<.00008&&Math.Abs(measuredTurns-turns)<(estimated?.10:.04)&&measuredWinding==winding,
   label+" matches known dimensions and winding: "+measuredMean+", "+measuredWire+", "+measuredTurns+", "+measuredWinding);
 }
 static void OpenCoiloverFixtureBody(ModelDoc2 part,Func<Face2,bool> openFace,string path){
  var body=((object[])((PartDoc)part).GetBodies2((int)swBodyType_e.swSolidBody,false)).Cast<Body2>().Single();
  var face=((object[])body.GetFaces()).Cast<Face2>().First(openFace);
  part.ClearSelection2(true);
  var select=((SelectionMgr)part.SelectionManager).CreateSelectData();
  Check(((Entity)face).Select4(false,select)&&part.Extension.InsertDeleteFace((int)swFaceDeleteOption_e.swFaceDelete_Default),
   "open a face to make "+Path.GetFileName(path)+" a sheet body");
  var sheets=((PartDoc)part).GetBodies2((int)swBodyType_e.swSheetBody,false) as object[];
  Check(sheets!=null&&sheets.Length==1,"one sheet body in "+Path.GetFileName(path));
  Save(part,path);
 }
 static Component2 PlaceCoiloverSheet(ISldWorks app,ModelDoc2 doc,string path,double x,double z){
  var occurrence=PlaceSpring(app,doc,path,x,0);
  var placement=(double[])occurrence.Transform2.ArrayData;placement[11]=z;
  occurrence.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(placement);
  return occurrence;
 }
 static Body2 CoiloverSheetBody(Component2 occurrence){
  object info;
  return ((object[])occurrence.GetBodies3((int)swBodyType_e.swSheetBody,out info)).Cast<Body2>().Single();
 }
 static void CoiloverSheet(Assembly code,ISldWorks app,string folder){
  const double mean=.062,wire=.007,turns=6.375,rise=.130,separatorStation=.12,shaftStation=.25;
  var ringPath=Path.Combine(folder,"open-ring.SLDPRT");
  var seatPath=Path.Combine(folder,"planar-seat.SLDPRT");
  var coilPath=Path.Combine(folder,"open-coil.SLDPRT");
  var template=app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart);
  var makeShape=typeof(SyntheticNativeCad).GetMethod("MakeShape",BindingFlags.Static|BindingFlags.NonPublic);
  var ring=(ModelDoc2)app.NewDocument(template,0,0,0);
  var tube=new Dictionary<string,object>{{"kind","tube"},{"a",new[]{0d,0d,0d}},{"b",new[]{0d,0d,.01}},{"radius",.040},{"wall",.018}};
  makeShape.Invoke(null,new object[]{app,ring,tube,true});
  OpenCoiloverFixtureBody(ring,face=>{
   var surface=(Surface)face.GetSurface();return surface.IsCylinder()&&((double[])surface.CylinderParams)[6]<.03;
  },ringPath);
  var seat=(ModelDoc2)app.NewDocument(template,0,0,0);
  var sheet=new Dictionary<string,object>{{"kind","sheet"},{"center",new[]{0d,0d,0d}},{"size",new[]{.08,.08,.001}}};
  makeShape.Invoke(null,new object[]{app,seat,sheet,true});
  Save(seat,seatPath);
  var coil=SpringPart(code,app,Path.Combine(folder,"solid-spring-source.SLDPRT"),mean,wire,turns,rise,true);
  var groundCoil=GroundSpringPart(app,coil,SpringCutter(app,new[]{.2,.2,.2}),Path.Combine(folder,"ground-spring-source.SLDPRT"),0,rise);
  var openCoil=CopySpringPart(app,groundCoil,"the open coil");
  OpenCoiloverFixtureBody(openCoil,face=>{
   var surface=(Surface)face.GetSurface();return surface.IsPlane()&&Math.Abs(((double[])surface.PlaneParams)[2])<.2;
  },coilPath);

  var doc=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
  var assemblyPath=Path.Combine(folder,"SurfaceCoilover.SLDASM");
  Save(doc,assemblyPath);
  var housing=PlaceCoiloverSheet(app,doc,ringPath,0,0);
  var shaft=PlaceCoiloverSheet(app,doc,seatPath,0,shaftStation);
  var separator=PlaceCoiloverSheet(app,doc,ringPath,0,separatorStation);
  var main=PlaceCoiloverSheet(app,doc,coilPath,0,.01);
  var tender=PlaceCoiloverSheet(app,doc,coilPath,0,separatorStation+.01);
  var unassigned=PlaceCoiloverSheet(app,doc,seatPath,.40,shaftStation);
  doc.EditRebuild3();
  Save(doc,assemblyPath);
  var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");
  var project=projectType.GetMethod("Open").Invoke(null,new object[]{assemblyPath});
  var selector=Create(code,"Preparation.FrameSelection",app,doc,true);
  doc.ClearSelection2(true);
  foreach(var occurrence in new[]{housing,shaft,separator,main,tender})
   Check(occurrence.Select4(true,null,false),"assign surface occurrence "+occurrence.Name2);
  var assignment=Call(selector,"Capture");
  var owner=Create(code,"Preparation.ComponentDefinition");
  Set(owner,"Id","sheet-rl-shock");Set(owner,"Name","Surface rear-left shock");Set(owner,"MvpRole","rl_spring_damper");
  Set(owner,"Configuration",Get(assignment,"Configuration"));Set(owner,"Selections",Get(assignment,"Selections"));
  Set(owner,"BodyIds",Call(selector,"BodyIds",assignment));
  var physics=Create(code,"Preparation.CoiloverSpring");Set(physics,"Mode","dual_rate");Set(physics,"CrossoverCompressionM",.10);Set(owner,"CoiloverSpring",physics);
  var appearance=Create(code,"Preparation.CoiloverAppearance");var procedure=Create(code,"Preparation.CoiloverProcedure");
  Set(procedure,"Enabled",true);Set(appearance,"Procedure",procedure);Set(owner,"AppearanceCoilover",appearance);
  ((IList)Get(project,"Components")).Add(owner);

  const BindingFlags nativeCalls=BindingFlags.Static|BindingFlags.NonPublic;
  var geometry=code.GetType("BeamNG.Cad.Preparation.CoiloverSeatGeometry");
  var capture=geometry.GetMethod("Capture",nativeCalls);
  var workspace=Get(project,"JointWorkspace");
  var picks=(IDictionary)Get(procedure,"Picks");
  var manager=(SelectionMgr)doc.SelectionManager;
  Func<Component2,bool,Face2> endFace=(occurrence,upper)=>{
   var faces=((object[])CoiloverSheetBody(occurrence).GetFaces()).Cast<Face2>().Where(face=>((Surface)face.GetSurface()).IsPlane());
   return faces.OrderBy(face=>((double[])face.GetBox())[2]*(upper?-1:1)).First();
  };
  Func<Component2,Face2> roundFace=occurrence=>((object[])CoiloverSheetBody(occurrence).GetFaces()).Cast<Face2>()
   .Single(face=>((Surface)face.GetSurface()).IsCylinder());
  Action<string,object> capturePick=(key,entity)=>{
   doc.ClearSelection2(true);
   var select=manager.CreateSelectData();
   Check(entity is Body2?((Body2)entity).Select2(false,select):((Entity)entity).Select4(false,select),"select surface "+key);
   picks[key]=capture.Invoke(null,new[]{(object)app,doc,owner,workspace,key});
   Check(Get(picks[key],"Body")!=null,"capture surface "+key);
  };
  capturePick("shaft_seat",endFace(shaft,false));
  doc.ClearSelection2(true);
  Check(((Entity)endFace(unassigned,false)).Select4(false,manager.CreateSelectData()),"select face on the unassigned occurrence of the same seat part");
  var rejected=false;
  try{capture.Invoke(null,new[]{(object)app,doc,owner,workspace,"shaft_seat"});}
  catch(TargetInvocationException error){rejected=error.InnerException is InvalidOperationException&&error.InnerException.Message.Contains("shock's CAD assignment");}
  Check(rejected,"reject the same planar face from a different unassigned occurrence");
  capturePick("housing_seat",endFace(housing,true));
  capturePick("axis",roundFace(housing));
  capturePick("housing_concentric",roundFace(housing));
  capturePick("separator_concentric",roundFace(separator));
  capturePick("separator_housing_seat",endFace(separator,false));
  capturePick("separator_shaft_seat",endFace(separator,true));
  capturePick("main_original",CoiloverSheetBody(main));
  capturePick("tender_original",((object[])CoiloverSheetBody(tender).GetFaces()).OfType<Face2>().First());
  var measured=geometry.GetMethod("MeasureOriginal",nativeCalls).Invoke(null,new[]{(object)app,doc,owner,workspace,"main_original"});
  CheckMeasuredSpring(measured,mean,wire,turns,"right","open surface spring",true);
  foreach(var stage in new[]{"Main","Tender"}){
   var spec=Get(procedure,stage);Set(spec,"MeanDiameterM",mean);Set(spec,"WireDiameterM",wire);Set(spec,"Turns",4d);
  }
  Call(project,"Save");
  project=projectType.GetMethod("Load").Invoke(null,new object[]{assemblyPath+".beamng-project.json"});
  owner=((IList)Get(project,"Components"))[0];workspace=Get(project,"JointWorkspace");
  picks=(IDictionary)Get(Get(Get(owner,"AppearanceCoilover"),"Procedure"),"Picks");
  doc.ClearSelection2(true);
  geometry.GetMethod("Show",nativeCalls).Invoke(null,new[]{(object)app,doc,owner,workspace,"shaft_seat"});
  var restoredFace=manager.GetSelectedObject6(1,-1) as Face2;
  Check(restoredFace!=null&&manager.GetSelectedObjectCount2(-1)==1&&
   app.IsSame(restoredFace,endFace(shaft,false))==(int)swObjectEquality.swObjectSame,
   "show the saved planar sheet face on the original assembly occurrence after loading the project");

  Func<string,string> bodyId=key=>{
   var picked=Create(code,"Preparation.FrameAssignment");Set(picked,"Configuration",Get(owner,"Configuration"));
   Set(picked,"Selections",One(Get(picks[key],"Body")));
   return ((IList)Call(selector,"BodyIds",picked)).Cast<string>().Single();
  };
  var package=geometry.GetMethod("Package",nativeCalls).Invoke(null,new[]{(object)app,doc,owner,workspace});
  var pieces=((IList)Get(package,"Item2")).Cast<object>().ToArray();
  var retained=pieces.SelectMany(piece=>((IList)Get(piece,"BodyIds")).Cast<string>()).ToArray();
  var expected=new[]{bodyId("shaft_seat"),bodyId("housing_seat"),bodyId("separator_concentric")};
  Check(expected.Length==retained.Length&&new HashSet<string>(expected).SetEquals(retained)&&
   !retained.Contains(bodyId("main_original"))&&!retained.Contains(bodyId("tender_original")),
   "fit excludes both selected surface springs and retains the housing, shaft and separator");
  Check(((IList)Get(pieces.Single(piece=>Equals(Get(piece,"Kind"),"separator")),"BodyIds")).Cast<string>().Single()==expected[2],
   "fit groups the sheet separator by its own occurrence body identity");
  var appearanceAssignment=code.GetType("BeamNG.Cad.Preparation.CoiloverAppearance").GetMethod("Assignment");
  foreach(var piece in pieces){
   var path=Path.Combine(folder,"surface-"+Get(piece,"Kind"));
   var export=Wait(Call(selector,"ExportAsync",appearanceAssignment.Invoke(null,new[]{piece}),path,System.Threading.CancellationToken.None,false));
   var meshes=((IList)Get(export,"Meshes")).Cast<object>().ToArray();
   Check(meshes.Length==((IList)Get(piece,"BodyIds")).Count&&meshes.All(mesh=>Equals(Get(mesh,"BodyKind"),"surface")&&
    File.Exists(Path.Combine(path,(string)Get(mesh,"File")))),"export retained "+Get(piece,"Kind")+" as appearance meshes");
  }
  File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS scoped sheet-body coilover capture, measurement and appearance packaging");
 }
 public static void Run(object application,string dll,string folder,string kind){
  var missingAsset=kind=="appearance_missing";var sourceOnly=kind=="appearance_source"||missingAsset;
  var axisCase=kind=="coilover_axis";if(sourceOnly||axisCase)kind="coilover";
  var app=(ISldWorks)application;app.CommandInProgress=true;var code=Assembly.LoadFrom(dll);System.Threading.SynchronizationContext.SetSynchronizationContext(new CadContext());
  if(kind=="coilover_measurement"){CoiloverMeasurement(code,app,folder);app.CommandInProgress=false;return;}
  if(kind=="coilover_sheet"){CoiloverSheet(code,app,folder);app.CommandInProgress=false;return;}
  if(kind=="moving_ui"||kind=="appearance_read"||kind=="appearance_recopy"||kind=="appearance_refresh"){MovingUi(code,app,folder,kind!="moving_ui",kind=="appearance_recopy"||kind=="appearance_refresh",kind=="appearance_refresh");app.CommandInProgress=false;return;}
  var doc=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
  var path=Path.Combine(folder,"NativeJoints.SLDASM");Save(doc,path);var instances=new List<Component2>();int error=0;
  for(int i=0;i<(sourceOnly?1:kind=="coilover"?6:2);i++){
   var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
   var shape=new Dictionary<string,object>{{"kind","box"},{"center",new[]{0.0,0.0,0.0}},{"size",new[]{.2,.1,.08}}};
   if(kind!="point"&&kind!="members"&&kind!="coilover")shape=new Dictionary<string,object>{{"kind","cylinder"},{"a",new[]{0.0,0.0,0.0}},{"b",new[]{0.0,0.0,.2}},{"radius",.03}};
   if(axisCase&&i==1)shape=new Dictionary<string,object>{{"kind","cylinder"},{"a",new[]{0.0,0.0,0.0}},{"b",new[]{0.0,0.0,.2}},{"radius",.03}};
   if(kind=="rack_points")shape=new Dictionary<string,object>{{"kind",i==0?"tube":"cylinder"},{"a",new[]{-.12,0d,0d}},{"b",new[]{.12,0d,0d}},{"radius",i==0?.04:.025},{"wall",.009}};
   var transform=(double[])typeof(SyntheticNativeCad).GetMethod("MakeShape",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{app,part,shape,true});
   if(kind=="rack_points"){
    var db=((IEnumerable)app.GetMaterialDatabases()).Cast<string>().Single(p=>Path.GetFileName(p).Equals("solidworks materials.sldmat",StringComparison.OrdinalIgnoreCase));
    ((PartDoc)part).SetMaterialPropertyName2("",db,"Plain Carbon Steel");
   }
   if(kind=="coilover"){
    var db=((IEnumerable)app.GetMaterialDatabases()).Cast<string>().Single(p=>Path.GetFileName(p).Equals("solidworks materials.sldmat",StringComparison.OrdinalIgnoreCase));
    ((PartDoc)part).SetMaterialPropertyName2("",db,"Plain Carbon Steel");
    var colourFile=Path.Combine(folder,"colour"+i+".p2m");
    var colourValues=new[]{(i+1)/7.0,.1,.9-i*.1}.Select(x=>Math.Round(x*255)/255).ToArray();
    var colourTemplate=File.ReadAllText(Path.Combine(app.GetExecutablePath(),@"data\graphics\materials\color.p2m"));
    File.WriteAllText(colourFile,System.Text.RegularExpressions.Regex.Replace(colourTemplate,"(?m)^\"col1\".*$","\"col1\" "+string.Join(" ",colourValues.Select(x=>x.ToString("R",System.Globalization.CultureInfo.InvariantCulture)))));
    var finish=part.Extension.CreateRenderMaterial(colourFile);
    finish.PrimaryColor=(int)Math.Round((i+1)/7.0*255)|((int)Math.Round(.1*255)<<8)|((int)Math.Round((.9-i*.1)*255)<<16);
    foreach(Body2 body in (object[])((PartDoc)part).GetBodies2(0,false))foreach(Face2 face in (object[])body.GetFaces())Check(finish.AddEntity(face),"paint source face");
    int finish1=0,finish2=0;Check(part.Extension.AddDisplayStateSpecificRenderMaterial(finish,(int)swDisplayStateOpts_e.swSpecifyDisplayState,part.ConfigurationManager.ActiveConfiguration.GetDisplayStates(),out finish1,out finish2),"save source native appearance");
    part.Extension.UpdateRenderMaterialsInSceneGraph(true);part.SetSaveFlag();
   }
   var partPath=Path.Combine(folder,"member"+i+".SLDPRT");Save(part,partPath);app.ActivateDoc3(doc.GetTitle(),false,0,ref error);
   if(sourceOnly){
    app.CloseDoc(part.GetTitle());int sourceWarning=0;part=(ModelDoc2)app.OpenDoc6(partPath,1,1,"",ref error,ref sourceWarning);Check(part!=null,"reopen source appearance fixture");
    var appearances=part.Extension.GetRenderMaterials2((int)swDisplayStateOpts_e.swThisDisplayState,null) as object[]??new object[0];
    foreach(RenderMaterial appearance in appearances)Console.WriteLine("SOURCE_APPEARANCE "+appearance.PrimaryColor+" "+appearance.FileName+" entities="+(appearance.GetEntities() as object[]??new object[0]).Length);
    Check(appearances.Cast<RenderMaterial>().Any(a=>a.PrimaryColor==15079972),"source native face colour persists through save/reopen");
    if(missingAsset){
     var painted=appearances.Cast<RenderMaterial>().Single(a=>a.PrimaryColor==15079972);
     var captured=Create(code,"Preparation.NativeAppearance",painted);
     var ownedPaint=Path.GetFullPath(Path.Combine(folder,"colour0.p2m"));
     Check(string.Equals(Path.GetFullPath(painted.FileName),ownedPaint,StringComparison.OrdinalIgnoreCase)&&File.Exists(ownedPaint),"missing-asset fixture owns its external file");
     File.Delete(ownedPaint); // Delete only the fixture path, never a path supplied by the host.
     Check(!File.Exists(painted.FileName),"external paint asset removed");
     part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
     typeof(SyntheticNativeCad).GetMethod("MakeShape",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{app,part,shape,true});
     partPath=Path.Combine(folder,"reconstructed.SLDPRT");Save(part,partPath);
     var faces=((object[])((Body2)((object[])((PartDoc)part).GetBodies2(0,false))[0]).GetFaces()).Cast<Face2>().ToArray();
     Call(captured,"Apply",part,faces,folder,new List<string>(),app);Save(part,partPath);
     app.CloseDoc(part.GetTitle());part=(ModelDoc2)app.OpenDoc6(partPath,1,1,"",ref error,ref sourceWarning);Check(part!=null,"reopen reconstructed appearance");
     var restored=(part.Extension.GetRenderMaterials2(1,null) as object[]??new object[0]).Cast<RenderMaterial>().Where(a=>File.Exists(a.FileName)&&(a.GetEntities() as object[]??new object[0]).Any(e=>e is Face2)).ToArray();
     Check(restored.Length>0&&restored.All(a=>a.PrimaryColor==15079972),"missing appearance asset preserves captured colour through reopen; actual="+string.Join(",",restored.Select(a=>a.PrimaryColor)));
     File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS missing-asset native appearance reconstruction");return;
    }
    File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS native source appearance round trip");return;
   }
   var instance=((AssemblyDoc)doc).AddComponent5(partPath,0,"",false,"",0,0,0);Check(instance!=null,"insert member "+i);instances.Add(instance);
   if(kind=="members"&&i==1){var placement=(double[])instance.Transform2.ArrayData;placement[9]+=.3;instance.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(placement);}
   doc.ClearSelection2(true);instance.Select4(false,null,false);
   if(kind=="rack_points"){
    ((AssemblyDoc)doc).UnfixComponent();
    instance.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(transform);
    doc.ClearSelection2(true);instance.Select4(false,null,false);
   }
   if(i==0||kind=="rack_points")((AssemblyDoc)doc).FixComponent();else ((AssemblyDoc)doc).UnfixComponent();
  }
  Save(doc,path);var project=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Open").Invoke(null,new object[]{path});
  var selection=Create(code,"Preparation.FrameSelection",app,doc,true);var groups=(IList)Get(project,"Components");
  foreach(var instance in instances){
   doc.ClearSelection2(true);instance.Select4(false,null,false);var assignment=Call(selection,"Capture");var group=Create(code,"Preparation.ComponentDefinition");
   Set(group,"Id","owner"+groups.Count);Set(group,"Name",instance.Name2);Set(group,"Configuration",Get(assignment,"Configuration"));Set(group,"Selections",Get(assignment,"Selections"));Set(group,"BodyIds",Call(selection,"BodyIds",assignment));groups.Add(group);
  }
  if(kind=="members"){Call(project,"Save");Members(code,app,doc,project,folder);app.CommandInProgress=false;return;}
  if(kind=="rack_points"){RackPoints(code,app,doc,project,instances,folder);app.CommandInProgress=false;return;}
  if(kind=="coilover"){
   for(int i=0;i<instances.Count;i++){
    object info;var body=(Body2)((object[])instances[i].GetBodies3(0,out info))[0];var reader=Create(code,"Preparation.SolidWorksAppearances",app,instances[i],body);
    var expected=new[]{(i+1)/7.0,.1,.9-i*.1}.Select(x=>Math.Round(x*255)/255).ToArray();
    var actual=(double[])Get(Call(reader,"Read",((object[])body.GetFaces())[0]),"BaseColor");
    Check(actual.Take(3).Zip(expected,(a,b)=>Math.Abs(a-b)).Max()<1e-6,"source colour "+i+" actual="+string.Join(",",actual)+" expected="+string.Join(",",expected));
   }
   var owner=groups[0];var appearance=Create(code,"Preparation.CoiloverAppearance");var pieces=(IList)Get(appearance,"Pieces");
   var selections=(IList)Get(owner,"Selections");var ids=(IList)Get(owner,"BodyIds");
   for(int i=0;i<3;i++){
    var group=groups[i];var piece=Create(code,"Preparation.CoiloverMeshAssignment");Set(piece,"Kind",new[]{"housing","shaft","spring"}[i]);
    Set(piece,"Selections",Get(group,"Selections"));Set(piece,"BodyIds",Get(group,"BodyIds"));Set(piece,"Configuration",Get(group,"Configuration"));Set(piece,"SourceDocument",path);pieces.Add(piece);
   }
   // Clone lists before union, so each saved piece retains its own body partition.
   var allSelections=(IList)Activator.CreateInstance(selections.GetType());var allIds=(IList)Activator.CreateInstance(ids.GetType());
   foreach(var group in groups){foreach(var item in (IList)Get(group,"Selections"))allSelections.Add(item);foreach(var item in (IList)Get(group,"BodyIds"))allIds.Add(item);}
   var spring=pieces[2];var springSelections=(IList)Activator.CreateInstance(selections.GetType());var springIds=(IList)Activator.CreateInstance(ids.GetType());
   for(int i=2;i<groups.Count;i++){foreach(var item in (IList)Get(groups[i],"Selections"))springSelections.Add(item);foreach(var item in (IList)Get(groups[i],"BodyIds"))springIds.Add(item);}
   Set(spring,"Selections",springSelections);Set(spring,"BodyIds",springIds);
   Set(owner,"Selections",allSelections);Set(owner,"BodyIds",allIds);Set(owner,"AppearanceCoilover",appearance);
   Set(owner,"MvpRole","fl_spring_damper");groups.Clear();groups.Add(owner);Call(project,"Save");
   var coiloverPreferences=Create(code,"UI.ExporterSettings",Path.Combine(folder,"coilover-ui-settings.xml"));
   using(var workflow=(Form)Create(code,"UI.ComponentWorkflow",app,doc,coiloverPreferences)){
    const BindingFlags workflowMembers=BindingFlags.Instance|BindingFlags.NonPublic;
    var workflowType=workflow.GetType();
    workflow.Show();Application.DoEvents();
    var active=workflowType.GetProperty("CurrentProject",workflowMembers).GetValue(workflow,null);
    var activeOwner=((IList)Get(active,"Components"))[0];
    Await(workflowType.GetMethods(workflowMembers).Single(m=>m.Name=="EditMovingMembers"&&m.GetParameters().Length==1)
     .Invoke(workflow,new[]{activeOwner}));
    var dialog=workflow.OwnedForms.Single();
    Application.DoEvents();
    var tabs=(TabControl)dialog.Controls.Find("MovingMembersTabs",true).Single();
    var physical=(TabPage)dialog.Controls.Find("PhysicalMovingPieces",true).Single();
    var visuals=(TabPage)dialog.Controls.Find("CoiloverAppearance",true).Single();
    Check(tabs.SelectedTab==physical&&physical.Controls.Find("MovingBodyRows",true).Single().Visible,
     "the moving-pieces dialog opens on the physical body classifications");
    tabs.SelectedTab=visuals;Application.DoEvents();
    Check(new[]{"CoiloverPieces","CoiloverHousingMount","AssignCoiloverAppearancePiece","ShowCoiloverAppearancePiece","ClearCoiloverAppearancePiece"}
     .All(name=>visuals.Controls.Find(name,true).Length==0),"the appearance tab excludes separate shock body assignments");
    var generate=(CheckBox)visuals.Controls.Find("GenerateCoiloverSprings",true).Single();
    var references=visuals.Controls.Find("CoiloverGeometryReference",true).Single();
    Check(generate.Visible&&!generate.Checked&&!references.Visible,"appearance setup leaves modelled springs as the default");
    var projectType=project.GetType();
    Func<object> loadSaved=()=>projectType.GetMethod("Load").Invoke(null,new object[]{path+".beamng-project.json"});
    generate.Checked=true;Application.DoEvents();
    Check(generate.Checked&&references.Visible&&visuals.Controls.Find("MainMeanDiameter",true).Single().Visible,
     "enabling generated geometry shows only spring inputs and reference picks");
    generate.Checked=false;Application.DoEvents();
    project=loadSaved();
    var savedAppearance=Get(((IList)Get(project,"Components"))[0],"AppearanceCoilover");
    Check(!references.Visible&&!((bool)Get(Get(savedAppearance,"Procedure"),"Enabled"))&&
     ((IList)Get(savedAppearance,"Pieces")).Count==3&&
     ((IList)Get(Get(project,"JointWorkspace"),"Members")).Count==0,
     "switching spring geometry off retains prior modelled appearances and moving classifications");
    dialog.Close();
   }
   var builder=Create(code,"Preparation.AssociationAssembly",app,doc);var result=Wait(Call(builder,"Create",project,Path.Combine(folder,"companion"),null,System.Threading.CancellationToken.None));
   var copied=Get(result,"Project");var copiedOwners=(IList)Get(copied,"Components");var members=(IList)Get(Get(copied,"JointWorkspace"),"Members");
   Check(copiedOwners.Count==1&&members.Count==3,"automatic coilover split keeps one logical owner and three members");
   Check(members.Cast<object>().Select(m=>(string)Get(m,"Part")).Distinct().Count()==3,"automatic moving members have separate native parts");
   var revised=(ModelDoc2)Get(result,"Document");var revisedPath=revised.GetPathName();Save(revised,revisedPath);
   foreach(var member in members){int state;var resolved=revised.Extension.GetObjectByPersistReference3(Convert.FromBase64String((string)Get(member,"ComponentReference")),out state);Check(resolved!=null&&state==0,"automatic member reference resolves: "+Get(member,"Kind"));}
   foreach(var member in members){
    int state;var instance=(Component2)revised.Extension.GetObjectByPersistReference3(Convert.FromBase64String((string)Get(member,"ComponentReference")),out state);object info;
    var bodyIndex=0;var start=(string)Get(member,"Kind")=="housing"?0:(string)Get(member,"Kind")=="shaft"?1:2;
    foreach(var body in ((object[])instance.GetBodies3(0,out info)).Cast<Body2>().OrderBy(b=>b.Name)){
     var reader=Create(code,"Preparation.SolidWorksAppearances",app,instance,body);var expected=new[]{(start+bodyIndex+1)/7.0,.1,.9-(start+bodyIndex)*.1}.Select(x=>Math.Round(x*255)/255).ToArray();
     foreach(Face2 face in (object[])body.GetFaces()){var appearanceValue=Call(reader,"Read",face);var color=(double[])Get(appearanceValue,"BaseColor");Check(color.Take(3).Zip(expected,(a,b)=>Math.Abs(a-b)).Max()<1e-6,"split member preserves body face appearance: "+Get(member,"Kind")+" / "+body.Name+" actual="+string.Join(",",color)+" expected="+string.Join(",",expected));}
     bodyIndex++;
    }
   }
   var fittedOwner=copiedOwners[0];var fittedAppearance=Get(fittedOwner,"AppearanceCoilover");
   var procedure=Create(code,"Preparation.CoiloverProcedure");Set(procedure,"Enabled",true);Set(fittedAppearance,"Procedure",procedure);
   ((IList)Get(fittedAppearance,"Pieces")).Clear();
   var pickedBodies=members.Cast<object>().ToDictionary(m=>(string)Get(m,"Kind"),m=>{
    int state;object info;var instance=(Component2)revised.Extension.GetObjectByPersistReference3(
     Convert.FromBase64String((string)Get(m,"ComponentReference")),out state);
    return (Body2)((object[])instance.GetBodies3(0,out info))[0];
   });
   members.Clear();
   var geometryType=code.GetType("BeamNG.Cad.Preparation.CoiloverSeatGeometry");
   var capture=geometryType.GetMethod("Capture",BindingFlags.Static|BindingFlags.NonPublic);
   var workspace=Get(copied,"JointWorkspace");
   var picks=(IDictionary)Get(procedure,"Picks");
   foreach(var role in new[]{"housing","shaft","spring"}){
    var body=pickedBodies[role];
    revised.ClearSelection2(true);
    var data=((SelectionMgr)revised.SelectionManager).CreateSelectData();
    var key=role=="spring"?"main_original":role+"_seat";
    bool selected=role=="spring"?body.Select2(false,data):
     ((Entity)((object[])body.GetFaces()).Cast<Face2>().First(f=>((Surface)f.GetSurface()).IsPlane())).Select4(false,data);
    Check(selected,"select "+key+" on the native shock body");
    picks[key]=capture.Invoke(null,new[]{(object)app,revised,fittedOwner,workspace,key});
    Check(Get(picks[key],"Body")!=null,"capture "+key+" from the shock group alone");
   }
   if(axisCase){
    var shaftFaces=((object[])pickedBodies["shaft"].GetFaces()).Cast<Face2>().ToArray();
    var axisManager=(SelectionMgr)revised.SelectionManager;
    var axisData=axisManager.CreateSelectData();
    revised.ClearSelection2(true);
    Check(((Entity)shaftFaces.Single(f=>((Surface)f.GetSurface()).IsCylinder())).Select4(false,axisData),
     "select the native shaft cylinder for the shock axis");
    var axisPick=capture.Invoke(null,new[]{(object)app,revised,fittedOwner,workspace,"axis"});
    Check(Equals(Get(Get(axisPick,"Selection"),"Kind"),"face")&&Get(axisPick,"Body")!=null,
     "capture the cylindrical face as a durable shock-axis pick");
    picks["axis"]=axisPick;
    var geometryReader=Create(code,"Preparation.CoiloverSeatGeometry",app,revised,fittedOwner,workspace);
    var readGeometry=geometryType.GetMethod("Geometry",BindingFlags.Instance|BindingFlags.NonPublic);
    var axisDirection=(double[])Get(readGeometry.Invoke(geometryReader,new[]{axisPick}),"Item2");
    var capNormal=(double[])Get(readGeometry.Invoke(geometryReader,new[]{picks["shaft_seat"]}),"Item2");
    Check(Math.Abs(axisDirection.Zip(capNormal,(a,b)=>a*b).Sum())>1-1e-9,
     "the cylinder centerline aligns with the shaft end normal in vehicle coordinates");
    revised.ClearSelection2(true);
    geometryType.GetMethod("Show",BindingFlags.Static|BindingFlags.NonPublic)
     .Invoke(null,new[]{(object)app,revised,fittedOwner,workspace,"axis"});
    Check(axisManager.GetSelectedObject6(1,-1) is Face2,"show resolves and selects the saved cylindrical face");
    revised.ClearSelection2(true);
    Check(((Entity)shaftFaces.First(f=>((Surface)f.GetSurface()).IsPlane())).Select4(false,axisData),
     "select a planar face for the shock-axis rejection check");
    var rejectedPlanar=false;
    try{capture.Invoke(null,new[]{(object)app,revised,fittedOwner,workspace,"axis"});}
    catch(TargetInvocationException failure){
     rejectedPlanar=failure.InnerException is InvalidOperationException&&
      failure.InnerException.Message.IndexOf("cylind",StringComparison.OrdinalIgnoreCase)>=0;
    }
    Check(rejectedPlanar,"shock-axis capture rejects planar faces");
   }
   var springSpec=Get(procedure,"Main");Set(springSpec,"MeanDiameterM",.045);Set(springSpec,"WireDiameterM",.005);Set(springSpec,"Turns",3d);
   var package=geometryType.GetMethod("Package",BindingFlags.Static|BindingFlags.NonPublic)
    .Invoke(null,new[]{(object)app,revised,fittedOwner,workspace});
   var hardwarePieces=(IList)Get(package,"Item2");
   Check(hardwarePieces.Count==1&&Equals(Get(hardwarePieces[0],"Kind"),"body")&&
    ((IList)Get(hardwarePieces[0],"BodyIds")).Count==((IList)Get(fittedOwner,"BodyIds")).Count-1,
    "spring fit keeps all native hardware and excludes only the picked original spring");
   File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS automatic native coilover splitting, body appearances and spring fit without housing assignments");app.CommandInProgress=false;return;
  }
  doc.ClearSelection2(true);var manager=(SelectionMgr)doc.SelectionManager;var selectData=manager.CreateSelectData();selectData.Mark=1;
  for(int i=0;i<2;i++){
   object info;var bodies=(object[])instances[i].GetBodies3(0,out info);var body=(Body2)bodies[0];
   var entity=kind=="point"?(Entity)((object[])body.GetVertices()).Cast<Vertex>().OrderBy(v=>string.Join(",",(double[])v.GetPoint())).First():
    (Entity)((object[])body.GetFaces()).Cast<Face2>().Single(f=>((Surface)f.GetSurface()).IsCylinder());
   Check(entity.Select4(i>0,selectData),"select native mate geometry "+i);
  }
  int mateError=0;var mate=((AssemblyDoc)doc).AddMate5((int)(kind=="point"?swMateType_e.swMateCOINCIDENT:swMateType_e.swMateCONCENTRIC),0,false,0,0,0,0,0,0,0,0,false,kind=="rack",0,out mateError);
  Check(mate!=null&&mateError==(int)swAddMateError_e.swAddMateError_NoError,"create native "+kind+" mate; status="+mateError);
  if(kind=="hinge"){
   doc.ClearSelection2(true);
   for(int i=0;i<2;i++){object info;var body=(Body2)((object[])instances[i].GetBodies3(0,out info))[0];var face=((object[])body.GetFaces()).Cast<Face2>().Where(f=>((Surface)f.GetSurface()).IsPlane()).OrderBy(f=>((double[])f.GetBox())[2]).First();Check(((Entity)face).Select4(i>0,selectData),"select axial stop "+i);}
   mate=((AssemblyDoc)doc).AddMate5((int)swMateType_e.swMateCOINCIDENT,0,false,0,0,0,0,0,0,0,0,false,false,0,out mateError);Check(mate!=null&&mateError==1,"create hinge axial stop");
  }
  doc.EditRebuild3();Save(doc,path);Call(project,"Save");
  var first=(IList)Scan(code,app,doc,project,Path.Combine(folder,"snapshot.json"));Check(first.Count==(kind=="hinge"?2:1),"native mate count captured");
  Check(Get(first[0],"Issue")==null&&((IList)Get(first[0],"Entities")).Count==2,"both mate entities resolve to owned CAD geometry");
  var firstId=(string)Get(first[0],"Id");
  doc.ClearSelection2(true);doc.ShowNamedView2("*Isometric",7);doc.ViewZoomtofit2();doc.GraphicsRedraw2();Application.DoEvents();
  var bmp=Path.Combine(folder,"native-joints.bmp");if(doc.SaveBMP(bmp,0,0)){using(var image=new System.Drawing.Bitmap(bmp))image.Save(Path.Combine(folder,"native-joints.png"));File.Delete(bmp);}
  app.CloseDoc(doc.GetTitle());int warning=0;doc=(ModelDoc2)app.OpenDoc6(path,2,1,"",ref error,ref warning);Check(doc!=null,"native assembly reopens");app.ActivateDoc3(doc.GetTitle(),false,0,ref error);
  project=code.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path+".beamng-project.json"});
  var second=(IList)Scan(code,app,doc,project,Path.Combine(folder,"reopened.json"));Check(second.Count==first.Count&&(string)Get(second[0],"Id")==firstId&&Get(second[0],"Issue")==null,"mate identity and ownership survive close/reopen");
  var preferences=Create(code,"UI.ExporterSettings",Path.Combine(folder,"ui-settings.xml"));
  using(var form=(Form)Create(code,"UI.ComponentWorkflow",app,doc,preferences)){
   form.Show();Application.DoEvents();var tabs=(TabControl)form.Controls.Find("WorkflowPages",true).Single();
   var page=tabs.TabPages.Cast<TabPage>().Single(p=>p.Text=="Joints & mounts");tabs.SelectedTab=page;Application.DoEvents();
   Check(!tabs.TabPages.Cast<TabPage>().Any(p=>p.Text=="Mounting points"||p.Text=="Connections"||p.Text=="Reference skeleton"),"native workflow has one unified top-level joints page");
   Check(page.Controls.Find("JointRequests",true).Single().ClientSize.Width>100,"native workflow joint request list is visible");
   using(var bitmap=new System.Drawing.Bitmap(form.Width,form.Height)){form.DrawToBitmap(bitmap,new System.Drawing.Rectangle(0,0,bitmap.Width,bitmap.Height));bitmap.Save(Path.Combine(folder,"native-workflow.png"));}
  }
  File.WriteAllText(Path.Combine(folder,"result.txt"),"PASS native "+kind+" mate extraction and persisted ownership");app.CommandInProgress=false;
 }
}
'@
Add-Type -ReferencedAssemblies $refs -TypeDefinition $source
$existing=@(Get-Process SLDWORKS -ErrorAction SilentlyContinue | ForEach-Object Id)
$ownedPid=$null
try {
 $process=Start-OwnedSolidWorks -Executable $SolidWorksExecutable
 $ownedPid=$process.Id
 if($existing -contains $ownedPid){throw 'Refusing existing user process'}
 $until=(Get-Date).AddSeconds(120)
 do {$app=[SyntheticNativeCad]::Find($ownedPid);if(-not $app){Start-Sleep -Milliseconds 500}}while(-not $app -and (Get-Date) -lt $until)
 if(-not $app){throw 'Owned SolidWorks did not register'}
 Write-Output "OWNED_CAD_PROCESS=$ownedPid"
 [SyntheticNativeCad]::GuardOwnedPrompt($ownedPid)
 [NativeJointsTest]::Run($app,(Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination,$Kind)
} catch {
 [IO.File]::WriteAllText((Join-Path $Destination 'failure.txt'),($_ | Out-String))
 Write-Warning ('Native fixture failed: '+$_.Exception.Message)
 throw
} finally {
 if($ownedPid -and $existing -notcontains $ownedPid){
  try{if($app){[SyntheticNativeCad]::Finish($app)}}catch{Write-Warning ('Owned cleanup: '+$_.Exception.Message)}
  $remaining=Get-Process -Id $ownedPid -ErrorAction SilentlyContinue
  if($remaining -and -not $remaining.WaitForExit(10000)){Stop-Process -Id $ownedPid -ErrorAction SilentlyContinue}
 }
}
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
