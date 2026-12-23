param([int]$SolidWorksProcessId,[string]$ProjectPath,[string]$OutputDirectory,[string]$Destination,[ValidateRange(1,2147483647)][int]$EngineBodies,[string]$WorkingReceipt)
$ErrorActionPreference='Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $OutputDirectory -ExistingProcessId $SolidWorksProcessId
try {
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Use -STA'}
if($WorkingReceipt -and -not $EngineBodies){throw 'Specify EngineBodies when verifying a saved working receipt'}
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
if(Test-Path -LiteralPath $Destination){throw 'Choose a new owned evidence folder'}
[void][IO.Directory]::CreateDirectory($Destination)
$helper=Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Test-CurrentAssignmentInspection.ps1') -Raw
$code=[regex]::Match($helper,"(?s)-TypeDefinition @'\r?\n(.*?)\r?\n'@").Groups[1].Value
$code+="`r`n"+@'
public static class CurrentCompanionAppearanceTest {
 sealed class Context : System.Threading.SynchronizationContext {
  readonly System.Collections.Concurrent.ConcurrentQueue<Action> queue=new System.Collections.Concurrent.ConcurrentQueue<Action>();
  public override void Post(System.Threading.SendOrPostCallback callback,object state){queue.Enqueue(()=>callback(state));}
  public void Drain(){Action call;while(queue.TryDequeue(out call)){System.Threading.SynchronizationContext.SetSynchronizationContext(this);call();}}
 }
 static object Get(object o,string name){return o.GetType().GetField(name).GetValue(o);}
 static void Put(object o,string name,object value){o.GetType().GetField(name).SetValue(o,value);}
 static object New(Assembly code,string name,params object[] args){return Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation."+name),BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance,null,args,null);}
 static object Call(object o,string name,params object[] args){return o.GetType().GetMethod(name).Invoke(o,args);}
 static object Assignment(Assembly code,object group){return code.GetType("BeamNG.Cad.Preparation.AssignmentInspection").GetMethod("Capture").Invoke(null,new object[]{group,false});}
 static Tuple<Component2,Body2>[] Bodies(object selector,object assignment){return ((IEnumerable)Call(selector,"SnapshotBodies",assignment)).Cast<Tuple<Component2,Body2>>().ToArray();}
 static string Hash(string path){
  using(var stream=new FileStream(path,FileMode.Open,FileAccess.Read,FileShare.ReadWrite|FileShare.Delete))
  using(var sha=System.Security.Cryptography.SHA256.Create())return Convert.ToBase64String(sha.ComputeHash(stream));
 }
 static void Check(bool value,string message){if(!value)throw new Exception(message);Console.WriteLine("PASS "+message);}
 static string Reference(ModelDoc2 doc,object entity){return Convert.ToBase64String((byte[])doc.Extension.GetPersistReference3(entity));}
 static bool Near(double a,double b){return Math.Abs(a-b)<=1e-9+1e-7*Math.Max(Math.Abs(a),Math.Abs(b));}
 static double[] Properties(Tuple<Component2,Body2> pair){
  var body=(Body2)pair.Item2.Copy2(false);
  try {
   var transform=pair.Item1.Transform2;
   if(transform!=null&&!body.ApplyTransform(transform))throw new Exception("Cannot measure placed body "+pair.Item2.Name);
   return ((double[])body.GetMassProperties(1)).Take(5).ToArray();
  } finally {Marshal.ReleaseComObject(body);}
 }
 sealed class BodySample {
  public string Key,Material,DatabaseHash,TextureHash;
  public double[] Placement,Color;
  public double Area;
  public int? Mapping;
  public double[] MappingSize;
 }
 static BodySample Measure(Assembly code,ISldWorks app,ModelDoc2 doc,Tuple<Component2,Body2> pair,object materials,object scene,double? faceArea){
  var material=Call(materials,"Read",pair.Item1,pair.Item2,"");
  var sample=new BodySample {
   Key=Reference(doc,pair.Item1)+"|"+Reference(doc,pair.Item2),Placement=Properties(pair),
   Material=(string)Get(material,"Name"),DatabaseHash=(string)Get(material,"DatabaseHash")
  };
  var faces=((object[])pair.Item2.GetFaces()).Cast<Face2>().Select(f=>Tuple.Create(f,f.GetArea())).ToArray();
  var target=faceArea.HasValue?faces.SingleOrDefault(f=>Near(f.Item2,faceArea.Value)):
   faces.OrderByDescending(f=>f.Item2).FirstOrDefault(f=>faces.Count(other=>Near(f.Item2,other.Item2))==1);
  if(target==null){if(faceArea.HasValue)throw new Exception("Cannot locate the sampled face on "+pair.Item2.Name);return sample;}
  var reader=New(code,"SolidWorksAppearances",app,pair.Item1,pair.Item2,scene);
  var appearance=Call(reader,"Read",target.Item1);var texture=(string)Get(appearance,"TextureFile");
  sample.Area=target.Item2;sample.Color=(double[])Get(appearance,"BaseColor");
  sample.TextureHash=string.IsNullOrEmpty(texture)?null:Hash(texture);
  var finish=(RenderMaterial)Call(reader,"ReadNative",target.Item1);
  if(finish!=null){sample.Mapping=finish.MappingType;sample.MappingSize=new[]{finish.Width,finish.Height};}
  return sample;
 }
 static void CheckEngine(Assembly code,ISldWorks app,ModelDoc2 output,Tuple<Component2,Body2>[] bodies,List<BodySample> samples,string receiptPath){
  var receipt=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink").GetMethod("Read").Invoke(null,new object[]{receiptPath});
  var group=((IEnumerable)Get(receipt,"Groups")).Cast<object>().Single();
  var sources=(List<string>)Get(group,"SourceBodies");var copied=(List<string>)Get(group,"CopiedBodies");
  var byName=bodies.ToDictionary(pair=>pair.Item2.Name);
  var materials=New(code,"SolidWorksMaterials",app);var scene=New(code,"SolidWorksAppearances+Scene",output);
  var sampledFaces=0;var nativeFinishes=0;
  foreach(var sample in samples){
   var bodyName=copied[sources.IndexOf(sample.Key)];
   var actual=Measure(code,app,output,byName[bodyName],materials,scene,sample.Color==null?(double?)null:sample.Area);
   if(!actual.Placement.Zip(sample.Placement,Near).All(same=>same))throw new Exception("Placed geometry changed on sampled body "+bodyName);
   if(actual.Material!=sample.Material||actual.DatabaseHash!=sample.DatabaseHash)throw new Exception("Physical material changed on sampled body "+bodyName);
   if(sample.Color==null)continue;
   sampledFaces++;
   if(!actual.Color.Zip(sample.Color,Near).All(same=>same)||actual.TextureHash!=sample.TextureHash||actual.Mapping!=sample.Mapping||
      (sample.Mapping.HasValue&&!actual.MappingSize.Zip(sample.MappingSize,Near).All(same=>same)))
    throw new Exception("Face finish or mapping changed on sampled body "+bodyName);
   if(sample.Mapping.HasValue)nativeFinishes++;
  }
  Check(true,samples.Count+" sampled Engine bodies retain placement and physical material after reopen");
  Check(sampledFaces>0&&nativeFinishes>0,sampledFaces+" sampled Engine faces retain color, including "+nativeFinishes+" native finishes and mapping sizes");
  var checkpoints=File.ReadAllLines(Path.Combine(Path.GetDirectoryName(receiptPath),"companion-progress.log"));
  Check(checkpoints.Count(line=>line.EndsWith(" Engine | Refreshing graphics",StringComparison.Ordinal))==1&&
        checkpoints.Count(line=>line.EndsWith(" Engine | Graphics refreshed",StringComparison.Ordinal))==1,"Engine updates the graphics scene once");
  var start=checkpoints.Single(line=>line.EndsWith(" Engine | Imported geometry saved",StringComparison.Ordinal));
  var end=checkpoints.Single(line=>line.EndsWith(" Engine | Appearances saved",StringComparison.Ordinal));
  Console.WriteLine("Engine appearance pass: "+(DateTimeOffset.Parse(end.Split(' ')[0])-DateTimeOffset.Parse(start.Split(' ')[0])).TotalSeconds.ToString("F1")+" seconds");
 }
 public static void Run(int pid,string dll,string projectPath,string folder,int engineBodies,string workingReceipt){
  var code=Assembly.LoadFrom(dll);var type=code.GetType("BeamNG.Cad.Preparation.VehicleProject");var sourceProject=type.GetMethod("Load").Invoke(null,new object[]{projectPath});
  var app=(ISldWorks)typeof(CurrentAssignmentInspectionTest).GetMethod("Find",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new object[]{pid});
  var original=app.ActiveDoc as ModelDoc2;var source=(ModelDoc2)app.GetOpenDocumentByName((string)Get(sourceProject,"SourceDocument"));
  if(source==null){int openError=0,openWarning=0;source=(ModelDoc2)app.OpenDoc6((string)Get(sourceProject,"SourceDocument"),2,3,"",ref openError,ref openWarning);if(source==null)throw new Exception("Could not open source read-only: "+openError);}
  var projectHash=Hash(projectPath);var cadHash=Hash(source.GetPathName());var dirty=source.GetSaveFlag();int error=0,warning=0;ModelDoc2 output=null;
  var previousContext=System.Threading.SynchronizationContext.Current;var context=new Context();System.Threading.SynchronizationContext.SetSynchronizationContext(context);
  var project=Call(sourceProject,"Fork",Path.Combine(folder,"sample-project.json"));var groups=(IList)Get(project,"Components");
  var names=engineBodies>0?new[]{"Engine"}:new[]{"Engine Mount","Frame","L Seat Panel","Nose Panel"};
  foreach(var group in groups.Cast<object>().Where(g=>!names.Contains((string)Get(g,"Name"))).ToArray())groups.Remove(group);
  if(engineBodies>0)Check(groups.Count==1,"saved project has one Engine group");
  ((IList)Get(project,"Anchors")).Clear();((IList)Get(project,"Connections")).Clear();Put(project,"TemplateDefinitionPath","");
  app.ActivateDoc3(source.GetTitle(),false,0,ref error);
  var expected=new Dictionary<string,Tuple<double[],string,int>>();
  var samples=new List<BodySample>();
  try {using(var preserved=(IDisposable)New(code,"SelectionSnapshot",source)){
   var selector=New(code,"FrameSelection",app,source,true);
   foreach(var group in groups){
    var name=(string)Get(group,"Name");var assignment=Assignment(code,group);var bodies=Bodies(selector,assignment);
    if(engineBodies>0){
     Check(bodies.Length==engineBodies,"source Engine resolves all "+engineBodies+" saved bodies");
     var scene=New(code,"SolidWorksAppearances+Scene",source);var materials=New(code,"SolidWorksMaterials",app);
     foreach(var index in Enumerable.Range(0,9).Select(i=>i*(bodies.Length-1)/8).Distinct())
      samples.Add(Measure(code,app,source,bodies[index],materials,scene,null));
     continue;
    }
    var pair=bodies[0];
    if(name!="Engine Mount"){
     var refs=(IList)Get(group,"Selections");refs.Clear();var reference=New(code,"SelectionReference");Put(reference,"Kind","body");Put(reference,"Name",pair.Item2.Name);
     Put(reference,"Reference",Convert.ToBase64String((byte[])source.Extension.GetPersistReference3(pair.Item2)));Put(reference,"ComponentReference",Convert.ToBase64String((byte[])source.Extension.GetPersistReference3(pair.Item1)));refs.Add(reference);
     Put(group,"BodyIds",Call(selector,"BodyIds",Assignment(code,group)));
    } else {Call(selector,"Show",assignment);Check(((SelectionMgr)source.SelectionManager).GetSelectedObjectCount2(-1)==7,"all seven real engine-mount bodies highlight");}
    var reader=New(code,"SolidWorksAppearances",app,pair.Item1,pair.Item2);var face=((object[])pair.Item2.GetFaces()).Cast<Face2>().First();var appearance=Call(reader,"Read",face);var texture=(string)Get(appearance,"TextureFile");
    expected[name]=Tuple.Create((double[])Get(appearance,"BaseColor"),string.IsNullOrEmpty(texture)?null:Hash(texture),name=="Engine Mount"?7:1);
   }
   Call(project,"Save");
   Console.WriteLine("Source resolution dirty state: before="+dirty+" after="+source.GetSaveFlag());
   dirty=source.GetSaveFlag();
   string outputPath;object copied;
   if(string.IsNullOrEmpty(workingReceipt)){
    var service=New(code,"AssociationAssembly",app,source);var task=(System.Threading.Tasks.Task)Call(service,"Create",project,Path.Combine(folder,"working"),new Action<int,string>((p,s)=>Console.WriteLine(p+"% "+s)),System.Threading.CancellationToken.None);
    while(!task.IsCompleted){context.Drain();System.Windows.Forms.Application.DoEvents();System.Threading.Thread.Sleep(15);}task.GetAwaiter().GetResult();
    var result=task.GetType().GetProperty("Result").GetValue(task,null);output=(ModelDoc2)Get(result,"Document");copied=Get(result,"Project");
    workingReceipt=(string)Get(result,"ReceiptPath");outputPath=output.GetPathName();
    Console.WriteLine("Closing the saved working assembly before reopening");
    app.ActivateDoc3(source.GetTitle(),false,0,ref error);app.CloseDoc(output.GetTitle());output=null;
   }else{
    var receipt=code.GetType("BeamNG.Cad.Preparation.CompanionAssemblyLink").GetMethod("Read").Invoke(null,new object[]{workingReceipt});
    Check(string.Equals((string)Get(receipt,"SourceDocument"),source.GetPathName(),StringComparison.OrdinalIgnoreCase),"saved companion matches the source assembly");
    outputPath=(string)Get(receipt,"Assembly");copied=type.GetMethod("Load").Invoke(null,new object[]{Get(receipt,"Project")});
   }
   Console.WriteLine("Opening the saved working assembly read-only");
   output=(ModelDoc2)app.OpenDoc6(outputPath,2,3,"",ref error,ref warning);
   Check(output!=null,"saved working assembly opened (SolidWorks status "+error+")");
   app.ActivateDoc3(output.GetTitle(),false,0,ref error);
   selector=New(code,"FrameSelection",app,output,true);
   foreach(var group in (IList)Get(copied,"Components")){
    var name=(string)Get(group,"Name");var bodies=Bodies(selector,Assignment(code,group));
    Check(bodies.Length==(engineBodies>0?engineBodies:expected[name].Item3),name+" body count survives copying and reopen ("+bodies.Length+")");
    if(engineBodies>0){CheckEngine(code,app,output,bodies,samples,workingReceipt);continue;}
    var pair=bodies[0];var reader=New(code,"SolidWorksAppearances",app,pair.Item1,pair.Item2);var face=((object[])pair.Item2.GetFaces()).Cast<Face2>().First();var actual=Call(reader,"Read",face);
    Check(((double[])Get(actual,"BaseColor")).Zip(expected[name].Item1,(a,b)=>Math.Abs(a-b)<1e-8).All(v=>v),name+" effective render colour matches source after reopen; actual="+string.Join(",",(double[])Get(actual,"BaseColor"))+" expected="+string.Join(",",expected[name].Item1));
    if(expected[name].Item2!=null){var texture=(string)Get(actual,"TextureFile");Check(!string.IsNullOrEmpty(texture)&&Hash(texture)==expected[name].Item2&&texture.StartsWith(folder,StringComparison.OrdinalIgnoreCase),name+" texture bytes are carried into the working folder");}
   }
   output.ClearSelection2(true);output.ShowNamedView2("*Isometric",7);output.ViewZoomtofit2();output.GraphicsRedraw2();System.Windows.Forms.Application.DoEvents();
   var bitmap=Path.Combine(folder,"working.bmp");if(output.SaveBMP(bitmap,0,0)){using(var image=new System.Drawing.Bitmap(bitmap))image.Save(Path.Combine(folder,"working.png"),System.Drawing.Imaging.ImageFormat.Png);File.Delete(bitmap);}
  }}finally {
   if(output!=null){app.ActivateDoc3(source.GetTitle(),false,0,ref error);app.CloseDoc(output.GetTitle());}
   if(original!=null)app.ActivateDoc3(original.GetTitle(),false,0,ref error);
   System.Threading.SynchronizationContext.SetSynchronizationContext(previousContext);
  }
  Check(projectHash==Hash(projectPath),"source project bytes preserved");
  Check(cadHash==Hash(source.GetPathName()),"source CAD file bytes preserved");
  Check(source.GetSaveFlag()==dirty,"copy preserves source dirty state after component resolution");
 }
}
'@
$refs=@('System.Core','System.Web.Extensions','System.Windows.Forms','System.Drawing',(Join-Path $OutputDirectory 'SolidWorks.Interop.sldworks.dll'),(Join-Path $OutputDirectory 'SolidWorks.Interop.swconst.dll'))
foreach($ref in $refs[4..5]){[void][Reflection.Assembly]::LoadFrom($ref)}
Add-Type -ReferencedAssemblies $refs -TypeDefinition $code
$owned=$null
try {
 if(-not $SolidWorksProcessId){
  $existing=@(Get-Process SLDWORKS -ErrorAction SilentlyContinue | ForEach-Object Id)
  $owned=Start-OwnedSolidWorks
  if($existing -contains $owned.Id){$owned=$null;throw 'Refusing an existing process'}
  $SolidWorksProcessId=$owned.Id
  $until=[DateTime]::UtcNow.AddMinutes(2);$app=$null
  do {try{$app=[CurrentAssignmentInspectionTest].GetMethod('Find',[Reflection.BindingFlags]'Static,NonPublic').Invoke($null,@([int]$SolidWorksProcessId))}catch{Start-Sleep -Milliseconds 500}}while(-not $app -and [DateTime]::UtcNow -lt $until)
  if(-not $app){throw 'Owned SolidWorks did not register'}
  Write-Output ('OWNED_CAD_PROCESS='+$owned.Id)
 }
 [CurrentCompanionAppearanceTest]::Run($SolidWorksProcessId,(Join-Path $OutputDirectory 'beamng.cad.dll'),$ProjectPath,[IO.Path]::GetFullPath($Destination),$EngineBodies,$WorkingReceipt)
} finally {
 if($owned){try{$app.ExitApp()}catch{};if(-not $owned.WaitForExit(10000)){Stop-Process -Id $owned.Id -Force -ErrorAction SilentlyContinue}}
}
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
