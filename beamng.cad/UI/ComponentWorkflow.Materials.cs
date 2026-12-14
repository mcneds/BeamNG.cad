using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private FlowLayoutPanel componentMaterialActions;
        private TextBox componentMaterials;
        private string materialOwner;
        private List<SelectionReference> materialSelections;
        private bool pickingComponentMaterial;
        internal event Action<IReadOnlyCollection<(string Document,string Configuration,string Body)>,int> MaterialInputsChanged;
        internal event Action<string> ReviewMaterialsRequested;
        private void AddComponentMaterialControls(TableLayoutPanel properties)
        {
            var section=Section(properties,"SolidWorks materials",
                "Assign a material to solid bodies in the current SolidWorks selection or in the saved component. For surface bodies, assign a material to their owning part in SolidWorks. Instances of the same part configuration share body materials. Save the CAD documents to keep changes.");
            var current=new Button {Name="SetMaterialForCurrentSelection",Text="Set material for current CAD selection",AutoSize=true};
            current.Click+=(sender,args)=>Run(()=>SetComponentMaterials(true));
            section.Controls.Add(current);
            componentMaterialActions=Flow();
            Button(componentMaterialActions,"Set material for saved component",()=>Run(()=>SetComponentMaterials(false)));
            componentMaterialActions.Controls.Add(RegisteredButton.RefreshComponentMaterials(this));
            section.Controls.Add(componentMaterialActions);
            section.Controls.Add(new Label {Text="Saved component materials",AutoSize=true});
            componentMaterials=new TextBox
            {
                Name="ComponentSolidWorksMaterials", AccessibleName="SolidWorks materials for saved physical CAD",
                Multiline=true, ReadOnly=true, ScrollBars=ScrollBars.Both, WordWrap=false, Height=155, Width=380
            };
            section.Controls.Add(componentMaterials);
        }

        private void AddReviewMaterialsButton(FlowLayoutPanel section)
        {
            var review=new Button {Name="ReviewComponentMaterials",Text="Review Materials",AutoSize=true};
            review.Click+=(sender,args)=>ReviewMaterialsRequested?.Invoke(Selected?.Id);
            section.Controls.Add(review);
        }

        internal void InvalidatePhysicalProperties(ComponentDefinition component)=>InvalidateHullPreview(component);

        internal void InvalidateProjectMaterialInputs(HashSet<string> targetIds,
            HashSet<(string Document,string Configuration,string Body)> targets,int stampBeforeWrite)
        {
            try { InvalidateComponentMaterialInputs(null,targetIds,targets); }
            finally { MaterialInputsChanged?.Invoke(targets,stampBeforeWrite); }
        }

        private void LoadComponentMaterialControls(ComponentDefinition component)
        {
            var available=component?.Selections?.Count>0 && component.Template!="calibrated_frame";
            componentMaterialActions.Enabled=available;
            var owner=available?component.Id:null;
            if(owner!=null&&owner==materialOwner&&ReferenceEquals(materialSelections,component.Selections))return;
            materialOwner=owner;
            materialSelections=available?component.Selections:null;
            componentMaterials.Text=available?"Refresh materials to inspect the saved CAD bodies."
                :component?.Template=="calibrated_frame"?"Open Frame to inspect the saved frame materials."
                :"Select a saved component to inspect its materials.";
        }

        private FrameAssignment ComponentMaterialAssignment(ComponentDefinition component)
        {
            if(component.Template=="calibrated_frame")
                throw new InvalidOperationException("Use the Frame workflow to assign materials to the calibrated frame.");
            var assignment=AssignmentInspection.Capture(component,false);
            AssignmentInspection.CheckDocument(component,false,selection.Document);
            if(assignment.Configuration!=selection.Configuration)
                throw new InvalidOperationException("Activate SolidWorks configuration '"+assignment.Configuration+"' to inspect this component's saved materials.");
            return assignment;
        }

        internal CadMaterialInspection LastComponentMaterials { get; private set; }

        private Task RefreshComponentMaterials()
        {
            var component=Required();
            try
            {
                LastComponentMaterials = null;
                var receipt = CadMaterialAudit.ReadGroup(app, selection.Document, selection.Configuration,
                    model.GetUpdateStamp(), "component", component.Id, cancel.Token, project.FilePath,
                    project.Identity.Id, project.OpenedRevision);
                componentMaterials.Text = receipt.Snapshot.Summary();
                LastComponentMaterials = receipt;
                status.Text="Read SolidWorks materials for "+component.Name+".";
            }
            catch(Exception error)
            {
                componentMaterials.Text=error.Message;
                throw;
            }
            return Task.CompletedTask;
        }

        private async Task SetComponentMaterials(bool currentSelection)
        {
            var targetTime=Stopwatch.StartNew();
            var component=currentSelection?null:Required();
            var saved=component==null?null:ComponentMaterialAssignment(component);
            var scope=component?.Name??"the current SolidWorks selection";
            status.Text="Inspecting material targets for "+scope+"...";
            List<Tuple<Component2,Body2>> targets;
            using(var quiet=new MaterialUiUpdateScope(app))
            {
                quiet.Track(model);
                targets=currentSelection?selection.MaterialBodies(null):selection.ComponentMaterialBodies(saved,component.BodyIds,false);
            }
            if(targets.Count==0)
                throw new InvalidOperationException("Choose solid bodies. For a surface, assign a material to its owning part in SolidWorks.");
            var targetIds=currentSelection
                ?new HashSet<string>(targets.Select(pair=>selection.BodyId(pair.Item1,pair.Item2)),StringComparer.Ordinal)
                :new HashSet<string>(StringComparer.Ordinal);
            var targetKeys=new HashSet<(string Document,string Configuration,string Body)>(
                targets.Select(pair=>FrameSelection.MaterialBodyKey(pair.Item1,pair.Item2)));

            using(var assignment=new BulkMaterialAssignment(app,model,targets))
            {
                Report("Material targets: "+targetTime.ElapsedMilliseconds+" ms.");
                assignment.Status=message=>{status.Text=message;status.Refresh();};
                status.Text="Choose a SolidWorks material for "+assignment.Count+" unique bodies.";
                pickingComponentMaterial=true;
                stop.Enabled=false;
                NativeMaterialChoice choice;
                try {choice=MaterialPicker.Pick(this,app,assignment.Count,Report);}
                finally {pickingComponentMaterial=false;stop.Enabled=true;}
                cancel.Token.ThrowIfCancellationRequested();
                if(choice==null)
                {
                    status.Text="Material assignment cancelled.";
                    return;
                }

                var progressTime=Stopwatch.StartNew();
                var assemblyStampBeforeWrite=model.GetUpdateStamp();
                var result=await assignment.ApplyAsync(choice,(done,total,label)=>
                {
                    if(done!=1 && done!=total && progressTime.ElapsedMilliseconds<12)return;
                    progressTime.Restart();
                    progress.Style=ProgressBarStyle.Continuous;
                    progress.Value=done*100/total;
                    status.Text="Checking "+choice.Name+" on "+scope+" ("+done+" / "+total+").";
                },cancel.Token);
                status.Text=result.Summary;
                if(result.Error!=null)status.ForeColor=Color.DarkRed;
                Report(choice.Name+": "+result.Summary);
                foreach(var detail in result.Diagnostics)Report(detail);
                foreach(var label in result.Applied)Report("Assigned: "+label);
                foreach(var label in result.AlreadyAssigned)Report("Already assigned: "+label);
                foreach(var label in result.Remaining)Report("Not confirmed: "+label);

                // A failed readback can follow a successful native write. Discard
                // cached mass inputs even when native confirmation is incomplete.
                if(!result.MayHaveWritten && result.AlreadyAssigned.Count==0)return;
                var refreshTime=Stopwatch.StartNew();
                try
                {
                    if(result.MayHaveWritten)
                    {
                        try
                        {
                            var affected=InvalidateComponentMaterialInputs(component,targetIds,targetKeys);
                            if(affected.Count>0)
                                status.Text+=" Preview or regenerate affected components to capture the current materials.";
                            if(currentSelection && Selected!=null && affected.Contains(Selected.Id))
                                componentMaterials.Text="Refresh materials to inspect the updated saved CAD bodies.";
                        }
                        finally {MaterialInputsChanged?.Invoke(targetKeys,assemblyStampBeforeWrite);}
                    }
                    if(currentSelection)return;
                    try {componentMaterials.Text=selection.ReadMaterials(saved).Summary();}
                    catch(Exception error)
                    {
                        componentMaterials.Text="Refresh materials to retry readback. "+error.Message;
                        Report(error.ToString());
                    }
                }
                finally {Report("Component material summary and project refresh: "+refreshTime.ElapsedMilliseconds+" ms.");}
            }
        }

        private HashSet<string> InvalidateComponentMaterialInputs(ComponentDefinition saved,
            HashSet<string> targetIds,HashSet<(string Document,string Configuration,string Body)> targets)
        {
            var affected=new HashSet<string>(StringComparer.Ordinal);
            var sourceDocuments=new Dictionary<string,string>(StringComparer.Ordinal);
            var document=selection.Document;
            var incompleteTargets=targets.Where(key=>!FrameSelection.HasMaterialBodyKey(key)).ToArray();
            bool MatchesOccurrence(ComponentDefinition component)
            {
                if(component.BodyIds?.Any(targetIds.Contains)!=true)return false;
                try
                {
                    return string.IsNullOrWhiteSpace(component.CadSourceDocument) ||
                        ComponentAssignments.SameDocument(component.CadSourceDocument,document);
                }
                catch(ArgumentException) {return true;}
                catch(NotSupportedException) {return true;}
            }
            bool AffectedGeometry(GeometryPackage geometry)
            {
                if(geometry?.Meshes?.Count>0)
                    return geometry.Meshes.Any(mesh=>
                    {
                        if(mesh==null)return true;
                        var key=FrameSelection.MaterialBodyKey(mesh.SourceDocument,mesh.Configuration,mesh.Body);
                        if(targets.Contains(key))return true;
                        if(FrameSelection.HasMaterialBodyKey(key))return incompleteTargets.Any(target=>CompatibleMaterialBodyKeys(target,key));
                        return targets.Any(target=>CompatibleMaterialBodyKeys(target,key));
                    });
                return true;
            }
            foreach(var component in project.Components)
            {
                var direct=(saved!=null && saved.Id==component.Id) || MatchesOccurrence(component);
                GeometryPackage geometry=null;
                if(!string.IsNullOrWhiteSpace(component.GeometryDirectory) && (!direct || string.IsNullOrWhiteSpace(component.CadSourceDocument)))
                    geometry=ReadCachedMaterialGeometry(component.GeometryDirectory,component.Name);
                if(direct || (!string.IsNullOrWhiteSpace(component.GeometryDirectory) && AffectedGeometry(geometry)))
                {
                    affected.Add(component.Id);
                    // Older projects might record the assembly only in the cached export.
                    var source=geometry?.SourceDocument;
                    sourceDocuments[component.Id]=string.IsNullOrWhiteSpace(source)&&direct?document:source;
                }
            }
            foreach(var member in project.JointWorkspace.Members)
            {
                if(affected.Contains(member.ComponentId) || string.IsNullOrWhiteSpace(member.GeometryDirectory))continue;
                var geometry=ReadCachedMaterialGeometry(member.GeometryDirectory,member.Name);
                if(AffectedGeometry(geometry))
                {
                    affected.Add(member.ComponentId);
                    sourceDocuments[member.ComponentId]=geometry?.SourceDocument;
                }
            }
            if(affected.Count==0)return affected;
            foreach(var component in project.Components.Where(c=>affected.Contains(c.Id)))
            {
                if(string.IsNullOrWhiteSpace(component.CadSourceDocument))
                    component.CadSourceDocument=sourceDocuments[component.Id];
                component.GeometryDirectory=null;
                component.MassAcknowledgement="";
                InvalidateHullPreview(component);
            }
            foreach(var member in project.JointWorkspace.Members.Where(m=>affected.Contains(m.ComponentId)))
                member.GeometryDirectory=null;
            Save();
            RefreshLists();
            return affected;
        }

        private GeometryPackage ReadCachedMaterialGeometry(string directory,string owner)
        {
            try
            {
                var path=Path.Combine(directory,"geometry.json");
                return File.Exists(path)?JsonFile.Read<GeometryPackage>(path):null;
            }
            catch(Exception error) when(error is IOException||error is UnauthorizedAccessException||error is SerializationException||error is ArgumentException)
            {
                Report("Could not inspect cached geometry for "+owner+": "+error.Message);
                return null;
            }
        }

        private static bool CompatibleMaterialBodyKeys(
            (string Document,string Configuration,string Body) left,(string Document,string Configuration,string Body) right)
        {
            bool Match(string a,string b)=>string.IsNullOrWhiteSpace(a)||string.IsNullOrWhiteSpace(b)||StringComparer.Ordinal.Equals(a,b);
            return Match(left.Document,right.Document) && Match(left.Configuration,right.Configuration) && Match(left.Body,right.Body);
        }
    }
}
