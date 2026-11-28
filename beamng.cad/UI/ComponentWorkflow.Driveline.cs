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
        private string measuringShaftId,measuringShaftOwner,measuringShaftConfiguration;
        private (string input,string output) measuringShaftEnds;
        private MountAnchor[] measuringShaftPicks;
        private int measuringShaftStamp;
        private MountAnchors shaftPicker;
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
            drivelinePanel.ApplyRequested += value => {
                var savedGraph = project.Driveline;
                var previousShaftAnchors = savedGraph?.Shafts.Where(s=>s.Measurement!=null).SelectMany(s=>s.Measurement.References).Distinct().ToArray();
                var savedAnchors = previousShaftAnchors?.Length>0 ? project.Anchors.ToArray() : null;
                var savedMode = project.JointWorkspace.Mode;
                var savedVersion = project.Version;
                project.Driveline = value;
                if (string.IsNullOrWhiteSpace(project.TemplateDefinitionPath)) project.JointWorkspace.Mode = "authored";
                try
                {
                    if(previousShaftAnchors!=null)
                        foreach(var reference in previousShaftAnchors)RemoveUnusedDrivelineAnchor(reference);
                    PersistProject();
                }
                catch
                {
                    project.Driveline = savedGraph;
                    if(savedAnchors!=null){project.Anchors.Clear();project.Anchors.AddRange(savedAnchors);}
                    project.JointWorkspace.Mode = savedMode;
                    project.Version = savedVersion;
                    throw;
                }
                ProjectChanged?.Invoke();
                RefreshLists();
            };
            drivelinePanel.PresetRequested+=()=>Run(async()=>
            {
                Save();var path=NewFolder("driveline-preset")+".json";await WorkerRun("driveline-preset",path);
                drivelinePanel.Adopt(Driveline.Read(path));status.Text="Layout converted to an editable draft. Review the routes and capture any missing attachment or reaction datums. Existing files remain unchanged until Apply.";
            });
            drivelinePanel.CheckRequested+=()=>Run(async()=>
            {
                var path=NewFolder("driveline-check")+".json";
                try
                {
                    RefreshDrivelineReferences();
                    await WorkerRun("driveline-check",path);
                }
                catch(Exception error)
                {
                    drivelinePanel.SelectGraphIssue(error.Message);
                    status.ForeColor=System.Drawing.Color.DarkRed;
                    status.Text=error.Message;
                    log.AppendText(error+Environment.NewLine);
                    return;
                }
                log.AppendText(File.ReadAllText(path)+Environment.NewLine);status.Text="Driveline references and torque connectivity passed. Physical generation and native motion acceptance remain required.";
            });
            drivelinePanel.CaptureRequested+=(id,axis)=>Run(()=>CaptureDrivelineDatum(id,axis,true));
            drivelinePanel.PortMidpointRequested+=id=>Run(()=>CaptureDrivelineDatum(id,false,false));
            drivelinePanel.ShaftCentreRequested+=id=>Run(()=>CaptureDrivelineDatum(id,false,true));
            drivelinePanel.ShaftMeasurementRequested+=(id,step)=>Run(()=>MeasureDrivelineShaft(id,step));
            ObserveShaftSelection();
            drivelinePanel.SuspensionDatumRequested+=()=>{
                if(SuspensionSetupRequested!=null)SuspensionSetupRequested(null);
                else {ShowStage("Joints");SelectSuspensionSetup(null);}
            };
            drivelinePanel.ClearAxisRequested+=id=>Run(()=>ClearDrivelineAxis(id));
            drivelinePanel.BindRequested+=id=>Run(()=>
            {
                var endpoint=project.Driveline.Endpoints.Single(e=>e.Id==id);
                var joints=project.Driveline.CompatiblePortJoints(project,endpoint).ToList();
                if(joints.Count==0)throw new InvalidOperationException("Review a native joint on this owner first, or capture the centre and a separate axis point.");
                using(var picker=new Form {Text="Bind driveline endpoint",Width=650,Height=350,StartPosition=FormStartPosition.CenterParent})
                {
                    var list=new ListBox {Dock=DockStyle.Fill,DisplayMember="Label",DataSource=joints};var button=new Button {Text="Bind joint centre and axis",Dock=DockStyle.Bottom,DialogResult=DialogResult.OK};picker.Controls.Add(list);picker.Controls.Add(button);
                    if(picker.ShowDialog(this)!=DialogResult.OK)return Task.CompletedTask;
                    endpoint.Joint=((JointDefinition)list.SelectedItem).Id;
                }
                Save();RefreshLists();return Task.CompletedTask;
            });
            drivelinePanel.HighlightRequested+=id=>Run(()=>
            {
                var endpoint=project.Driveline.Endpoints.Single(e=>e.Id==id);
                var component=project.Components.Single(c=>c.Id==endpoint.Component);selection.Show(Assignment(component));model.ViewZoomToSelection();
                status.Text="Showing endpoint owner: "+component.Name;return Task.CompletedTask;
            });
        }

        private void RefreshDrivelineReferences()
        {
            var graph=project.Driveline;
            if(graph==null)return;
            var references=new HashSet<string>(graph.Endpoints.SelectMany(e=>new[]{e.Anchor,e.AxisAnchor})
                .Concat(graph.Shafts.Where(s=>s.Measurement!=null).SelectMany(s=>s.Measurement.References))
                .Where(id=>!string.IsNullOrEmpty(id)));
            var updater=new MountAnchors(app,model);
            foreach(var anchor in project.Anchors.Where(a=>references.Contains(a.Id)))
            {
                try { updater.Update(anchor); }
                catch { anchor.Status="needs_repair"; }
            }
            Save();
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
                shaftProbeQueued=false;
                if(IsDisposed)return;
                ProbeDrivelinePorts();
                if(!drivelinePanel.ProbingShaftSelection||measuringShaftPicks==null)return;
                string issue=null;
                try
                {
                    selection.ValidateDocument();
                    if(selection.Configuration!=measuringShaftConfiguration||model.GetUpdateStamp()!=measuringShaftStamp)
                        throw new InvalidOperationException("The CAD changed. Start the measurement again.");
                    var owner=project.Components.Single(c=>c.Id==measuringShaftOwner);
                    var step=Array.FindIndex(measuringShaftPicks,p=>p==null);
                    if(step<0)return;
                    var candidate=shaftPicker.CaptureShaftDatum(owner,"Preview",step==0);
                    if(step>0)DriveShaftMeasurement.CheckCap(measuringShaftPicks[0],candidate);
                    if(step==2)DriveShaftMeasurement.Direction(measuringShaftPicks[0],measuringShaftPicks[1],candidate);
                }
                catch(Exception e){issue=e.Message;}
                drivelinePanel.SetShaftSelectionStatus(issue);
            }));
            return 0;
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
                    RequirePortSelection(probe.Count,count,endpoint,probe.Axis);
                    ReadDrivelinePortDatum(endpoint,probe.Axis,portPicker);
                }
                catch(Exception error){issue=error.Message;}
                probe.Show(issue);
            }
        }

        private Task MeasureDrivelineShaft(string id,int step)
        {
            if(step==-2)
            {
                measuringShaftPicks=null;
                shaftPicker=null;
                drivelinePanel.ShowShaftMeasurement(null,null);
                return Task.CompletedTask;
            }
            var shaft=project.Driveline?.Shafts.SingleOrDefault(s=>s.Id==id);
            var owner=project.Components.FirstOrDefault(c=>c.Id==shaft?.Component);
            var ends=shaft==null ? default : DrivelineEditing.ShaftEnds(project.Driveline,shaft);
            if(owner==null||owner.Configuration!=selection.Configuration||ComponentAssignments.State(project,owner,false)!="saved"||ends.input==null)
                throw new InvalidOperationException("Assign this shaft to its CAD group in the active configuration and apply its route before measuring it.");
            if(step==-1)
            {
                measuringShaftId=id;
                measuringShaftOwner=owner.Id;
                measuringShaftConfiguration=selection.Configuration;
                measuringShaftEnds=ends;
                measuringShaftStamp=model.GetUpdateStamp();
                measuringShaftPicks=new MountAnchor[3];
                shaftPicker=new MountAnchors(app,model,true);
                drivelinePanel.ShowShaftMeasurement(id,measuringShaftPicks);
                return Task.CompletedTask;
            }
            if(measuringShaftPicks==null||measuringShaftId!=id||measuringShaftOwner!=owner.Id||measuringShaftEnds!=ends||
                measuringShaftConfiguration!=selection.Configuration||measuringShaftStamp!=model.GetUpdateStamp())
            {
                measuringShaftPicks=null;
                shaftPicker=null;
                drivelinePanel.ShowShaftMeasurement(null,null);
                throw new InvalidOperationException("The shaft route or CAD changed. Start the shaft measurement again.");
            }
            var service=new MountAnchors(app,model);
            if(step<3)
            {
                var labels=new[]{"shaft axis","input cap","output cap"};
                var pick=service.CaptureShaftDatum(owner,shaft.Name+" "+labels[step],step==0);
                if(step>0)
                {
                    var axis=measuringShaftPicks[0];
                    DriveShaftMeasurement.CheckCap(axis,pick);
                    if(step==2)DriveShaftMeasurement.Direction(axis,measuringShaftPicks[1],pick);
                }
                measuringShaftPicks[step]=pick;
                drivelinePanel.ShowShaftMeasurement(id,measuringShaftPicks);
                return Task.CompletedTask;
            }
            if(measuringShaftPicks.Any(p=>p==null))throw new InvalidOperationException("Capture the shaft axis and both caps first.");
            foreach(var datum in measuringShaftPicks)service.Update(datum);
            DriveShaftMeasurement.Direction(measuringShaftPicks[0],measuringShaftPicks[1],measuringShaftPicks[2]);
            var prior=shaft.Measurement;
            var savedAnchors=project.Anchors.ToList();
            project.Anchors.AddRange(measuringShaftPicks);
            shaft.Measurement=new DriveShaftMeasurement {
                ShaftAxis=measuringShaftPicks[0].Id,InputCap=measuringShaftPicks[1].Id,OutputCap=measuringShaftPicks[2].Id
            };
            foreach(var previous in prior?.References??Enumerable.Empty<string>())RemoveUnusedDrivelineAnchor(previous);
            try {Save();}
            catch {shaft.Measurement=prior;project.Anchors=savedAnchors;throw;}
            measuringShaftPicks=null;
            shaftPicker=null;
            drivelinePanel.ShowShaftMeasurement(null,null);
            RefreshLists();
            status.Text=shaft.Name+": shaft cylinder and ordered caps saved.";
            return Task.CompletedTask;
        }

        private Task CaptureDrivelineDatum(string id,bool axis,bool singleSelection)
        {
            var endpoint=project.Driveline.Endpoints.Single(e=>e.Id==id);
            var count=((SelectionMgr)model.SelectionManager).GetSelectedObjectCount2(-1);
            RequirePortSelection(singleSelection?1:2,count,endpoint,axis);
            var captured=ReadDrivelinePortDatum(endpoint,axis,new MountAnchors(app,model));
            var previous=axis?endpoint.AxisAnchor:endpoint.Anchor;
            var previousJoint=endpoint.Joint;
            var previousAnchors=project.Anchors.ToList();
            project.Anchors.Add(captured);
            if(axis)endpoint.AxisAnchor=captured.Id;
            else {endpoint.Anchor=captured.Id;endpoint.Joint=null;}
            RemoveUnusedDrivelineAnchor(previous);
            try { Save(); }
            catch
            {
                if(axis)endpoint.AxisAnchor=previous;
                else {endpoint.Anchor=previous;endpoint.Joint=previousJoint;}
                project.Anchors=previousAnchors;
                throw;
            }
            RefreshLists();
            var datum = axis ? "axis point" : project.Driveline.UsesCircularReactionAxis(project, endpoint) ? "centre and reaction axis" : "centre";
            status.Text=endpoint.Name+": CAD "+datum+" saved.";
            return Task.CompletedTask;
        }

        private static void RequirePortSelection(int expected,int actual,DriveEndpoint endpoint,bool axis)
        {
            if(actual!=expected)
                throw new InvalidOperationException((expected==1?"Select one CAD point or circular edge for ":"Select two CAD points on the same occurrence for the midpoint of ")+endpoint.Name+(axis?" axis point.":" centre."));
        }

        private MountAnchor ReadDrivelinePortDatum(DriveEndpoint endpoint,bool axis,MountAnchors picker)
        {
            var owner=project.Components.Single(c=>c.Id==endpoint.Component);
            if(owner.Configuration!=selection.Configuration)
                throw new InvalidOperationException("Activate the CAD configuration assigned to "+owner.Name+" before picking its port datum.");
            var captured=picker.Capture(owner,endpoint.Name+(axis?" axis point":" centre"));
            if(axis)
            {
                var centre=endpoint.Joint!=null?project.JointWorkspace.Joints.FirstOrDefault(j=>j.Id==endpoint.Joint&&j.Status=="approved")?.Center
                    :project.Anchors.FirstOrDefault(a=>a.Id==endpoint.Anchor&&a.Status=="resolved")?.Position;
                centre=centre??endpoint.Position;
                if(centre?.Length!=3||centre.Zip(captured.Position,(a,b)=>(a-b)*(a-b)).Sum()<1e-16)
                    throw new InvalidOperationException("Capture the port centre first, then select a distinct point along its axis.");
            }
            if(!string.IsNullOrEmpty(endpoint.Member))
            {
                var member=project.JointWorkspace.Members.Single(m=>m.Id==endpoint.Member&&m.ComponentId==owner.Id);
                using(var hash=System.Security.Cryptography.SHA256.Create())
                    foreach(var body in captured.BodyReferences.Where(b=>b!=null))
                    {
                        var bodyId="body_"+BitConverter.ToString(hash.ComputeHash(System.Text.Encoding.UTF8.GetBytes(captured.ComponentReference+"|"+body))).Replace("-","").ToLowerInvariant().Substring(0,24);
                        if(!member.BodyIds.Contains(bodyId))throw new InvalidOperationException("Select geometry belonging to this endpoint's moving member, or an explicit assembly datum.");
                    }
            }
            return captured;
        }

        private Task ClearDrivelineAxis(string id)
        {
            var endpoint=project.Driveline.Endpoints.Single(e=>e.Id==id);
            if(project.Driveline.DatumRequirements().TryGetValue(id,out var required)&&required==2)
                throw new InvalidOperationException("This endpoint requires an explicit axis.");
            var previous=endpoint.AxisAnchor;
            endpoint.AxisAnchor=null;endpoint.Axis=null;
            RemoveUnusedDrivelineAnchor(previous);
            Save();RefreshLists();status.Text=endpoint.Name+": optional axis point cleared.";
            return Task.CompletedTask;
        }

        private void RemoveUnusedDrivelineAnchor(string id)
        {
            if(string.IsNullOrEmpty(id)||project.IsRackAxisPoint(id)||
                project.JointWorkspace.Bindings.Any(b=>b.AnchorId==id)||
                project.JointWorkspace.Joints.Any(j=>j.AnchorIds.Contains(id))||
                project.Connections.Any(c=>c.AnchorA==id||c.AnchorB==id)||
                project.Driveline.Endpoints.Any(e=>e.Anchor==id||e.AxisAnchor==id)||
                project.Driveline.Shafts.Any(s=>s.Measurement?.References.Contains(id)==true))return;
            project.Anchors.RemoveAll(a=>a.Id==id);
        }
    }
}
