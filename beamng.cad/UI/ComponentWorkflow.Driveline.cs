using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SelectionMgr = SolidWorks.Interop.sldworks.SelectionMgr;
using DAssemblyDocEvents_Event = SolidWorks.Interop.sldworks.DAssemblyDocEvents_Event;
using DSldWorksEvents_Event = SolidWorks.Interop.sldworks.DSldWorksEvents_Event;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private readonly DrivelinePanel drivelinePanel=new DrivelinePanel();
        private ShaftMeasurementEdit shaftEdit;
        private MountAnchors portPicker;
        private int portPickerStamp;
        private string portPickerConfiguration;
        private bool shaftProbeQueued;
        internal void FocusDrivelineItem(string kind,string id)=>drivelinePanel.FocusGraphItem(kind,id);

        private void LoadReviewedDefinition(string path)
        {
            var json=new System.Web.Script.Serialization.JavaScriptSerializer {MaxJsonLength=int.MaxValue};
            var root=json.DeserializeObject(File.ReadAllText(path)) as System.Collections.Generic.Dictionary<string,object>;
            if(root==null)throw new InvalidOperationException("Choose a reviewed vehicle definition object.");
            var graph=root.TryGetValue("driveline",out var value)&&value!=null?Driveline.FromJson(json.Serialize(value)):null;
            project.TemplateDefinitionPath=path;if(graph!=null)project.Driveline=graph;
        }
        private void InitializeDriveline(TabControl tabs)
        {
            var page=new TabPage("Driveline");
            page.Controls.Add(drivelinePanel);
            // Add pages in display order so WinForms can select them before docking creates the handle.
            tabs.TabPages.Add(page);
            drivelinePanel.ApplyRequested += ApplyDrivelineGraph;
            drivelinePanel.CheckRequested += CheckDrivelineGraph;
            drivelinePanel.CaptureRequested+=(id,axis)=>Run(()=>SaveDrivelineDatum(id,axis?"axis":"centre"));
            drivelinePanel.PortMidpointRequested+=id=>Run(()=>SaveDrivelineDatum(id,"midpoint"));
            drivelinePanel.ShaftCentreRequested+=id=>Run(()=>SaveDrivelineDatum(id,"centre"));
            drivelinePanel.ShaftMeasurementRequested+=(id,step)=>Run(()=>MeasureDrivelineShaft(id,step));
            ObserveShaftSelection();
            drivelinePanel.SuspensionDatumRequested+=()=>{
                if(SuspensionSetupRequested!=null)SuspensionSetupRequested(null);
                else {ShowStage("Joints");SelectSuspensionSetup(null);}
            };
            drivelinePanel.ClearAxisRequested+=id=>Run(()=>SaveDrivelineDatum(id,"clearAxis"));
            drivelinePanel.BindRequested += BindReviewedEndpoint;
            drivelinePanel.HighlightRequested+=id=>Run(()=>ShowDrivelineOwner(id));
        }

        internal DrivelineCheckReceipt LastDrivelineCheck { get; private set; }

        private void CheckDrivelineGraph()
        {
            LastDrivelineCheck = null;
            Run(async () => {
                try
                {
                    var receipt = await DrivelineCheck.RunAsync(app, project.FilePath, project.Identity.Id,
                        project.OpenedRevision, selection.Document, selection.Configuration, model.GetUpdateStamp(),
                        cancel.Token, settings.SettingsPath, new Progress<string>(Report));
                    LastDrivelineCheck = receipt;
                    project = receipt.SavedProject;
                    RefreshLists();
                    log.AppendText(File.ReadAllText(receipt.ReportPath) + Environment.NewLine);
                    status.Text = "Driveline references and torque connectivity passed. Physical generation and native motion acceptance remain required.";
                }
                catch (OperationCanceledException) { throw; }
                catch (Exception error)
                {
                    drivelinePanel.SelectGraphIssue(error.Message);
                    status.ForeColor = System.Drawing.Color.DarkRed;
                    status.Text = error.Message;
                    log.AppendText(error + Environment.NewLine);
                }
            });
        }

        private void ObserveShaftSelection()
        {
            drivelinePanel.ShaftSelectionProbeRequested+=()=>QueueShaftSelectionProbe();
            if(!(model is DAssemblyDocEvents_Event doc))return;
            var sw=app as DSldWorksEvents_Event;
            doc.NewSelectionNotify+=QueueShaftSelectionProbe;
            doc.ClearSelectionsNotify+=QueueShaftSelectionProbe;
            doc.DeleteSelectionPreNotify+=QueueShaftSelectionProbe;
            doc.ActiveConfigChangePostNotify+=QueueShaftSelectionProbe;
            if(sw!=null)sw.ActiveDocChangeNotify+=QueueShaftSelectionProbe;
            Disposed+=(sender,eventArgs)=>{
                doc.NewSelectionNotify-=QueueShaftSelectionProbe;
                doc.ClearSelectionsNotify-=QueueShaftSelectionProbe;
                doc.DeleteSelectionPreNotify-=QueueShaftSelectionProbe;
                doc.ActiveConfigChangePostNotify-=QueueShaftSelectionProbe;
                if(sw!=null)sw.ActiveDocChangeNotify-=QueueShaftSelectionProbe;
            };
        }

        private int QueueShaftSelectionProbe()
        {
            if(shaftProbeQueued||!IsHandleCreated||IsDisposed||(!drivelinePanel.ProbingShaftSelection&&!drivelinePanel.PortSelectionProbes.Any()))return 0;
            shaftProbeQueued=true;
            BeginInvoke((Action)(()=>{
                // Reading a persistent reference can synchronously notify SolidWorks
                // selection observers. Keep those notifications inside this probe.
                try { ProbeShaftSelection(); }
                finally { shaftProbeQueued=false; }
            }));
            return 0;
        }

        private void ProbeShaftSelection()
        {
            if(IsDisposed)return;
            ProbeDrivelinePorts();
            if (!drivelinePanel.ProbingShaftSelection || shaftEdit == null) return;
            string issue = null;
            try { RequireCurrentMeasurement().Preview(shaftEdit.Next); }
            catch(Exception e){issue=e.Message;}
            drivelinePanel.SetShaftSelectionStatus(issue);
        }

        private void ProbeDrivelinePorts()
        {
            var probes=drivelinePanel.PortSelectionProbes.ToArray();
            if(probes.Length==0){portPicker=null;return;}
            int count;
            try
            {
                selection.ValidateDocument();
                var stamp=model.GetUpdateStamp();
                var configuration=selection.Configuration;
                if(portPicker==null||stamp!=portPickerStamp||configuration!=portPickerConfiguration)
                {
                    portPicker=new MountAnchors(app,model,true);
                    portPickerStamp=stamp;
                    portPickerConfiguration=configuration;
                }
                count=((SelectionMgr)model.SelectionManager).GetSelectedObjectCount2(-1);
            }
            catch(Exception error){foreach(var probe in probes)probe.Show(error.Message);return;}
            foreach(var probe in probes)
            {
                var endpoint=project.Driveline?.Endpoints.FirstOrDefault(e=>e.Id==probe.Endpoint);
                string issue=null;
                try
                {
                    if(endpoint==null)throw new InvalidOperationException("Apply this port's route before capturing its CAD datum.");
                    DrivelineDatums.Read(project, configuration: selection.Configuration, endpoint, portPicker,
                        probe.Count, count, probe.Axis, out _);
                }
                catch(Exception error){issue=error.Message;}
                probe.Show(issue);
            }
        }

        internal DrivelineDatumReceipt LastDrivelineDatum { get; private set; }
        internal AssignmentInspectionReceipt LastEndpointInspection { get; private set; }

        private Task ShowDrivelineOwner(string id)
        {
            LastEndpointInspection = null;
            var endpoint = project.Driveline.Endpoints.Single(e=>e.Id==id);
            var owner = project.Components.Single(c=>c.Id==endpoint.Component);
            LastEndpointInspection = ComponentAssignmentApi.Show(app, project.FilePath, project.OpenedRevision,
                selection.Document, selection.Configuration, owner.Id, "physical", true, cancel.Token);
            status.Text = "Showing endpoint owner: " + owner.Name;
            return Task.CompletedTask;
        }

        private void AcceptDrivelineDatum(DrivelineDatumReceipt saved)
        {
            LastDrivelineDatum = saved;
            project = saved.SavedProject;
            log.AppendText(new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(saved) + Environment.NewLine);
            RefreshLists();
        }

        private void ResetShaftMeasurement()
        {
            shaftEdit?.Cancel();
            shaftEdit = null;
            drivelinePanel.ShowShaftMeasurement(null,null);
        }

        private bool MeasurementMatchesProject() =>
            shaftEdit != null && project != null &&
            string.Equals(project.FilePath, shaftEdit.ProjectPath, StringComparison.OrdinalIgnoreCase) &&
            project.Identity?.Id == shaftEdit.ProjectId && project.Identity.Namespace == shaftEdit.VehicleNamespace &&
            project.OpenedRevision == shaftEdit.InputProjectSha256;

        private ShaftMeasurementEdit RequireCurrentMeasurement()
        {
            if (MeasurementMatchesProject()) return shaftEdit;
            ResetShaftMeasurement();
            throw new InvalidOperationException("stale_project: restart shaft measurement in the current saved project.");
        }

        private Task MeasureDrivelineShaft(string id, int step)
        {
            LastDrivelineDatum = null;
            if (step == -2)
            {
                ResetShaftMeasurement();
                status.Text = "Shaft measurement cancelled. Saved geometry is unchanged.";
                return Task.CompletedTask;
            }
            var shaft = project.Driveline.Shafts.Single(s=>s.Id==id);
            if (step == -1)
            {
                var edit = ShaftMeasurementEdit.Begin(app, project.FilePath, project.Identity.Id, project.OpenedRevision,
                    selection.Document, selection.Configuration, model.GetUpdateStamp(), id, shaft.Component, cancel.Token);
                shaftEdit?.Cancel();
                shaftEdit = edit;
            }
            else if (RequireCurrentMeasurement().ShaftId != id)
                throw new InvalidOperationException("wrong_shaft: restart measurement on the selected section.");
            else if (step >= 0 && step < 3)
                shaftEdit.Capture(new[]{"axis","input","output"}[step]);
            else if (step == 3)
            {
                DrivelineDatumReceipt saved;
                try { saved = shaftEdit.Commit(); }
                finally
                {
                    shaftEdit = null;
                    drivelinePanel.ShowShaftMeasurement(null,null);
                }
                AcceptDrivelineDatum(saved);
                status.Text = shaft.Name+": shaft cylinder and ordered caps saved.";
                return Task.CompletedTask;
            }
            else throw new InvalidOperationException("wrong_step: restart shaft measurement.");
            status.Text = shaftEdit.Next == "commit" ? "Review the shaft direction before saving." :
                "Shaft measurement in progress. Follow the selection instructions in Driveline.";
            drivelinePanel.ShowShaftMeasurement(id, shaftEdit.Picks);
            return Task.CompletedTask;
        }

        private Task SaveDrivelineDatum(string id, string action)
        {
            LastDrivelineDatum = null;
            var endpoint = project.Driveline.Endpoints.Single(e=>e.Id==id);
            var saved = DrivelineDatums.Apply(app, project.FilePath, project.Identity.Id, project.OpenedRevision,
                selection.Document, selection.Configuration, model.GetUpdateStamp(), id, endpoint.Component, action, cancel.Token);
            AcceptDrivelineDatum(saved);
            var current = project.Driveline.Endpoints.Single(e=>e.Id==id);
            string datum = action=="axis" ? "axis point" : project.Driveline.UsesCircularReactionAxis(project,current)
                ? "centre and reaction axis" : "centre";
            status.Text = endpoint.Name + (action=="clearAxis" ? ": optional axis point cleared." : ": CAD "+datum+" saved.");
            return Task.CompletedTask;
        }

        internal DrivelineEditReceipt LastDrivelineEdit { get; private set; }

        private void ApplyDrivelineGraph(Driveline value)
        {
            LastDrivelineEdit = null;
            var result = DrivelineEdit.Apply(project.FilePath, project.Identity.Id,
                drivelinePanel.DraftProjectSha256, DrivelineEdit.Encode(value));
            LastDrivelineEdit = result;
            project = result.SavedProject;
            log.AppendText(new System.Web.Script.Serialization.JavaScriptSerializer().Serialize(result) + Environment.NewLine);
            ProjectChanged?.Invoke();
            RefreshLists();
        }

        private void BindReviewedEndpoint(string id) => Run(() =>
        {
            LastJointBinding = null;
            var opened = project;
            var pin = opened.OpenedRevision;
            var endpoint = opened.Driveline.Endpoints.Single(e => e.Id == id);
            var joints = opened.Driveline.CompatiblePortJoints(opened, endpoint).Where(JointBindings.CanBind).ToList();
            if (joints.Count == 0)
                throw new InvalidOperationException("Review a native joint on this owner first, or capture the centre and a separate axis point.");
            using (var picker = new HandbookForm {Text="Bind driveline endpoint",Width=650,Height=350,StartPosition=FormStartPosition.CenterParent})
            {
                var list = new ListBox {Dock=DockStyle.Fill, DisplayMember="Label", DataSource=joints};
                var button = RegisteredButton.ConfirmEndpointJoint();
                button.Dock = DockStyle.Bottom;
                picker.Controls.Add(list);
                picker.Controls.Add(button);
                if (picker.ShowDialog(this) != DialogResult.OK) return Task.CompletedTask;
                if (!ReferenceEquals(opened, project)) throw new InvalidOperationException("Review the current project again.");
                ShowBinding(JointBindings.BindEndpoint(opened.FilePath, opened.Identity.Id, pin,
                    id, endpoint.Component, ((JointDefinition)list.SelectedItem).Id));
            }
            return Task.CompletedTask;
        });
    }
}
