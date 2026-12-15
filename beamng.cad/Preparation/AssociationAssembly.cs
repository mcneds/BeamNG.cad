using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using BeamNG.Cad.Diagnostics;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    // Independent native geometry. No Save Bodies / in-context features are inserted
    // into source documents, and no source document is ever saved or closed here.
    internal sealed partial class AssociationAssembly
    {
        [DataContract] internal sealed class Receipt
        {
            [DataMember] public string Format="beamng-association-assembly";
            [DataMember] public int Version=4;
            [DataMember] public string SourceProject,SourceDocument,Configuration,Assembly,Project;
            [DataMember] public string Status="incomplete";
            // Absent in older receipts, which always copied detailed finishes.
            [DataMember(EmitDefaultValue=false)] public bool? CopyDetailedAppearances;
            [DataMember] public List<Group> Groups=new List<Group>();
            [DataMember] public List<string> Notes=new List<string>();
            [DataMember] public List<ComponentDefinition> SourceComponents;
            [DataMember] public List<MvpTemplateChoice> SourceTemplates;
            [DataMember(EmitDefaultValue=false)] public Driveline SourceDriveline;
            [DataMember] public string PreviousAssembly;
        }
        [DataContract] internal sealed class Group
        {
            [DataMember] public string Id,Name,Part;
            [DataMember] public List<string> SourceBodies=new List<string>();
            [DataMember] public List<string> CopiedBodies=new List<string>();
            // Hidden reference bodies remain in the native part and in the copy map.
            [DataMember(EmitDefaultValue=false)] public List<string> HiddenSourceBodies;
            [DataMember] public Dictionary<string,string[]> Scopes=new Dictionary<string,string[]>();
            [DataMember] public string ComponentReference;
            [DataMember] public List<Group> Members=new List<Group>();
            // A reviewed replacement is owned by the companion. Root-source
            // assignment/geometry refresh must not overwrite it or its mates.
            [DataMember] public bool SourceOverride;
            [DataMember] public string SourceDocument,SourceProject,SourceConfiguration;
            // Native part copies retain local coordinates; ordinary body exports
            // bake the source instance transform into their geometry.
            [DataMember] public bool NativePartCopy,AppearanceSnapshot;
        }
        public sealed class Result
        {
            public ModelDoc2 Document;
            public VehicleProject Project;
            public string ReceiptPath;
            // Correlation for callers and native verification only; never saved
            // into CAD, the project, or its ownership/provenance receipt.
            public string DiagnosticOperationId;
        }
        private sealed class BodyCopy
        {
            public Body2 Geometry;
            public Dictionary<int,double[]> FaceColors=new Dictionary<int,double[]>();
            public ILookup<string,double[]> Finishes;
            public Dictionary<int,NativeAppearance> NativeFinishes=new Dictionary<int,NativeAppearance>();
            public ILookup<string,NativeAppearance> NativeKeys;
        }
        private readonly ISldWorks app;
        private readonly ModelDoc2 source;
        private readonly bool copyDetailedAppearances;
        private SolidWorksAppearances.Scene appearanceScene;
        // Moving-member replacement consumes copied parts, not an intermediate
        // assembly. Avoid creating a native document window only to destroy it.
        private bool copyPartsOnly;
        private int nextCopiedFaceId;
        private DiagnosticOperation diagnostics;
        private int? diagnosticComponentIndex,diagnosticBodyIndex;
        public AssociationAssembly(ISldWorks app,ModelDoc2 source):this(app,source,true){}
        internal AssociationAssembly(ISldWorks app,ModelDoc2 source,bool copyDetailedAppearances)
        {this.app=app;this.source=source;this.copyDetailedAppearances=copyDetailedAppearances;}
        private void Stage(DiagnosticStage stage)=>diagnostics?.Stage(stage,diagnosticComponentIndex,diagnosticBodyIndex);
        private T Native<T>(DiagnosticStage stage,Func<T> action)=>diagnostics==null?action():diagnostics.Native(stage,action,diagnosticComponentIndex,diagnosticBodyIndex);
        private void Native(DiagnosticStage stage,Action action)
        {
            if(diagnostics==null)action();else diagnostics.Native(stage,action,diagnosticComponentIndex,diagnosticBodyIndex);
        }
        private async Task<Result> WithDiagnostics(DiagnosticOperation operation,DiagnosticStage stage,Func<Task<Result>> action)
        {
            var ownsOperation=operation==null;
            var current=operation??DiagnosticLog.BeginOperation(DiagnosticOperationKind.CompanionCreation,DiagnosticSource.NativeCaller);
            var previous=diagnostics;var previousComponent=diagnosticComponentIndex;var previousBody=diagnosticBodyIndex;
            diagnostics=current;
            try
            {
                Stage(stage);
                var result=await action();
                if(result!=null)result.DiagnosticOperationId=current.Id;
                if(ownsOperation)current.Complete();
                return result;
            }
            catch(OperationCanceledException){if(ownsOperation)current.Cancel();throw;}
            catch(Exception error){if(ownsOperation)current.Fail(error);throw;}
            finally
            {
                diagnostics=previous;diagnosticComponentIndex=previousComponent;diagnosticBodyIndex=previousBody;
                if(ownsOperation)current.Dispose();
            }
        }
        private static string Reference(ModelDoc2 document,object entity)
        {
            var bytes=document.Extension.GetPersistReference3(entity) as byte[];
            if(bytes==null||bytes.Length==0)throw new InvalidOperationException("Native geometry has no persistent reference.");
            return Convert.ToBase64String(bytes);
        }
        private static string Key(ModelDoc2 document,Tuple<Component2,Body2> body)=>Reference(document,body.Item1)+"|"+Reference(document,body.Item2);
        private static string SafeName(string name)
        {
            var value=Regex.Replace(name??"Group","[^a-zA-Z0-9_-]+","_").Trim('_');
            return string.IsNullOrEmpty(value)?"Group":value.Substring(0,Math.Min(48,value.Length));
        }
        internal void Activate(ModelDoc2 document)
        {
            int error=0;var activated=Native(DiagnosticStage.ActivateDocument,()=>app.ActivateDoc3(document.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error));
            diagnostics?.ReturnCode(DiagnosticStage.ActivateDocument,error);
            if(activated==null||Native(DiagnosticStage.ValidateActivatedDocument,()=>app.IsSame(activated,document))!=(int)swObjectEquality.swObjectSame)
                throw new InvalidOperationException("Could not activate "+document.GetTitle()+" ("+error+").");
        }
        private static void Save(ModelDoc2 document,string path,DiagnosticOperation operation=null,int? componentIndex=null,int? bodyIndex=null)
        {
            int error=0,warning=0;
            Func<bool> save=()=>document.Extension.SaveAs(path,0,(int)swSaveAsOptions_e.swSaveAsOptions_Silent,null,ref error,ref warning);
            var saved=operation==null?save():operation.Native(DiagnosticStage.SaveDocumentAs,save,componentIndex,bodyIndex);
            operation?.ReturnCode(DiagnosticStage.SaveDocumentAs,error,warning);
            if(!saved||error!=0)
                throw new IOException("Could not save working CAD: "+path+" ("+error+").");
        }
        private void SaveGenerated(ModelDoc2 document,string path)=>Save(document,path,diagnostics,diagnosticComponentIndex,diagnosticBodyIndex);
        private void CloseGenerated(ModelDoc2 document)=>Native(DiagnosticStage.CloseGeneratedDocument,()=>app.CloseDoc(document.GetTitle()));
        private ModelDoc2 NewWorkingPart(string template,bool detailed)
        {
            var type=(int)swDocumentTypes_e.swDocPART;
            var visible=Native(DiagnosticStage.ReadDocumentVisibility,()=>app.GetDocumentVisible(type));
            try
            {
                Native(DiagnosticStage.SetDocumentVisibility,()=>app.DocumentVisible(detailed,type));
                return Native(DiagnosticStage.NewPartDocument,()=>(ModelDoc2)app.NewDocument(template,0,0,0));
            }
            finally { Native(DiagnosticStage.RestoreDocumentVisibility,()=>app.DocumentVisible(visible,type)); }
        }
        private ModelDoc2 OpenBackgroundPart(string path,ref int error,ref int warning)
        {
            var type=(int)swDocumentTypes_e.swDocPART;
            var visible=Native(DiagnosticStage.ReadDocumentVisibility,()=>app.GetDocumentVisible(type));
            var openError=error;var openWarning=warning;
            try
            {
                Native(DiagnosticStage.SetDocumentVisibility,()=>app.DocumentVisible(false,type));
                var document=Native(DiagnosticStage.OpenPartDocument,()=>(ModelDoc2)app.OpenDoc6(path,type,(int)swOpenDocOptions_e.swOpenDocOptions_Silent,"",ref openError,ref openWarning));
                diagnostics?.ReturnCode(DiagnosticStage.OpenPartDocument,openError,openWarning);
                return document;
            }
            finally
            {
                error=openError;warning=openWarning;
                Native(DiagnosticStage.RestoreDocumentVisibility,()=>app.DocumentVisible(visible,type));
            }
        }
        private static IEnumerable<Tuple<string,FrameAssignment,string>> Scopes(ComponentDefinition c)
        {
            if(c.Selections?.Count>0)yield return Tuple.Create("cad",new FrameAssignment {Configuration=c.Configuration,Selections=c.Selections},c.CadSourceDocument);
            if(c.AppearanceSelections?.Count>0)yield return Tuple.Create("appearance",new FrameAssignment {Configuration=c.AppearanceConfiguration,Selections=c.AppearanceSelections},c.AppearanceSourceDocument);
            foreach(var piece in c.AppearanceCoilover?.Pieces??new List<CoiloverMeshAssignment>())
                if(piece.Selections?.Count>0)yield return Tuple.Create("coilover:"+piece.Kind,CoiloverAppearance.Assignment(piece),piece.SourceDocument);
        }
        private static double[] Color(VisualAppearance appearance)=>new[]{appearance.BaseColor[0],appearance.BaseColor[1],appearance.BaseColor[2],.3,.8,.3,1-appearance.Roughness,1-appearance.BaseColor[3],0};
        private static string FaceKey(Face2 face)=>string.Join("|",((double[])face.GetBox()).Concat(new[]{face.GetArea()}).Select(x=>Math.Round(x,9).ToString("G17",CultureInfo.InvariantCulture)));
        private BodyCopy CopyBody(Tuple<Component2,Body2> pair,Dictionary<RenderMaterial,NativeAppearance> native,List<string> notes,
            Action<int,int> capturingFace)
        {
            // Rebind detached appearances/materials to destination entities rather
            // than carrying native attributes owned by the source document.
            var copy=Native(DiagnosticStage.CopyBody,()=>(Body2)pair.Item2.Copy2(false));
            if(copy==null)throw new InvalidOperationException("Could not copy body "+pair.Item2.Name);
            try
            {
                return Native(DiagnosticStage.CaptureBodyAppearances,()=>
                {
                    // Match in the unchanged part coordinates before applying placement.
                    // Never stamp face IDs or appearance properties on the source body.
                    var reader=new SolidWorksAppearances(app,pair.Item1,pair.Item2,appearanceScene);
                    var colors=((object[])pair.Item2.GetFaces()).Cast<Face2>().ToLookup(FaceKey);
                    var result=new BodyCopy {Geometry=copy};
                    var capturedFaces=new List<Tuple<Face2,double[],NativeAppearance>>();
                    var faces=(object[])copy.GetFaces();
                    for(var index=0;index<faces.Length;index++)
                    {
                        capturingFace(index+1,faces.Length);
                        var face=(Face2)faces[index];
                        var originals=colors[FaceKey(face)].ToArray();var matches=originals.Select(reader.Read).ToArray();
                        var faceId=++nextCopiedFaceId;
                        face.SetFaceId(faceId); // Unique throughout this generated part, never on source geometry.
                        if(matches.Length>0&&matches.All(a=>SolidWorksAppearances.Same(a,matches[0])))
                        {
                            var color=Color(matches[0]);result.FaceColors.Add(faceId,color);NativeAppearance captured=null;
                            var finish=copyDetailedAppearances?reader.ReadNative(originals[0]):null;
                            if(finish!=null)
                            {
                                if(!native.TryGetValue(finish,out captured))
                                    native.Add(finish,captured=new NativeAppearance(finish));
                                result.NativeFinishes.Add(faceId,captured);
                            }
                            capturedFaces.Add(Tuple.Create(face,color,captured));
                        }
                        else notes.Add(pair.Item1.Name2+" / "+pair.Item2.Name+": an ambiguous face finish kept its native copied appearance.");
                    }
                    if(!Native(DiagnosticStage.TransformCopiedBody,()=>pair.Item1.Transform2==null||copy.ApplyTransform(pair.Item1.Transform2)))throw new InvalidOperationException("Could not preserve body placement: "+pair.Item2.Name);
                    // Temporary bodies do not reliably retain visual property setters.
                    // Keep the captured values in managed data until the native part exists.
                    // Temporary/imported face IDs can be cleared by SolidWorks.
                    // Retain the captured face wrappers through placement instead
                    // of rebuilding these lookups from IDs that may now be zero.
                    result.Finishes=capturedFaces.ToLookup(f=>FaceKey(f.Item1),f=>f.Item2);
                    result.NativeKeys=capturedFaces.Where(f=>f.Item3!=null).ToLookup(f=>FaceKey(f.Item1),f=>f.Item3);
                    return result;
                });
            }
            catch{Native(DiagnosticStage.ReleaseCopiedBody,()=>Marshal.ReleaseComObject(copy));throw;}
        }
        private static void ClearArtifacts(ComponentDefinition c)
        {
            c.GeometryDirectory=null;c.AppearanceDirectory=null;c.AppearancePackageState=null;c.AppearancePackageError=null;
            foreach(var piece in c.AppearanceCoilover?.Pieces??new List<CoiloverMeshAssignment>())piece.GeometryDirectory=null;
        }
        public Task<Result> Create(VehicleProject project,string folder,Action<int,string> progress,CancellationToken token)=>Create(project,folder,progress,token,null);
        internal Task<Result> Create(VehicleProject project,string folder,Action<int,string> progress,CancellationToken token,DiagnosticOperation operation)=>
            WithDiagnostics(operation,DiagnosticStage.CreateCompanion,()=>CreateCore(project,folder,progress,token));
        private async Task<Result> CreateCore(VehicleProject project,string folder,Action<int,string> progress,CancellationToken token)
        {
            var selection=Native(DiagnosticStage.ValidateDocument,()=>{var value=new FrameSelection(app,source,true);value.ValidateDocument();return value;});
            if(!Native(DiagnosticStage.ValidateDocument,()=>ComponentAssignments.SameDocument(project.SourceDocument,selection.Document)))throw new InvalidOperationException("This project belongs to another assembly.");
            // Freeze the saved project, with no modification of the caller's objects.
            Stage(DiagnosticStage.ReadProjectSnapshot);
            var snapshot=VehicleProject.Load(project.FilePath);
            appearanceScene=Native(DiagnosticStage.CaptureAppearanceScene,()=>new SolidWorksAppearances.Scene(source));
            foreach(var c in snapshot.Components)foreach(var scope in Scopes(c))
            {
                Native(DiagnosticStage.ValidateDocument,()=>
                {
                    if(!string.IsNullOrEmpty(scope.Item3)&&!ComponentAssignments.SameDocument(scope.Item3,selection.Document))
                        throw new InvalidOperationException(c.Name+": this assignment comes from another CAD document. Reassign it in the active assembly before making a working copy.");
                    if(scope.Item2.Configuration!=selection.Configuration)throw new InvalidOperationException(c.Name+": activate its assigned configuration before making a working copy.");
                });
            }
            if(!snapshot.Components.Any(c=>Scopes(c).Any()))throw new InvalidOperationException("Assign CAD geometry to at least one group first.");
            var partTemplate=Native(DiagnosticStage.ReadDocumentTemplates,()=>app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart));
            var assemblyTemplate=Native(DiagnosticStage.ReadDocumentTemplates,()=>app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplateAssembly));
            if(!File.Exists(partTemplate)||!File.Exists(assemblyTemplate))throw new InvalidOperationException("Set default SolidWorks part and assembly templates first.");
            Stage(DiagnosticStage.PrepareCompanionFolder);
            folder=Path.GetFullPath(folder);
            if(Directory.Exists(folder)||File.Exists(folder))throw new IOException("Choose a new working folder. Existing files are preserved.");
            var suffix=Guid.NewGuid().ToString("N").Substring(0,8);
            var path=Path.Combine(folder,SafeName(Path.GetFileNameWithoutExtension(Native(DiagnosticStage.ValidateDocument,()=>source.GetPathName())))+"_working_"+suffix+".SLDASM");
            if(path.Length>220)throw new IOException("Choose a shorter working folder path for native CAD files.");
            Directory.CreateDirectory(folder);
            var baseline=VehicleProject.Load(project.FilePath);
            var receipt=Native(DiagnosticStage.ValidateDocument,()=>new Receipt {SourceProject=project.FilePath,SourceDocument=selection.Document,Configuration=selection.Configuration,Assembly=path,Project=VehicleProject.PathFor(path),SourceComponents=baseline.Components,SourceTemplates=baseline.MvpTemplates,SourceDriveline=baseline.Driveline?.Copy()});
            receipt.CopyDetailedAppearances=copyDetailedAppearances;
            receipt.Notes.Add(copyDetailedAppearances
                ?"Independent geometry snapshot. Native face appearances, exposed finish/mapping properties and available texture assets are copied; decals are not transferred. Native physical material assignments are copied separately."
                :"Independent geometry snapshot with basic face colours. Detailed render finishes and texture assets are not transferred. Native physical material assignments are copied separately.");
            var receiptPath=Path.Combine(folder,"working-assembly.json");Stage(DiagnosticStage.SaveCompanionReceipt);JsonFile.Write(receiptPath,receipt);
            var owned=new List<ModelDoc2>();ModelDoc2 assembly=null;
            var success=false;
            try
            {
                var quiet=Native(DiagnosticStage.BeginMaterialUi,()=>new MaterialUiUpdateScope(app));
                try
                {
                    Native(DiagnosticStage.CoverDocumentTransitions,quiet.CoverDocumentTransitions);
                    void ReportProgress(int value,string message)
                    {
                        quiet.SetStatus(message);
                        progress?.Invoke(value,message);
                    }
                    for(var index=0;index<snapshot.Components.Count;index++)
                    {
                        token.ThrowIfCancellationRequested();var c=snapshot.Components[index];
                        diagnosticComponentIndex=index;diagnosticBodyIndex=null;
                        void Report(string stage)=>ReportProgress(index*80/snapshot.Components.Count,c.Name+" · "+stage);
                        var faceProgress=Stopwatch.StartNew();
                        void ReportFace(string stage,int face,int total,bool boundary)
                        {
                            if(!boundary&&faceProgress.ElapsedMilliseconds<100)return;
                            Report(stage+" · face "+face+" of "+total);
                            faceProgress.Restart();
                        }
                        Stage(DiagnosticStage.ResolveAssignments);
                        Report("resolving assignments (group "+(index+1)+" of "+snapshot.Components.Count+")");
                        Activate(source);
                        var group=new Group {Id=c.Id,Name=c.Name};
                        var unique=new Dictionary<string,Tuple<Component2,Body2>>();
                        foreach(var scope in Scopes(c))
                        {
                            Native(DiagnosticStage.SnapshotAssignedBodies,()=>
                            {
                                var bodies=selection.SnapshotBodies(scope.Item2);var keys=new List<string>();
                                foreach(var pair in bodies){var key=Key(source,pair);unique[key]=pair;keys.Add(key);}
                                group.Scopes.Add(scope.Item1,keys.ToArray());
                            });
                        }
                        ClearArtifacts(c);
                        if(unique.Count==0){receipt.Notes.Add(c.Name+": unassigned group retained without geometry.");continue;}
                        group.Part=Path.Combine(folder,(index+1).ToString("D3")+"_"+SafeName(c.Name)+"_"+suffix+".SLDPRT");
                        var copies=new List<Tuple<string,BodyCopy,BodyMaterial>>();
                        nextCopiedFaceId=0;
                        try
                        {
                            var materials=new SolidWorksMaterials(app);
                            var native=new Dictionary<RenderMaterial,NativeAppearance>();
                            foreach(var pair in unique)
                            {
                                token.ThrowIfCancellationRequested();
                                diagnosticBodyIndex=copies.Count;
                                var bodyNumber=copies.Count+1;
                                var bodyStage="body "+bodyNumber+" of "+unique.Count;
                                if(copies.Count%16==0||bodyNumber==unique.Count)
                                    Report("copying "+bodyStage);
                                var material=Native(DiagnosticStage.ReadBodyMaterial,()=>materials.Read(pair.Value.Item1,pair.Value.Item2,pair.Key));
                                // Preserve a missing/unsupported assignment as such, never substitute steel.
                                if(material.Error!=null)receipt.Notes.Add(c.Name+" / "+pair.Value.Item2.Name+": "+material.Error);
                                var captureStage="capturing appearances · "+bodyStage;
                                var copy=CopyBody(pair.Value,native,receipt.Notes,
                                    (face,total)=>ReportFace(captureStage,face,total,bodyNumber==1&&face==1));
                                copies.Add(Tuple.Create(pair.Key,copy,material));
                            }
                            diagnosticBodyIndex=null;
                            // Give detailed render materials a view on the destination part.
                            // Keep basic-colour copies in the background.
                            var part=NewWorkingPart(partTemplate,copyDetailedAppearances)??throw new InvalidOperationException("Could not create working part.");owned.Add(part);
                            if(Native(DiagnosticStage.ValidatePartTemplate,()=>(((PartDoc)part).GetBodies2((int)swBodyType_e.swAllBodies,false) as object[])?.Length>0))
                                throw new InvalidOperationException("Choose an empty default part template before creating a working assembly.");
                            Native(DiagnosticStage.ClearPartMaterial,()=>((PartDoc)part).SetMaterialPropertyName2(part.ConfigurationManager.ActiveConfiguration.Name,"",""));
                            var bodyIndex=0;var imported=new List<Tuple<string,BodyCopy>>();
                            foreach(var copy in copies)
                            {
                                token.ThrowIfCancellationRequested();
                                diagnosticBodyIndex=bodyIndex;
                                if(bodyIndex%16==0||bodyIndex+1==copies.Count)
                                    Report("importing body "+(bodyIndex+1)+" of "+copies.Count);
                                var feature=Native(DiagnosticStage.ImportBody,()=>((PartDoc)part).CreateFeatureFromBody3(copy.Item2.Geometry,false,(int)swCreateFeatureBodyOpts_e.swCreateFeatureBodyCheck) as Feature);
                                if(feature==null)throw new InvalidOperationException(c.Name+": native body import failed.");
                                var body=Native(DiagnosticStage.ReadImportedBody,()=>(Body2)feature.GetBody());
                                if(body==null)throw new InvalidOperationException(c.Name+": imported feature has no body.");
                                var bodyName="TaggedBody_"+(++bodyIndex).ToString("D4");
                                Native(DiagnosticStage.NameImportedBody,()=>{body.Name=bodyName;if(body.Name!=bodyName)throw new InvalidOperationException("Native body name was not retained.");});
                                group.SourceBodies.Add(copy.Item1);group.CopiedBodies.Add(bodyName);
                                if(!string.IsNullOrWhiteSpace(copy.Item3.Name)&&!string.IsNullOrWhiteSpace(copy.Item3.Database))
                                {
                                    if(!Native(DiagnosticStage.ApplyBodyMaterial,()=>body.Select2(false,null)))throw new InvalidOperationException("Could not select imported body for material assignment.");
                                    var applied=Native(DiagnosticStage.ApplyBodyMaterial,()=>body.SetMaterialProperty(part.ConfigurationManager.ActiveConfiguration.Name,Path.GetFileName(copy.Item3.Database),copy.Item3.Name));
                                    string db;var assigned=Native(DiagnosticStage.VerifyBodyMaterial,()=>body.GetMaterialPropertyName(part.ConfigurationManager.ActiveConfiguration.Name,out db));
                                    if(applied!=1||assigned!=copy.Item3.Name)throw new InvalidOperationException(c.Name+": could not preserve physical material "+copy.Item3.Name+" (status "+applied+")");
                                    Native(DiagnosticStage.ClearSelection,()=>part.ClearSelection2(true));
                                }
                                imported.Add(Tuple.Create(bodyName,copy.Item2));
                            }
                            // Commit imported topology before binding appearances.
                            diagnosticBodyIndex=null;
                            Report("saving imported geometry");
                            Native(DiagnosticStage.ClearSelection,()=>part.ClearSelection2(true));
                            Native(DiagnosticStage.RebuildDocument,()=>part.ForceRebuild3(false));SaveGenerated(part,group.Part);
                            if(copyDetailedAppearances)Activate(part);
                            var savedBodies=Native(DiagnosticStage.ReadSavedBodies,()=>((object[])((PartDoc)part).GetBodies2((int)swBodyType_e.swAllBodies,false))
                                .Cast<Body2>().ToDictionary(b=>b.Name));
                            // Restore visual finishes after all body imports and
                            // physical material assignments have completed.
                            Report("matching appearances on "+imported.Count+" bodies");
                            var nativeFaces=new Dictionary<NativeAppearance,List<Face2>>();
                            for(var importedIndex=0;importedIndex<imported.Count;importedIndex++)
                            {
                                token.ThrowIfCancellationRequested();
                                diagnosticBodyIndex=importedIndex;
                                Native(DiagnosticStage.MatchBodyAppearances,()=>
                                {
                                    var importedBody=imported[importedIndex];
                                    var body=savedBodies[importedBody.Item1];var copied=importedBody.Item2;var finishes=copied.Finishes;
                                    var facesOnBody=(object[])body.GetFaces();
                                    var matchStage="matching appearances · body "+(importedIndex+1)+" of "+imported.Count;
                                    for(var faceIndex=0;faceIndex<facesOnBody.Length;faceIndex++)
                                    {
                                        ReportFace(matchStage,faceIndex+1,facesOnBody.Length,importedIndex==0&&faceIndex==0);
                                        var face=(Face2)facesOnBody[faceIndex];
                                        var key=FaceKey(face);
                                        if(copied.FaceColors.TryGetValue(face.GetFaceId(),out var color))face.MaterialPropertyValues=color;
                                        else
                                        {
                                            var values=finishes[key].ToArray();
                                            if(values.Length>0&&values.All(v=>v.SequenceEqual(values[0])))face.MaterialPropertyValues=values[0];
                                            else receipt.Notes.Add(c.Name+" / "+body.Name+": an imported face finish could not be mapped uniquely.");
                                        }
                                        if(!copyDetailedAppearances)continue;
                                        if(!copied.NativeFinishes.TryGetValue(face.GetFaceId(),out var finish))
                                        {
                                            var candidates=copied.NativeKeys[key].Distinct().ToArray();
                                            if(candidates.Length==1)finish=candidates[0];
                                        }
                                        if(finish!=null)
                                        {
                                            // Earlier finishes can rebuild the part before this face is
                                            // passed to RenderMaterial.AddEntity. Keep a rebuild-safe face
                                            // for this open document only, never in the saved receipt.
                                            if(!nativeFaces.TryGetValue(finish,out var faces))nativeFaces.Add(finish,faces=new List<Face2>());
                                            faces.Add(((IEntity)face).GetSafeEntity() as Face2??
                                                throw new InvalidOperationException("Cannot retain the imported face for detailed appearance transfer."));
                                        }
                                    }
                                });
                            }
                            diagnosticBodyIndex=null;
                            var appearanceIndex=0;
                            foreach(var finish in nativeFaces)
                            {
                                token.ThrowIfCancellationRequested();
                                var stage="appearance "+(++appearanceIndex)+" of "+nativeFaces.Count;
                                var faceCount=finish.Value.Count;
                                Report("preparing "+stage);
                                var applyStage="applying "+stage;
                                Stage(DiagnosticStage.ApplyNativeAppearance);
                                finish.Key.ApplyWithProgress(part,finish.Value,folder,receipt.Notes,
                                    face=>ReportFace(applyStage,face,faceCount,face==1||face==faceCount),
                                    ()=>Report("registering "+stage),diagnostics,diagnosticComponentIndex,appearanceIndex-1,token,app);
                            }
                            if(nativeFaces.Count>0)
                            {
                                Report("refreshing graphics");
                                Native(DiagnosticStage.RefreshRenderMaterials,()=>part.Extension.UpdateRenderMaterialsInSceneGraph(true));
                                Native(DiagnosticStage.SetDocumentSaveFlag,part.SetSaveFlag);
                            }
                            Report("saving appearances");
                            Native(DiagnosticStage.ClearSelection,()=>part.ClearSelection2(true));int finishError=0,finishWarning=0;
                            var finishSaved=Native(DiagnosticStage.SaveDocument,()=>part.Save3((int)swSaveAsOptions_e.swSaveAsOptions_Silent,ref finishError,ref finishWarning));
                            diagnostics?.ReturnCode(DiagnosticStage.SaveDocument,finishError,finishWarning);
                            if(!finishSaved||finishError!=0)
                                throw new IOException("Could not save copied appearances: "+group.Part+" ("+finishError+").");
                            // Closing an active generated part makes SolidWorks
                            // destroy its window and implicitly choose the next
                            // document in one native callback. Activate the stable
                            // source first, then close the now inactive copy.
                            Report("closing working part");
                            Activate(source);
                            CloseGenerated(part);owned.Remove(part);
                            receipt.Groups.Add(group);Stage(DiagnosticStage.SaveCompanionReceipt);JsonFile.Write(receiptPath,receipt);
                        }
                        finally
                        {
                            for(var copyIndex=0;copyIndex<copies.Count;copyIndex++)
                            {
                                diagnosticBodyIndex=copyIndex;
                                var copy=copies[copyIndex];Native(DiagnosticStage.ReleaseCopiedBody,()=>Marshal.ReleaseComObject(copy.Item2.Geometry));
                            }
                            diagnosticBodyIndex=null;
                        }
                        await Task.Yield();
                    }
                    diagnosticComponentIndex=null;diagnosticBodyIndex=null;
                    token.ThrowIfCancellationRequested();
                    if(copyPartsOnly)
                    {
                        receipt.Status="parts_completed";Stage(DiagnosticStage.SaveCompanionReceipt);JsonFile.Write(receiptPath,receipt);
                        JsonFile.Write(Path.Combine(folder,"appearance-provenance.json"),receipt);success=true;
                        progress?.Invoke(100,"Moving member parts copied");
                        return new Result {ReceiptPath=receiptPath};
                    }
                    ReportProgress(82,"Assembling tagged groups");
                    assembly=Native(DiagnosticStage.NewAssemblyDocument,()=>(ModelDoc2)app.NewDocument(assemblyTemplate,0,0,0))??throw new InvalidOperationException("Could not create working assembly.");owned.Add(assembly);
                    if(Native(DiagnosticStage.ValidateAssemblyTemplate,()=>(((AssemblyDoc)assembly).GetComponents(false) as object[])?.Length>0))
                        throw new InvalidOperationException("Choose an empty default assembly template before creating a working assembly.");
                    SaveGenerated(assembly,path);
                    var newSelection=new FrameSelection(app,assembly,true);
                    var configuration=Native(DiagnosticStage.ReadAssemblyConfiguration,()=>assembly.ConfigurationManager.ActiveConfiguration.Name);
                    var instances=new Dictionary<string,Component2>();
                    for(var groupIndex=0;groupIndex<receipt.Groups.Count;groupIndex++)
                    {
                        token.ThrowIfCancellationRequested();int error=0,warning=0;
                        diagnosticComponentIndex=groupIndex;
                        var group=receipt.Groups[groupIndex];
                        ReportProgress(82,group.Name+" · inserting group "+(groupIndex+1)+" of "+receipt.Groups.Count);
                        var part=OpenBackgroundPart(group.Part,ref error,ref warning);
                        if(part==null)throw new IOException("Could not load working part: "+group.Part);owned.Add(part);
                        Activate(assembly);
                        var instance=Native(DiagnosticStage.InsertAssemblyComponent,()=>((AssemblyDoc)assembly).AddComponent5(group.Part,0,"",false,"",0,0,0))??throw new InvalidOperationException("Could not insert "+group.Name);
                        Native(DiagnosticStage.PlaceAssemblyComponent,()=>{instance.Transform2=(MathTransform)((MathUtility)app.GetMathUtility()).CreateTransform(new[]{1d,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0});});
                        Native(DiagnosticStage.FixAssemblyComponent,()=>
                        {
                            assembly.ClearSelection2(true);if(!instance.Select4(false,null,false))throw new InvalidOperationException("Could not fix "+group.Name);
                            ((AssemblyDoc)assembly).FixComponent();
                        });
                        instances.Add(group.Id,instance);
                        CloseGenerated(part);owned.Remove(part);
                    }
                    diagnosticComponentIndex=null;
                    Activate(assembly);SaveGenerated(assembly,path);Native(DiagnosticStage.ClearSelection,()=>assembly.ClearSelection2(true));
                    for(var groupIndex=0;groupIndex<receipt.Groups.Count;groupIndex++)
                    {
                        diagnosticComponentIndex=groupIndex;
                        Native(DiagnosticStage.RebindAssignments,()=>
                        {
                            var group=receipt.Groups[groupIndex];
                            ReportProgress(82,group.Name+" · rebinding group "+(groupIndex+1)+" of "+receipt.Groups.Count);
                            var c=snapshot.Components.Single(item=>item.Id==group.Id);var instance=instances[group.Id];
                            group.ComponentReference=Reference(assembly,instance);
                            object info;var bodies=((object[])instance.GetBodies3((int)swBodyType_e.swAllBodies,out info)).Cast<Body2>().ToDictionary(b=>b.Name);
                            foreach(var scope in group.Scopes)
                            {
                                var refs=scope.Value.Select(key=>{
                                    var body=bodies[group.CopiedBodies[group.SourceBodies.IndexOf(key)]];
                                    return new SelectionReference {Kind="body",Name=group.Name+" / "+body.Name,Reference=Reference(assembly,body),ComponentReference=Reference(assembly,instance)};
                                }).ToList();
                                var ids=newSelection.BodyIds(new FrameAssignment {Configuration=configuration,Selections=refs});
                                if(scope.Key=="cad")
                                {
                                    CoiloverMassMaterial.RemapCopiedBodies(c,scope.Value,ids);
                                    WheelBodyRole.RemapCopiedBodies(c,scope.Value,ids);
                                    c.Selections=refs;c.BodyIds=ids;c.Configuration=configuration;c.CadSourceDocument=path;
                                }
                                else if(scope.Key=="appearance"){c.AppearanceSelections=refs;c.AppearanceConfiguration=configuration;c.AppearanceSourceDocument=path;c.AppearancePackageState="pending";}
                                else {var piece=c.AppearanceCoilover.Pieces.Single(p=>"coilover:"+p.Kind==scope.Key);piece.Selections=refs;piece.BodyIds=ids;piece.SourceDocument=path;piece.Configuration=configuration;c.AppearancePackageState="pending";}
                            }
                        });
                    }
                    diagnosticComponentIndex=null;
                    token.ThrowIfCancellationRequested();ReportProgress(95,"Saving working assignments");
                    // New documents invalidate native face references and build provenance.
                    // Keep names/IDs/connection topology and recorded positions for explicit repair.
                    foreach(var anchor in snapshot.Anchors){anchor.Status="needs_repair";anchor.References.Clear();anchor.BodyReferences?.Clear();anchor.ComponentReference=null;}
                    if(snapshot.Anchors.Count>0)receipt.Notes.Add(snapshot.Anchors.Count+" mounting points retained with their connections and recorded coordinates; use Repair selected point to bind them to the copied CAD.");
                    var copyProject=VehicleProject.Open(path);
                    copyProject.Components=snapshot.Components;copyProject.Anchors=snapshot.Anchors;copyProject.Connections=snapshot.Connections;copyProject.MvpTemplates=snapshot.MvpTemplates;
                    foreach(var component in copyProject.Components)
                    {
                        var procedure=component.AppearanceCoilover?.Procedure;
                        if(procedure==null)continue;
                        procedure.Picks.Clear();
                        procedure.NativeState=null;
                        if(procedure.Enabled)CoiloverAppearance.Pending(component);
                    }
                    copyProject.JointWorkspace=snapshot.JointWorkspace.WithoutMateScan(snapshot.Anchors);
                    copyProject.Driveline=snapshot.Driveline?.Copy();
                    copyProject.JointWorkspace.Invalidate(snapshot.Components.Select(c=>c.Id),"Copied CAD needs new native joint references");
                    // A reviewed definition is editable input, but its old source identities are not acceptance evidence.
                    if(File.Exists(snapshot.TemplateDefinitionPath))
                    {
                        copyProject.TemplateDefinitionPath=Path.Combine(folder,"template-definition.json");File.Copy(snapshot.TemplateDefinitionPath,copyProject.TemplateDefinitionPath);
                        receipt.Notes.Add("Template definition copied for review. Recheck its hardpoints and recalibrate against this CAD before generating physics.");
                    }
                    var profile=FramePipeline.ModProfile.Load(project.ProfilePath);
                    if(!File.Exists(profile.PreviewImage))profile.PreviewImage="";
                    profile.Save(copyProject.ProfilePath);
                    foreach(var c in copyProject.Components.Where(c=>c.Template=="calibrated_frame"&&c.Selections.Count>0))
                        PreparationFile.Load(path).Save(new FrameAssignment {Id=c.Id,Configuration=configuration,Selections=c.Selections,Hull=c.Hull});
                    Stage(DiagnosticStage.SaveCompanionProject);
                    copyProject.Save();SaveGenerated(assembly,path);
                    receipt.Status="completed";Stage(DiagnosticStage.SaveCompanionReceipt);JsonFile.Write(receiptPath,receipt);
                    JsonFile.Write(Path.Combine(folder,"appearance-provenance.json"),receipt);success=true;
                    var result=new Result {Document=assembly,Project=copyProject,ReceiptPath=receiptPath};
                    var splitOwners=copyProject.Components.Where(c=>CoiloverAppearance.Active(c)&&AssignedCoiloverMembers(c)!=null).Select(c=>c.Id).ToArray();
                    foreach(var c in copyProject.Components.Where(c=>CoiloverAppearance.Active(c)&&!CoiloverAppearance.IsProcedural(c)&&AssignedCoiloverMembers(c)==null))
                        receipt.Notes.Add(c.Name+": moving pieces remain combined because housing/shaft/spring assignments do not partition every physical body. Review Moving members.");
                    JsonFile.Write(receiptPath,receipt);
                    for(var i=0;i<splitOwners.Length;i++)
                    {
                        token.ThrowIfCancellationRequested();var owner=result.Project.Components.Single(c=>c.Id==splitOwners[i]);
                        var members=AssignedCoiloverMembers(owner);
                        result.Project.JointWorkspace.Members.RemoveAll(m=>m.ComponentId==owner.Id);
                        result.Project.JointWorkspace.Members.AddRange(members);result.Project.Save();
                        var index=i;
                        Stage(DiagnosticStage.SplitMovingMembers);
                        result=await new AssociationAssembly(app,result.Document,copyDetailedAppearances).SplitMembers(result.Project,receiptPath,owner.Id,
                            (value,message)=>progress?.Invoke(95+(index*5+value*5/100)/splitOwners.Length,message),token,diagnostics);
                        assembly=result.Document;
                    }
                    progress?.Invoke(100,"Working assembly ready"+(splitOwners.Length==0?"":"; coilover moving pieces separated"));
                    return result;
                }
                finally { Native(DiagnosticStage.RestoreMaterialUi,quiet.Dispose); }
            }
            finally
            {
                diagnosticComponentIndex=null;diagnosticBodyIndex=null;
                if(!success)
                {
                    Stage(DiagnosticStage.CleanupGeneratedDocuments);
                    foreach(var document in owned.AsEnumerable().Reverse())try{CloseGenerated(document);}catch{}
                    Stage(DiagnosticStage.RestoreSourceDocument);
                    Activate(source);
                }
                else if(assembly!=null)
                {
                    Stage(DiagnosticStage.FinalizeCompanion);
                    Activate(assembly);
                    Native(DiagnosticStage.SetIsometricView,()=>assembly.ShowNamedView2("*Isometric",7));
                    Native(DiagnosticStage.ZoomToFit,assembly.ViewZoomtofit2);
                    Native(DiagnosticStage.GraphicsRedraw,assembly.GraphicsRedraw2);
                }
                else {Stage(DiagnosticStage.RestoreSourceDocument);Activate(source);}
            }
        }
    }
}
