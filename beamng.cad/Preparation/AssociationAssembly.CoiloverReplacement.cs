using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class CoiloverNativeSpringState
    {
        [DataMember] public string SourceDocument, Configuration;
        [DataMember] public List<CoiloverNativeSpringRecord> Bodies = new List<CoiloverNativeSpringRecord>();
        [DataMember] public List<CoiloverNativeVisibility> Visibility = new List<CoiloverNativeVisibility>();
    }

    [DataContract] internal sealed class CoiloverNativeSpringRecord
    {
        [DataMember] public string Role, GeneratedFeatureReference, TargetPartPath;
        [DataMember] public SelectionReference OriginalBody, GeneratedBody;
    }

    [DataContract] internal sealed class CoiloverNativeVisibility
    {
        [DataMember] public string ComponentReference;
        [DataMember] public Dictionary<string, string> OriginalStates, AppliedStates;
        [DataMember(EmitDefaultValue=false)] public Dictionary<string,int> OriginalOccurrenceVisibility;
    }

    internal sealed partial class AssociationAssembly
    {
        internal Result EditCoiloverSprings(VehicleProject project, string componentId,
            IReadOnlyList<CoiloverNativeSpring> springs, string receiptPath)
        {
            var selection = new FrameSelection(app, source, true);
            selection.ValidateDocument();
            if (!(source is AssemblyDoc) || !ComponentAssignments.SameDocument(source.GetPathName(), project.SourceDocument) ||
                source.IsOpenedReadOnly() || source.GetActiveSketch2() != null)
                throw new InvalidOperationException("Open the writable coilover assembly and finish any active sketch before updating its CAD.");
            if (source.GetSaveFlag()) throw new InvalidOperationException("Save the assembly before updating its coilover CAD.");
            var owner = project.Components.Single(c => c.Id == componentId);
            var procedure = owner.AppearanceCoilover?.Procedure;
            if (!CoiloverAppearance.Supported(owner) || procedure == null || selection.Configuration != owner.Configuration)
                throw new InvalidOperationException("Open the saved configuration for this coilover first.");
            var previous = procedure.NativeState;
            if (previous != null && (!ComponentAssignments.SameDocument(previous.SourceDocument, project.SourceDocument) ||
                previous.Configuration != selection.Configuration))
                throw new InvalidOperationException("Activate the assembly and configuration with the generated coilover bodies first.");
            if (springs.Count == 0 && previous == null) return new Result {Document=source,Project=project,ReceiptPath=receiptPath};
            if (springs.Any(s=>s.Role!="main"&&s.Role!="tender"&&s.Role!="separator") ||
                springs.Select(s => s.Role).Distinct().Count() != springs.Count)
                throw new InvalidOperationException("Each fitted coilover piece needs a distinct role.");

            if (receiptPath != null)
            {
                var receipt = CompanionAssemblyLink.Read(receiptPath);
                if (!ComponentAssignments.SameDocument(receipt.Assembly, source.GetPathName()) ||
                    !ComponentAssignments.SameDocument(receipt.Project, project.FilePath))
                    throw new InvalidOperationException("Open the latest linked companion before editing its coilover parts.");
                return EditCompanionCoilover(project, componentId, springs, previous, receipt,receiptPath);
            }
            return EditSourceCoilover(project, componentId, springs, previous);
        }

        private Result EditCompanionCoilover(VehicleProject project, string componentId,
            IReadOnlyList<CoiloverNativeSpring> springs, CoiloverNativeSpringState previous, Receipt receipt,string receiptPath)
        {
            var oldAssembly = receipt.Assembly;
            var directory = NewCoiloverEditDirectory(Path.GetDirectoryName(oldAssembly));
            var assemblyPath = Path.Combine(directory, "Companion_" + Guid.NewGuid().ToString("N").Substring(0, 8) + ".SLDASM");
            var projectPath = VehicleProject.PathFor(assemblyPath);
            File.Copy(receiptPath,Path.Combine(directory,"previous-working-assembly.json"));
            var oldParts = CoiloverEditedOccurrences(source, springs, previous, true);
            var targets = springs.Select(s => RequireCoiloverOccurrence(source,s.TargetComponentReference ?? s.OriginalBody?.ComponentReference)).ToArray();
            foreach (var target in targets)
                if (((object[])((AssemblyDoc)source).GetComponents(false)).Cast<Component2>()
                    .Count(c => ComponentAssignments.SameDocument(c.GetPathName(),target.GetPathName())) != 1)
                    throw new InvalidOperationException("The companion spring target must be a dedicated part occurrence. Split the coilover before editing this shared part.");

            var relocated = new Dictionary<string,string>(StringComparer.OrdinalIgnoreCase);
            File.Copy(oldAssembly,assemblyPath);
            foreach (var instance in oldParts)
            {
                var oldPath = instance.GetPathName();
                if (instance.GetParent() != null)
                    throw new InvalidOperationException("Edit coilover bodies in top-level working companion parts.");
                if (relocated.ContainsKey(oldPath)) continue;
                var newPath = Path.Combine(directory,"Coilover_" + Guid.NewGuid().ToString("N").Substring(0,8) + ".SLDPRT");
                File.Copy(oldPath,newPath);
                if (!app.ReplaceReferencedDocument(assemblyPath,oldPath,newPath))
                    throw new InvalidOperationException("Could not copy the affected companion part without replacing its native references.");
                relocated.Add(oldPath,newPath);
            }
            JsonFile.Write(projectPath,project);
            var output = VehicleProject.Load(projectPath);
            output.SourceDocument = assemblyPath;
            foreach (var c in output.Components) Retarget(c,oldAssembly,assemblyPath);
            var health = CaptureNativeReferenceHealth(source);
            ModelDoc2 revised = null;
            var completed = false;
            try
            {
                revised = OpenAssembly(assemblyPath,out var opened);
                Activate(revised);
                RebaseReferences(source,revised,output,relocated);
                var instances = CoiloverInstanceMap(source,revised,relocated);
                SelectionReference Rebase(SelectionReference saved)=>RebaseCoiloverSelection(source,revised,instances,saved);
                var newOwner = output.Components.Single(c => c.Id == componentId);
                var newInputs = springs.Select(s=>new CoiloverNativeSpring {
                    Role=s.Role,StartM=s.StartM,Axis=s.Axis,Radial=s.Radial,TranslationM=s.TranslationM,RiseM=s.RiseM,
                    MeanDiameterM=s.MeanDiameterM,WireDiameterM=s.WireDiameterM,Turns=s.Turns,Clockwise=s.Clockwise,
                    OriginalBody=Rebase(s.OriginalBody),FinishBody=Rebase(s.FinishBody),
                    TargetComponentReference=Reference(revised,instances[Reference(source,
                        RequireCoiloverOccurrence(source,s.TargetComponentReference??s.OriginalBody.ComponentReference))])
                }).ToArray();
                var operation = new CoiloverCadEdit(this,revised,directory,true);
                newOwner.AppearanceCoilover.Procedure.NativeState = operation.Apply(newInputs,newOwner.AppearanceCoilover.Procedure.NativeState);
                CoiloverAppearance.Pending(newOwner);
                VerifyCoiloverEdit(revised,output,health);
                operation.SaveParts();
                Activate(revised);
                SaveBodyEditDocument(revised);
                if (File.Exists(output.TemplateDefinitionPath))
                {
                    var copy = Path.Combine(directory,"template-definition.json");
                    File.Copy(output.TemplateDefinitionPath,copy);
                    output.TemplateDefinitionPath = copy;
                }
                FramePipeline.ModProfile.Load(project.ProfilePath).Save(output.ProfilePath);
                foreach (var frame in output.Components.Where(c=>c.Template=="calibrated_frame"&&c.Selections.Count>0))
                    PreparationFile.Load(assemblyPath).Save(new FrameAssignment {Id=frame.Id,Configuration=frame.Configuration,Selections=frame.Selections,Hull=frame.Hull});
                output.Save();

                foreach (var group in receipt.Groups) RebaseCoiloverGroup(group, revised, instances, relocated);
                receipt.PreviousAssembly = oldAssembly;
                receipt.Assembly = assemblyPath;
                receipt.Project = projectPath;
                receipt.Notes.Add("Coilover appearance revision. Original spring bodies retained for physical ownership.");
                var links = new[] {receipt.SourceProject+".companion.json",projectPath+".companion.json",receiptPath};
                var linkBackup = new BodyEditBackup(directory,links);
                try { CompanionAssemblyLink.Promote(receiptPath,receipt); }
                catch { linkBackup.Restore(links); throw; }
                completed = true;
                return new Result {Document=revised,Project=output,ReceiptPath=receiptPath};
            }
            finally
            {
                if (!completed)
                {
                    if (revised != null) app.CloseDoc(revised.GetTitle());
                    Activate(source);
                }
            }
        }

        private Result EditSourceCoilover(VehicleProject project, string componentId,
            IReadOnlyList<CoiloverNativeSpring> springs, CoiloverNativeSpringState previous)
        {
            var edited = CoiloverEditedOccurrences(source,springs,previous,false);
            var directory = NewCoiloverEditDirectory(Path.GetDirectoryName(project.FilePath));
            var paths = new[] {source.GetPathName(),project.FilePath}.Concat(edited.Select(c => c.GetPathName())).ToArray();
            var backup = new BodyEditBackup(directory,paths);
            var output = project.Snapshot();
            var owner = output.Components.Single(c => c.Id == componentId);
            var health = CaptureNativeReferenceHealth(source);
            var originalOccurrences = SourceOccurrencePaths(source);
            var operation = new CoiloverCadEdit(this,source,directory,false);
            const string undoName = "Update coilover appearance";
            var writes = new List<string>();
            var recording = false;
            var undoAvailable = false;
            try
            {
                source.Extension.StartRecordingUndoObject();
                recording = true;
                owner.AppearanceCoilover.Procedure.NativeState = operation.Apply(springs,previous);
                CoiloverAppearance.Pending(owner);
                VerifyCoiloverEdit(source,output,health);
                // End the recording before saving. SolidWorks can discard an open record on Save3.
                undoAvailable = source.Extension.FinishRecordingUndoObject2(undoName,false);
                recording = false;
                operation.SaveParts(writes);
                writes.Add(output.FilePath);
                output.Save();
                Activate(source);
                writes.Add(source.GetPathName());
                SaveBodyEditDocument(source);
                return new Result {Document=source,Project=output};
            }
            catch (Exception failure)
            {
                var recovery = new List<Exception>();
                try
                {
                    Activate(source);
                    if (recording) undoAvailable=source.Extension.FinishRecordingUndoObject2(undoName,false);
                    if (undoAvailable && operation.EditedAssembly && !originalOccurrences.SetEquals(SourceOccurrencePaths(source))) source.EditUndo2(1);
                }
                catch (Exception error) { recovery.Add(error); }
                try { operation.RestoreVisibility(); } catch (Exception error) { recovery.Add(error); }
                try { backup.Restore(writes); } catch (Exception error) { recovery.Add(error); }
                try
                {
                    if (!originalOccurrences.SetEquals(SourceOccurrencePaths(source)))
                    {
                        Activate(source);
                        var reload=(swComponentReloadError_e)source.ReloadOrReplace(false,null,true);
                        if (reload!=swComponentReloadError_e.swReloadOkay || !originalOccurrences.SetEquals(SourceOccurrencePaths(source)))
                            throw new InvalidOperationException("SolidWorks could not reload the original assembly ("+reload+").");
                    }
                    VerifyNativeReferenceHealth(source,health);
                }
                catch (Exception error) { recovery.Add(error); }
                if (recovery.Count != 0)
                    throw new InvalidOperationException("Could not fully restore the coilover edit. The original files are backed up in "+backup.Directory+".",
                        new AggregateException(new[] {failure}.Concat(recovery)));
                throw;
            }
        }

        private static HashSet<string> SourceOccurrencePaths(ModelDoc2 document)=>new HashSet<string>(
            (((AssemblyDoc)document).GetComponents(false) as Array??Array.Empty<object>()).Cast<Component2>()
                .Select(c=>c.Name2+"|"+c.GetPathName()),StringComparer.OrdinalIgnoreCase);

        private static string NewCoiloverEditDirectory(string parent)
        {
            var folder = Path.Combine(parent,"coilover-"+DateTime.UtcNow.ToString("yyyyMMdd-HHmmss")+"-"+Guid.NewGuid().ToString("N").Substring(0,6));
            Directory.CreateDirectory(folder);
            return folder;
        }

        private void VerifyCoiloverEdit(ModelDoc2 document,VehicleProject project,NativeReferenceSnapshot snapshot)
        {
            Activate(document);
            document.EditRebuild3();
            VerifyNativeReferenceHealth(document,snapshot);
            var inspect = new FrameSelection(app,document,true);
            foreach (var component in project.Components.Where(c=>c.Configuration==inspect.Configuration&&
                ComponentAssignments.SameDocument(c.CadSourceDocument,inspect.Document)&&c.Selections.Count>0))
            {
                var ids = inspect.BodyIds(new FrameAssignment {Configuration=component.Configuration,Selections=component.Selections});
                if (!new HashSet<string>(component.BodyIds).SetEquals(ids))
                    throw new InvalidOperationException("The coilover edit would change the physical CAD assignment for " + component.Name + ".");
            }
        }

        private static Component2 RequireCoiloverOccurrence(ModelDoc2 document,string reference)
        {
            var component = Resolve(document,reference) as Component2;
            if (component == null || !(component.GetModelDoc2() is PartDoc) || component.IsSuppressed())
                throw new InvalidOperationException("Resolve the saved coilover part in this assembly and select it again.");
            return component;
        }

        private static Component2[] CoiloverEditedOccurrences(ModelDoc2 document,IReadOnlyList<CoiloverNativeSpring> springs,
            CoiloverNativeSpringState previous,bool companion)
        {
            var owners = springs.Select(s=>s.OriginalBody?.ComponentReference).Concat(
                previous?.Visibility?.Select(v=>v.ComponentReference)??Enumerable.Empty<string>());
            if (companion) owners = owners.Concat(springs.Select(s=>s.TargetComponentReference??s.OriginalBody?.ComponentReference))
                .Concat(previous?.Bodies?.Select(b=>b.GeneratedBody.ComponentReference)??Enumerable.Empty<string>());
            var instances = owners.Distinct().Select(r=>RequireCoiloverOccurrence(document,r)).ToArray();
            foreach (var instance in instances)
            {
                var part = (ModelDoc2)instance.GetModelDoc2();
                if (!File.Exists(instance.GetPathName()) || part.GetSaveFlag() || part.GetActiveSketch2()!=null)
                    throw new InvalidOperationException("Save the affected coilover parts and finish any active sketch before updating coilover CAD.");
            }
            return instances;
        }

        private static Dictionary<string,Component2> CoiloverInstanceMap(ModelDoc2 before,ModelDoc2 after,
            IReadOnlyDictionary<string,string> relocated)
        {
            var candidates = (((AssemblyDoc)after).GetComponents(false) as object[]??Array.Empty<object>()).Cast<Component2>().ToArray();
            var result = new Dictionary<string,Component2>();
            foreach (var original in (((AssemblyDoc)before).GetComponents(false) as object[]??Array.Empty<object>()).Cast<Component2>())
            {
                var oldPath = original.GetPathName();
                var wanted = relocated.TryGetValue(oldPath,out var nextPath)?nextPath:oldPath;
                var matches = candidates.Where(c=>ComponentAssignments.SameDocument(c.GetPathName(),wanted)).ToArray();
                var current = matches.SingleOrDefault(c=>c.Name2==original.Name2)??matches.SingleOrDefault(c=>c.GetID()==original.GetID());
                if (current == null) throw new InvalidOperationException("Could not identify the copied coilover assembly instance "+original.Name2+".");
                result.Add(Reference(before,original),current);
            }
            return result;
        }

        private SelectionReference RebaseCoiloverSelection(ModelDoc2 before,ModelDoc2 after,
            IReadOnlyDictionary<string,Component2> instances,SelectionReference saved)
        {
            if (saved == null) return null;
            var original = Resolve(before,saved.Reference)??throw new InvalidOperationException("Reselect "+saved.Name+" before creating a new companion revision.");
            object replacement;
            string componentReference = null;
            if (string.IsNullOrEmpty(saved.ComponentReference))
            {
                replacement = Resolve(after,saved.Reference);
                if (replacement == null || app.IsSame(original,replacement)==(int)swObjectEquality.swObjectSame)
                    throw new InvalidOperationException("Could not identify the copied assembly datum "+saved.Name+".");
            }
            else
            {
                var old = RequireCoiloverOccurrence(before,saved.ComponentReference);
                var current = instances[Reference(before,old)];
                componentReference = Reference(after,current);
                if (original is Body2 body)
                {
                    replacement = CoiloverBodies(current).SingleOrDefault(b=>b.Name==body.Name);
                }
                else
                {
                    var oldPart = (ModelDoc2)old.GetModelDoc2();
                    var newPart = (ModelDoc2)current.GetModelDoc2();
                    var local = oldPart.Extension.GetCorresponding2(original)??oldPart.Extension.GetCorresponding(original);
                    var localRef = local==null?null:Reference(oldPart,local);
                    var newLocal = localRef==null?null:Resolve(newPart,localRef);
                    replacement = newLocal==null?null:current.GetCorresponding(newLocal);
                }
            }
            if (replacement == null) throw new InvalidOperationException("Could not identify the copied coilover reference "+saved.Name+".");
            return new SelectionReference {Kind=saved.Kind,Name=saved.Name,Reference=Reference(after,replacement),ComponentReference=componentReference};
        }

        private static void RebaseCoiloverProcedure(CoiloverProcedure procedure,ModelDoc2 before,ModelDoc2 after,
            IReadOnlyDictionary<string,Component2> instances,Func<SelectionReference,SelectionReference> rebase)
        {
            if (procedure == null) return;
            var beforePath = before.GetPathName();
            var afterPath = after.GetPathName();
            foreach (var key in procedure.Picks.Keys.ToArray())
            {
                var pick = procedure.Picks[key];
                if (!ComponentAssignments.SameDocument(pick.Document,beforePath)) continue;
                try
                {
                    procedure.Picks[key] = new CoiloverReference {Name=pick.Name,Document=afterPath,Configuration=pick.Configuration,
                        Selection=rebase(pick.Selection),Body=rebase(pick.Body)};
                }
                catch (InvalidOperationException) { /* Keep the old document identity so the pick can be repaired explicitly. */ }
            }
            var state = procedure.NativeState;
            if (state == null || !ComponentAssignments.SameDocument(state.SourceDocument,beforePath)) return;
            foreach (var record in state.Bodies)
            {
                record.OriginalBody = rebase(record.OriginalBody);
                record.GeneratedBody = rebase(record.GeneratedBody);
                record.TargetPartPath = RequireCoiloverOccurrence(after,record.GeneratedBody.ComponentReference).GetPathName();
            }
            foreach (var visibility in state.Visibility)
            {
                var original = RequireCoiloverOccurrence(before,visibility.ComponentReference);
                visibility.ComponentReference = Reference(after,instances[Reference(before,original)]);
            }
            state.SourceDocument = afterPath;
        }

        private static void RebaseCoiloverGroup(Group group,ModelDoc2 revised,IReadOnlyDictionary<string,Component2> instances,
            IReadOnlyDictionary<string,string> relocated)
        {
            if (!string.IsNullOrEmpty(group.ComponentReference)&&instances.TryGetValue(group.ComponentReference,out var instance))
                group.ComponentReference = Reference(revised,instance);
            if (!string.IsNullOrEmpty(group.Part)&&relocated.TryGetValue(group.Part,out var path)) group.Part=path;
            foreach (var member in group.Members??new List<Group>()) RebaseCoiloverGroup(member,revised,instances,relocated);
        }

        private static Body2[] CoiloverBodies(Component2 instance) =>
            (instance.GetBodies3((int)swBodyType_e.swSolidBody,out var ignored) as Array)?.Cast<Body2>().ToArray()??Array.Empty<Body2>();

        private sealed class CoiloverCadEdit
        {
            private readonly AssociationAssembly edit;
            private readonly ModelDoc2 document;
            private readonly string directory;
            private readonly bool companion;
            private readonly string configuration;
            private readonly Dictionary<string,ModelDoc2> changedParts = new Dictionary<string,ModelDoc2>(StringComparer.OrdinalIgnoreCase);
            private readonly Stack<Action> rollbackVisibility = new Stack<Action>();
            internal bool EditedAssembly { get; private set; }

            internal CoiloverCadEdit(AssociationAssembly edit,ModelDoc2 document,string directory,bool companion)
            {
                this.edit=edit;this.document=document;this.directory=directory;this.companion=companion;
                configuration=document.ConfigurationManager.ActiveConfiguration.Name;
            }

            internal CoiloverNativeSpringState Apply(IReadOnlyList<CoiloverNativeSpring> springs,CoiloverNativeSpringState previous)
            {
                var result = new CoiloverNativeSpringState {SourceDocument=document.GetPathName(),Configuration=configuration};
                if (previous != null)
                {
                    foreach (var visibility in previous.Visibility) RestoreOriginalState(visibility);
                }
                foreach (var spring in springs) result.Bodies.Add(CreateReplacement(spring));
                if (previous != null)
                    foreach (var body in previous.Bodies) RemovePreviousBody(body);
                var hidden=result.Bodies.Select(b=>b.OriginalBody).ToLookup(b=>b.ComponentReference);
                var shown=result.Bodies.Where(_=>companion).Select(b=>b.GeneratedBody).ToLookup(b=>b.ComponentReference);
                foreach (var reference in hidden.Select(g=>g.Key).Union(shown.Select(g=>g.Key)))
                {
                    var instance = RequireCoiloverOccurrence(document,reference);
                    var names = hidden[reference].Select(b=>RequireBody(b).Name).Distinct().ToArray();
                    var generated = shown[reference].Select(b=>b.Name).ToArray();
                    object bodyInfo;
                    var allBodies=(instance.GetBodies3((int)swBodyType_e.swAllBodies,out bodyInfo) as Array)?.Cast<Body2>();
                    var wholeOccurrence = !companion && allBodies!=null && new HashSet<string>(allBodies.Select(b=>b.Name)).SetEquals(names);
                    if (wholeOccurrence)
                    {
                        var existing=ReadOccurrenceVisibility(instance);
                        rollbackVisibility.Push(()=>SetOccurrenceVisibility(instance,existing));
                        SetOccurrenceVisibility(instance,existing.ToDictionary(p=>p.Key,p=>(int)swComponentVisibilityState_e.swComponentHidden));
                        result.Visibility.Add(new CoiloverNativeVisibility {ComponentReference=Reference(document,instance),OriginalOccurrenceVisibility=existing});
                        continue;
                    }
                    if (((ModelDoc2)instance.GetModelDoc2()).IsOpenedReadOnly())
                        throw new InvalidOperationException("Unlock the multibody part so a derived display state can hide only its old coilover bodies.");
                    var baseline = ReadStates(instance);
                    var visibility = edit.SetCompanionBodyVisibility(document,instance,names,generated);
                    EditedAssembly = true;
                    rollbackVisibility.Push(visibility.Restore);
                    TrackPart(visibility.Part);
                    result.Visibility.Add(new CoiloverNativeVisibility {ComponentReference=Reference(document,instance),
                        OriginalStates=baseline,AppliedStates=ReadStates(instance)});
                }
                return springs.Count==0?null:result;
            }

            private void TrackPart(ModelDoc2 part)=>changedParts[part.GetPathName()]=part;

            private Dictionary<string,string> ReadStates(Component2 instance)
            {
                edit.Activate(document);
                var names = DisplayStates(document.ConfigurationManager.ActiveConfiguration);
                return names.ToDictionary(name=>name,name=>ReferencedState(instance,name,names.Length),StringComparer.Ordinal);
            }

            private void RestoreOriginalState(CoiloverNativeVisibility visibility)
            {
                var instance = RequireCoiloverOccurrence(document,visibility.ComponentReference);
                if (visibility.OriginalOccurrenceVisibility!=null)
                {
                    var existing=ReadOccurrenceVisibility(instance);
                    if (visibility.OriginalOccurrenceVisibility.Keys.Any(name=>!existing.TryGetValue(name,out var setting)||
                        setting!=(int)swComponentVisibilityState_e.swComponentHidden))
                        throw new InvalidOperationException("Restore the saved component visibility before restoring the original coilover appearance.");
                    rollbackVisibility.Push(()=>SetOccurrenceVisibility(instance,existing));
                    SetOccurrenceVisibility(instance,visibility.OriginalOccurrenceVisibility);
                    return;
                }
                var current = ReadStates(instance);
                if (visibility.AppliedStates.Any(p=>!current.TryGetValue(p.Key,out var state)||state!=p.Value))
                    throw new InvalidOperationException("The saved coilover display states changed. Restore the previously applied display states before continuing.");
                void Restore(IReadOnlyDictionary<string,string> states)
                {
                    edit.Activate(document);
                    foreach (var pair in states) SetReferencedState(instance,pair.Key,pair.Value,current.Count);
                }
                rollbackVisibility.Push(()=>Restore(current));
                Restore(visibility.OriginalStates);
                EditedAssembly = true;
            }

            private Dictionary<string,int> ReadOccurrenceVisibility(Component2 instance)
            {
                var names=DisplayStates(document.ConfigurationManager.ActiveConfiguration);
                return names.ToDictionary(name=>name,name=>OccurrenceVisibility(instance,name),StringComparer.Ordinal);
            }

            private static int OccurrenceVisibility(Component2 instance,string state)
            {
                var values=instance.GetVisibilityInAsmDisplayStates((int)swDisplayStateOpts_e.swSpecifyDisplayState,new[] {state}) as Array;
                if (values?.Length!=1) throw new InvalidOperationException("Could not read the old coilover occurrence visibility.");
                return Convert.ToInt32(values.GetValue(0));
            }

            private void SetOccurrenceVisibility(Component2 instance,IReadOnlyDictionary<string,int> states)
            {
                edit.Activate(document);
                foreach (var group in states.GroupBy(p=>p.Value))
                {
                    var names=group.Select(p=>p.Key).Where(name=>OccurrenceVisibility(instance,name)!=group.Key).ToArray();
                    if (names.Length==0) continue;
                    if (!instance.SetVisibilityInAsmDisplayStates(group.Key,(int)swDisplayStateOpts_e.swSpecifyDisplayState,names)||
                        names.Any(name=>OccurrenceVisibility(instance,name)!=group.Key))
                        throw new InvalidOperationException("SolidWorks could not verify the old coilover occurrence visibility.");
                    EditedAssembly = true;
                }
                document.GraphicsRedraw2();
            }

            internal void RestoreVisibility()
            {
                var failures=new List<Exception>();
                while (rollbackVisibility.Count!=0)
                    try { rollbackVisibility.Pop()(); }
                    catch (Exception error) { failures.Add(error); }
                if (failures.Count!=0) throw new AggregateException(failures);
            }

            private Body2 RequireBody(SelectionReference saved)
            {
                var selected = Resolve(document,saved?.Reference) as Body2;
                var instance = RequireCoiloverOccurrence(document,saved?.ComponentReference);
                var current = selected==null?null:CoiloverBodies(instance).SingleOrDefault(b=>b.Name==selected.Name);
                if (current==null)
                    throw new InvalidOperationException("Reselect the original solid body for the coilover piece.");
                return current;
            }

            private CoiloverNativeSpringRecord CreateReplacement(CoiloverNativeSpring spring)
            {
                edit.Activate(document);
                var original = RequireBody(spring.OriginalBody);
                var originalComponent = RequireCoiloverOccurrence(document,spring.OriginalBody.ComponentReference);
                var finish = ReadFinish(spring.FinishBody??(spring.Role=="separator"?spring.OriginalBody:null));
                var name = "BeamNG_"+SafeName(spring.Role)+"_"+Guid.NewGuid().ToString("N").Substring(0,10);
                var template = edit.app.GetUserPreferenceStringValue((int)swUserPreferenceStringValue_e.swDefaultTemplatePart);
                if (!File.Exists(template)) throw new InvalidOperationException("Set an empty default SolidWorks part template before creating coilover bodies.");
                // Sketch and sweep selection require an activatable document window.
                var scratch = edit.app.NewDocument(template,0,0,0) as ModelDoc2??
                    throw new InvalidOperationException("Could not create a temporary SolidWorks coilover part.");
                try
                {
                    edit.Activate(scratch);
                    Body2 shape;
                    if (spring.Role=="separator")
                    {
                        shape = original.Copy2(false) as Body2??throw new InvalidOperationException("Could not copy the crossover separator.");
                        Transform(shape,originalComponent.Transform2);
                        var shift = spring.TranslationM;
                        var math = (MathUtility)edit.app.GetMathUtility();
                        Transform(shape,(MathTransform)math.CreateTransform(new[] {1d,0,0,0,1,0,0,0,1,shift[0],shift[1],shift[2],1,0,0,0}));
                    }
                    else shape = CoiloverNativeSpring.CreateSolid(scratch,spring).Copy2(false) as Body2??
                        throw new InvalidOperationException("Could not copy the generated spring solid.");

                    var destination = companion?RequireCoiloverOccurrence(document,spring.TargetComponentReference??spring.OriginalBody.ComponentReference):null;
                    string featureReference = null;
                    if (destination != null)
                    {
                        var part = (ModelDoc2)destination.GetModelDoc2();
                        Transform(shape,(MathTransform)destination.Transform2?.Inverse());
                        edit.InPartVisibilityConfiguration(document,part,destination.ReferencedConfiguration,config=>
                        {
                            featureReference = Import(part,shape,name,finish);
                            // Other assembly configurations can reference the same part configuration.
                            // Leave the new body hidden in existing states until the active occurrence
                            // selects a derived state for the replacement.
                            foreach (var state in DisplayStates(config))
                            {
                                ApplyPartDisplayState(config,state);
                                var visible=VisiblePartBodies((PartDoc)part);
                                visible.Remove(name);
                                SetVisibleBodies((PartDoc)part,visible);
                            }
                        });
                        TrackPart(part);
                    }
                    else
                    {
                        edit.Activate(scratch);
                        if (spring.Role=="separator") featureReference = Import(scratch,shape,name,finish);
                        else
                        {
                            var body=((object[])((PartDoc)scratch).GetBodies2((int)swBodyType_e.swSolidBody,false)).Cast<Body2>().Single();
                            NameAndFinish(scratch,body,name,finish);
                        }
                        var generatedPath = Path.Combine(directory,name+".SLDPRT");
                        Save(scratch,generatedPath);
                        edit.Activate(document);
                        destination = ((AssemblyDoc)document).AddComponent5(generatedPath,0,"",false,"",0,0,0)??
                            throw new InvalidOperationException("Could not add the generated coilover component to the source assembly.");
                        EditedAssembly = true;
                        var math = (MathUtility)edit.app.GetMathUtility();
                        destination.Transform2 = (MathTransform)math.CreateTransform(new[] {1d,0,0,0,1,0,0,0,1,0,0,0,1,0,0,0});
                        edit.Activate(document);
                        document.ClearSelection2(true);
                        if (!destination.Select4(false,null,false)) throw new InvalidOperationException("Could not select the generated source spring.");
                        ((AssemblyDoc)document).FixComponent();
                        document.ClearSelection2(true);
                        foreach (var other in ((string[])document.GetConfigurationNames()).Where(c=>c!=configuration))
                            if (!((AssemblyDoc)document).SetComponentState((int)swComponentSuppressionState_e.swComponentSuppressed,
                                new object[] {destination},(int)swInConfigurationOpts_e.swSpecifyConfiguration,other,false))
                                throw new InvalidOperationException("Could not scope the generated spring to the active assembly configuration.");
                    }
                    edit.Activate(document);
                    var inserted = CoiloverBodies(destination).SingleOrDefault(body=>body.Name==name)??
                        throw new InvalidOperationException("Could not resolve the generated coilover body after insertion.");
                    return new CoiloverNativeSpringRecord {Role=spring.Role,OriginalBody=spring.OriginalBody,
                        TargetPartPath=destination.GetPathName(),GeneratedFeatureReference=featureReference,
                        GeneratedBody=new SelectionReference {Kind="body",Name=name,Reference=Reference(document,inserted),
                            ComponentReference=Reference(document,destination)}};
                }
                finally
                {
                    edit.app.CloseDoc(scratch.GetTitle());
                    edit.Activate(document);
                }
            }

            private static void Transform(Body2 shape,MathTransform transform)
            {
                if (transform!=null&&!shape.ApplyTransform(transform))
                    throw new InvalidOperationException("Could not transform the generated body to its coilover part coordinates.");
            }

            private (double[] Legacy,NativeAppearance Native) ReadFinish(SelectionReference selected)
            {
                if (selected==null) return default;
                var instance=RequireCoiloverOccurrence(document,selected.ComponentReference);
                var entity=Resolve(document,selected.Reference);
                var face=entity as Face2;
                var body=entity as Body2??face?.GetBody() as Body2;
                if (body==null) throw new InvalidOperationException("Reselect the spring model whose appearance you want to copy.");
                face=face??((object[])body.GetFaces()).Cast<Face2>().OrderByDescending(f=>f.GetArea()).First();
                var reader=new SolidWorksAppearances(edit.app,instance,body);
                var native=reader.ReadNative(face);
                return (Color(reader.Read(face)),native==null?null:new NativeAppearance(native));
            }

            private string Import(ModelDoc2 part,Body2 shape,string name,(double[] Legacy,NativeAppearance Native) finish)
            {
                part.ClearSelection2(true);
                var feature=((PartDoc)part).CreateFeatureFromBody3(shape,false,(int)swCreateFeatureBodyOpts_e.swCreateFeatureBodyCheck) as Feature;
                if (feature==null || !(feature.GetBody() is Body2 body))
                    throw new InvalidOperationException("Could not add the checked solid to the coilover part.");
                feature.Name=name;
                NameAndFinish(part,body,name,finish);
                var others=((string[])part.GetConfigurationNames()).Where(c=>c!=part.ConfigurationManager.ActiveConfiguration.Name).ToArray();
                if (others.Length>0&&!feature.SetSuppression2((int)swFeatureSuppressionAction_e.swSuppressFeature,(int)swInConfigurationOpts_e.swSpecifyConfiguration,others))
                    throw new InvalidOperationException("Could not scope the generated body to the coilover part configuration.");
                part.EditRebuild3();
                return Reference(part,feature);
            }

            private void NameAndFinish(ModelDoc2 part,Body2 body,string name,(double[] Legacy,NativeAppearance Native) finish)
            {
                body.Name=name;
                if (body.Name!=name) throw new InvalidOperationException("SolidWorks could not retain the generated coilover body name.");
                if (finish.Legacy==null) return;
                var faces=((object[])body.GetFaces()).Cast<Face2>().ToArray();
                foreach (var face in faces) face.MaterialPropertyValues=finish.Legacy;
                finish.Native?.Apply(part,faces,directory,new List<string>(),edit.app);
            }

            private void RemovePreviousBody(CoiloverNativeSpringRecord record)
            {
                var occurrence=RequireCoiloverOccurrence(document,record.GeneratedBody.ComponentReference);
                if (!ComponentAssignments.SameDocument(occurrence.GetPathName(),record.TargetPartPath))
                    throw new InvalidOperationException("The previously generated coilover body no longer belongs to its recorded part.");
                if (!companion)
                {
                    var oldBody=RequireBody(record.GeneratedBody);
                    object info;
                    if (oldBody.Name!=record.GeneratedBody.Name ||
                        (occurrence.GetBodies3((int)swBodyType_e.swAllBodies,out info) as Array)?.Length!=1)
                        throw new InvalidOperationException("The generated spring part has changed. Its occurrence was kept to preserve your CAD edits.");
                    RemoveInstance(document,occurrence,record.GeneratedBody.Name);
                    EditedAssembly = true;
                    return;
                }
                var part=(ModelDoc2)occurrence.GetModelDoc2();
                edit.InPartVisibilityConfiguration(document,part,occurrence.ReferencedConfiguration,config=>
                {
                    var feature=Resolve(part,record.GeneratedFeatureReference) as Feature;
                    if (feature==null || feature.Name!=record.GeneratedBody.Name || !(feature.GetBody() is Body2 body) || body.Name!=record.GeneratedBody.Name)
                        throw new InvalidOperationException("The previously generated coilover feature could not be identified safely.");
                    part.ClearSelection2(true);
                    if(!feature.Select2(false,0)||!part.Extension.DeleteSelection2(0))
                        throw new InvalidOperationException("Could not remove the previous generated coilover feature.");
                    part.EditRebuild3();
                });
                TrackPart(part);
            }

            internal void SaveParts(List<string> writes=null)
            {
                foreach (var pair in changedParts)
                {
                    writes?.Add(pair.Key);
                    edit.SaveBodyEditDocument(pair.Value);
                }
            }
        }
    }
}
