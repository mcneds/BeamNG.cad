using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    internal sealed class NativeMaterialChoice
    {
        public string Database;
        public string Name;
        public string Category;
        public string EntryHash;
    }

    internal sealed class BulkMaterialResult
    {
        public readonly List<string> Applied = new List<string>();
        public readonly List<string> AlreadyAssigned = new List<string>();
        public readonly List<string> Remaining = new List<string>();
        public readonly HashSet<(string Document,string Configuration,string Body)> AffectedKeys =
            new HashSet<(string Document,string Configuration,string Body)>();
        public string Error;
        public bool Cancelled;
        public bool MayHaveWritten;
        public int RebuildCount;
        public readonly List<string> Diagnostics = new List<string>();
        public readonly List<string> Warnings = new List<string>();
        internal bool IncludesPartTargets;
        public string Summary => (Cancelled ? "Cancelled. " : "") + Applied.Count +
            (IncludesPartTargets ? " material assignments applied; " : " bodies assigned; ") +
            AlreadyAssigned.Count + " already assigned; " + Remaining.Count + " remaining."
            + (Error == null ? "" : " " + Error)
            + (Warnings.Count == 0 ? "" : " " + string.Join(" ",Warnings));
    }

    // All COM access stays on the SolidWorks UI thread.
    internal sealed class BulkMaterialAssignment : IDisposable
    {
        private sealed class Target
        {
            public ModelDoc2 Part;
            public string Document, Configuration, Name, Label;
            public byte[] Reference;
            public List<Sheet> Sheets;
            public string[] InheritingBodies;
            public bool IsPart => Sheets != null;
            public bool HasSelectedInheritor => Sheets.Any(sheet=>string.IsNullOrWhiteSpace(sheet.Material));
        }
        private sealed class Sheet
        {
            public string Name, Material, Database;
            public byte[] Reference;
        }
        private readonly ISldWorks app;
        private readonly ModelDoc2 assembly;
        private readonly string assemblyConfiguration;
        private readonly List<Target> targets = new List<Target>();
        private readonly Dictionary<ModelDoc2,string> configurations = new Dictionary<ModelDoc2,string>();
        private readonly Dictionary<ModelDoc2,bool> visibility = new Dictionary<ModelDoc2,bool>();
        private readonly HashSet<ModelDoc2> touched = new HashSet<ModelDoc2>();
        private readonly Dictionary<ModelDoc2,List<Tuple<byte[],int>>> partSelections = new Dictionary<ModelDoc2,List<Tuple<byte[],int>>>();
        private readonly List<Tuple<byte[],int>> selection = new List<Tuple<byte[],int>>();
        private bool disposed;
        private bool contextDirty;
        private MaterialUiUpdateScope quietUi;
        public int Count => targets.Count;
        internal string[] TargetLabels => targets.Select(target => target.Label).ToArray();
        public bool HasPartTargets => targets.Any(target=>target.IsPart);
        public string ScopePreview { get; }
        public string ScopeFingerprint { get; }
        public Action<string> Status { get; set; }
        internal Action VerifySavedOwners { get; set; }

        public BulkMaterialAssignment(ISldWorks app, ModelDoc2 assembly, List<Tuple<Component2,Body2>> bodies)
            : this(app,assembly,bodies,false) {}

        public BulkMaterialAssignment(ISldWorks app, ModelDoc2 assembly, List<Tuple<Component2,Body2>> bodies,bool allowSurfaces)
        {
            this.app=app;this.assembly=assembly;
            assemblyConfiguration=assembly.ConfigurationManager.ActiveConfiguration.Name;
            var manager=(SelectionMgr)assembly.SelectionManager;
            for(var i=1;i<=manager.GetSelectedObjectCount2(-1);i++)
            {
                var reference=assembly.Extension.GetPersistReference3(manager.GetSelectedObject6(i,-1)) as byte[];
                if(reference==null || reference.Length==0)
                    throw new InvalidOperationException("The current selection cannot be restored. Clear it before assigning materials.");
                selection.Add(Tuple.Create(reference,manager.GetSelectedObjectMark(i)));
            }
            // Capture names/configurations before switching any source configuration:
            // assembly-context Body2 objects can become stale during that switch.
            var uniqueTargets=new HashSet<(ModelDoc2 Part,string Configuration,string Body,swBodyType_e Type)>();
            var partTargets=new Dictionary<(ModelDoc2 Part,string Configuration),Target>();
            var sources=new Dictionary<Component2,(ModelDoc2 Part,string Configuration)>();
            var titles=new Dictionary<ModelDoc2,string>();
            foreach(var pair in bodies)
            {
                var type=(swBodyType_e)pair.Item2.GetType();
                if(type!=swBodyType_e.swSolidBody && !(allowSurfaces && type==swBodyType_e.swSheetBody))
                    throw new InvalidOperationException("Material assignment requires solid bodies: "+pair.Item2.Name);
                if(!sources.TryGetValue(pair.Item1,out var source))
                {
                    var model=pair.Item1.GetModelDoc2() as ModelDoc2;
                    if(!(model is PartDoc))throw new InvalidOperationException("Resolve component: "+pair.Item1.Name2);
                    source=(model,pair.Item1.ReferencedConfiguration);
                    sources.Add(pair.Item1,source);
                }
                var part=source.Part;
                if(!titles.TryGetValue(part,out var title))
                {
                    title=part.GetTitle();
                    var path=part.GetPathName();
                    if(part.IsOpenedReadOnly() || (!string.IsNullOrEmpty(path) && File.Exists(path) &&
                        (File.GetAttributes(path) & FileAttributes.ReadOnly)!=0))
                        throw new InvalidOperationException("Part is read-only: "+title);
                    titles.Add(part,title);
                    configurations.Add(part,part.ConfigurationManager.ActiveConfiguration.Name);
                    visibility.Add(part,part.Visible);
                    var saved=new List<Tuple<byte[],int>>();
                    var selected=(SelectionMgr)part.SelectionManager;
                    for(var i=1;i<=selected.GetSelectedObjectCount2(-1);i++)
                    {
                        var reference=part.Extension.GetPersistReference3(selected.GetSelectedObject6(i,-1)) as byte[];
                        if(reference==null || reference.Length==0)throw new InvalidOperationException("Clear the nonpersistent selection in "+title+" before assigning materials.");
                        saved.Add(Tuple.Create(reference,selected.GetSelectedObjectMark(i)));
                    }
                    partSelections.Add(part,saved);
                }
                var config=source.Configuration;
                var name=pair.Item2.Name;
                if(!uniqueTargets.Add((part,config,name,type)))continue;
                var document=pair.Item1.GetPathName();
                if(type==swBodyType_e.swSolidBody)
                    targets.Add(new Target {Part=part,Document=document,Configuration=config,Name=name,Label=title+" / "+config+" / "+name});
                else
                {
                    if(!partTargets.TryGetValue((part,config),out var partTarget))
                    {
                        partTarget=new Target {Part=part,Document=document,Configuration=config,Label=title+" / "+config+" / part material",
                            Sheets=new List<Sheet>()};
                        partTargets.Add((part,config),partTarget);
                        targets.Add(partTarget);
                    }
                    partTarget.Sheets.Add(new Sheet {Name=name});
                }
            }
            if(targets.Count==0)throw new InvalidOperationException(allowSurfaces?"No solid or surface bodies selected.":"No solid bodies selected.");
            // Capture the part scope before any selected solid gets its own override.
            var ordered=targets.GroupBy(t=>Tuple.Create(t.Part,t.Configuration))
                .SelectMany(g=>g.OrderByDescending(target=>target.IsPart)).ToList();
            targets.Clear();targets.AddRange(ordered);
            using(quietUi=new MaterialUiUpdateScope(app))
            {
                quietUi.Track(assembly);
                try
                {
                    foreach(var group in targets.GroupBy(t=>Tuple.Create(t.Part,t.Configuration)))
                    {
                        // Reading already loaded source bodies needs no foreground
                        // activation, body selection, or document window.
                        if(group.Key.Item1.ConfigurationManager.ActiveConfiguration.Name!=group.Key.Item2)
                            Activate(group.Key.Item1,group.Key.Item2);
                        var sourceBodies=SourceBodies(group.Key.Item1,group.Any(target=>target.IsPart)).ToLookup(body=>body.Name);
                        foreach(var target in group)
                        {
                            if(target.IsPart)
                            {
                                target.InheritingBodies=InheritingBodies(sourceBodies.SelectMany(bodiesForName=>bodiesForName),target.Configuration);
                                foreach(var sheet in target.Sheets)
                                {
                                    var body=FindSourceBody(sourceBodies,sheet.Name,swBodyType_e.swSheetBody,target.Label);
                                    sheet.Reference=CaptureReference(target,body);
                                    sheet.Material=body.GetMaterialPropertyName(target.Configuration,out sheet.Database);
                                }
                            }
                            else target.Reference=CaptureReference(target,
                                FindSourceBody(sourceBodies,target.Name,swBodyType_e.swSolidBody,target.Label));
                        }
                    }
                }
                finally { Restore(); }
            }
            if(HasPartTargets)
            {
                var scopes=new List<string>
                {
                    "A part material applies to the listed inheriting bodies in every occurrence of that part configuration."
                };
                scopes.AddRange(targets.Where(target=>target.IsPart).Select(target=>
                    target.Label + (target.HasSelectedInheritor
                        ? " applies to " + string.Join(", ",target.InheritingBodies)
                        : " has explicit materials on the selected surfaces.")));
                scopes.AddRange(targets.Where(target=>!target.IsPart).Select(target=>"Solid body override for "+target.Label));
                ScopePreview=string.Join(System.Environment.NewLine,scopes);
            }
            else ScopePreview="";
            ScopeFingerprint=string.Join("\n",targets.Select(ScopeRecord).OrderBy(record=>record,StringComparer.Ordinal));
        }

        private static string ScopeRecord(Target target)
        {
            var fields=new List<string> {target.Document?.ToUpperInvariant(),target.Configuration,target.Label};
            if(target.IsPart)
            {
                fields.Add("part");
                fields.Add(target.InheritingBodies.Length.ToString(System.Globalization.CultureInfo.InvariantCulture));
                fields.AddRange(target.InheritingBodies);
                foreach(var sheet in target.Sheets.OrderBy(sheet=>sheet.Name,StringComparer.Ordinal))
                    fields.AddRange(new[] {sheet.Name,Convert.ToBase64String(sheet.Reference),sheet.Material,sheet.Database});
            }
            else fields.AddRange(new[] {"body",Convert.ToBase64String(target.Reference)});
            return string.Join("\0",fields);
        }

        public void RequireSameScope(BulkMaterialAssignment current)
        {
            RequireReviewedScope(current?.assembly, current?.assemblyConfiguration, current?.ScopeFingerprint);
        }

        internal void RequireReviewedScope(ModelDoc2 owner, string configuration, string fingerprint)
        {
            if(!ReferenceEquals(assembly,owner) || assemblyConfiguration!=configuration || ScopeFingerprint!=fingerprint)
                throw new InvalidOperationException("stale_scope: Material assignment scope changed. Refresh and choose the targets again.");
        }

        private static IEnumerable<Body2> SourceBodies(ModelDoc2 part,bool includeSurfaces)
        {
            var type=includeSurfaces?swBodyType_e.swAllBodies:swBodyType_e.swSolidBody;
            var bodies=(((PartDoc)part).GetBodies2((int)type,false) as object[] ?? Array.Empty<object>()).Cast<Body2>();
            return includeSurfaces?bodies.Where(body=>
            {
                var bodyType=body.GetType();
                return bodyType==(int)swBodyType_e.swSolidBody || bodyType==(int)swBodyType_e.swSheetBody;
            }):bodies;
        }

        private static Body2 FindSourceBody(ILookup<string,Body2> bodies,string name,swBodyType_e type,string label)
        {
            var matches=bodies[name].Where(body=>body.GetType()==(int)type).ToArray();
            if(matches.Length!=1)throw new InvalidOperationException("No unique source body for "+label+" / "+name);
            return matches[0];
        }

        private static byte[] CaptureReference(Target target,Body2 body)
        {
            var reference=target.Part.Extension.GetPersistReference3(body) as byte[];
            if(reference==null || reference.Length==0)
                throw new InvalidOperationException("Cannot retain body reference: "+target.Label+" / "+body.Name);
            return reference;
        }

        private static string[] InheritingBodies(IEnumerable<Body2> bodies,string config)
            => bodies.Where(body=>string.IsNullOrWhiteSpace(body.GetMaterialPropertyName(config,out _)))
                .Select(body=>body.Name).OrderBy(name=>name,StringComparer.Ordinal).ToArray();

        private void Activate(ModelDoc2 doc,string configuration)
        {
            contextDirty=true;
            if(configurations.ContainsKey(doc))touched.Add(doc);
            quietUi?.Track(doc);
            if(app.ActiveDoc!=doc)
            {
                quietUi?.CoverDocumentTransitions();
                int error=0;
                if(app.ActivateDoc3(doc.GetTitle(),false,(int)swRebuildOnActivation_e.swDontRebuildActiveDoc,ref error)==null)
                    throw new InvalidOperationException("Cannot activate "+doc.GetTitle()+" ("+error+").");
            }
            quietUi?.Track(doc);
            if(doc.ConfigurationManager.ActiveConfiguration.Name!=configuration && !doc.ShowConfiguration2(configuration))
                throw new InvalidOperationException("Cannot activate configuration "+configuration+" in "+doc.GetTitle());
        }

        // Kept separate from the picker so assignment/readback is integration-testable
        // without driving dialog controls or requiring the material to be calibratable.
        public async Task<BulkMaterialResult> ApplyAsync(NativeMaterialChoice material, Action<int,int,string> progress, CancellationToken token)
        {
            if(disposed)throw new ObjectDisposedException(nameof(BulkMaterialAssignment));
            if(material==null || string.IsNullOrWhiteSpace(material.Name))throw new ArgumentException("Choose a material first.");
            var elapsed=Stopwatch.StartNew();
            token.ThrowIfCancellationRequested();
            var catalog=MaterialDatabaseCatalog.Capture(app);
            var database=catalog.RequireAssignable(material);
            // IBody2 documents database filenames registered in Material Databases.
            var databaseName=Path.GetFileName(database);
            var result=new BulkMaterialResult {IncludesPartTargets=HasPartTargets};
            result.Remaining.AddRange(targets.Select(t=>t.Label));
            result.Diagnostics.Add("Material choice validation: "+elapsed.ElapsedMilliseconds+" ms.");
            var savedParts=new HashSet<ModelDoc2>();
            var uiUpdate=Stopwatch.StartNew();
            var previousContext=SynchronizationContext.Current;
            var uiContext=previousContext as WindowsFormsSynchronizationContext ?? new WindowsFormsSynchronizationContext();
            var done=0;
            try
            {
                foreach(var target in targets.Where(target=>target.IsPart))
                    foreach(var sheet in target.Sheets.Where(sheet=>!string.IsNullOrWhiteSpace(sheet.Material)))
                        if(!MaterialMatches(sheet.Material,sheet.Database,material,database,catalog))
                            throw new InvalidOperationException(target.Label+" / "+sheet.Name+" already has a body material override. "+
                                "Choose its current material or remove the override in SolidWorks before changing the part material.");
                quietUi=new MaterialUiUpdateScope(app);
                quietUi.Track(assembly);
                foreach(var group in targets.GroupBy(t=>Tuple.Create(t.Part,t.Configuration)))
                {
                    token.ThrowIfCancellationRequested();
                    var part=group.Key.Item1;
                    var configuration=group.Key.Item2;
                    var stage=Stopwatch.StartNew();
                    Activate(part,configuration);
                    var groupLabel=part.GetTitle()+" / "+configuration;
                    result.Diagnostics.Add(groupLabel+": activation "+stage.ElapsedMilliseconds+" ms.");
                    stage.Restart();
                    var alreadyAssigned=new HashSet<Target>();
                    var changed=false;
                    foreach(var target in group)
                    {
                        token.ThrowIfCancellationRequested();
                        VerifySavedOwners?.Invoke();
                        if(target.Part.IsOpenedReadOnly())throw new InvalidOperationException("Part became read-only: "+target.Label);
                        if(!AssignIfNeeded(target,material,database,databaseName,catalog,result))
                        {
                            alreadyAssigned.Add(target);
                            result.AlreadyAssigned.Add(target.Label);
                        }
                        else
                        {
                            changed=true;
                            if(savedParts.Add(part) && !target.IsPart)part.SetSaveFlag();
                            VerifyMaterial(target,material,database,catalog);
                            result.Applied.Add(target.Label);
                        }
                        result.Remaining.Remove(target.Label);
                        done++;
                        var shouldYield=uiUpdate.ElapsedMilliseconds>=12;
                        if(done==1 || done==targets.Count || shouldYield)
                        {
                            quietUi.Track(part);
                            quietUi.SetStatus("Assigning "+material.Name+": "+done+" / "+targets.Count+
                                (HasPartTargets?" targets verified":" bodies verified"));
                        }
                        progress?.Invoke(done,targets.Count,target.Label);
                        // Yield to the WinForms/SolidWorks message pump without paying
                        // for a timer on every body in a fast batch.
                        if(shouldYield)
                        {
                            // SolidWorks and the workspace cover can change the
                            // current context while processing a native call.
                            SynchronizationContext.SetSynchronizationContext(uiContext);
                            await Task.Delay(1,token);
                            uiUpdate.Restart();
                        }
                    }
                    result.Diagnostics.Add(groupLabel+": assignment/readback "+stage.ElapsedMilliseconds+" ms.");
                    token.ThrowIfCancellationRequested();
                    if(changed && part.ConfigurationManager.ActiveConfiguration.NeedsRebuild)
                    {
                        ReportStatus("Updating changed features in "+groupLabel+"...");
                        SynchronizationContext.SetSynchronizationContext(uiContext);
                        await Task.Delay(1,token);
                        token.ThrowIfCancellationRequested();
                        // A rebuild can replace bodies. Do not retain pre-rebuild
                        // confirmations if it fails or the references become stale.
                        foreach(var target in group)
                        {
                            (alreadyAssigned.Contains(target)?result.AlreadyAssigned:result.Applied).Remove(target.Label);
                            if(!result.Remaining.Contains(target.Label))result.Remaining.Add(target.Label);
                        }
                        quietUi.ReleaseForRebuild();
                        stage.Restart();
                        try
                        {
                            result.RebuildCount++;
                            if(!part.EditRebuild3())throw new InvalidOperationException("Rebuild failed for "+groupLabel+"; material assignments are not confirmed.");
                        }
                        finally
                        {
                            result.Diagnostics.Add(groupLabel+": conditional rebuild "+stage.ElapsedMilliseconds+" ms.");
                            quietUi.Track(part);
                        }
                        ReportStatus("Verifying materials in "+groupLabel+"...");
                        stage.Restart();
                        foreach(var target in group)
                        {
                            VerifyMaterial(target,material,database,catalog);
                            (alreadyAssigned.Contains(target)?result.AlreadyAssigned:result.Applied).Add(target.Label);
                            result.Remaining.Remove(target.Label);
                        }
                        result.Diagnostics.Add(groupLabel+": post-rebuild verification "+stage.ElapsedMilliseconds+" ms.");
                    }
                }
            }
            catch(OperationCanceledException) { result.Cancelled=true; }
            catch(Exception e) { result.Error=e.Message; }
            finally
            {
                var restore=Stopwatch.StartNew();
                // Status observers must not prevent native cleanup.
                try { quietUi?.SetStatus("Restoring assembly view..."); } catch(Exception e) { result.Error=(result.Error+" "+e.Message).Trim(); }
                try { Status?.Invoke("Restoring assembly view..."); } catch(Exception e) { result.Error=(result.Error+" "+e.Message).Trim(); }
                try { Restore(); }
                catch(Exception e) { result.Error=(result.Error+" Restore failed: "+e.Message).Trim(); }
                // Restore already attempted each document and selection. Retrying in
                // Dispose could throw away the outcome of a completed native write.
                finally { contextDirty=false; touched.Clear(); }
                try { quietUi?.Dispose(); }
                catch(Exception e) { result.Error=(result.Error+" "+e.Message).Trim(); }
                SynchronizationContext.SetSynchronizationContext(previousContext);
                result.Diagnostics.Add("Restore assembly view: "+restore.ElapsedMilliseconds+" ms.");
                result.Diagnostics.Add("Material assignment total: "+elapsed.ElapsedMilliseconds+" ms; "+result.RebuildCount+" conditional rebuilds.");
            }
            return result;
        }

        private void ReportStatus(string message)
        {
            quietUi?.SetStatus(message);
            Status?.Invoke(message);
        }

        private static bool MaterialMatches(Body2 body,string configuration,NativeMaterialChoice material,string database,
            MaterialDatabaseCatalog catalog,out string actual,out string actualDatabase)
        {
            actual=body.GetMaterialPropertyName(configuration,out actualDatabase);
            return MaterialMatches(actual,actualDatabase,material,database,catalog);
        }

        private static bool MaterialMatches(string actual,string actualDatabase,NativeMaterialChoice material,string database,
            MaterialDatabaseCatalog catalog)
        {
            return actual==material.Name && catalog.TryResolve(actualDatabase,out var resolved)
                && string.Equals(resolved,database,StringComparison.OrdinalIgnoreCase);
        }

        private static Body2 ResolveBody(Target target,byte[] reference,swBodyType_e type,string name)
        {
            int error;
            var body=target.Part.Extension.GetObjectByPersistReference3(reference,out error) as Body2;
            if(body==null || error!=0 || body.GetType()!=(int)type || body.Name!=name)
                throw new InvalidOperationException("Body reference is stale: "+target.Label+" / "+name);
            return body;
        }

        private bool AssignIfNeeded(Target target,NativeMaterialChoice material,string database,string databaseName,
            MaterialDatabaseCatalog catalog,BulkMaterialResult result)
        {
            if(target.IsPart)
            {
                RequireCurrentPartScope(target);
                var part=(PartDoc)target.Part;
                var actual=part.GetMaterialPropertyName2(target.Configuration,out var actualDatabase);
                if(!target.HasSelectedInheritor || MaterialMatches(actual,actualDatabase,material,database,catalog))
                {
                    VerifyMaterial(target,material,database,catalog);
                    return false;
                }
                AssignPartMaterial(target,part,database,material.Name,result);
                return true;
            }

            var body=ResolveBody(target,target.Reference,swBodyType_e.swSolidBody,target.Name);
            // The body API reads only the explicit override. Inherited part
            // materials still need a native write to create a body override.
            if(MaterialMatches(body,target.Configuration,material,database,catalog,out _,out _))return false;
            // The native setter can report success without an explicit selection.
            if(!body.Select2(false,null))throw new InvalidOperationException("Cannot select source body: "+target.Label);
            VerifySavedOwners?.Invoke();
            result.AffectedKeys.Add(FrameSelection.MaterialBodyKey(target.Document,target.Configuration,target.Name));
            result.MayHaveWritten=true;
            var status=body.SetMaterialProperty(target.Configuration,databaseName,material.Name);
            if(status!=1)throw new InvalidOperationException("SolidWorks rejected "+target.Label+" (material status "+status+").");
            return true;
        }

        private static void RequireCurrentPartScope(Target target)
        {
            if(!target.InheritingBodies.SequenceEqual(InheritingBodies(SourceBodies(target.Part,true),target.Configuration)))
                throw new InvalidOperationException(target.Label+": the bodies inheriting material changed. Review the assignment scope again.");
            foreach(var sheet in target.Sheets)
            {
                var body=ResolveBody(target,sheet.Reference,swBodyType_e.swSheetBody,sheet.Name);
                var material=body.GetMaterialPropertyName(target.Configuration,out var database);
                if(material!=sheet.Material || database!=sheet.Database)
                    throw new InvalidOperationException(target.Label+" / "+sheet.Name+": the surface material changed. Review the assignment scope again.");
            }
        }

        private void AssignPartMaterial(Target target,PartDoc part,string database,string material,BulkMaterialResult result)
        {
            var visual=part.GetMaterialVisualProperties();
            var applyAppearance=visual?.ApplyAppearance==true;
            var applyColor=visual?.ApplyMaterialColorToPart==true;
            var restoreVisuals=applyAppearance || applyColor;
            var thisConfiguration=(int)swInConfigurationOpts_e.swThisConfiguration;
            try
            {
                if(restoreVisuals)
                {
                    visual.ApplyAppearance=false;
                    visual.ApplyMaterialColorToPart=false;
                    if(part.SetMaterialVisualProperties(visual,thisConfiguration,null)!=0)
                        throw new InvalidOperationException("Could not preserve the existing appearance for "+target.Label+".");
                }
                target.Part.ClearSelection2(true);
                VerifySavedOwners?.Invoke();
                result.AffectedKeys.UnionWith(target.InheritingBodies.Select(name=>
                    FrameSelection.MaterialBodyKey(target.Document,target.Configuration,name)));
                result.MayHaveWritten=true;
                part.SetMaterialPropertyName2(target.Configuration,database,material);
                target.Part.SetSaveFlag();
            }
            finally
            {
                if(restoreVisuals)
                {
                    try
                    {
                        // The material setter replaces SolidWorks' visual-properties object.
                        // Read the current object and restore the two application flags on it.
                        var current=part.GetMaterialVisualProperties();
                        if(current==null)throw new InvalidOperationException("SolidWorks returned no visual properties.");
                        if(current.ApplyAppearance!=applyAppearance || current.ApplyMaterialColorToPart!=applyColor)
                        {
                            current.ApplyAppearance=applyAppearance;
                            current.ApplyMaterialColorToPart=applyColor;
                            var status=part.SetMaterialVisualProperties(current,thisConfiguration,null);
                            if(status!=0)
                            {
                                var restored=part.GetMaterialVisualProperties();
                                if(restored==null || restored.ApplyAppearance!=applyAppearance || restored.ApplyMaterialColorToPart!=applyColor)
                                    throw new InvalidOperationException("SolidWorks returned visual-property status "+status+".");
                            }
                        }
                    }
                    catch(Exception error)
                    {
                        result.Warnings.Add("Check the material appearance settings for "+target.Label+". "+error.Message);
                    }
                }
            }
        }

        private static void VerifyMaterial(Target target,NativeMaterialChoice material,string database,MaterialDatabaseCatalog catalog)
        {
            if(target.IsPart)
            {
                var partMaterial=((PartDoc)target.Part).GetMaterialPropertyName2(target.Configuration,out var partDatabase);
                if(target.HasSelectedInheritor && !MaterialMatches(partMaterial,partDatabase,material,database,catalog))
                    throw new InvalidOperationException("Part material assignment could not be verified for "+target.Label+
                        ". Read back '"+partMaterial+"' from '"+partDatabase+"'.");
                foreach(var sheet in target.Sheets)
                {
                    var surface=ResolveBody(target,sheet.Reference,swBodyType_e.swSheetBody,sheet.Name);
                    var effective=surface.GetMaterialPropertyName(target.Configuration,out var sourceDatabase);
                    if(string.IsNullOrWhiteSpace(effective))
                    {
                        effective=partMaterial;
                        sourceDatabase=partDatabase;
                    }
                    if(!MaterialMatches(effective,sourceDatabase,material,database,catalog))
                        throw new InvalidOperationException("Surface material could not be verified for "+target.Label+" / "+sheet.Name+
                            ". Read back '"+effective+"' from '"+sourceDatabase+"'.");
                }
                return;
            }
            var body=ResolveBody(target,target.Reference,swBodyType_e.swSolidBody,target.Name);
            if(!MaterialMatches(body,target.Configuration,material,database,catalog,out var actual,out var actualDatabase))
                throw new InvalidOperationException("Assignment could not be verified for "+target.Label+"; this body may have changed. Read back '"+actual+"' from '"+actualDatabase+"', expected '"+material.Name+"' from '"+database+"'.");
        }

        private void Restore()
        {
            if(!contextDirty)return;
            var failures=new List<string>();
            foreach(var part in touched.ToArray())
                try { Activate(part,configurations[part]);RestoreSelection(part,partSelections[part]); } catch(Exception e) { failures.Add(e.Message); }
            try
            {
                Activate(assembly,assemblyConfiguration);
                RestoreSelection(assembly,selection);
            }
            catch(Exception e) { failures.Add(e.Message); }
            // Restore view flags before hiding windows created by activation;
            // their native view handles may disappear when hidden.
            try { quietUi?.RestoreDocumentUpdates(); } catch(Exception e) { failures.Add(e.Message); }
            quietUi?.ReleaseRedrawForVisibility();
            foreach(var part in touched)
                // Visible can read false solely because frame redraw is disabled.
                // Always restore the saved document visibility explicitly.
                try { part.Visible=visibility[part]; } catch(Exception e) { failures.Add(e.Message); }
            try
            {
                Activate(assembly,assemblyConfiguration);
                RestoreSelection(assembly,selection);
            }
            catch(Exception e) { failures.Add(e.Message); }
            if(failures.Count>0)throw new InvalidOperationException(string.Join("\r\n",failures));
            touched.Clear();
            contextDirty=false;
        }

        private static void RestoreSelection(ModelDoc2 document,List<Tuple<byte[],int>> saved)
        {
            document.ClearSelection2(true);
            var manager=(SelectionMgr)document.SelectionManager;
            foreach(var item in saved)
            {
                int error;
                var obj=document.Extension.GetObjectByPersistReference3(item.Item1,out error);
                if(obj==null || error!=0)throw new InvalidOperationException("An original selection is no longer available.");
                var data=manager.CreateSelectData();data.Mark=item.Item2;
                var selected=obj is Body2 body ? body.Select2(true,data)
                    : obj is Component2 component ? component.Select4(true,data,false)
                    : obj is Entity entity ? entity.Select4(true,data)
                    : obj is Feature feature ? feature.Select2(true,item.Item2)
                    : manager.AddSelectionListObject(obj,data);
                if(!selected)throw new InvalidOperationException("Could not restore an original selection.");
            }
        }

        public void Dispose()
        {
            if(disposed)return;
            disposed=true;
            if(contextDirty)using(quietUi=new MaterialUiUpdateScope(app))Restore();
        }
    }
}
