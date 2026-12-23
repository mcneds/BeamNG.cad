param([Parameter(Mandatory=$true)][string]$OutputDirectory,[Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference='Stop'
if([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA'){throw 'Use -STA'}
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
$Destination=[IO.Path]::GetFullPath($Destination)
if(Test-Path -LiteralPath $Destination){throw 'Use a fresh owned fixture directory'}
[void][IO.Directory]::CreateDirectory($Destination)
Add-Type -ReferencedAssemblies 'System.Core','System.Windows.Forms','System.Drawing','System.Runtime.Serialization','System.Xml' -TypeDefinition @'
using System;
using System.IO;
using System.Collections;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Reflection;
using System.Windows.Forms;
public static class DrivelineTest {
 static object New(Assembly code,string name){return Activator.CreateInstance(code.GetType("BeamNG.Cad."+name),true);}
 static object Get(object o,string name){var flags=BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance;var p=o.GetType().GetProperty(name,flags);return p!=null?p.GetValue(o,null):o.GetType().GetField(name,flags).GetValue(o);}
 static void Set(object o,string name,object value){var p=o.GetType().GetProperty(name);if(p!=null)p.SetValue(o,value,null);else o.GetType().GetField(name).SetValue(o,value);}
 static object Call(object o,string name,params object[] args){return o.GetType().GetMethod(name,BindingFlags.Public|BindingFlags.NonPublic|BindingFlags.Instance).Invoke(o,args);}
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);Console.WriteLine("PASS "+message);}
 static readonly BindingFlags Instance = BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic;
 static Assembly addin;
 static object fixtureProject;
 static int graphWrites;
 static object Edit(string method,params object[] args){
  return addin.GetType("BeamNG.Cad.Preparation.DrivelineEditing").GetMethod(method,BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,args);
 }
 static object[] Rows(object record,string table){return ((IEnumerable)Get(record,table)).Cast<object>().ToArray();}
 static string Id(object record){return (string)Get(record,"Id");}
 static object Find(object graph,string table,string id){return Rows(graph,table).Single(x=>Id(x)==id);}
 static string Port(object device,string direction,int index=1){
  return (string)Get(Rows(device,"Ports").Single(p=>(string)Get(p,"Direction")==direction&&(int)Get(p,"Index")==index),"Endpoint");
 }
 static byte[] Bytes(object record){
  using(var stream=new MemoryStream()){
   new System.Runtime.Serialization.Json.DataContractJsonSerializer(record.GetType()).WriteObject(stream,record);
   return stream.ToArray();
  }
 }
 static void Reject(string method,string reason,params object[] args){
  var before=Bytes(args[0]);
  try { Edit(method,args); }
  catch(TargetInvocationException e){
   if(e.InnerException is InvalidOperationException&&e.InnerException.Message.IndexOf(reason,StringComparison.OrdinalIgnoreCase)>=0){
    Check(before.SequenceEqual(Bytes(args[0])),method+" rejects "+reason+" without changing the graph");return;
   }
   throw;
  }
  throw new Exception(method+" unexpectedly accepted "+reason);
 }
 static void SaveGraph(object graph){Set(fixtureProject,"Driveline",graph);Call(fixtureProject,"Save");graphWrites++;}
 static void Group(object project,string role,string id){
  var c=New(addin,"Preparation.ComponentDefinition");Set(c,"Id",id);Set(c,"Name","CAD "+id);Set(c,"MvpRole",role);
  ((IList)Get(project,"Components")).Add(c);
 }
 static void PrepareGroups(object project){
  ((IList)Get(project,"Components")).Clear();
  foreach(var role in new[]{"engine","cvt","rear_final_drive","front_diff","rr_wheel","rl_wheel","fl_wheel","fr_wheel"})
   Group(project,role,role);
  for(int i=1;i<=6;i++)Group(project,"drive_shaft","shaft_"+i);
  var settings=(IDictionary)Get(Get(project,"JointWorkspace"),"Parameters");
  settings["rear_reduction"]=6.5;
 }
 static void CheckHousingRoles(object project){
  var catalogType=addin.GetType("BeamNG.Cad.Preparation.MvpCatalog");
  var catalog=catalogType.GetMethod("Load").Invoke(null,null);
  var roles=((IEnumerable)Call(catalog,"AssignableRoles",project)).Cast<object>().ToDictionary(Id);
  Check((string)Get(roles["gearbox"],"Label")=="Gearbox"&&(bool)Get(roles["gearbox"],"Repeatable")&&
   (string)Get(roles["rear_diff"],"Label")=="Rear differential"&&(bool)Get(roles["rear_diff"],"Repeatable")&&
   !roles.ContainsKey("rear_final_drive"),"new groups offer separate, assignable gearbox and rear differential roles");
  var template=addin.GetType("BeamNG.Cad.Preparation.DrivelineTemplates");
  var legacy=template.GetMethod("CreatePreAuditFourWheelDrive",BindingFlags.Static|BindingFlags.NonPublic).Invoke(null,new[]{project});
  var diff=Rows(legacy,"Devices").Single(d=>Equals(Get(d,"Name"),"Rear differential"));
  Check(Equals(Get(diff,"Component"),"rear_final_drive")&&Rows(legacy,"Connections").Any(l=>
   Equals(Get(l,"B"),Port(diff,"input"))&&Equals(Get(l,"Kind"),"internal")),
   "a saved combined rear drive housing still owns both sides of the rear drive connection");
 }
 static void CommandTests(object project){
  var graph=New(addin,"Preparation.Driveline");Set(graph,"Version",3);
  var first=Edit("AddDevice",graph,"reduction",null);var second=Edit("AddDevice",graph,"differential",null);
  var wheel=Edit("AddDevice",graph,"wheel",null);var clutch=Edit("AddDevice",graph,"clutch",null);
  var a=Port(first,"output");var b=Port(second,"input");
  Reject("Connect","clutch",graph,a,Port(clutch,"input"));
  Reject("Connect","input",graph,a,Port(second,"output"));
  var edge=(string)Edit("Connect",graph,a,b);
  Check((string)Get(Find(graph,"Connections",edge),"Kind")=="direct","two unassigned housings create a direct wire");
  Edit("SetOwner",graph,project,Id(first),"rear_final_drive");
  Edit("SetOwner",graph,project,Id(second),"rear_final_drive");
  Check((string)Get(Find(graph,"Connections",edge),"Kind")=="internal","a shared gearbox housing gives an internal connection");
  Edit("SetOwner",graph,project,Id(second),"front_diff");
  Reject("Connect","cycle",graph,Port(second,"output"),Port(first,"input"));
  Reject("Connect","free ports",graph,a,Port(wheel,"input"));
  Reject("SetType","disconnect",graph,Id(first),"splitter");
  var wheelWire=(string)Edit("Connect",graph,Port(second,"output"),Port(wheel,"input"));
  Check((string)Get(Find(graph,"Shafts",wheelWire),"Representation")=="ideal","wheel wire creates a suspension halfshaft awaiting CAD");
  Reject("SetOwner","wheel",graph,project,Id(wheel),"rear_final_drive");
  Edit("SetOwner",graph,project,Id(wheel),"fr_wheel");
  Check((string)Get(wheel,"Wheel")=="FR","wheel CAD ownership identifies the suspension corner");
  Reject("AssignShaft","Driveshaft",graph,project,edge,false,"front_diff");
  Edit("AssignShaft",graph,project,wheelWire,true,"shaft_1");
  Reject("AssignShaft","separate",graph,project,edge,false,"shaft_1");
  Reject("MakeDirect","mounted device",graph,wheelWire);
  Edit("AssignShaft",graph,project,edge,false,"shaft_2");var section=Find(graph,"Shafts",edge);
  Set(section,"A",b);Set(section,"B",a); // Reviewed A/B orientation may oppose torque flow.
  var middle=(string)Edit("Split",graph,edge);
  var next=Rows(graph,"Shafts").Single(s=>Id(s)!=edge&&Id(s)!=wheelWire);
  Check((string)Get(section,"A")==middle&&(string)Get(next,"B")==b,"splitting a reversed section retains its upstream CAD group");
  Edit("AssignShaft",graph,project,Id(next),true,"shaft_3");var centre=Find(graph,"Endpoints",middle);
  Set(centre,"Anchor","captured");Edit("SetJunctionOwner",graph,middle,"shaft_2");
  Check((string)Get(centre,"Anchor")=="captured","reselecting the same centre owner preserves CAD bindings");
  Edit("SetJunctionOwner",graph,middle,"shaft_3");
  Check(Get(centre,"Anchor")==null,"changing the centre owner clears its old binding");
  Reject("MakeDirect","single shaft",graph,edge);
  Edit("Remove",graph,"shaft",Id(next));
  Check(!Rows(graph,"Endpoints").Any(e=>Id(e)==middle)&&new[]{(string)Get(section,"A"),(string)Get(section,"B")}.Contains(b),
   "removing one section keeps the adjacent shaft and both device ports");
  Edit("MakeDirect",graph,edge);
  Check(Rows(graph,"Connections").Length==1&&Rows(graph,"Shafts").Single()==Find(graph,"Shafts",wheelWire),"one mounted section can return to torque only");
  Edit("Remove",graph,"device",Id(second));
  Check(Rows(graph,"Connections").Length==0&&Rows(graph,"Shafts").Length==0&&Rows(graph,"Endpoints").Any(e=>Id(e)==a),"deleting a device removes incident wires and retains the neighbouring port");
  Edit("SetType",graph,Id(first),"splitter");
  Check(Port(first,"output")==a&&Rows(first,"Ports").Length==3,"retyping an unconnected device preserves compatible port IDs");
 }
 static System.Drawing.Point ScreenAt(Control canvas,string id){
  return System.Drawing.Point.Round((System.Drawing.PointF)Call(canvas,"ToClient",Call(canvas,"PositionOf",id)));
 }
 static void Mouse(Control canvas,string method,MouseButtons button,System.Drawing.Point p){
  Call(canvas,method,new MouseEventArgs(button,1,p.X,p.Y,0));
 }
 static void Drag(Control canvas,string from,string to){
  var start=ScreenAt(canvas,from);
  Check((string)Get(Call(canvas,"HitAt",start),"Id")==from,"output socket hit test matches its drawn position");
  Mouse(canvas,"OnMouseDown",MouseButtons.Left,start);
  var target=ScreenAt(canvas,to);
  Check((string)Get(Call(canvas,"HitAt",target),"Id")==to,"input socket hit test matches its drawn position");
  Mouse(canvas,"OnMouseMove",MouseButtons.Left,target);Mouse(canvas,"OnMouseUp",MouseButtons.Left,target);
 }
 static void Place(Control canvas,string token,System.Drawing.Point client){
  var screen=canvas.PointToScreen(client);var data=new DataObject(DataFormats.StringFormat,token);
  Call(canvas,"OnDragDrop",new DragEventArgs(data,0,screen.X,screen.Y,DragDropEffects.Copy,DragDropEffects.Copy));
 }
 static void ChooseDroppedType(Control canvas,string token,string expectedType,bool accept){
  bool opened=false;string initial=null;
  using(var timer=new Timer{Interval=35}){
   timer.Tick+=(sender,args)=>{
    var form=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Modal&&f.Controls.Find("DrivelineDropType",true).Length==1);
    if(form==null)return;
    timer.Stop();opened=true;var select=(ComboBox)form.Controls.Find("DrivelineDropType",true).Single();
    initial=select.SelectedItem==null?null:select.SelectedItem.ToString();
    form.DialogResult=accept?DialogResult.OK:DialogResult.Cancel;form.Close();
   };
   timer.Start();Place(canvas,token,new System.Drawing.Point(5,5));timer.Stop();
  }
  Check(opened&&initial==expectedType,"a CAD group on empty canvas offers "+expectedType);
 }
 static void Sample(Control panel,object project){
  Group(project,"gearbox","gearbox");
  Group(project,"rear_diff","rear_diff");
  var oldGraph=Get(project,"Driveline");var before=File.ReadAllBytes((string)Get(project,"FilePath"));
  var sample=panel.Controls.OfType<ToolStrip>().SelectMany(s=>s.Items.Cast<ToolStripItem>()).Single(i=>i.Text=="Load 4WD sample");
  sample.PerformClick();Application.DoEvents();var graph=Get(panel,"Draft");
  Check((bool)Get(panel,"HasChanges")&&ReferenceEquals(oldGraph,Get(project,"Driveline")),"loading the 4WD sample starts an editable draft");
  var devices=Rows(graph,"Devices");var links=Rows(graph,"Connections");var shafts=Rows(graph,"Shafts");
  var gearbox=devices.Single(d=>(string)Get(d,"Name")=="Rear gearbox");
  var engine=devices.Single(d=>(string)Get(d,"Type")=="engine");var cvt=devices.Single(d=>(string)Get(d,"Type")=="cvt");
  var clutch=devices.Single(d=>(string)Get(d,"Type")=="clutch");
  Check(devices.Length==12&&links.Any(l=>(string)Get(l,"A")==Port(engine,"output")&&(string)Get(l,"B")==Port(clutch,"input"))&&
   links.Any(l=>(string)Get(l,"A")==Port(clutch,"output")&&(string)Get(l,"B")==Port(cvt,"input"))&&
   links.Any(l=>(string)Get(l,"A")==Port(cvt,"output")&&(string)Get(l,"B")==Port(gearbox,"input"))&&
   links.Count(l=>(string)Get(l,"Kind")=="internal")==3,"sample routes through a native launch clutch in the CVT housing and keeps the internal gearbox routes");
  var rearDiff=devices.Single(d=>Equals(Get(d,"Name"),"Rear differential"));
  Check(Equals(Get(gearbox,"Component"),"gearbox")&&Equals(Get(rearDiff,"Component"),"rear_diff")&&
   links.Any(l=>Equals(Get(l,"B"),Port(rearDiff,"input"))&&Equals(Get(l,"Kind"),"direct")),
   "sample binds separate gearbox and differential housings with a direct connection");
  Check((double)((IDictionary)Get(gearbox,"Parameters"))["gearRatio"]==6.5,"a project gearbox ratio overrides the 4WD sample");
  var frontOutput=devices.Single(d=>Equals(Get(d,"Name"),"Gearbox front output"));
  var frontDiff=devices.Single(d=>Equals(Get(d,"Name"),"Front differential"));
  Check((double)((IDictionary)Get(frontOutput,"Parameters"))["gearRatio"]==.125&&
   (double)((IDictionary)Get(frontDiff,"Parameters"))["gearRatio"]==8,
   "4WD sample writes provisional front output and differential ratios even without project overrides");
  var fixedSections=shafts.Where(s=>(string)Get(s,"Representation")=="fixed_axis").ToArray();
  var shared=(string)Get(fixedSections[0],"B");
  Check(shafts.Length==6&&fixedSections.Length==2&&shared==(string)Get(fixedSections[1],"A")&&shafts.All(s=>Get(s,"Component")==null),
   "ordered fixed-axis sections share one centre and all six shaft owners await assignment");
  foreach(var wheel in devices.Where(d=>(string)Get(d,"Type")=="wheel")){
   string corner=(string)Get(wheel,"Wheel");var diff=corner[0]=='F'?frontDiff:rearDiff;
   Check(shafts.Any(s=>(string)Get(s,"A")==Port(diff,"output",corner[1]=='L'?1:2)&&(string)Get(s,"B")==Port(wheel,"input")&&
    (string)Get(s,"Representation")=="ideal"),corner+" uses the matching differential output and wheel halfshaft");
  }
  var canvas=(Control)Get(panel,"canvas");
  Call(canvas,"FitGraph");
  var requirements=(IDictionary)Call(graph,"DatumRequirements");
  Check(Equals(requirements[Port(engine,"output")],2)&&!requirements.Contains(Port(cvt,"input")),
   "a direct wire needs the engine crank datum and leaves the CVT input free of shaft datums");
  Call(panel,"SelectItem",Port(engine,"output"));
  Check(panel.Controls.Find("DrivelineCrankDatumHeading",true).Single().Text=="Engine crankshaft datum"&&
   panel.Controls.Find("DrivelineCrankAxisHelp",true).Single().Text.Contains("torque reaction"),
   "the engine output inspector identifies the crankshaft datum and its purpose");
  Call(panel,"SelectItem",Id(fixedSections[0]));
  Call(canvas,"FitGraph");
  Place(canvas,"cad:shaft_2",ScreenAt(canvas,Id(fixedSections[0])));
  Call(panel,"AssignShaft",Id(fixedSections[1]),"shaft_1");
  graph=Get(panel,"Draft");
  Check((string)Get(Find(graph,"Shafts",Id(fixedSections[0])),"Component")=="shaft_2"&&
   (string)Get(Find(graph,"Shafts",Id(fixedSections[1])),"Component")=="shaft_1",
   "binding a CAD group to a wire preserves the chosen section order");
  Call(panel,"Apply");
  string path=(string)Get(project,"FilePath");
  Check(File.ReadAllBytes(path+".driveline-v2.bak").SequenceEqual(before),"adopting the sample backs up the exact v2 project");
  var persisted=project.GetType().GetMethod("Load").Invoke(null,new object[]{path});
  var saved=Get(persisted,"Driveline");
  Check((int)Get(saved,"Version")==3&&(string)Get(Find(saved,"Shafts",Id(fixedSections[0])),"Component")=="shaft_2","sample owners survive a project reload");
  Check(Equals(Get(Find(saved,"Devices",Id(gearbox)),"Component"),"gearbox")&&
   Equals(Get(Find(saved,"Devices",Id(rearDiff)),"Component"),"rear_diff"),"separate rear drive housings survive a project reload");
 }
 static void CheckSampleGearing(Control panel,object project){
  var menu=(ToolStripMenuItem)Get(panel,"sampleRatios");
  var original=Get(project,"Driveline");
  var graph=Call(original,"Copy");
  var devices=Rows(graph,"Devices");
  var gearbox=devices.Single(d=>Equals(Get(d,"Name"),"Rear gearbox"));
  var front=devices.Single(d=>Equals(Get(d,"Name"),"Gearbox front output"));
  var diff=devices.Single(d=>Equals(Get(d,"Name"),"Front differential"));
  ((IDictionary)Get(gearbox,"Parameters")).Remove("gearRatio");
  ((IDictionary)Get(front,"Parameters")).Remove("gearRatio");
  ((IDictionary)Get(diff,"Parameters"))["gearRatio"]=1.0;
  Set(project,"Driveline",graph);Call(panel,"Configure",project,true);
  Check(menu.Available&&!(bool)Get(panel,"HasChanges")&&panel.Controls.Find("DrivelineStatus",true).Single().Text.Contains("1:1"),
   "opening an older sample identifies unset gears without editing the saved graph");
  menu.PerformClick();
  var draft=Get(panel,"Draft");
  Check(!menu.Available&&(bool)Get(panel,"HasChanges")&&
   (double)((IDictionary)Get(Find(draft,"Devices",Id(gearbox)),"Parameters"))["gearRatio"]==6.5&&
   (double)((IDictionary)Get(Find(draft,"Devices",Id(front)),"Parameters"))["gearRatio"]==.125&&
   (double)((IDictionary)Get(Find(draft,"Devices",Id(diff)),"Parameters"))["gearRatio"]==1.0&&
   !((IDictionary)Get(gearbox,"Parameters")).Contains("gearRatio"),
   "repair fills only absent ratios in the draft and preserves an explicit direct drive");
  Set(Rows(front,"Ports").Single(p=>Equals(Get(p,"Direction"),"output")),"Name","Custom output");
  Call(panel,"Configure",project,true);
  Check(!menu.Available,"a custom gear port with the same housing names has no sample repair");
  var settings=(IDictionary)Get(Get(project,"JointWorkspace"),"Parameters");settings.Remove("rear_reduction");
  Set(project,"Driveline",original);Call(panel,"Configure",project,true);Call(panel,"LoadSample");
  var fresh=Rows(Get(panel,"Draft"),"Devices").Single(d=>Equals(Get(d,"Name"),"Rear gearbox"));
  Check((double)((IDictionary)Get(fresh,"Parameters"))["gearRatio"]==8,"no project ratios gives the 4WD sample its eight-to-one final drive");
  settings["rear_reduction"]=6.5;Call(panel,"Configure",project,true);
 }
 static void CheckLaunchClutchRepair(Control panel,object project){
  var original=Get(project,"Driveline");var graph=Call(original,"Copy");
  var devices=Rows(graph,"Devices");var engine=devices.Single(d=>Equals(Get(d,"Type"),"engine"));
  var clutch=devices.Single(d=>Equals(Get(d,"Type"),"clutch"));var cvt=devices.Single(d=>Equals(Get(d,"Type"),"cvt"));
  Set(cvt,"Name","Variable transmission");
  var route=Rows(graph,"Connections").Single(l=>Equals(Get(l,"B"),Port(cvt,"input")));
  Edit("Remove",graph,"device",Id(clutch));Set(route,"A",Port(engine,"output"));Set(route,"Kind","direct");
  ((IList)Get(graph,"Connections")).Add(route);
  SaveGraph(graph);Call(panel,"Configure",project,true);Call(panel,"SelectItem",Id(cvt));
  var path=(string)Get(project,"FilePath");var before=File.ReadAllBytes(path);int writes=graphWrites;
  panel.Controls.OfType<ToolStrip>().SelectMany(s=>s.Items.Cast<ToolStripItem>()).Single(i=>i.Text=="Check graph").PerformClick();
  Application.DoEvents();
  Check(panel.Controls.Find("DrivelineRepairLaunchClutch",true).Single().Visible&&
   panel.Controls.Find("DrivelineStatus",true).Single().Text.Contains("Variable transmission (CVT)"),
   "Check graph opens the clutch repair and identifies the connected CVT");
  Check(graphWrites==writes&&before.SequenceEqual(File.ReadAllBytes(path))&&!(bool)Get(panel,"HasChanges"),
   "offering a clutch repair does not alter the saved graph or start a draft");
  var repaired=Call(graph,"Copy");var clutchId=(string)Edit("InsertLaunchClutch",repaired,Id(engine),project);
  clutch=Find(repaired,"Devices",clutchId);var downstream=Find(repaired,"Connections",Id(route));
  Check(Equals(Get(downstream,"A"),Port(clutch,"output"))&&Equals(Get(downstream,"B"),Port(cvt,"input"))&&
   Equals(Get(downstream,"Kind"),"internal")&&Bytes(repaired).Length>Bytes(graph).Length,
   "the draft repair keeps the saved CVT route ID and connects it to the new clutch");
  Call(panel,"Adopt",repaired);Call(panel,"Apply");
  Check(graphWrites==writes+1&&Rows(Get(project,"Driveline"),"Devices").Any(d=>Id(d)==clutchId),
   "Apply writes the repaired draft to the project");
  SaveGraph(original);Call(panel,"Configure",project,true);
 }
 static void ReviewedIds(Control panel,object project){
  var graph=Call(Get(project,"Driveline"),"Copy");
  var device=Rows(graph,"Devices").Single(d=>(string)Get(d,"Type")=="clutch");
  var port=Rows(device,"Ports").Single(p=>Equals(Get(p,"Direction"),"output"));var oldEnd=(string)Get(port,"Endpoint");
  var end=Find(graph,"Endpoints",oldEnd);
  var link=Rows(graph,"Connections").Single(l=>(string)Get(l,"A")==oldEnd);
  var shaft=Rows(graph,"Shafts").First();
  Set(device,"Id","Axle");Set(port,"Endpoint","Axle");Set(end,"Id","Axle");
  Set(link,"A","Axle");Set(link,"Id","Axle");Set(shaft,"Id","Axle");
  Call(panel,"Adopt",graph);
  foreach(var item in new[]{new[]{"device","DrivelineDeviceType"},new[]{"endpoint","DrivelineInspectOwner"},
      new[]{"shaft","DrivelineSplitSection"},new[]{"connection","DrivelineConnectionType"}}){
   Call(panel,"SelectItem",item[0]+":Axle");
   Check(panel.Controls.Find(item[1],true).Length==1,"same-ID reviewed "+item[0]+" opens its own inspector");
  }
  Call(panel,"AssignShaft","connection:Axle","shaft_3");
  graph=Get(panel,"Draft");
  var assigned=Rows(graph,"Shafts").Single(s=>(string)Get(s,"Component")=="shaft_3");
  Check(Id(assigned)!="Axle"&&(string)Get(assigned,"A")=="Axle"&&Rows(graph,"Shafts").Any(s=>Id(s)=="Axle"),
   "converting a same-ID wire preserves the existing shaft and its endpoint references");
  Call(panel,"SelectItem","shaft:Axle");Call(panel,"RemoveSelected");
  graph=Get(panel,"Draft");
  Check(Rows(graph,"Devices").Any(d=>Id(d)=="Axle")&&Rows(graph,"Endpoints").Any(e=>Id(e)=="Axle")&&
   Rows(graph,"Shafts").All(s=>Id(s)!="Axle"),"deleting the selected shaft preserves the same-ID device and socket");
  Call(panel,"Configure",project,true);
 }
 static void CheckResponsiveCamera(Control panel,object project,Form window){
  var canvas=(Control)Get(panel,"canvas");
  var originalSize=window.ClientSize;
  var graph=Get(panel,"Draft");
  var engine=Rows(graph,"Devices").Single(d=>Equals(Get(d,"Type"),"engine"));
  var engineId=Id(engine);
  var position=Call(canvas,"PositionOf",engineId);
  string projectPath=(string)Get(project,"FilePath");
  var saved=File.ReadAllBytes(projectPath);
  string layoutPath=projectPath+".driveline-layout.local.json";
  var layout=File.ReadAllBytes(layoutPath);
  try{
   window.ClientSize=new Size(320,760);Application.DoEvents();
   var narrow=(float)Get(canvas,"scale");
   var narrowEngine=ScreenAt(canvas,engineId);
   window.ClientSize=new Size(900,760);Application.DoEvents();
   var wide=(float)Get(canvas,"scale");
   Check(wide>narrow&&ScreenAt(canvas,engineId)!=narrowEngine,
    "widening a fitted pane grows and recentres the saved 4WD graph without Fit");
   window.ClientSize=new Size(320,760);Application.DoEvents();
   Check(Math.Abs((float)Get(canvas,"scale")-narrow)<.001f,"shrinking the fitted pane restores the narrow scale");
   Call(canvas,"OnMouseWheel",new MouseEventArgs(MouseButtons.None,0,94,80,120));
   Call(canvas,"OnKeyDown",new KeyEventArgs(Keys.Shift|Keys.Right));
   var zoom=(float)Get(canvas,"scale");
   var centre=(PointF)Get(canvas,"ViewCenter");
   window.ClientSize=new Size(900,760);Application.DoEvents();
   var resized=(PointF)Get(canvas,"ViewCenter");
   Check((float)Get(canvas,"scale")==zoom&&Math.Abs(centre.X-resized.X)<.05f&&Math.Abs(centre.Y-resized.Y)<.05f,
    "manual zoom and the world point at the viewport centre survive resizing");
   Call(canvas,"OnKeyDown",new KeyEventArgs(Keys.Home));
   Check(Math.Abs((float)Get(canvas,"scale")-wide)<.001f,"Home restores fitted view");
   window.ClientSize=new Size(320,760);Application.DoEvents();
   Check(Math.Abs((float)Get(canvas,"scale")-narrow)<.001f,"resizing refits again after Home");
   Check(Equals(Call(canvas,"PositionOf",engineId),position)&&!(bool)Get(panel,"HasChanges")&&
    saved.SequenceEqual(File.ReadAllBytes(projectPath))&&layout.SequenceEqual(File.ReadAllBytes(layoutPath)),
    "camera resizing keeps node positions and saved project and layout data");
  }finally{window.ClientSize=originalSize;Application.DoEvents();}
 }
 static void SetWireType(Control panel,string type){
  var picker=(ComboBox)panel.Controls.Find("DrivelineConnectionType",true).Single();
  picker.SelectedItem=picker.Items.Cast<object>().Single(item=>item.ToString()==type);
  Application.DoEvents();
 }
 static double Luminance(Color color){
  Func<byte,double> linear=b=>b<=10?b/3294.6:Math.Pow((b/255.0+.055)/1.055,2.4);
  return .2126*linear(color.R)+.7152*linear(color.G)+.0722*linear(color.B);
 }
 static Color PaintedLabel(ToolStripItem item,out Color ink){
  // Inset past the focus border and omit the dropdown arrow and menu image margin.
  var strip=item.GetCurrentParent();
  var area=item.Bounds;
  area.Inflate(-3,-3);
  if(strip is ToolStripDropDownMenu)area=Rectangle.FromLTRB(area.Left+24,area.Top,area.Right,area.Bottom);
  if(item is ToolStripDropDownButton)area.Width-=12;
  area.Intersect(strip.ClientRectangle);
  if(area.IsEmpty||area.Width<=0||area.Height<=0)throw new Exception("No visible label on "+item.Text);
  var counts=new Dictionary<int,int>();
  using(var bitmap=new Bitmap(strip.Width,strip.Height)){
   strip.DrawToBitmap(bitmap,strip.ClientRectangle);
   for(int y=area.Top;y<area.Bottom;y++)for(int x=area.Left;x<area.Right;x++){
    int argb=bitmap.GetPixel(x,y).ToArgb(),count;
    counts.TryGetValue(argb,out count);counts[argb]=count+1;
   }
  }
  var fill=Color.FromArgb(counts.OrderByDescending(p=>p.Value).First().Key);
  double surface=Luminance(fill);
  Func<Color,double> contrast=c=>(Math.Max(surface,Luminance(c))+.05)/(Math.Min(surface,Luminance(c))+.05);
  ink=counts.Where(p=>p.Value>=4).Select(p=>Color.FromArgb(p.Key)).OrderByDescending(contrast).First();
  double ratio=contrast(ink);
  Check(ratio>=(item.Enabled?4.5:3.0)&&(SystemInformation.HighContrast||surface>.55),
   String.Format("{0} '{1}' {2} label contrast {3:F1}:1 (fill {4:X6}, glyph {5:X6})",
    strip.GetType().Name,item.Text,item.Enabled?"enabled":"disabled",ratio,fill.ToArgb()&0xffffff,ink.ToArgb()&0xffffff));
  return fill;
 }
 static void CheckStrips(Control panel,Form window){
  var header=panel.Controls.OfType<ToolStrip>().Single(s=>s.Dock==DockStyle.Top);
  var footer=panel.Controls.OfType<ToolStrip>().Single(s=>s.Dock==DockStyle.Bottom);
  var palette=(ToolStripButton)header.Items.Cast<ToolStripItem>().Single(i=>i.Text=="Palette");
  var inspector=(ToolStripButton)header.Items.Cast<ToolStripItem>().Single(i=>i.Text=="Inspector");
  var graph=header.Items.OfType<ToolStripDropDownButton>().Single();
  var sample=header.Items["DrivelineSample"];
  var fit=header.Items.Cast<ToolStripItem>().Single(i=>i.Text=="Fit");
  var apply=footer.Items["DrivelineApply"];
  var discard=footer.Items.Cast<ToolStripItem>().Single(i=>i.Text=="Discard");
  var checkGraph=footer.Items.Cast<ToolStripItem>().Single(i=>i.Text=="Check graph");
  var originalSize=window.ClientSize;
  Color ink,disabledInk,enabledInk;
  Check(!apply.Enabled&&!discard.Enabled&&palette.Checked,"clean draft has disabled save actions and an open palette");
  PaintedLabel(apply,out disabledInk);
  PaintedLabel(discard,out ink);
  PaintedLabel(checkGraph,out ink);
  PaintedLabel(sample,out ink);
  PaintedLabel(fit,out ink);
  var normal=PaintedLabel(inspector,out ink);
  var active=PaintedLabel(palette,out ink);
  Check(active!=normal,"checked Palette has a visible state on the toolbar");
  inspector.Select();
  var focus=PaintedLabel(inspector,out ink);
  Check(inspector.Selected&&focus!=normal,"keyboard selection visibly highlights Inspector");
  PaintedLabel(graph,out ink);
  graph.ShowDropDown();
  try{
   Application.DoEvents();
   Check(graph.DropDown.Visible,"Graph opens its command menu");
   foreach(ToolStripItem item in graph.DropDownItems)if(item.Available)PaintedLabel(item,out ink);
   var first=graph.DropDownItems[0];
   var unselected=PaintedLabel(graph.DropDownItems[1],out ink);
   first.Select();
   Check(first.Selected&&PaintedLabel(first,out ink)!=unselected,"Graph menu selection is visible");
  }finally{graph.HideDropDown();}
  sample.PerformClick();
  Check(apply.Enabled&&discard.Enabled,"sample draft enables Apply and Discard");
  PaintedLabel(apply,out enabledInk);
  PaintedLabel(discard,out ink);
  Check(enabledInk!=disabledInk,"Apply label visibly distinguishes disabled and enabled states");
  discard.PerformClick();
  window.ClientSize=new Size(190,originalSize.Height);Application.DoEvents();
  try{
   foreach(var strip in new[]{header,footer}){
    foreach(var visible in strip.Items.Cast<ToolStripItem>().Where(i=>i.Placement==ToolStripItemPlacement.Main))
     PaintedLabel(visible,out ink);
    var overflow=strip.OverflowButton;
    var commands=strip.Items.Cast<ToolStripItem>().Where(i=>i.Placement==ToolStripItemPlacement.Overflow).ToArray();
    Check(overflow.Visible&&commands.Length>0,"narrow "+strip.Dock+" strip exposes its overflow commands");
    overflow.ShowDropDown();
    try{
     Application.DoEvents();
     foreach(var command in commands){
      Check(command.GetCurrentParent()==overflow.DropDown,command.Text+" is reachable in overflow");
      PaintedLabel(command,out ink);
     }
    }finally{overflow.HideDropDown();}
   }
  }finally{window.ClientSize=originalSize;Application.DoEvents();}
 }
 static string InspectorDatumText(Control panel,string caption){
  var table=panel.Controls.Find("DrivelineInspector",true).Single().Controls.OfType<TableLayoutPanel>().Single();
  var label=table.Controls.OfType<Label>().Single(l=>l.Text==caption);
  return table.GetControlFromPosition(1,table.GetRow(label)).Text;
 }
 static void CheckShaftCentreButtons(Control panel,string shaft,string input,string output,string description){
  Call(panel,"SelectItem",shaft);Application.DoEvents();
  var requested=new List<string>();Action<string> capture=id=>requested.Add(id);
  var captureEvent=panel.GetType().GetEvent("ShaftCentreRequested",Instance);
  captureEvent.GetAddMethod(true).Invoke(panel,new object[]{capture});
  try{
   var inputButton=(Button)panel.Controls.Find("DrivelineCaptureInput",true).Single();
   var outputButton=(Button)panel.Controls.Find("DrivelineCaptureOutput",true).SingleOrDefault();
   Check(inputButton.Text=="Capture Input"&&(output==null?outputButton==null:outputButton!=null&&outputButton.Text=="Capture Output"),
    description+" shows capture controls for CAD-owned ends");
   inputButton.PerformClick();if(outputButton!=null)outputButton.PerformClick();
   var expected=output==null?new[]{input}:new[]{input,output};
   Check(requested.SequenceEqual(expected)&&Equals(Get(panel,"selectedId"),shaft),
    description+" captures in torque order and keeps the shaft selected");
  }finally{captureEvent.GetRemoveMethod(true).Invoke(panel,new object[]{capture});}
 }
 static void CheckShaftCentreCapture(Control panel,object project){
  var copy=Call(project,"Snapshot");
  foreach(var id in new[]{"cvt","rear_final_drive","shaft_1","front_diff","fr_wheel"}){
   var owner=Find(copy,"Components",id);
   Set(owner,"CadSourceDocument",Get(copy,"SourceDocument"));
   ((IList)Get(owner,"Selections")).Add(New(addin,"Preparation.SelectionReference"));
  }
  const string layout="{\"version\":3,\"devices\":[{\"id\":\"cvt-device\",\"type\":\"cvt\",\"component\":\"cvt\",\"ports\":[{\"direction\":\"output\",\"endpoint\":\"output\"}]},{\"id\":\"gearbox-device\",\"type\":\"reduction\",\"component\":\"rear_final_drive\",\"ports\":[{\"direction\":\"input\",\"endpoint\":\"input\"}]}],\"endpoints\":[{\"id\":\"output\",\"name\":\"CVT Output\",\"component\":\"cvt\"},{\"id\":\"input\",\"name\":\"Rear gearbox Input\",\"component\":\"rear_final_drive\"}],\"shafts\":[{\"id\":\"shaft\",\"component\":\"shaft_1\",\"a\":\"output\",\"b\":\"input\",\"representation\":\"fixed_axis\"}]}";
  var graph=addin.GetType("BeamNG.Cad.Preparation.Driveline").GetMethod("FromJson").Invoke(null,new object[]{layout});
  Set(copy,"Driveline",graph);
  var requirements=(IDictionary)Call(graph,"DatumRequirements");
  Check(Equals(requirements["output"],1)&&Equals(requirements["input"],1),"fixed-axis shaft ports require only their centres");
  var centre=New(addin,"Preparation.MountAnchor");Set(centre,"ComponentId","cvt");Set(centre,"Name","Saved CVT centre");Set(centre,"Status","resolved");
  ((IList)Get(copy,"Anchors")).Add(centre);Set(Find(graph,"Endpoints","output"),"Anchor",Id(centre));
  var saved=Bytes(graph);
  Call(panel,"Configure",copy,true);
  CheckShaftCentreButtons(panel,"shaft","output","input","Straight shaft");
  Check(InspectorDatumText(panel,"Input port centre").Contains("Saved CVT centre")&&
   InspectorDatumText(panel,"Output port centre")=="Needs capture","shaft inspector shows both saved and missing centres in torque order");
  Check(saved.SequenceEqual(Bytes(graph)),"the shaft buttons leave persistence to the shared capture workflow");
  Call(panel,"SelectItem","output");
  Check(InspectorDatumText(panel,"Centre").Contains("Saved CVT centre"),"the input centre is also shown on the upstream output socket");
  Check(panel.Controls.Find("DrivelineCaptureAxis",true).Length==1&&panel.Controls.Find("DrivelineClearAxis",true).Length==0,
   "a centre-only port can add an optional alignment axis later");
  Set(Find(graph,"Endpoints","output"),"AxisAnchor","previous-axis");
  Call(panel,"Configure",copy,true);Call(panel,"SelectItem","output");
  Check(panel.Controls.Find("DrivelineClearAxis",true).Length==1,"a saved optional axis point can be cleared");

  var straight=Find(graph,"Shafts","shaft");Set(straight,"A","input");Set(straight,"B","output");
  Call(panel,"Configure",copy,true);
  CheckShaftCentreButtons(panel,"shaft","output","input","Reversed shaft record");
  var shared=(string)Edit("Split",graph,"shaft");
  var second=Rows(graph,"Shafts").Single(s=>Id(s)!="shaft");
  Edit("AssignShaft",graph,copy,Id(second),true,"shaft_2");
  Call(panel,"Configure",copy,true);
  CheckShaftCentreButtons(panel,"shaft","output",shared,"Upstream split section");
  CheckShaftCentreButtons(panel,Id(second),shared,"input","Downstream split section");
  var sections=(IList)Get(graph,"Shafts");sections.Remove(second);
  Call(panel,"Configure",copy,true);Call(panel,"SelectItem","shaft");
  Check(InspectorDatumText(panel,"End A").Length>0&&InspectorDatumText(panel,"End B").Length>0&&
   panel.Controls.Find("DrivelineCaptureInput",true).Length==0&&panel.Controls.Find("DrivelineCaptureOutput",true).Length==0,
   "a disconnected shaft keeps its endpoint links and omits directional capture");
  sections.Add(second);

  var differential=Edit("AddDevice",graph,"differential",Find(copy,"Components","front_diff"));
  var wheel=Edit("AddDevice",graph,"wheel",Find(copy,"Components","fr_wheel"));
  var diffOutput=Port(differential,"output");var wheelInput=Port(wheel,"input");
  var cv=(string)Edit("Connect",graph,diffOutput,wheelInput);
  Edit("AssignShaft",graph,copy,cv,true,"shaft_3");
  var cvInput=Find(graph,"Endpoints",diffOutput);
  var cvCentre=New(addin,"Preparation.MountAnchor");Set(cvCentre,"ComponentId","front_diff");
  Set(cvCentre,"Name","Saved CV centre");Set(cvCentre,"Status","resolved");Set(cvCentre,"Position",new[]{0d,0d,0d});
  var anchors=(IList)Get(copy,"Anchors");anchors.Add(cvCentre);Set(cvInput,"Anchor",Id(cvCentre));
  Func<string> cvIssue=()=>((IEnumerable<string>)Call(graph,"ReferenceIssues",copy))
   .SingleOrDefault(issue=>issue.StartsWith((string)Get(cvInput,"Name")+":",StringComparison.Ordinal));
  Check(cvIssue().Contains("capture the reaction axis"),"a saved sketch centre with a missing reaction axis prompts capture");
  Call(panel,"Configure",copy,true);
  CheckShaftCentreButtons(panel,cv,diffOutput,null,"CV halfshaft");
  Check(InspectorDatumText(panel,"Input port centre").Contains("Saved CV centre")&&
   InspectorDatumText(panel,"Output port centre")=="From suspension template"&&InspectorDatumText(panel,"Reaction axis")=="Needs capture",
   "the halfshaft shows the sketch centre, suspension output and missing reaction axis together");
  requirements=(IDictionary)Call(graph,"DatumRequirements");
  Check(Equals(requirements[diffOutput],2)&&!requirements.Contains(wheelInput),"CV input requires a reaction axis and suspension supplies the wheel datum");
  var socketRequests=new List<Tuple<string,bool>>();Action<string,bool> captureSocket=(id,axis)=>socketRequests.Add(Tuple.Create(id,axis));
  var socketEvent=panel.GetType().GetEvent("CaptureRequested",Instance);
  socketEvent.GetAddMethod(true).Invoke(panel,new object[]{captureSocket});
  try{
   var captureReaction=(Button)panel.Controls.Find("DrivelineCaptureReactionAxis",true).Single();
   Check(captureReaction.Text=="Capture reaction axis point","the halfshaft offers manual reaction-axis capture");
   captureReaction.PerformClick();
   Check(socketRequests.SequenceEqual(new[]{Tuple.Create(diffOutput,true)})&&Equals(Get(panel,"selectedId"),cv),
    "manual reaction-axis capture targets the drive output from the halfshaft inspector");
   socketRequests.Clear();
   Call(panel,"SelectItem",diffOutput);
   ((Button)panel.Controls.Find("DrivelineCaptureCentre",true).Single()).PerformClick();
   ((Button)panel.Controls.Find("DrivelineCaptureAxis",true).Single()).PerformClick();
   Check(socketRequests.SequenceEqual(new[]{Tuple.Create(diffOutput,false),Tuple.Create(diffOutput,true)}),
    "the differential output socket captures the same CV input centre and its required axis");
   Check(panel.Controls.Find("DrivelineClearAxis",true).Length==0,"the required reaction axis cannot be cleared from the socket");
  }finally{socketEvent.GetRemoveMethod(true).Invoke(panel,new object[]{captureSocket});}
  Set(cvCentre,"CircleAxis",new[]{-1d,.2d,0d});
  var halfshaft=Find(graph,"Shafts",cv);Set(halfshaft,"A",wheelInput);Set(halfshaft,"B",diffOutput);
  Check(cvIssue()==null,"the circular edge completes the native port datum in reversed endpoint order");
  Call(panel,"Configure",copy,true);Call(panel,"SelectItem",cv);
  Check(InspectorDatumText(panel,"Reaction axis")=="From circular edge","the halfshaft shows the saved circular axis");
  Call(panel,"SelectItem",diffOutput);
  Check(InspectorDatumText(panel,"Axis")=="From circular edge","the socket shows the same circular axis");

  var manualAxis=New(addin,"Preparation.MountAnchor");Set(manualAxis,"ComponentId","front_diff");
  Set(manualAxis,"Name","Manual reaction axis point");Set(manualAxis,"Status","resolved");Set(manualAxis,"Position",new[]{1d,0d,0d});
  anchors.Add(manualAxis);Set(cvInput,"AxisAnchor",Id(manualAxis));
  Call(panel,"Configure",copy,true);Call(panel,"SelectItem",cv);
  Check(InspectorDatumText(panel,"Reaction axis") == "Manual reaction axis point [resolved]"&&cvIssue()==null,
   "an explicit reaction axis point overrides the circular edge");
  Set(manualAxis,"Status","needs_repair");
  Check(cvIssue().Contains("repair captured axis point"),"a broken explicit axis needs repair even when the edge supplies an axis");
  Call(panel,"Configure",project,true);
 }
 static void Interactions(Control panel,object project,Form window){
  var canvas=(Control)Get(panel,"canvas");
  var blank=New(addin,"Preparation.Driveline");Set(blank,"Version",3);
  Call(panel,"Adopt",blank);
  Place(canvas,"type:engine",new System.Drawing.Point(50,40));
  Place(canvas,"type:clutch",new System.Drawing.Point(220,85));
  var dropPoint=(System.Drawing.PointF)Call(canvas,"ToClient",new System.Drawing.PointF(420,130));
  Place(canvas,"type:cvt",System.Drawing.Point.Round(dropPoint));
  var graph=Get(panel,"Draft");var devices=Rows(graph,"Devices");
  Check(devices.Length==3&&devices.All(d=>Get(d,"Component")==null),"palette placement creates typed boxes before CAD assignment");
  var engine=devices.Single(d=>(string)Get(d,"Type")=="engine");var cvt=devices.Single(d=>(string)Get(d,"Type")=="cvt");
  var clutch=devices.Single(d=>(string)Get(d,"Type")=="clutch");
  var positions=(IDictionary)Get(panel,"positions");
  positions[Id(engine)]=new PointF(80,100);positions[Id(clutch)]=new PointF(320,100);positions[Id(cvt)]=new PointF(560,100);
  Call(panel,"RefreshView");
  var crank=Port(engine,"output");var a=Port(clutch,"output");var b=Port(cvt,"input");Call(canvas,"FitGraph");
  Drag(canvas,crank,b);
  Check(Rows(Get(panel,"Draft"),"Connections").Length==0,"the engine output only accepts a launch clutch input");
  Drag(canvas,crank,Port(clutch,"input"));
  Drag(canvas,a,b);
  graph=Get(panel,"Draft");var edge=Rows(graph,"Connections").Single(l=>Equals(Get(l,"A"),a));
  Check(Equals(Get(edge,"Kind"),"direct")&&(string)Get(edge,"A")==a&&(string)Get(edge,"B")==b,
   "dragging between the clutch output and CVT input creates a direct connection");
  var driveEnd=Find(graph,"Endpoints",crank);
  Set(driveEnd,"Position",new[]{.1,.2,.3});
  Set(driveEnd,"Axis",new[]{1.0,0.0,0.0});
  var datum=Bytes(driveEnd);
  Call(panel,"SelectItem",Id(edge));
  var connectionType=(ComboBox)panel.Controls.Find("DrivelineConnectionType",true).Single();
  Check(connectionType.Text=="Direct connection"&&panel.Controls.Find("DrivelineShaftOwner",true).Length==0,
   "a selected direct connection shows its type without a Driveshaft picker");
  SetWireType(panel,"Driveshaft section");
  graph=Get(panel,"Draft");
  var section=Find(graph,"Shafts",Id(edge));
  Check(Equals(Get(section,"Representation"),"fixed_axis")&&Equals(Get(section,"A"),a)&&Equals(Get(section,"B"),b)&&
   panel.Controls.Find("DrivelineShaftOwner",true).Length==1&&datum.SequenceEqual(Bytes(Find(graph,"Endpoints",crank))),
   "the connection selector converts the downstream clutch output wire to a physical shaft and preserves the crank datum");
  SetWireType(panel,"Direct connection");
  graph=Get(panel,"Draft");
  Check(Rows(graph,"Shafts").Length==0&&Equals(Get(Find(graph,"Connections",Id(edge)),"Kind"),"direct")&&
   datum.SequenceEqual(Bytes(Find(graph,"Endpoints",crank))),"switching back to direct restores the same wire and keeps the crank datum");
  Call(canvas,"FitGraph");
  Place(canvas,"cad:shaft_1",ScreenAt(canvas,Id(edge)));
  graph=Get(panel,"Draft");
  Check((string)Get(Find(graph,"Shafts",Id(edge)),"Component")=="shaft_1","dropping a Driveshaft on a torque wire binds that section");
  Call(panel,"SelectItem",Id(edge));
  ((Button)panel.Controls.Find("DrivelineSplitSection",true).Single()).PerformClick();
  Check(Rows(Get(panel,"Draft"),"Shafts").Length==2,"wire inspector splits a fixed-axis route at a shared centre");
  Call(panel,"Apply");
  var before=File.ReadAllBytes((string)Get(project,"FilePath"));int writes=graphWrites;
  var position=(System.Drawing.PointF)Call(canvas,"PositionOf",Id(engine));
  var start=ScreenAt(canvas,Id(engine));Mouse(canvas,"OnMouseDown",MouseButtons.Left,start);
  var stop=new System.Drawing.Point(start.X+65,start.Y+31);Mouse(canvas,"OnMouseMove",MouseButtons.Left,stop);Mouse(canvas,"OnMouseUp",MouseButtons.Left,stop);
  var moved=(System.Drawing.PointF)Call(canvas,"PositionOf",Id(engine));
  Check(!moved.Equals(position)&&(bool)Get(panel,"HasChanges"),"dragging a box updates its canvas layout");
  Call(panel,"Apply");Call(panel,"Configure",project,true);
  Check(graphWrites==writes&&before.SequenceEqual(File.ReadAllBytes((string)Get(project,"FilePath")))&&
   ((System.Drawing.PointF)Call(canvas,"PositionOf",Id(engine))).Equals(moved),"layout-only Apply survives reload with identical physical project bytes");
  var scale=(float)Get(canvas,"scale");
  Call(canvas,"OnMouseWheel",new MouseEventArgs(MouseButtons.None,0,65,45,120));
  Check((float)Get(canvas,"scale")>scale,"mouse wheel zooms the canvas");
  var origin=(System.Drawing.PointF)Call(canvas,"ToClient",System.Drawing.PointF.Empty);
  var pan=new System.Drawing.Point(64,52);Mouse(canvas,"OnMouseDown",MouseButtons.Middle,pan);
  pan.Offset(25,18);Mouse(canvas,"OnMouseMove",MouseButtons.Middle,pan);Mouse(canvas,"OnMouseUp",MouseButtons.Middle,pan);
  var panned=(System.Drawing.PointF)Call(canvas,"ToClient",System.Drawing.PointF.Empty);
  Check(Math.Abs(panned.X-origin.X-25)<.01&&Math.Abs(panned.Y-origin.Y-18)<.01&&!(bool)Get(panel,"HasChanges"),
   "middle drag pans the viewport independently of saved node positions");
  Call(canvas,"OnKeyDown",new KeyEventArgs(Keys.Home));
  Call(canvas,"SelectItem",Id(engine),false);Call(canvas,"OnKeyDown",new KeyEventArgs(Keys.Control|Keys.Right));
  Call(panel,"Configure",project,true);
  Check(((System.Drawing.PointF)Call(canvas,"PositionOf",Id(engine))).Equals(moved),"Discard restores saved placement after keyboard movement");
  foreach(var size in new[]{new System.Drawing.Size(900,720),new System.Drawing.Size(320,575)}){
   window.ClientSize=size;Application.DoEvents();Call(canvas,"FitGraph");
   using(var bitmap=new System.Drawing.Bitmap(canvas.Width,canvas.Height))canvas.DrawToBitmap(bitmap,canvas.ClientRectangle);
   Check(canvas.Visible&&canvas.ClientSize.Width>=300&&canvas.ClientSize.Height>=120,"graph workspace is reachable at width "+size.Width);
  }
  Call(panel,"SelectGraphIssue",a+": capture centre");
  Check((string)Get(panel,"selectedId")==a,"graph diagnostics select the actual endpoint");
  Call(panel,"Adopt",blank);
  ChooseDroppedType(canvas,"cad:gearbox","Reduction",false);
  Check(Rows(Get(panel,"Draft"),"Devices").Length==0,"cancelling the type picker leaves the empty draft intact");
  ChooseDroppedType(canvas,"cad:rear_diff","Differential",true);
  var diff=Rows(Get(panel,"Draft"),"Devices").Single();
  Check((string)Get(diff,"Type")=="differential"&&(string)Get(diff,"Component")=="rear_diff","CAD-first placement binds the chosen type and group");
  Call(panel,"PlaceDevice","wheel",null,new System.Drawing.PointF(375,90));
  var wheel=Rows(Get(panel,"Draft"),"Devices").Single(d=>(string)Get(d,"Type")=="wheel");
  Call(canvas,"SelectItem",Port(diff,"output"),true);Call(canvas,"OnKeyDown",new KeyEventArgs(Keys.Enter));
  Call(canvas,"SelectItem",Port(wheel,"input"),true);Call(canvas,"OnKeyDown",new KeyEventArgs(Keys.Enter));
  var halfshaft=Rows(Get(panel,"Draft"),"Shafts").Single();
  Check((string)Get(halfshaft,"Representation")=="ideal","keyboard-only socket connection creates a wheel halfshaft");
  Call(panel,"SelectItem",Id(halfshaft));Call(canvas,"OnKeyDown",new KeyEventArgs(Keys.Delete));
  Check(Rows(Get(panel,"Draft"),"Shafts").Length==0&&Rows(Get(panel,"Draft"),"Devices").Length==2,"Delete disconnects a wire while retaining its devices");
  Call(panel,"Configure",project,true);
 }
 public static void Run(string dll,string folder){
  var code=Assembly.LoadFrom(dll);var projectType=code.GetType("BeamNG.Cad.Preparation.VehicleProject");
  var document=Path.Combine(folder,"fixture.SLDASM");File.WriteAllText(document,"Persistence fixture only; never opened in CAD");
  var project=projectType.GetMethod("Open").Invoke(null,new[]{document});var path=(string)Get(project,"FilePath");var original=File.ReadAllBytes(path);
  var graph=New(code,"Preparation.Driveline");var device=New(code,"Preparation.DriveDevice");Set(device,"Name","Rear gearbox housing");Set(device,"Type","cvt");((IList)Get(graph,"Devices")).Add(device);
  var parameters=(IDictionary)Get(device,"Parameters");parameters.Add("minGearRatio",.7);parameters.Add("maxGearRatio",3.2);
  var endpoint=New(code,"Preparation.DriveEndpoint");Set(endpoint,"Name","Custom output");Set(endpoint,"Component","stable-owner");((IList)Get(graph,"Endpoints")).Add(endpoint);
  var shaft=New(code,"Preparation.DriveShaft");Set(shaft,"LegacyPlunge",.03);((IList)Get(graph,"Shafts")).Add(shaft);
  var clone=Call(graph,"Copy");Set(((IList)Get(clone,"Endpoints"))[0],"Name","Edited copy");Check((string)Get(endpoint,"Name")=="Custom output","graph drafts do not mutate saved endpoint objects");
  Set(project,"Driveline",graph);Call(project,"Save");Check((int)Get(project,"Version")==4,"graph adoption writes project version 4");
  Check(File.ReadAllBytes(path+".v3.bak").SequenceEqual(original),"graph migration preserves the exact previous project bytes");
  var restored=projectType.GetMethod("Load").Invoke(null,new[]{path});var saved=Get(restored,"Driveline");
  Check((string)Get(((IList)Get(saved,"Endpoints"))[0],"Id")== (string)Get(endpoint,"Id"),"endpoint identity survives disk reload");
  var settings=(IDictionary)Get(((IList)Get(saved,"Devices"))[0],"Parameters");Check((double)settings["maxGearRatio"]==3.2,"device settings survive dictionary serialization");
  Check((double)Get(((IList)Get(saved,"Shafts"))[0],"LegacyPlunge")==.03,"migration retains the original shaft plunge requirement");
  var issues=((IEnumerable)Call(saved,"ReferenceIssues",restored)).Cast<object>().ToList();Check(issues.Count>0,"partial graphs report missing CAD references instead of inventing endpoints");
  addin=code;fixtureProject=restored;PrepareGroups(restored);CheckHousingRoles(restored);CommandTests(restored);
  using(var panel=(Control)New(code,"UI.DrivelinePanel"))using(var window=new Form {
   ClientSize=new System.Drawing.Size(900,720),StartPosition=FormStartPosition.Manual,
   Location=new System.Drawing.Point(-20000,-20000),ShowInTaskbar=false,
   BackColor=Color.FromArgb(66,66,66),ForeColor=Color.Gainsboro}){
   var apply=panel.GetType().GetEvent("ApplyRequested",Instance);
   var save=Delegate.CreateDelegate(apply.EventHandlerType,typeof(DrivelineTest).GetMethod("SaveGraph",BindingFlags.Static|BindingFlags.NonPublic));
   apply.GetAddMethod(true).Invoke(panel,new object[]{save});
   Call(panel,"Configure",restored,true);window.Controls.Add(panel);window.Show();Application.DoEvents();
   CheckStrips(panel,window);
   var draft=Call(saved,"Copy");Call(panel,"Adopt",draft);Check((bool)Get(panel,"HasChanges"),"adopting a graph creates a separate draft");
   Call(panel,"Configure",restored,true);Check(!(bool)Get(panel,"HasChanges"),"discard restores the saved graph");
   var v1=Bytes(saved);
   Reject("AddDevice","current",saved,"engine",null);
   Call(panel,"SelectItem",Id(Rows(saved,"Shafts")[0]));
   Check(v1.SequenceEqual(Bytes(Get(panel,"Draft")))&&panel.Controls.Find("DrivelineSplitSection",true).Length==0,
    "legacy detailed shaft inspection preserves the complete v1 graph");
   var v2=Call(saved,"Copy");Set(v2,"Version",2);
   var ideal=New(code,"Preparation.DriveShaft");Set(ideal,"Representation","ideal");Set(ideal,"HalfTravel",.025);((IList)Get(v2,"Shafts")).Add(ideal);
   Set(restored,"Driveline",v2);Call(restored,"Save");Call(panel,"Configure",restored,true);Call(panel,"SelectItem",Id(ideal));
   Check(Bytes(v2).SequenceEqual(Bytes(Get(panel,"Draft")))&&(double)Get(Find(Get(panel,"Draft"),"Shafts",Id(ideal)),"HalfTravel")==.025,
    "v2 inspection retains saved ideal shaft travel and legacy records");
   CheckShaftCentreCapture(panel,restored);
   Sample(panel,restored);CheckSampleGearing(panel,restored);CheckResponsiveCamera(panel,restored,window);CheckLaunchClutchRepair(panel,restored);
   ReviewedIds(panel,restored);Interactions(panel,restored,window);window.Close();
  }
  var unchanged=projectType.GetMethod("Load").Invoke(null,new[]{path});Check((int)Get(unchanged,"Version")==4,"loading graph work does not downgrade its project version");
 }
}
'@
[DrivelineTest]::Run((Join-Path $OutputDirectory 'beamng.cad.dll'),$Destination)
