using System;
using System.IO;
using System.Linq;
using System.Collections;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Runtime.InteropServices;
using System.Runtime.InteropServices.ComTypes;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
public static class LimitStrapFixture {
 [DllImport("ole32.dll")] static extern int GetRunningObjectTable(int reserved,out IRunningObjectTable table);
 [DllImport("ole32.dll")] static extern int CreateBindCtx(int reserved,out IBindCtx context);
 public static ISldWorks Find(int pid){
  IRunningObjectTable table;IBindCtx context;GetRunningObjectTable(0,out table);CreateBindCtx(0,out context);
  IEnumMoniker list;table.EnumRunning(out list);var item=new IMoniker[1];
  try{while(list.Next(1,item,IntPtr.Zero)==0){try{string name;item[0].GetDisplayName(context,null,out name);if(name=="SolidWorks_PID_"+pid){object value;table.GetObject(item[0],out value);return (ISldWorks)value;}}finally{Marshal.ReleaseComObject(item[0]);}}return null;}
  finally{Marshal.ReleaseComObject(list);Marshal.ReleaseComObject(context);Marshal.ReleaseComObject(table);}
 }
 static object Get(object o,string n){return o.GetType().GetField(n).GetValue(o);}
 static void Set(object o,string n,object v){o.GetType().GetField(n).SetValue(o,v);}
 static object Call(object o,string n,params object[] a){return o.GetType().GetMethod(n,BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic).Invoke(o,a);}
 static object Create(Assembly code,string name,params object[] a){return Activator.CreateInstance(code.GetType("BeamNG.Cad."+name),BindingFlags.Instance|BindingFlags.Public|BindingFlags.NonPublic,null,a,null);}
 static void Check(bool ok,string label){if(!ok)throw new Exception(label);Console.WriteLine("PASS "+label);}
 static void Near(double[] actual,double[] expected,string label){Check(actual.Length==expected.Length && actual.Zip(expected,(a,b)=>Math.Abs(a-b)).Max()<1e-8,label+" actual="+string.Join(",",actual));}
 static object Static(Assembly code,string type,string method,params object[] args){
  return code.GetType("BeamNG.Cad.Preparation."+type).GetMethod(method,BindingFlags.Static|BindingFlags.Public|BindingFlags.NonPublic).Invoke(null,args);
 }
 public static void Finish(object instance){((ISldWorks)instance).ExitApp();}
 public static void Run(object instance,int pid,string dll,string folder){
  var app=(ISldWorks)instance;
  Check(app.GetProcessID()==pid,"owned process identity");
  var deadline=DateTime.UtcNow.AddSeconds(90);
  while(!app.StartupProcessCompleted && DateTime.UtcNow<deadline)Thread.Sleep(250);
  Check(app.StartupProcessCompleted,"startup complete");
  app.Visible=false;app.UserControl=false;
  var code=Assembly.LoadFrom(dll);
  var part=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart),0,0,0);
  Check(part!=null,"disposable part");
  Check(part.Extension.SelectByID2("Front Plane","PLANE",0,0,0,false,0,null,0),"sketch plane");
  part.SketchManager.InsertSketch(true);
  var sketch=(Sketch)part.GetActiveSketch2();Check(sketch!=null,"active sketch");
  part.SketchManager.AddToDB=true;
  try {Check(part.SketchManager.CreateCornerRectangle(0,0,0,.1,.1,0)!=null,"rectangular profile");}
  finally {part.SketchManager.AddToDB=false;}
  part.SketchManager.InsertSketch(true);
  part.ClearSelection2(true);
  Check(((Feature)sketch).Select2(false,0),"explicit profile selection");
  Check(part.FeatureManager.FeatureExtrusion2(true,false,false,0,0,.1,.1,false,false,false,false,0,0,false,false,false,false,false,true,true,0,0,false)!=null,"extrude block");
  int errors=0,warnings=0;
  string partPath=Path.Combine(folder,"block.SLDPRT"), asmPath=Path.Combine(folder,"fixture.SLDASM");
  Check(part.Extension.SaveAs(partPath,0,1,null,ref errors,ref warnings),"save part");
  var model=(ModelDoc2)app.NewDocument(app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly),0,0,0);
  var components=new Component2[2];
  for(int i=0;i<2;i++){
   var c=((AssemblyDoc)model).AddComponent5(partPath,0,"",false,"",0,0,0);
   if(c.IsFixed()){c.Select4(false,null,false);((AssemblyDoc)model).UnfixComponent();}
   c.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(new double[]{1,0,0,0,1,0,0,0,1,i*.4,0,0,1,0,0,0});
   c.Select4(false,null,false);((AssemblyDoc)model).FixComponent();components[i]=c;
  }
  Check(model.Extension.SaveAs(asmPath,0,1,null,ref errors,ref warnings),"save assembly");
  var path=asmPath+".beamng-project.json";
  var project=Static(code,"VehicleProject","CreateFresh",asmPath,path,Static(code,"MvpCatalog","Load"),"legacy");
  ((IList)Get(project,"Components")).Clear();
  var selection=Create(code,"Preparation.FrameSelection",app,model);
  var mounts=Create(code,"Preparation.MountAnchors",app,model);
  var strap=Create(code,"Preparation.LimitStrap");
  var references=new string[2];
  for(int i=0;i<2;i++){
   var c=components[i];model.ClearSelection2(true);Check(c.Select4(false,null,false),"select physical owner");
   var assignment=Call(selection,"Capture");var owner=Create(code,"Preparation.ComponentDefinition");
   var side=i==0?"A":"B";Set(owner,"Id","owner"+side);Set(owner,"Name","Block "+side);
   Set(owner,"CadSourceDocument",asmPath);
   Set(owner,"Selections",Get(assignment,"Selections"));Set(owner,"Configuration",Get(assignment,"Configuration"));Set(owner,"BodyIds",Call(selection,"BodyIds",assignment));
   ((IList)Get(project,"Components")).Add(owner);
   object info;var body=((object[])c.GetBodies3(0,out info)).Cast<Body2>().Single();
   var vertex=((object[])body.GetVertices()).Cast<Vertex>().OrderBy(v=>((double[])v.GetPoint()).Sum(x=>x*x)).First();
   model.ClearSelection2(true);Check(((Entity)vertex).Select4(false,null),"select actual vertex "+side);
   var anchor=((Array)Call(mounts,"CapturePoints",owner)).GetValue(0);
   Set(anchor,"Name","Pin "+side);((IList)Get(project,"Anchors")).Add(anchor);
   Set(strap,"Owner"+side,Get(owner,"Id"));Set(strap,"Anchor"+side,Get(anchor,"Id"));
   references[i]=(string)((IList)Get(anchor,"References"))[0];
   Near((double[])Get(anchor,"Position"),new[]{i*.4,0,0},"native pin "+side);
  }
  Set(strap,"TautLengthM",.45);Set(strap,"StiffnessNPerM",19000d);
  Static(code,"LimitStrap","Store",project,mounts,null,strap);
  var edited=Create(code,"Preparation.LimitStrap");
  foreach(var field in strap.GetType().GetFields())field.SetValue(edited,field.GetValue(strap));
  Set(edited,"StiffnessNPerM",20000d);
  Static(code,"LimitStrap","Store",project,mounts,strap,edited);
  strap=edited;
  var id=Get(strap,"Id");
  model.ClearSelection2(true);
  Check(model.Save3((int)swSaveAsOptions_e.swSaveAsOptions_Silent,ref errors,ref warnings),"save before reopen");
  app.CloseDoc(model.GetTitle());
  model=(ModelDoc2)app.OpenDoc6(asmPath,(int)swDocumentTypes_e.swDocASSEMBLY,(int)swOpenDocOptions_e.swOpenDocOptions_Silent,"",ref errors,ref warnings);
  Check(model!=null,"reopen assembly");
  project=Static(code,"VehicleProject","Load",path);strap=((IList)Get(project,"LimitStraps")).Cast<object>().Single();
  Check(id.Equals(Get(strap,"Id")),"persistent strap ID");
  mounts=Create(code,"Preparation.MountAnchors",app,model);
  var anchors=(IList)Get(project,"Anchors");
  foreach(var anchor in anchors)Set(anchor,"Position",new[]{9d,9d,9d});
  Call(strap,"Validate",project,mounts);
  for(int i=0;i<2;i++){
   Check(references[i]==(string)((IList)Get(anchors[i],"References"))[0],"persisted selection identity");
   Near((double[])Get(anchors[i],"Position"),new[]{i*.4,0,0},"resolved after reopen");
  }
  Check((double)Get(strap,"StiffnessNPerM")==20000,"edited stiffness persisted");
  var originalList=(IList)Get(project,"LimitStraps");
  var originalBytes=File.ReadAllBytes(path);
  var originalPosition=Get(anchors[0],"Position");
  var candidate=Create(code,"Preparation.LimitStrap");
  foreach(var field in strap.GetType().GetFields())field.SetValue(candidate,field.GetValue(strap));
  // Both occurrences reference the same part: matching the body name alone is insufficient.
  ((IList)Get(anchors[1],"References"))[0]=references[0];
  try {
   try{Static(code,"LimitStrap","Apply",project,mounts,strap,candidate);throw new Exception("Accepted mount from the other occurrence");}
   catch(TargetInvocationException ex){Check(ex.InnerException is InvalidOperationException,"foreign occurrence refused");}
   Check(Object.ReferenceEquals(originalList,Get(project,"LimitStraps")) &&
       Object.ReferenceEquals(originalPosition,Get(anchors[0],"Position")) &&
       originalBytes.SequenceEqual(File.ReadAllBytes(path)),"foreign occurrence preserves project and geometry");
  } finally {((IList)Get(anchors[1],"References"))[0]=references[1];}
  var competing=Static(code,"VehicleProject","Load",path);
  Set(((IList)Get(competing,"Components"))[0],"Name","independent edit");
  Call(competing,"Save");
  var newerBytes=File.ReadAllBytes(path);
  try {
   try{Static(code,"LimitStrap","Store",project,mounts,strap,candidate);throw new Exception("Stale strap saved");}
   catch(TargetInvocationException ex){Check(ex.GetBaseException().Message.Contains("stale_project"),"stale strap save refused");}
   Check(Object.ReferenceEquals(originalList,Get(project,"LimitStraps")) &&
       Object.ReferenceEquals(anchors,Get(project,"Anchors")) && Object.ReferenceEquals(originalPosition,Get(anchors[0],"Position")) &&
       newerBytes.SequenceEqual(File.ReadAllBytes(path)),"save refusal preserves live mount geometry and concurrent project");
  } finally {File.WriteAllBytes(path,originalBytes);}
  foreach(string refusal in new[]{"wrong owner","stale mount"}){
   if(refusal=="wrong owner")Set(candidate,"OwnerB","absent-owner");
   else {
    Set(candidate,"OwnerB",Get(strap,"OwnerB"));
    ((IList)Get(anchors[1],"References"))[0]=Convert.ToBase64String(new byte[]{1,2,3});
   }
   try{Static(code,"LimitStrap","Apply",project,mounts,strap,candidate);throw new Exception("Accepted "+refusal);}
   catch(TargetInvocationException ex){Check(ex.InnerException is InvalidOperationException,refusal+" refused by validation");}
   Check(Object.ReferenceEquals(originalList,Get(project,"LimitStraps")) && originalList.Count==1 &&
       Object.ReferenceEquals(strap,originalList[0]),refusal+" preserves original in-memory list and edit");
   Check(Object.ReferenceEquals(originalPosition,Get(anchors[0],"Position")) &&
       (string)Get(anchors[1],"Status")=="resolved",refusal+" preserves mount state");
   Check(originalBytes.SequenceEqual(File.ReadAllBytes(path)),refusal+" preserves saved bytes");
  }
  ((IList)Get(anchors[1],"References"))[0]=references[1];
  Static(code,"LimitStrap","Store",project,mounts,strap,null);
  Check(Get(Static(code,"VehicleProject","Load",path),"LimitStraps")==null,"removal persisted");
  Static(code,"LimitStrap","Store",project,mounts,null,strap);
  ((IList)Get(anchors[1],"References"))[0]=Convert.ToBase64String(new byte[]{1,2,3});
  var priorPosition=Get(anchors[1],"Position");
  var priorStatus=(string)Get(anchors[1],"Status");
  var priorFile=File.ReadAllBytes(path);
  try{Call(strap,"Validate",project,mounts);throw new Exception("Stale mount accepted");}
  catch(TargetInvocationException error){
   Check(error.InnerException is InvalidOperationException && error.InnerException.Message.Contains("Mount reference is missing"),
    "stale reference rejected during native resolution");
  }
  Check(Object.ReferenceEquals(priorPosition,Get(anchors[1],"Position")) &&
    (string)Get(anchors[1],"Status")==priorStatus && priorFile.SequenceEqual(File.ReadAllBytes(path)),
    "rejected resolution preserves the last resolved mount and saved project");
 }
}
