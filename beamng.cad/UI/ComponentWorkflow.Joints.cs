using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private void PrepareNativeMate()
        {
            var receipt=CompanionAssemblyLink.Read(CompanionReceipt());
            if(!ComponentAssignments.SameDocument(receipt.Project,project.FilePath))throw new InvalidOperationException("Open the current companion to author native mates.");
            var manager=(SelectionMgr)model.SelectionManager;var selected=new List<object>();var instances=new Dictionary<string,Component2>();
            for(var i=1;i<=manager.GetSelectedObjectCount2(-1);i++)
            {
                selected.Add(manager.GetSelectedObject6(i,-1));var component=manager.GetSelectedObjectsComponent4(i,-1) as Component2;
                if(component!=null)instances[component.Name2]=component;
            }
            if(instances.Count<2)throw new InvalidOperationException("Select mate geometry on two companion members first.");
            foreach(var instance in instances.Values)
            {
                var reference=Convert.ToBase64String((byte[])model.Extension.GetPersistReference3(instance));
                var owners=project.Components.Where(c=>c.Selections.Any(s=>s.ComponentReference==reference)).ToArray();
                if(owners.Length!=1)throw new InvalidOperationException("Mate selection must belong to exactly one tagged companion group.");
                if(owners[0].Template=="calibrated_frame"||owners[0].MvpRole=="frame")continue;
                if(instance.IsFixed())
                {
                    model.ClearSelection2(true);instance.Select4(false,null,false);((AssemblyDoc)model).UnfixComponent();
                    var member=project.JointWorkspace.Members.FirstOrDefault(m=>m.ComponentReference==reference);if(member!=null)member.PlacementFixed=false;
                }
            }
            model.ClearSelection2(true);foreach(var item in selected)manager.AddSelectionListObject(item,manager.CreateSelectData());
            Save();if(!app.RunCommand(90,""))throw new InvalidOperationException("SolidWorks could not open Mate. Use Assembly > Mate with the selected companion geometry.");
        }
        private async Task ScanJoints()
        {
            await FramePipeline.JointReview.Refresh(app,model,project,settings,new Progress<string>(Report),cancel.Token);
            RefreshLists();status.Text="Scanned "+project.JointWorkspace.Mates.Count+" native mates. Review the proposed motion and bind actual hardpoints; failure settings remain separate.";
        }
        private ComponentDefinition RequestOwner(JointRequest request)
        {
            var exact=project.Components.FirstOrDefault(c=>request.Id.StartsWith(c.Id+".",StringComparison.Ordinal));
            if(exact!=null)return exact;
            var choices=project.Components.Where(c=>c.MvpRole==request.Role).ToArray();
            if(choices.Length==1)return choices[0];
            if(Selected!=null&&choices.Contains(Selected))return Selected;
            throw new InvalidOperationException("Select the physical CAD group for "+request.Label+" first.");
        }
        private void CaptureJointPoint(JointRequest request)
        {
            var owner=RequestOwner(request);var anchor=new MountAnchors(app,model).Capture(owner,request.Label);
            var previous=project.JointWorkspace.Bindings.FirstOrDefault(b=>b.Request==request.Id);
            if(previous?.AnchorId!=null)
            {
                anchor.Id=previous.AnchorId;project.Anchors.RemoveAll(a=>a.Id==anchor.Id);
            }
            project.Anchors.Add(anchor);project.JointWorkspace.Bindings.RemoveAll(b=>b.Request==request.Id);
            project.JointWorkspace.Bindings.Add(new HardpointBinding {Request=request.Id,ComponentId=owner.Id,AnchorId=anchor.Id});
            project.JointWorkspace.Mode="authored";Save();RefreshLists();status.Text=request.Label+": CAD reference saved.";
        }
        internal JointBindingReceipt LastJointBinding { get; private set; }

        private void ShowBinding(JointBindingReceipt receipt)
        {
            LastJointBinding = receipt;
            project = receipt.SavedProject;
            RefreshLists();
            ProjectChanged?.Invoke();
        }

        private void MirrorRequestedPoint(JointRequest request) => Run(() => MirrorJointPoints(targetId: request.Id));
        private void MirrorRequestedSide(char side) => Run(() => MirrorJointPoints(sourceSide: side));
        private void RemoveRequestedMirror(JointRequest request) => Run(() => RemoveMirroredPoint(request));
        private void BindRequestedJoint(JointRequest request) => Run(() => {
            BindJointCenter(request);
            return Task.CompletedTask;
        });

        private Task MirrorJointPoints(string targetId=null,char? sourceSide=null)
        {
            LastJointBinding = null;
            var action = targetId != null ? "add" : sourceSide == 'L' ? "leftToRight" : "rightToLeft";
            ShowBinding(JointBindings.Mirror(project.FilePath, project.Identity.Id, project.OpenedRevision, action, targetId));
            var count = LastJointBinding.Changes.Length;
            status.Text = "Mirrored " + count + (count == 1 ? " hardpoint" : " hardpoints") + " across BeamNG X = 0.";
            return Task.CompletedTask;
        }

        private Task RemoveMirroredPoint(JointRequest request)
        {
            LastJointBinding = null;
            ShowBinding(JointBindings.Mirror(project.FilePath, project.Identity.Id, project.OpenedRevision, "remove", request.Id));
            status.Text = "Removed the mirrored point for " + request.Label + ".";
            return Task.CompletedTask;
        }

        private void BindJointCenter(JointRequest request)
        {
            LastJointBinding = null;
            var owner = RequestOwner(request);
            var opened = project;
            var pin = opened.OpenedRevision;
            var workspace = JointWorkspace.ForCurrentAssembly(opened);
            var choices = workspace.Joints.Where(j => JointBindings.CanBind(j) && (j.Parent == owner.Id || j.Child == owner.Id)).ToList();
            if(choices.Count==0)throw new InvalidOperationException("Scan and approve a joint on "+owner.Name+", or capture its actual CAD point.");
            var previous=project.JointWorkspace.Bindings.FirstOrDefault(b=>b.Request==request.Id);
            var captured=project.Anchors.FirstOrDefault(a=>a.Id==previous?.AnchorId&&a.Status=="resolved"&&a.ComponentId==owner.Id);
            var mirrored=!string.IsNullOrEmpty(previous?.MirrorRequest)&&
                VehicleReadiness.MirrorSource(project,workspace,mvpCatalog.JointRequests(project),request)?.Id==previous.MirrorRequest;
            using(var picker=new HandbookForm {Text="Choose reviewed joint for "+request.Label,Width=680,Height=350,StartPosition=FormStartPosition.CenterParent})
            {
                var items=new ListBox {Dock=DockStyle.Fill,DisplayMember="Label",DataSource=choices};
                var canKeepPoint=captured!=null||mirrored;
                var keepPoint=new CheckBox {Text=mirrored?"Keep the mirrored point on this joint":"Keep the captured CAD point on this joint (for distinct hinge pivots / bearing endpoints)",Dock=DockStyle.Bottom,Height=44,Enabled=canKeepPoint,Checked=canKeepPoint};
                var apply=RegisteredButton.ConfirmJointBinding();apply.Dock=DockStyle.Bottom;picker.Controls.Add(items);picker.Controls.Add(keepPoint);picker.Controls.Add(apply);
                if(picker.ShowDialog(this)!=DialogResult.OK)return;
                var selected=(JointDefinition)items.SelectedItem;
                if (!ReferenceEquals(opened, project)) throw new InvalidOperationException("Reopen the joint picker on the active project.");
                var point = !keepPoint.Checked ? "center" : mirrored ? "mirror" : "anchor";
                var reference = !keepPoint.Checked ? null : mirrored ? previous.MirrorRequest : captured?.Id;
                ShowBinding(JointBindings.Bind(opened.FilePath, opened.Identity.Id, pin,
                    request.Id, owner.Id, selected.Id, point, reference));
            }
        }
        private void ApproveJoint(string id)
        {
            var joint=project.JointWorkspace.Joints.Single(j=>j.Id==id);
            if(!JointBindings.Supported(joint))
                throw new InvalidOperationException("Resolve the unsupported/conflicting mate arrangement before approval: "+joint.Issue);
            if(joint.Source=="mates"&&(project.JointWorkspace.ScanStamp!=model.GetUpdateStamp()||project.JointWorkspace.ScanConfiguration!=model.ConfigurationManager.ActiveConfiguration.Name))
                throw new InvalidOperationException("CAD changed since the scan. Scan native mates again before approving.");
            joint.Status="approved";Save();RefreshLists();
        }
        private void HighlightJoint(string id)
        {
            var binding=project.JointWorkspace.Bindings.FirstOrDefault(b=>b.Request==id);
            var joint=project.JointWorkspace.Joints.FirstOrDefault(j=>j.Id==id||j.Id==binding?.JointId);
            var owner=id.StartsWith("panel:")?id.Substring(6):binding?.ComponentId??joint?.Child;
            var component=project.Components.FirstOrDefault(c=>c.Id==owner);
            if(component==null)throw new InvalidOperationException("Bind this request to actual CAD before highlighting it.");
            var anchor=project.Anchors.FirstOrDefault(a=>a.Id==binding?.AnchorId);
            var references=anchor?.References??project.JointWorkspace.Mates.Where(m=>joint?.MateIds.Contains(m.Id)==true)
                .SelectMany(m=>m.Entities).Select(e=>e.Reference).Where(r=>!string.IsNullOrEmpty(r)).Distinct().ToList();
            if(references.Count>0)
            {
                var geometry=new List<object>();
                foreach(var reference in references)
                {
                    int state;var entity=model.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out state);
                    if(entity==null||state!=0)throw new InvalidOperationException("This joint reference no longer resolves. Scan mates or recapture the CAD point.");
                    geometry.Add(entity);
                }
                model.ClearSelection2(true);var manager=(SelectionMgr)model.SelectionManager;
                foreach(var entity in geometry)manager.AddSelectionListObject(entity,manager.CreateSelectData());
                model.ViewZoomToSelection();model.GraphicsRedraw2();
                var point=anchor?.Position??joint?.Center;
                status.Text="Selected the saved joint geometry"+(point==null?".":"; centre in BeamNG metres: "+string.Join(", ",point.Select(p=>p.ToString("F4",System.Globalization.CultureInfo.InvariantCulture))));
                return;
            }
            selection.Show(Assignment(component));model.ViewZoomToSelection();model.GraphicsRedraw2();
        }
        private Task EditMovingMembers()=>EditMovingMembers(Required());

        private Task EditMovingMembers(ComponentDefinition component)
        {
            var editor=new MovingMembersPanel(app,model,project,component);
            ConfigureCoiloverAppearance(editor,component.Id);
            var opened = project;
            editor.CurrentOwner = () => ReferenceEquals(opened, project) && project.Components.Contains(component);
            editor.Saved += () => {
                log.AppendText(new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(editor.LastMemberSave)
                    + System.Environment.NewLine);
                ProjectChanged?.Invoke();
                RefreshLists();
            };
            editor.AppearanceRefreshRequested+=()=>RunMovingOperation(editor,()=>RefreshCompanionAppearances(component));
            editor.SplitRequested+=()=>RunMovingOperation(editor,async()=>
            {
                var result=await new AssociationAssembly(app,model).SplitMembers(project,CompanionReceipt(),component.Id,
                    (value,message)=>{progress.Style=ProgressBarStyle.Continuous;progress.Value=value;status.Text=message;editor.OperationFeedback(message);},cancel.Token);
                ShowCompanion(result,"Moving members created in a new companion revision. Rebind affected mates and inspect their motion.");
                editor.Close();
            });
            editor.Show(this);return Task.CompletedTask;
        }

        private void ConfigureCoiloverAppearance(MovingMembersPanel dialog,string componentId)
        {
            var appearance=dialog.CoiloverAppearanceEditor;
            if(appearance==null)return;
            var geometry=appearance.ProcedureEditor;
            var projectPath=project.FilePath;

            ComponentDefinition CurrentOwner()=>ComponentAssignments.SameDocument(projectPath,project.FilePath)
                ?project.Components.FirstOrDefault(c=>c.Id==componentId&&CoiloverAppearance.Supported(c))
                :null;
            ComponentDefinition RequireOwner()=>CurrentOwner()??
                throw new InvalidOperationException("Open Moving pieces for the coilover in the current project.");
            void RefreshAppearance()
            {
                var owner=CurrentOwner();
                if(owner!=null&&TryAttachmentConfiguration(out var configuration))
                    geometry.SetSelectionContext(selection.Document,configuration);
                appearance.SetComponent(owner);
            }
            RefreshAppearance();
            ProjectChanged+=RefreshAppearance;
            dialog.Disposed+=(s,e)=>ProjectChanged-=RefreshAppearance;

            void ChangeAppearance(Func<ComponentDefinition,string> change, Func<ComponentDefinition,string> afterSave = null)
            {
                RunMovingOperation(dialog,()=>{
                    var owner=RequireOwner();
                    var previous=owner.AppearanceCoilover;
                    var previousState=owner.AppearancePackageState;
                    var previousError=owner.AppearancePackageError;
                    owner.AppearanceCoilover=new CoiloverAppearance {
                        HousingMount=previous?.HousingMount??"top",
                        Pieces=previous?.Pieces?.ToList()??new List<CoiloverMeshAssignment>(),
                        Procedure=previous?.Procedure?.Copy()
                    };
                    string message;
                    try
                    {
                        message=change(owner);
                        PersistProject();
                    }
                    catch
                    {
                        owner.AppearanceCoilover=previous;
                        owner.AppearancePackageState=previousState;
                        owner.AppearancePackageError=previousError;
                        throw;
                    }
                    ProjectChanged?.Invoke();RefreshLists();
                    var detail=afterSave?.Invoke(owner);
                    status.Text=detail==null?message:message+" "+detail;
                    return Task.CompletedTask;
                });
            }

            void ChangeProcedure(Func<ComponentDefinition,CoiloverProcedure,string> change, Func<ComponentDefinition,string> afterSave = null)
            {
                ChangeAppearance(owner=>{
                    var procedure=owner.AppearanceCoilover.Procedure??new CoiloverProcedure();
                    owner.AppearanceCoilover.Procedure=procedure;
                    var message=change(owner,procedure);
                    CoiloverAppearance.Pending(owner);
                    return message;
                },afterSave);
            }

            string ReviewOriginalMeasurement(ComponentDefinition owner, string key)
            {
                if (key != "main_original" && key != "tender_original") return null;
                CoiloverMeasuredGeometry measured;
                try
                {
                    measured = CoiloverSeatGeometry.MeasureOriginal(app, model, owner, JointWorkspace.ForCurrentAssembly(project), key);
                }
                catch (Exception error) when (error is COMException || error is InvalidOperationException)
                {
                    return "SolidWorks could not measure this spring. You can enter its geometry manually.";
                }
                return measured == null
                    ? "Could not measure a round-wire coil from this body. You can enter its geometry manually."
                    : geometry.ReviewMeasurement(dialog, key, measured);
            }

            geometry.EnabledRequested+=value=>ChangeProcedure((owner,procedure)=>{
                procedure.Enabled=value;
                return value?"Generated spring geometry enabled.":"Generated spring geometry disabled.";
            });
            geometry.SettingsRequested+=()=>ChangeProcedure((owner,procedure)=>{
                geometry.ReadSettings(procedure);
                return "Spring geometry settings saved.";
            });
            geometry.CaptureRequested+=key=>ChangeProcedure((owner,procedure)=>{
                procedure.Picks[key]=CoiloverSeatGeometry.Capture(app,model,owner,JointWorkspace.ForCurrentAssembly(project),key);
                return CoiloverProcedurePanel.ReferenceLabel(key)+" saved.";
            },owner=>ReviewOriginalMeasurement(owner,key));
            geometry.ShowRequested+=key=>RunMovingOperation(dialog,()=>{
                CoiloverSeatGeometry.Show(app,model,RequireOwner(),JointWorkspace.ForCurrentAssembly(project),key);
                status.Text="Selected "+CoiloverProcedurePanel.ReferenceLabel(key).ToLowerInvariant()+" in SolidWorks.";
                return Task.CompletedTask;
            });
            geometry.ClearRequested+=key=>ChangeProcedure((owner,procedure)=>{
                procedure.Picks.Remove(key);
                return CoiloverProcedurePanel.ReferenceLabel(key)+" cleared.";
            });
        }

        private void RunMovingOperation(MovingMembersPanel dialog,Func<Task> action)
        {
            Run(async()=>
            {
                dialog.Enabled=false;dialog.OperationFeedback("Working…");dialog.CoiloverAppearanceEditor?.SetFeedback("Working…");
                try
                {
                    selection.ValidateDocument();await action();
                    dialog.OperationFeedback(status.Text);dialog.CoiloverAppearanceEditor?.SetFeedback(status.Text);
                }
                catch(OperationCanceledException){dialog.OperationFeedback("Cancelled. Saved classifications retained.");dialog.CoiloverAppearanceEditor?.SetFeedback("Cancelled.");throw;}
                catch(Exception error){dialog.CoiloverAppearanceEditor?.SetFeedback(error.Message,true);dialog.OperationFailed(error);throw;}
                finally {if(!dialog.IsDisposed)dialog.Enabled=true;}
            },false);
        }
        private Task VerifyAttachments()=>RunPackageChecks(attachmentsOnly:true);

        private async Task RunPackageChecks(bool attachmentsOnly)
        {
            var path=project.FilePath;
            var inputHash=FramePipeline.ModPackage.Hash(path);
            var receipt=VehicleProject.Load(path).LastBuildReceipt;
            FramePipeline.ModPackage.ArchivePath(receipt);
            var build=JsonFile.Read<FramePipeline.ModBuildRecord>(receipt);
            var manifest=Path.Combine(Path.GetDirectoryName(receipt),"manifest.json");
            var vehicleSuite=false;
            if(!attachmentsOnly)
            {
                var json=new System.Web.Script.Serialization.JavaScriptSerializer {MaxJsonLength=int.MaxValue};
                var data=json.Deserialize<Dictionary<string,object>>(File.ReadAllText(manifest));
                vehicleSuite=((System.Collections.IEnumerable)data["capabilities"]).Cast<object>().Contains("vehicle");
            }
            var stop=NewFolder("verification-cancel")+".flag";
            var arguments=FramePipeline.OwnedWorker.Quote(manifest)+
                " --archive-sha256 "+build.zip_sha256+" --manifest-sha256 "+build.component_manifest_sha256+
                " --game "+FramePipeline.OwnedWorker.Quote(settings.GameDirectory)+
                " --store "+FramePipeline.OwnedWorker.Quote(Path.Combine(settings.FrameOutput,vehicleSuite?"scenario-tests":"attachment-tests"))+
                " --cancel-file "+FramePipeline.OwnedWorker.Quote(stop)+(settings.SaveBuildReports=="true"?" --save-report":"");
            if(!vehicleSuite)arguments+=" --project "+FramePipeline.OwnedWorker.Quote(path)+" --project-sha256 "+inputHash;
            var script=Path.Combine(Path.GetDirectoryName(VehicleCadIntake.Worker),vehicleSuite?"scenario_suite.py":"attachment_check.py");
            try { await FramePipeline.OwnedWorker.RunWithScratch(settings.CalibrationPythonExecutable,script,arguments,
                new Progress<string>(Report),cancel.Token,stop,settings.FrameOutput); }
            finally { File.Delete(stop); UpdateVerificationState(receipt); }
            status.Text=(vehicleSuite?"Vehicle acceptance":"Attachment checks")+" passed for ZIP "+build.zip_sha256+
                ". The log gives the receipt location. Physical qualification requires separate evidence.";
        }
    }
}
