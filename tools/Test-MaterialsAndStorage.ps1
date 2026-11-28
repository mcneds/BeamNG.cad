param([string]$OutputDirectory=(Join-Path $PSScriptRoot '..\beamng.cad\bin\material-integration'))
$ErrorActionPreference='Stop'
$OutputDirectory=(Resolve-Path -LiteralPath $OutputDirectory).Path
Add-Type -ReferencedAssemblies @('System.Core','System.Xml','System.Xml.Linq') -TypeDefinition @'
using System;
using System.Collections;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Diagnostics;
using System.Xml.Linq;
public static class MaterialsStorageTest {
 static void Check(bool ok,string message){if(!ok)throw new Exception(message);Console.WriteLine("PASS "+message);}
 static object Catalogue(Type type,params string[] libraries){
  return Activator.CreateInstance(type,BindingFlags.Instance|BindingFlags.NonPublic,null,new object[]{libraries},null);
 }
 static object[] Choices(object catalogue){
  return ((IEnumerable)catalogue.GetType().GetMethod("GetChoices").Invoke(catalogue,null)).Cast<object>().ToArray();
 }
 static string Field(object item,string name){return (string)item.GetType().GetField(name).GetValue(item);}
 static void LibraryCatalogue(Assembly code,string root){
  var catalogueType=code.GetType("BeamNG.Cad.Preparation.MaterialDatabaseCatalog");
  var require=catalogueType.GetMethod("RequireAssignable");
  var custom=Path.Combine(root,"shop.sldmat");
  var other=Path.Combine(root,"supplier.sldmat");
  var content="<materials><classification name='Steel'><classification name='Tube'>"
   +"<material name='Fixture Steel'><physicalproperties><DENS value='7800'/></physicalproperties></material>"
   +"<material name='Duplicate'/><material name='duplicate'/></classification></classification></materials>";
  File.WriteAllText(custom,content);
  File.WriteAllText(other,"<materials><material name='Fixture Steel'/></materials>");
  var catalogue=Catalogue(catalogueType,custom,custom,other);
  var choices=Choices(catalogue);
  Check(choices.Length==2 && choices.All(c=>Field(c,"Name")=="Fixture Steel"),
   "catalogue excludes duplicate names within a library and retains the same name from distinct libraries");
  var choice=choices.Single(c=>Field(c,"Database")==custom);
  Check(Field(choice,"Category")=="Steel / Tube" && !string.IsNullOrEmpty(Field(choice,"EntryHash")),
   "custom material preserves its category and exact entry identity");
  Check((string)require.Invoke(catalogue,new[]{choice})==custom,
   "a custom material can be assigned even when it lacks calibration properties");
  var stamp=File.GetLastWriteTimeUtc(custom);
  File.WriteAllText(custom,content.Replace("7800","7900"));
  File.SetLastWriteTimeUtc(custom,stamp);
  bool stale=false;
  try{require.Invoke(catalogue,new[]{choice});}
  catch(TargetInvocationException e){stale=e.InnerException.Message.IndexOf("changed on disk",StringComparison.Ordinal)>=0;}
  Check(stale,"Apply rejects a changed entry even if the library metadata is unchanged");
  File.SetLastWriteTimeUtc(custom,stamp.AddSeconds(3));
  var refreshed=Choices(Catalogue(catalogueType,custom)).Single();
  Check(Field(refreshed,"EntryHash")!=Field(choice,"EntryHash"),"picker catalogue refreshes when library metadata changes");

  var duplicateFolder=Path.Combine(root,"duplicate");
  Directory.CreateDirectory(duplicateFolder);
  var ambiguous=Path.Combine(duplicateFolder,Path.GetFileName(custom));
  File.WriteAllText(ambiguous,content);
  catalogue=Catalogue(catalogueType,custom,ambiguous,other);
  Check(Field(Choices(catalogue).Single(),"Database")==other,"catalogue excludes both libraries with the same registered filename");
  bool ambiguousRejected=false;
  try{require.Invoke(catalogue,new[]{refreshed});}
  catch(TargetInvocationException e){ambiguousRejected=e.InnerException.Message.IndexOf("uniquely registered",StringComparison.Ordinal)>=0;}
  Check(ambiguousRejected,"an ambiguous library filename cannot be used by the native body setter");
 }
 static void MaterialExport(string directory,string body,string kind,string error){
  Directory.CreateDirectory(directory);
  File.WriteAllText(Path.Combine(directory,"geometry.json"),
   "{\"MaterialSource\":\"solidworks\",\"Meshes\":[{\"Id\":\""+body+"\",\"BodyKind\":\""+kind+"\"}]}");
  File.WriteAllText(Path.Combine(directory,"material-snapshot.json"),
   "{\"format\":\"solidworks-body-materials\",\"version\":1,\"units\":\"SI\",\"bodies\":[{\"body_id\":\""+body+
   "\",\"body\":\""+body+"\",\"component\":\"Fixture part\",\"error\":"+(error==null?"null":"\""+error+"\"")+"}]}");
 }
 static void PreparationMaterials(Assembly code,string root){
  var frame=Path.Combine(root,"frame");
  var sheet=Path.Combine(root,"sheet");
  var solid=Path.Combine(root,"solid");
  MaterialExport(frame,"Frame member","solid","No frame material");
  MaterialExport(sheet,"Sheet body","surface","No sheet material");
  MaterialExport(solid,"Current solid","solid",null);
  var project=Activator.CreateInstance(code.GetType("BeamNG.Cad.Preparation.VehicleProject"),true);
  var components=(IList)project.GetType().GetField("Components").GetValue(project);
  var componentType=code.GetType("BeamNG.Cad.Preparation.ComponentDefinition");
  Func<string,string,string,string,object> component=(name,directory,body,mode)=>{
   var value=Activator.CreateInstance(componentType,true);
   componentType.GetField("Name").SetValue(value,name);
   componentType.GetField("GeometryDirectory").SetValue(value,directory);
   componentType.GetField("FrameAttachment").SetValue(value,mode);
   ((IList)componentType.GetField("BodyIds").GetValue(value)).Add(body);
   return value;
  };
  components.Add(component("Welded sheet",sheet,"Sheet body","welded"));
  components.Add(component("Stale weld",solid,"Old solid","welded"));
  components.Add(component("Cosmetic part",null,"Visual body",null));
  var preflight=code.GetType("BeamNG.Cad.Preparation.ProjectMaterialAudit")
   .GetMethod("ReadPreparationIssues",BindingFlags.Static|BindingFlags.NonPublic);
  Func<bool,bool,string[]> issues=(checkFrame,checkWelds)=>
   (string[])preflight.Invoke(null,new object[]{frame,project,checkFrame,checkWelds});
  var all=issues(true,true);
  Check(all.Length==4 && all.Any(issue=>issue.Contains("Frame member: No frame material")) &&
   all.Any(issue=>issue.Contains("Sheet body: No sheet material")) &&
   all.Any(issue=>issue.Contains("Welded sheet: Set a positive material thickness")) &&
   all.Any(issue=>issue.Contains("Stale weld: assign one flat sheet")),
   "preparation reports all frame and welded material, thickness, and ownership issues");
  Check(issues(true,false).Single().Contains("No frame material") &&
   issues(false,true).Length==3 && issues(false,true).All(issue=>!issue.Contains("Frame member")),
   "material preflight supports separate frame and weld workflow checks");
 }
 public static void Run(string dll,string library,string root){
  var code=Assembly.LoadFrom(dll);
  var material=code.GetType("BeamNG.Cad.Preparation.BodyMaterial");
  var parse=code.GetType("BeamNG.Cad.Preparation.SolidWorksMaterials").GetMethod("ReadEntry",BindingFlags.Static|BindingFlags.NonPublic);
  var entry=XDocument.Load(library).Descendants().Single(e=>e.Name.LocalName=="material" && (string)e.Attribute("name")=="Plain Carbon Steel");
  var captured=Activator.CreateInstance(material,true);parse.Invoke(null,new object[]{entry,captured});
  Check((double)material.GetField("Density").GetValue(captured)==7800,"native library density is read exactly");
  Check((double)material.GetField("Young").GetValue(captured)==210e9,"native library Young modulus is read exactly");
  var derived=new XElement(entry);derived.Descendants().Single(e=>e.Name.LocalName=="GXY").Remove();
  var value=Activator.CreateInstance(material,true);parse.Invoke(null,new object[]{derived,value});
  Check(Math.Abs((double)material.GetField("Shear").GetValue(value)-210e9/(2*1.28))<.01,"missing shear modulus is derived and labelled");
  foreach(var property in new[]{"DENS","EX","SIGYLD","SIGXT"}){
   var bad=new XElement(entry);bad.Descendants().Single(e=>e.Name.LocalName==property).Remove();bool rejected=false;
   try{parse.Invoke(null,new object[]{bad,Activator.CreateInstance(material,true)});}catch(TargetInvocationException e){rejected=e.InnerException.Message.Contains(property);}
   Check(rejected,"missing "+property+" blocks calibration");
  }
  var storage=code.GetType("BeamNG.Cad.FramePipeline.BuildStorage");
  Directory.CreateDirectory(root);
  LibraryCatalogue(code,root);
  PreparationMaterials(code,root);
  var settingsType=code.GetType("BeamNG.Cad.UI.ExporterSettings");
  var path=Path.Combine(root,"settings.xml");var settings=Activator.CreateInstance(settingsType,new object[]{path});
  Check((string)settingsType.GetProperty("SaveBuildReports").GetValue(settings,null)=="false","full reports default off");
  var output=Path.Combine(root,"new build directory");
  settingsType.GetProperty("FrameOutput").SetValue(settings,output,null);settingsType.GetProperty("SaveBuildReports").SetValue(settings,"true",null);
  settingsType.GetMethod("Save").Invoke(settings,null);settings=Activator.CreateInstance(settingsType,new object[]{path});
  Check((string)settingsType.GetProperty("FrameOutput").GetValue(settings,null)==output && (string)settingsType.GetProperty("SaveBuildReports").GetValue(settings,null)=="true","directory and report preference persist");
  var start=new ProcessStartInfo();storage.GetMethod("ConfigureScratch").Invoke(null,new object[]{start,output});
  Check(Directory.Exists(start.EnvironmentVariables["TEMP"]) && start.EnvironmentVariables["TEMP"].StartsWith(output+Path.DirectorySeparatorChar),"worker scratch follows the selected build drive");
  Check(start.EnvironmentVariables["TEMP"]==start.EnvironmentVariables["TMP"],"child processes receive matching temp paths");
  bool invalid=false;try{storage.GetMethod("EnsureDirectory").Invoke(null,new object[]{"relative-build"});}catch(TargetInvocationException){invalid=true;}
  Check(invalid,"relative build directory rejected");
 }
}
'@
[MaterialsStorageTest]::Run((Join-Path $OutputDirectory 'beamng.cad.dll'),'C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\lang\english\sldmaterials\solidworks materials.sldmat',(Join-Path $OutputDirectory ('material-storage-test-'+[Guid]::NewGuid().ToString('N'))))
