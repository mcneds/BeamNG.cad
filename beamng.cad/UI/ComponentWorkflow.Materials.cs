using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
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
            section.Controls.Add(RegisteredButton.AssignComponentSelection(this));
            componentMaterialActions=Flow();
            componentMaterialActions.Controls.Add(RegisteredButton.AssignComponentMaterial(this));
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

        internal void RefreshAfterMaterialWrite(CadMaterialAssignmentReceipt receipt)
        {
            if (!receipt.MayHaveWritten) return;
            try
            {
                var pending = receipt.SavedProjectSha256 == null;
                foreach (var group in project.Components.Where(c => pending || receipt.InvalidatedGroups.Contains(c.Id)))
                    InvalidateHullPreview(group);
                if (pending || receipt.InvalidatedGroups.Count == 0) return;
                project = project.ReloadSameProject();
                RefreshLists();
                ProjectChanged?.Invoke();
            }
            finally { MaterialInputsChanged?.Invoke(receipt.Result.AffectedKeys, receipt.Review.UpdateStamp); }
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
                selection.ValidateDocument();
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

        internal CadMaterialAssignmentReceipt LastComponentAssignment { get; private set; }

        private async Task SetComponentMaterials(bool currentSelection)
        {
            LastComponentAssignment = null;
            selection.ValidateDocument();
            var targetTime=Stopwatch.StartNew();
            var component=currentSelection?null:Required();
            var saved=component==null?null:ComponentMaterialAssignment(component);
            var scope=component?.Name??"the current SolidWorks selection";
            status.Text="Inspecting material targets for "+scope+"...";
            var review = CadMaterialAssignment.Review(app, selection.Document, selection.Configuration,
                model.GetUpdateStamp(), currentSelection ? "solidSelection" : "component", cancel.Token,
                project.FilePath, project.Identity.Id, project.OpenedRevision, component?.Id);
            Report("Material targets: "+targetTime.ElapsedMilliseconds+" ms.");
            Action<string> reportStatus=message=>{status.Text=message;status.Refresh();};
            status.Text="Choose a SolidWorks material for "+review.Targets.Count+" unique bodies.";
            pickingComponentMaterial=true;
            stop.Enabled=false;
            CadMaterialOption choice;
            try {choice=MaterialPicker.Pick(this,review,Report);}
            finally {pickingComponentMaterial=false;stop.Enabled=true;}
            cancel.Token.ThrowIfCancellationRequested();
            if(choice==null)
            {
                status.Text="Material assignment cancelled.";
                return;
            }

            var progressTime=Stopwatch.StartNew();
            LastComponentAssignment=await CadMaterialAssignment.ApplyAsync(app,review,choice,cancel.Token,(done,total,label)=>
            {
                if(done!=1 && done!=total && progressTime.ElapsedMilliseconds<12)return;
                progressTime.Restart();
                progress.Style=ProgressBarStyle.Continuous;
                progress.Value=done*100/total;
                status.Text="Checking "+choice.Name+" on "+scope+" ("+done+" / "+total+").";
            },reportStatus);
            var result=LastComponentAssignment.Result;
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
                    RefreshAfterMaterialWrite(LastComponentAssignment);
                    var affected = LastComponentAssignment.InvalidatedGroups;
                    if (affected.Count > 0)
                        status.Text += " Preview or regenerate affected components to capture the current materials.";
                    if (currentSelection && Selected != null && affected.Contains(Selected.Id))
                        componentMaterials.Text = "Refresh materials to inspect the updated saved CAD bodies.";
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

        private GeometryPackage ReadCachedMaterialGeometry(string directory,string owner)
            => CadMaterialInvalidation.ReadCachedMaterialGeometry(directory,owner,Report);
    }
}
