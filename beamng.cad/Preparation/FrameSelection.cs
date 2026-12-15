using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;
namespace BeamNG.Cad.Preparation
{
    internal sealed partial class FrameSelection
    {
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly bool allowSurfaceBodies;
        public FrameSelection(ISldWorks app, ModelDoc2 model):this(app,model,false){}
        public FrameSelection(ISldWorks app, ModelDoc2 model,bool allowSurfaceBodies) { this.app = app; this.model = model;this.allowSurfaceBodies=allowSurfaceBodies; }
        public string Configuration => model.ConfigurationManager.ActiveConfiguration.Name;
        public string Document => model.GetPathName();
        public void ValidateDocument()
        {
            try
            {
                // Check native identity before dereferencing a possibly closed document.
                var active=app.ActiveDoc;
                if (active == null || app.IsSame(active, model) != (int)swObjectEquality.swObjectSame)
                    throw new InvalidOperationException("Activate the assembly used by this frame editor. If it was reopened, return to Frame to reload its CAD context.");
                if (model.GetType() != (int)swDocumentTypes_e.swDocASSEMBLY || string.IsNullOrEmpty(Document))
                    throw new InvalidOperationException("Open and save the top-level assembly first.");
            }
            catch(System.Runtime.InteropServices.COMException error) when(error.ErrorCode==unchecked((int)0x80010108))
            {
                throw new InvalidOperationException("The CAD document was closed or replaced. Activate the saved source assembly and refresh the frame preview.",error);
            }
        }
        private string Reference(object item)
        {
            var bytes = model.Extension.GetPersistReference3(item) as byte[];
            if (bytes == null || bytes.Length == 0) throw new InvalidOperationException("SolidWorks could not create a durable reference for this selection.");
            return Convert.ToBase64String(bytes);
        }
        private object Resolve(string reference)
        {
            int status;
            var item = model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference), out status);
            if(status==(int)swPersistReferencedObjectStates_e.swPersistReferencedObject_Suppressed)
                throw new InvalidOperationException("Saved selection is genuinely suppressed in this configuration. Unsuppress it explicitly in SolidWorks or replace the saved selection.");
            if (item == null || status != 0) throw new InvalidOperationException("A saved frame reference is missing or unavailable (status " + status + "). Replace the frame selection.");
            return item;
        }
        public FrameAssignment Capture()=>CaptureScope(false);
        internal void VerifyCurrentSelection(FrameAssignment expected,string[] expectedBodyIds,bool wholeComponents=false)
        {
            FrameAssignment live;
            string[] liveIds;
            try
            {
                live=wholeComponents ? CaptureOwningComponents() : Capture();
                liveIds=BodyIds(live).OrderBy(id=>id,StringComparer.Ordinal).ToArray();
            }
            catch (InvalidOperationException e)
            {
                throw new InvalidOperationException("stale_selection: reselect the intended CAD geometry and begin again.",e);
            }
            if (!References(expected).SequenceEqual(References(live)) || !expectedBodyIds.SequenceEqual(liveIds))
                throw new InvalidOperationException("stale_selection: the native selection changed. Review it and begin again.");
        }

        private static IEnumerable<Tuple<string,string,string>> References(FrameAssignment selection)
            => selection.Selections.Select(s=>Tuple.Create(s.Kind,s.Reference,s.ComponentReference));

        private static double SelectedBodyMass(Component2 component, Body2 body,
            Dictionary<Tuple<ModelDoc2,string>,ILookup<string,Body2>> sourceLookup)
        {
            // Resolve the part body so its own material/density is used.
            // Component bodies do not always support GetCorresponding2.
            var sourceModel = (ModelDoc2)component.GetModelDoc2();
            if (sourceModel.ConfigurationManager.ActiveConfiguration.Name != component.ReferencedConfiguration)
                throw new InvalidOperationException("Referenced part configuration is not active");
            var key=Tuple.Create(sourceModel,component.ReferencedConfiguration);
            if(!sourceLookup.TryGetValue(key,out var lookup)){
                lookup=(((PartDoc)sourceModel).GetBodies2((int)swBodyType_e.swSolidBody,false) as object[]??Array.Empty<object>()).Cast<Body2>().ToLookup(b=>b.Name);sourceLookup.Add(key,lookup);
            }
            var sourceBody=lookup[body.Name].SingleOrDefault();
            if (sourceBody == null) throw new InvalidOperationException("Body has no part-context counterpart");
            var mass = (MassProperty2)sourceModel.Extension.CreateMassProperty2();
            mass.UseSystemUnits = true;
            // The API requires IDispatch, not an array of COM IUnknowns.
            mass.SelectedItems = new[] { new System.Runtime.InteropServices.DispatchWrapper(sourceBody) };
            if (!mass.Recalculate()) throw new InvalidOperationException("Body mass calculation failed");
            var bodyMass = mass.Mass;
            var selectedVolume = mass.Volume;
            var bodyVolume = ((double[])body.GetMassProperties(1))[3];
            if (bodyVolume <= 0 || Math.Abs(selectedVolume/bodyVolume-1) > 1e-6)
                throw new InvalidOperationException("Selected mass volume differs from exported body");
            if (bodyMass <= 0 || double.IsNaN(bodyMass) || double.IsInfinity(bodyMass))
                throw new InvalidOperationException("Body has no positive finite material mass");
            return bodyMass;
        }

        private const string DisplayMeshSource = "SolidWorks display tessellation; native CAD physical moments";
        private const string FreshMeshWithCadMoments = "Fresh body tessellation; native CAD physical moments";

        internal static bool UsesNativeMomentCapture(string geometryDirectory)
        {
            if (string.IsNullOrWhiteSpace(geometryDirectory)) return false;
            var index = Path.Combine(geometryDirectory, "geometry.json");
            if (!File.Exists(index)) return false;
            var previous = JsonFile.Read<GeometryPackage>(index);
            return previous.Meshes.Count > 0 && previous.Meshes.All(m => m.NativeUnitDensityProperties != null &&
                (m.TessellationSource == DisplayMeshSource || m.TessellationSource == FreshMeshWithCadMoments));
        }

        public GeometryPackage ExportDisplay(FrameAssignment frame,string folder)
            => ExportDisplayAsync(frame, folder, CancellationToken.None, false).GetAwaiter().GetResult();

        internal async Task<GeometryPackage> ExportDisplayAsync(FrameAssignment frame, string folder, CancellationToken token, bool yield = true,
            string previousDirectory = null)
        {
            var sheetSettings = SavedSheetDensity.Read(previousDirectory);
            Validate(frame);var stamp=model.GetUpdateStamp();var dirty=model.GetSaveFlag();
            List<Tuple<Component2,Body2>> bodies;using(var saved=new SelectionSnapshot(model))bodies=Expand(frame);
            var materials=ReadMaterials(frame);var math=(MathUtility)app.GetMathUtility();
            var appearanceScene=new SolidWorksAppearances.Scene(model);
            var package=new GeometryPackage {SourceDocument=Document,Configuration=Configuration,Assignment=frame};
            Directory.CreateDirectory(folder);
            foreach(var pair in bodies){
                token.ThrowIfCancellationRequested();
                Validate(frame);
                var component=pair.Item1;var body=pair.Item2;var id=BodyId(component,body);var transform=component.Transform2;
                var material=materials.Bodies.Single(v=>v.BodyId==id);var surface=body.GetType()==(int)swBodyType_e.swSheetBody;
                var record=new MeshRecord {Id=id,File=id+".stl",Component=component.Name2,Body=body.Name,SourceDocument=component.GetPathName(),Configuration=component.ReferencedConfiguration,
                    ComponentReference=Reference(component),BodyReference=Reference(body),MassSource="Native CAD volume times captured SolidWorks material density",
                    BodyKind=surface?"surface":"solid",DensityKgM3=material.Density,TessellationSource="SolidWorks display tessellation; native CAD physical moments"};
                CaptureNativeMoments(record,body,transform,math);
                if(surface)record.SurfaceAreaM2=record.NativeUnitDensityProperties[3];
                else record.MassKg=material.Density*record.NativeUnitDensityProperties[3];
                if (!surface && !record.MassKg.HasValue && material.Error == SolidWorksMaterials.NoAssignedMaterial)
                {
                    var part = (ModelDoc2)component.GetModelDoc2();
                    if (part != null && part.ConfigurationManager.ActiveConfiguration.Name == component.ReferencedConfiguration)
                    {
                        var density = part.Extension.GetUserPreferenceDouble((int)swUserPreferenceDoubleValue_e.swMaterialPropertyDensity,
                            (int)swUserPreferenceOption_e.swDetailingNoOptionSpecified);
                        if (density > 0 && !double.IsInfinity(density))
                        {
                            record.DensityKgM3 = density;
                            record.MassKg = density * record.NativeUnitDensityProperties[3];
                            record.MassSource = "Native CAD volume times current document density; no assigned physical material";
                        }
                    }
                }
                if (surface && !record.DensityKgM3.HasValue && sheetSettings != null && sheetSettings.Contains(id))
                {
                    record.DensityKgM3 = sheetSettings.Density;
                    record.MassSource = "Native CAD surface area with saved provisional sheet density and component thickness";
                }
                try {record.AppearanceGroups=StlAssemblyExporter.ExportDisplayBodyWithAppearance(app,component,body,Path.Combine(folder,record.File),transform,appearanceScene);}
                catch(InvalidOperationException error) when(error.Message.StartsWith("Display tessellation unavailable",StringComparison.Ordinal)){
                    record.AppearanceGroups=StlAssemblyExporter.ExportSelectedBodyWithAppearance(app,component,body,Path.Combine(folder,record.File),transform,appearanceScene);
                    record.TessellationSource=FreshMeshWithCadMoments;
                }
                package.Meshes.Add(record);
                if (yield) await Task.Delay(1, token);
            }
            token.ThrowIfCancellationRequested();
            Validate(frame);if(model.GetUpdateStamp()!=stamp||model.GetSaveFlag()!=dirty||materials.Fingerprint()!=ReadMaterials(frame).Fingerprint())throw new InvalidOperationException("CAD changed during display capture");
            if (sheetSettings != null) JsonFile.Write(Path.Combine(folder, SavedSheetDensity.FileName), sheetSettings);
            JsonFile.Write(Path.Combine(folder,"geometry.json"),package);JsonFile.Write(Path.Combine(folder,"material-snapshot.json"),materials);return package;
        }
        public FrameAssignment CaptureOwningComponents()=>CaptureScope(true);
        private static void CaptureNativeMoments(MeshRecord record,Body2 body,MathTransform transform,MathUtility math)
        {
            var properties=(double[])body.GetMassProperties(1);
            var center=(MathPoint)math.CreatePoint(properties.Take(3).ToArray());
            if(transform!=null)center=(MathPoint)center.MultiplyTransform(transform);
            record.NativeUnitDensityProperties=properties;
            record.NativeCenterAssembly=(double[])center.ArrayData;
            record.NativeAxesAssembly=Enumerable.Range(0,3).Select(i=>{
                var axis=new double[3];axis[i]=1;
                var vector=(MathVector)math.CreateVector(axis);
                if(transform!=null)vector=(MathVector)vector.MultiplyTransform(transform);
                return (double[])vector.ArrayData;
            }).ToArray();
        }
        private FrameAssignment CaptureScope(bool wholeComponents)
        {
            ValidateDocument();
            using(var preserved=new SelectionSnapshot(model))
            {
                var normalizer=new SelectionNormalizer(model);
                var frame=allowSurfaceBodies?normalizer.CaptureComponentGeometry(wholeComponents):normalizer.Capture();
                // Explicit selection actions load only the chosen scope, including
                // lightweight children of a selected subassembly. Refresh stays read-only.
                Expand(frame);
                return frame;
            }
        }
        internal string[] VerifiedFrameBodyIds(FrameAssignment frame)
        {
            if (frame.Selections == null || frame.Selections.Any(pick => pick == null ||
                string.IsNullOrWhiteSpace(pick.Reference) ||
                (pick.Kind == "body" && string.IsNullOrWhiteSpace(pick.ComponentReference))))
                throw new InvalidDataException("missing_reference: reselect the frame and save its body owners.");
            var pairs = SnapshotBodies(frame);
            RequireBodyOwners(pairs);
            if (pairs.Any(pair => pair.Item2.GetType() != (int)swBodyType_e.swSolidBody))
                throw new InvalidOperationException("surface_frame: select only solid bodies for the frame.");
            if (pairs.Count == 0) throw new InvalidOperationException("empty_frame: select available solid frame bodies.");
            return pairs.Select(p => BodyId(p.Item1,p.Item2)).OrderBy(id => id, StringComparer.Ordinal).ToArray();
        }

        internal void CheckHighlightedFrame(FrameAssignment frame)
        {
            var manager = (SelectionMgr)model.SelectionManager;
            bool Matches(SelectionReference item, int index)
            {
                var selected = manager.GetSelectedObject6(index, -1);
                if (item.Kind == "component")
                    return selected is Component2 && Reference(selected) == item.Reference;
                return selected is Body2 body && manager.GetSelectedObjectsComponent4(index, -1) is Component2 occurrence &&
                    Reference(body) == item.Reference && Reference(occurrence) == item.ComponentReference;
            }
            if (manager.GetSelectedObjectCount2(-1) != frame.Selections.Count ||
                frame.Selections.Where((item,i) => !Matches(item, i+1)).Any())
                throw new InvalidOperationException("selection_failed: verify the saved frame bodies and their owning occurrences and try again.");
        }

        public void Show(FrameAssignment frame)
        {
            Validate(frame);
            // Resolve and check the complete group before touching the user's
            // selection. Never show a partial group as if it were complete.
            var normalizer=new SelectionNormalizer(model);
            var loaded=new HashSet<string>();
            var items=frame.Selections.Select(s=>
            {
                try
                {
                    // A persisted body cannot resolve until its owning nested
                    // component is loaded. Export already follows this order.
                    var owner=s.Kind=="component"?s.Reference:s.ComponentReference;
                    if(!string.IsNullOrEmpty(owner)&&loaded.Add(owner))normalizer.Available((Component2)Resolve(owner),true);
                    var item=Resolve(s.Reference);
                    if(!((s.Kind=="component" && item is Component2) || (s.Kind=="body" && item is Body2)))
                        throw new InvalidOperationException("Saved selection changed type. Repair this group's CAD assignment.");
                    return item;
                }
                catch(Exception e){throw new InvalidOperationException(s.Name+": "+e.Message,e);}
            }).ToArray();
            var previous=new SelectionSnapshot(model);
            try
            {
                model.ClearSelection2(true);
                var data=((SelectionMgr)model.SelectionManager).CreateSelectData();data.Mark=0;
                for(var i=0;i<items.Length;i++)
                {
                    var selected=items[i] is Component2 component ? component.Select4(true,data,false)
                        : items[i] is Body2 body && body.Select2(true,data);
                    if(!selected)throw new InvalidOperationException(frame.Selections[i].Name+": saved geometry could not be highlighted. Resolve/show the component or repair its saved assignment.");
                }
            }
            catch{previous.Dispose();throw;}
        }
        private void Validate(FrameAssignment frame)
        {
            ValidateDocument();
            if (frame == null || frame.Selections.Count == 0) throw new InvalidOperationException("Define the frame selection first.");
            if (frame.Configuration != Configuration) throw new InvalidOperationException("The active configuration changed. Reopen the frame workflow for this configuration.");
        }
        private IEnumerable<Tuple<Component2, Body2>> Bodies(Component2 component)
            => AvailableBodies(component,true);
        private IEnumerable<Tuple<Component2, Body2>> AvailableBodies(Component2 component,bool load)
        {
            component=new SelectionNormalizer(model).Available(component,load);
            var children = component.GetChildren() as object[];
            if (children != null && children.Length > 0)
            {
                foreach (Component2 child in children)
                {
                    // An explicitly selected suppressed component still fails above.
                    if(child.GetSuppression2()==(int)swComponentSuppressionState_e.swComponentSuppressed)continue;
                    foreach (var body in AvailableBodies(child,load)) yield return body;
                }
                yield break;
            }
            if (!(component.GetModelDoc2() is ModelDoc2 part)) throw new InvalidOperationException("Resolve the lightweight/unavailable component: " + component.Name2);
            if (!(part is PartDoc)) throw new InvalidOperationException("Selected component has no available part geometry: " + component.Name2);
            // Component bodies respect instance configuration and assembly features without changing a document configuration.
            object info;
            var bodies = component.GetBodies3((int)swBodyType_e.swAllBodies, out info) as object[];
            if (bodies == null || bodies.Length == 0) throw new InvalidOperationException("No available bodies: " + component.Name2+
                " in configuration '"+component.ReferencedConfiguration+"'. Geometry assignments require solid or surface bodies; reference planes, axes and sketches do not count. Deselect this component or check its configuration. The saved assignment has not changed.");
            foreach (Body2 body in bodies)
            {
                if(body.GetType()!=(int)swBodyType_e.swSolidBody && (!allowSurfaceBodies||body.GetType()!=(int)swBodyType_e.swSheetBody))
                    throw new InvalidOperationException(component.Name2+" / "+body.Name+": "+(allowSurfaceBodies?"Only solid and surface bodies are supported.":"The frame requires solid bodies. Assign surface panels in Components / mounts."));
                yield return Tuple.Create(component, body);
            }
        }
        private List<Tuple<Component2, Body2>> Expand(FrameAssignment frame)
            => ExpandAvailable(frame,true);
        // Explicit snapshot action; includes surfaces and preserves the caller's selection.
        public List<Tuple<Component2,Body2>> SnapshotBodies(FrameAssignment frame)
        {
            using(var preserved=new SelectionSnapshot(model))return Expand(frame);
        }
        private List<Tuple<Component2, Body2>> ExpandAvailable(FrameAssignment frame,bool load)
        {
            Validate(frame);
            var bodies = new List<Tuple<Component2, Body2>>();
            foreach (var selection in frame.Selections)
            {
                try
                {
                    if (selection.Kind == "component") bodies.AddRange(AvailableBodies((Component2)Resolve(selection.Reference),load));
                    else if (selection.Kind == "body")
                    {
                        var component = new SelectionNormalizer(model).Available((Component2)Resolve(selection.ComponentReference),load);
                        bodies.Add(Tuple.Create(component, (Body2)Resolve(selection.Reference)));
                    }
                    else throw new InvalidDataException("Unsupported selection kind.");
                }
                catch (Exception e) { throw new InvalidOperationException(selection.Name + ": " + e.Message, e); }
            }
            var unique = new List<Tuple<Component2, Body2>>();
            var identities = new HashSet<string>();
            foreach (var pair in bodies)
                if (identities.Add(Reference(pair.Item1) + "|" + Reference(pair.Item2))) unique.Add(pair);
            return unique;
        }
        public string Summary(FrameAssignment frame)
        {
            var bodies = ExpandAvailable(frame,false);
            return bodies.Count + " bodies in " + bodies.Select(b => b.Item1.Name2).Distinct().Count() + " component instances\r\n"
                + string.Join("\r\n", bodies.Select(b => b.Item1.Name2 + " / " + b.Item2.Name));
        }
        public GeometryPackage Export(FrameAssignment frame, string folder)
            => ExportAsync(frame, folder, CancellationToken.None, false).GetAwaiter().GetResult();
        public List<string> BodyIds(FrameAssignment frame)
        {using(var preserved=new SelectionSnapshot(model))return Expand(frame).Select(p=>BodyId(p.Item1,p.Item2)).Distinct().ToList();}
        public Dictionary<string,SelectionReference> BodyReferences(FrameAssignment frame)
        {
            using(var preserved=new SelectionSnapshot(model))
            {
                return Expand(frame).ToDictionary(
                    p=>BodyId(p.Item1,p.Item2),
                    p=>new SelectionReference {Kind="body",Name=p.Item1.Name2+" / "+p.Item2.Name,
                        ComponentReference=Reference(p.Item1),Reference=Reference(p.Item2)});
            }
        }
        internal string BodyId(Component2 component,Body2 body)
            => BodyIdFromReferenceKey(Reference(component)+"|"+Reference(body));
        internal static string BodyIdFromReferenceKey(string key)
        {
            using(var hash=SHA256.Create())return "body_"+BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(key))).Replace("-","").ToLowerInvariant().Substring(0,24);
        }
        public MaterialSnapshot ReadMaterials(FrameAssignment frame) => InspectMaterials(frame, null);

        internal MaterialSnapshot InspectMaterials(FrameAssignment frame, ISet<string> surfaces)
        {
            var reader = new SolidWorksMaterials(app);
            var snapshot = new MaterialSnapshot();
            var bodies = ExpandAvailable(frame, false);
            RequireBodyOwners(bodies);
            foreach (var pair in bodies)
            {
                var id = BodyId(pair.Item1, pair.Item2);
                if (surfaces != null && pair.Item2.GetType() == (int)swBodyType_e.swSheetBody)
                    surfaces.Add(id);
                snapshot.Bodies.Add(reader.Read(pair.Item1, pair.Item2, id));
            }
            return snapshot;
        }

        internal Dictionary<string,Tuple<Component2,Body2>> MaterialAuditBodies(FrameAssignment assignment)
        {
            var bodies = ExpandAvailable(assignment,false);
            RequireBodyOwners(bodies);
            return bodies.ToDictionary(pair=>BodyId(pair.Item1,pair.Item2));
        }

        internal static (string Document,string Configuration,string Body) MaterialBodyKey(string document,string configuration,string body)
            => (document?.ToUpperInvariant(),configuration,body);

        internal static (string Document,string Configuration,string Body) MaterialBodyKey(Component2 component,Body2 body)
            => MaterialBodyKey(component.GetPathName(),component.ReferencedConfiguration,body.Name);

        internal bool MaterialTargetsOverlap(FrameAssignment frame,IReadOnlyCollection<(string Document,string Configuration,string Body)> targets)
        {
            var written = new HashSet<(string Document,string Configuration,string Body)>(targets);
            if(written.Any(key=>!HasMaterialBodyKey(key)))
                throw new InvalidOperationException("A selected material target has no verifiable source body.");
            foreach(var pair in ExpandAvailable(frame,false))
            {
                var key=MaterialBodyKey(pair.Item1,pair.Item2);
                if(!HasMaterialBodyKey(key))
                    throw new InvalidOperationException("A saved frame body has no verifiable material source.");
                if(written.Contains(key))return true;
            }
            return false;
        }

        internal static bool HasMaterialBodyKey((string Document,string Configuration,string Body) key)
            => !string.IsNullOrWhiteSpace(key.Document)&&!string.IsNullOrWhiteSpace(key.Configuration)&&!string.IsNullOrWhiteSpace(key.Body);

        // A body name is local to a part. Establish the occurrence before resolving
        // that name on the source part, even when both references still resolve.
        internal void RequireBodyOwners(IEnumerable<Tuple<Component2, Body2>> pairs)
        {
            var occurrences = new Dictionary<string, HashSet<string>>(StringComparer.Ordinal);
            foreach (var pair in pairs)
            {
                var owner = Reference(pair.Item1);
                if (!occurrences.TryGetValue(owner, out var bodies))
                {
                    var available = pair.Item1.GetBodies3((int)swBodyType_e.swAllBodies, out _) as object[];
                    bodies = new HashSet<string>((available ?? Array.Empty<object>()).Select(Reference), StringComparer.Ordinal);
                    occurrences.Add(owner, bodies);
                }
                if (!bodies.Contains(Reference(pair.Item2)))
                    throw new InvalidOperationException("foreign_body: reselect " + pair.Item2.Name +
                        " in its owning occurrence and save the assignment again.");
            }
        }

        public List<Tuple<Component2, Body2>> MaterialBodies(FrameAssignment savedFrame)
        {
            ValidateDocument();
            using(var preserved=new SelectionSnapshot(model))
            {
                if(savedFrame==null)savedFrame=Capture();
                var expanded=Expand(savedFrame);
                foreach(var pair in expanded)
                    if(pair.Item2.GetType()!=(int)swBodyType_e.swSolidBody && savedFrame.Selections.Any(s=>s.Kind=="body" && s.Reference==Reference(pair.Item2)))
                        throw new InvalidOperationException("Material assignment requires solid bodies: "+pair.Item2.Name);
                return expanded.Where(p=>p.Item2.GetType()==(int)swBodyType_e.swSolidBody).ToList();
            }
        }
        internal List<Tuple<Component2,Body2>> ComponentMaterialBodies(FrameAssignment group,List<string> savedBodyIds,bool selectedOnly)
        {
            Validate(group);
            using(var preserved=new SelectionSnapshot(model))
            {
                var selectedIds=selectedOnly?MaterialBodies(null).Select(pair=>BodyId(pair.Item1,pair.Item2)).ToList():null;
                var bodies=Expand(group).ToDictionary(pair=>BodyId(pair.Item1,pair.Item2));
                if(savedBodyIds?.Count>0&&!new HashSet<string>(savedBodyIds).SetEquals(bodies.Keys))
                    throw new InvalidOperationException("Component body ownership changed. Replace its CAD assignment before assigning materials.");
                if(selectedIds!=null)
                {
                    if(selectedIds.Any(id=>!bodies.ContainsKey(id)))
                        throw new InvalidOperationException("Select solid bodies belonging to this component's saved CAD assignment.");
                    return selectedIds.Select(id=>bodies[id]).ToList();
                }
                return bodies.Values.Where(pair=>pair.Item2.GetType()==(int)swBodyType_e.swSolidBody).ToList();
            }
        }
        public void EditSelectedMaterials()
        {
            ValidateDocument();
            var manager=(SelectionMgr)model.SelectionManager;
            if(manager.GetSelectedObjectCount2(-1)==0)throw new InvalidOperationException("Select bodies or part components in SolidWorks first");
            for(var i=1;i<=manager.GetSelectedObjectCount2(-1);i++)
                if(!(manager.GetSelectedObject6(i,-1) is Body2) && !(manager.GetSelectedObject6(i,-1) is Component2))
                    throw new InvalidOperationException("Select bodies or part components to edit their native materials");
            // swCommands_EditMaterial. The native dialog owns selection scope,
            // Apply/Cancel and the shared-part semantics; this code sets no material.
            if(!app.RunCommand(501,""))throw new InvalidOperationException("SolidWorks could not open Edit Material for this selection. Use its Material > Edit Material context menu.");
        }
        public Task<GeometryPackage> ExportAsync(FrameAssignment frame, string folder, CancellationToken token, bool yield = true)
            => ExportCoreAsync(frame,folder,token,yield,false,null);

        internal Task<GeometryPackage> ExportPhysicalAsync(FrameAssignment frame, string folder, CancellationToken token, Action<string> report)
            => ExportCoreAsync(frame,folder,token,true,true,report);

        internal Task<GeometryPackage> ExportComponentPhysicalAsync(FrameAssignment assignment,ComponentDefinition owner,string folder,CancellationToken token,Action<string> report)
        {
            var materials=CoiloverMassMaterial.IsCoilover(owner.MvpRole) && owner.MassPolicy=="cad" ? owner.CoiloverMassMaterials : null;
            var reviewed=materials?.Count>0 ? new HashSet<string>(materials.Select(m=>m.BodyId)) : null;
            foreach(var tire in owner.WheelBodyRoles?.Where(r=>r.AlignTireMeshToAxle) ?? Enumerable.Empty<WheelBodyRole>())
            {
                if(reviewed==null)reviewed=new HashSet<string>();
                reviewed.Add(tire.BodyId);
            }
            if (owner.Template!="calibrated_frame" && owner.MassPolicy!="custom" && reviewed==null &&
                !(owner.CanUseBodyMaterialFallback && owner.BodyMaterialFallbacks?.Count>0) &&
                UsesNativeMomentCapture(owner.GeometryDirectory))
                return ExportDisplayAsync(assignment,folder,token,previousDirectory:owner.GeometryDirectory);
            return ExportCoreAsync(assignment,folder,token,true,true,report,nativeMomentBodies:reviewed,physicalOwner:owner);
        }

        internal Task<GeometryPackage> ExportGeometryOnlyAsync(FrameAssignment frame, string folder, CancellationToken token, bool includeMaterials=false)
            => ExportCoreAsync(frame,folder,token,true,false,null,geometryOnly:true,includeMaterials:includeMaterials);

        private async Task<GeometryPackage> ExportCoreAsync(FrameAssignment frame, string folder, CancellationToken token, bool yield,
            bool allowAmbiguousAppearance, Action<string> report, bool geometryOnly=false, bool includeMaterials=false,
            ISet<string> nativeMomentBodies=null, ComponentDefinition physicalOwner=null)
        {
            token.ThrowIfCancellationRequested();
            List<Tuple<Component2,Body2>> bodies;
            using(var preserved=new SelectionSnapshot(model))bodies=Expand(frame);
            var version = model.GetUpdateStamp();
            Directory.CreateDirectory(folder);
            var package = new GeometryPackage { SourceDocument = Document, Configuration = Configuration, Assignment = frame };
            var nativeMaterials=geometryOnly&&includeMaterials?new SolidWorksMaterials(app):null;
            var materialSnapshot=geometryOnly?(nativeMaterials!=null?new MaterialSnapshot():null):ReadMaterials(frame);
            var appearanceScene=geometryOnly?null:new SolidWorksAppearances.Scene(model);
            var engineCustomMass=physicalOwner?.MvpRole=="engine" && physicalOwner.MassPolicy=="custom";
            var hasBodyMaterialFallbacks=physicalOwner?.CanUseBodyMaterialFallback==true && physicalOwner.BodyMaterialFallbacks?.Count>0;
            // The differential housing carries driveline reactions. Its rigid points
            // need the native CAD inertia rather than moments from the display tessellation.
            var captureComponentMoments=engineCustomMass || hasBodyMaterialFallbacks ||
                (physicalOwner?.MvpRole=="front_diff" && physicalOwner.MassPolicy=="cad");
            var capturedMaterials=hasBodyMaterialFallbacks ? materialSnapshot.Bodies.ToDictionary(b=>b.BodyId) : null;
            var math=nativeMomentBodies!=null || captureComponentMoments ? (MathUtility)app.GetMathUtility() : null;
            var sourceLookup=new Dictionary<Tuple<ModelDoc2,string>,ILookup<string,Body2>>();
            foreach (var pair in bodies)
            {
                var component = pair.Item1; var body = pair.Item2;
                MeshRecord record;
                string id;
                token.ThrowIfCancellationRequested(); Validate(frame);
                if (model.GetUpdateStamp() != version) throw new InvalidOperationException("Assembly changed during export. Prepare again.");
                var componentRef = Reference(component); var bodyRef = Reference(body);
                using (var hash = SHA256.Create()) id = "body_" + BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(componentRef + "|" + bodyRef))).Replace("-", "").ToLowerInvariant().Substring(0, 24);
                record = new MeshRecord { Id = id, File = id + ".stl", Component = component.Name2, Body = body.Name,
                    SourceDocument = component.GetPathName(), Configuration = component.ReferencedConfiguration,
                    ComponentReference = componentRef, BodyReference = bodyRef };
                var stl=Path.Combine(folder,record.File);
                var bodyType=body.GetType();
                var isSurface=bodyType==(int)swBodyType_e.swSheetBody;
                var fallback=hasBodyMaterialFallbacks ? physicalOwner.UnassignedBodyMaterial(capturedMaterials[id],isSurface) : null;
                if(captureComponentMoments || nativeMomentBodies?.Contains(id)==true)
                {
                    CaptureNativeMoments(record,body,component.Transform2,math);
                    if(bodyType==(int)swBodyType_e.swSolidBody)record.BodyKind="solid";
                }
                if(geometryOnly)
                {
                    StlAssemblyExporter.ExportSelectedBody(app,body,stl,component.Transform2);
                    if(nativeMaterials!=null)materialSnapshot.Bodies.Add(nativeMaterials.Read(component,body,id));
                }
                else
                {
                    record.AppearanceGroups=StlAssemblyExporter.ExportSelectedBodyWithAppearance(app,component,body,stl,component.Transform2,appearanceScene,allowAmbiguousAppearance);
                    if(record.AppearanceGroups==null)report?.Invoke(component.Name2+" / "+body.Name+": CAD geometry exported without face colours because the face match was ambiguous.");
                }
                if(isSurface)
                {
                    if(!allowSurfaceBodies)throw new InvalidOperationException("Surface bodies require the component workflow");
                    record.BodyKind="surface";
                    if(!geometryOnly)record.SurfaceAreaM2=record.NativeUnitDensityProperties?[3]??((double[])body.GetMassProperties(1))[3];
                    var material=materialSnapshot?.Bodies.Single(m=>m.BodyId==id);
                    record.DensityKgM3=material?.Density;
                    record.MassSource="Surface body: weight is determined by the component's surface thickness/mass setting";
                    if(fallback!=null)
                    {
                        record.DensityKgM3=fallback.Density;
                        record.ProjectBodyMaterial=fallback.Material;
                        record.MassSource="Project body material using SolidWorks sheet area and saved thickness";
                    }
                    else if(physicalOwner?.UseSheetMaterialFallback(material)==true)
                    {
                        record.DensityKgM3=ComponentDefinition.Steel4130SheetDensity;
                        record.ProjectSheetMaterial=physicalOwner.SurfaceMaterialFallback;
                        record.MassSource="Project 4130 steel using SolidWorks sheet area and saved thickness";
                    }
                }
                else if(fallback!=null)
                {
                    record.BodyKind="solid";
                    record.DensityKgM3=fallback.Density;
                    record.ProjectBodyMaterial=fallback.Material;
                    record.MassKg=record.NativeUnitDensityProperties[3]*fallback.Density;
                    record.MassSource="Project body material using SolidWorks solid volume";
                }
                else if(engineCustomMass)
                {
                    record.BodyKind="solid";
                    record.MassSource="SolidWorks native unit-density properties for the saved Engine custom mass";
                }
                else if(!geometryOnly)
                {
                    try
                    {
                        record.MassKg = SelectedBodyMass(component, body, sourceLookup);
                        record.MassSource = "SolidWorks explicit part-body MassProperty2; document material/density settings";
                    }
                    catch(OperationCanceledException){throw;}
                    catch (Exception error) { record.MassSource = "Unavailable from SolidWorks for this body: " + error.Message; }
                }
                package.Meshes.Add(record);
                if (yield) await Task.Delay(1, token);
            }
            token.ThrowIfCancellationRequested(); Validate(frame);
            if (model.GetUpdateStamp() != version) throw new InvalidOperationException("Assembly changed during export. Prepare again.");
            JsonFile.Write(Path.Combine(folder, "geometry.json"), package);
            if(!geometryOnly && materialSnapshot.Fingerprint()!=ReadMaterials(frame).Fingerprint())
                    throw new InvalidOperationException("SolidWorks materials changed during export. Prepare again.");
            if(materialSnapshot!=null)JsonFile.Write(Path.Combine(folder,"material-snapshot.json"),materialSnapshot);
            return package;
        }
    }
}
