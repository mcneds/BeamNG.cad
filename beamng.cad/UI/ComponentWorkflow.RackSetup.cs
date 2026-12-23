using System;
using System.Collections.Generic;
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
        private RackSetupPanel rackSetup;

        private Control CreateRackSetup()
        {
            rackSetup=new RackSetupPanel();
            rackSetup.ClassifyRequested+=()=>Run(()=>EditMovingMembers(CurrentRackOwner()));
            rackSetup.SaveRequested+=()=>TrySaveRackSetup();
            rackSetup.CaptureRequested+=()=>Run(CaptureRackAxisPoints);
            rackSetup.ShowRequested+=enabled=>RunSketchPointTool(()=>sketchPointTools.ShowPoints(enabled));
            rackSetup.FilterRequested+=enabled=>RunSketchPointTool(()=>sketchPointTools.FilterSelection(enabled));
            rackSetup.LineEndpointsRequested+=enabled=>RunSketchPointTool(()=>sketchPointTools.SetIncludeLineEndpoints(enabled));
            rackSetup.StopPicking+=ResetRackSketchTools;
            return rackSetup;
        }

        private void RefreshRackSetup()
        {
            if(rackSetup==null)return;
            var rack=VehicleReadiness.RackOwner(project);
            var workspace=JointWorkspace.ForCurrentAssembly(project);
            var motion=workspace.RackMotion;
            var active=TryAttachmentConfiguration(out var configuration);
            var assigned=active&&RackCadAssigned(rack,configuration);
            var issue=assigned?VehicleReadiness.RackSetupIssue(project,workspace,rack,mvpCatalog.JointRequests(project)):
                "Assign the physical steering rack group in Components for the active configuration.";
            var resolved=rack==null||motion==null?0:new[]{motion.AxisPointAId,motion.AxisPointBId}.Distinct()
                .Count(id=>VehicleReadiness.RackAxisPoint(project,rack.Id,id)!=null);
            var housing=assigned?workspace.Members.FirstOrDefault(m=>m.ComponentId==rack.Id&&m.Kind=="housing")?.Id:null;
            var housingIssue=assigned?VehicleReadiness.RackFixedHousingIssue(project,workspace,rack,housing):
                "Assign and classify the steering rack before choosing a fixed CAD housing.";
            rackSetup.Configure(project.FilePath,configuration,workspace,assigned,issue,
                resolved==2?"Both rack axis points are saved.":$"{resolved} of 2 rack axis points are current. Capture the pair to repair them.",
                housingIssue==null?housing:null,housingIssue);
            RefreshRackSketchTools();
        }

        private bool RackCadAssigned(ComponentDefinition rack,string configuration)=>rack!=null&&rack.Representation!="visual_only"&&
            rack.Configuration==configuration&&ComponentAssignments.State(project,rack,false)=="saved";

        private ComponentDefinition CurrentRackOwner()
        {
            var rack=VehicleReadiness.RackOwner(project);
            if(!TryAttachmentConfiguration(out var configuration)||!RackCadAssigned(rack,configuration))
                throw new InvalidOperationException("Assign the physical steering rack CAD in this configuration first.");
            return rack;
        }

        private void RefreshRackSketchTools()=>rackSetup?.SetSketchTools(sketchPointTools.Showing,sketchPointTools.Filtering,sketchPointTools.IncludeLineEndpoints);

        private void ResetRackSketchTools()
        {
            if(rackSetup?.Visible==true&&fastenerEditor==null)sketchPointTools.Reset();
        }

        private bool HasPendingRackChanges=>rackSetup?.HasChanges==true;

        private bool ResolveRackDraft()
        {
            if(!HasPendingRackChanges)return true;
            var answer=MessageBox.Show(this,"Save rack settings before continuing? No discards the changes.","Pending rack settings",MessageBoxButtons.YesNoCancel,MessageBoxIcon.Question);
            if(answer==DialogResult.Cancel)return false;
            if(answer==DialogResult.No){rackSetup.Discard();return true;}
            return TrySaveRackSetup();
        }

        private bool TrySaveRackSetup()
        {
            if(IsBusy)return false;
            try
            {
                selection.ValidateDocument();
                var workspace=project.JointWorkspace;
                if(workspace.Mode!="authored")throw new InvalidOperationException("Select Authored CAD joints before setting up rack motion.");
                var values=rackSetup.ReadSettings();
                if(values.HousingMember!=null)
                {
                    var issue=VehicleReadiness.RackFixedHousingIssue(project,JointWorkspace.ForCurrentAssembly(project),
                        CurrentRackOwner(),values.HousingMember);
                    if(issue!=null)throw new InvalidOperationException(issue);
                }
                var previous=workspace.RackMotion;
                var previousParameters=workspace.Parameters;
                workspace.RackMotion=new RackMotionSettings {AxisSource=values.Source,AxisPointAId=previous?.AxisPointAId,AxisPointBId=previous?.AxisPointBId,
                    FixedHousingMemberId=values.HousingMember};
                workspace.Parameters=new Dictionary<string,double>(previousParameters) {
                    [RackMotionSettings.HalfTravelParameter]=values.HalfTravel,[RackMotionSettings.SpeedParameter]=values.Speed};
                try {PersistProject();}
                catch {workspace.RackMotion=previous;workspace.Parameters=previousParameters;throw;}
                RefreshLists();
                rackSetup.Discard();
                ProjectChanged?.Invoke();
                status.ForeColor=SystemColors.ControlText;
                status.Text="Steering rack settings saved.";
                return true;
            }
            catch(Exception error)
            {
                status.ForeColor=Color.DarkRed;
                status.Text="Failed: "+error.Message;
                log.AppendText(error+System.Environment.NewLine);
                return false;
            }
        }

        private Task CaptureRackAxisPoints()
        {
            var workspace=project.JointWorkspace;
            if(workspace.Mode!="authored"||workspace.RackAxisSource!=RackMotionSettings.AxisPoints)
                throw new InvalidOperationException("Save Separate axis points as the rack's slide direction source first.");
            var rack=CurrentRackOwner();
            var manager=(SelectionMgr)model.SelectionManager;
            if(manager.GetSelectedObjectCount2(-1)!=2)
                throw new InvalidOperationException("Select two separate CAD points along the rack's slide direction.");
            var points=new MountAnchors(app,model).CapturePoints(rack);
            var issue=VehicleReadiness.RackAxisProblem(VehicleReadiness.Difference(points[0].Position,points[1].Position));
            if(issue!=null)throw new InvalidOperationException(issue);
            var previous=workspace.RackMotion;
            var previousAnchors=project.Anchors;
            var reusable=new HashSet<string>(new[]{previous.AxisPointAId,previous.AxisPointBId}
                .Where(id=>!string.IsNullOrEmpty(id)&&!RackPointUsedElsewhere(id)));
            if(reusable.Contains(previous.AxisPointAId))points[0].Id=previous.AxisPointAId;
            if(previous.AxisPointBId!=points[0].Id&&reusable.Contains(previous.AxisPointBId))points[1].Id=previous.AxisPointBId;
            points[0].Name="Rack axis point A";
            points[1].Name="Rack axis point B";
            project.Anchors=previousAnchors.Where(a=>!reusable.Contains(a.Id)).Concat(points).ToList();
            workspace.RackMotion=new RackMotionSettings {AxisSource=RackMotionSettings.AxisPoints,AxisPointAId=points[0].Id,AxisPointBId=points[1].Id,
                FixedHousingMemberId=previous.FixedHousingMemberId};
            try {PersistProject();}
            catch {workspace.RackMotion=previous;project.Anchors=previousAnchors;throw;}
            RefreshLists();
            status.Text="Both rack axis references saved.";
            return Task.CompletedTask;
        }

        private bool RackPointUsedElsewhere(string id)=>
            project.Connections.Any(c=>c.AnchorA==id||c.AnchorB==id)||project.JointWorkspace.Bindings.Any(b=>b.AnchorId==id)||
            project.Driveline?.Endpoints.Any(e=>e.Anchor==id||e.AxisAnchor==id)==true;

        private async Task CheckJointDefinition()
        {
            if(project.JointWorkspace.Mode=="authored")
            {
                await ScanJoints();
                var stamp=model.GetUpdateStamp();
                var configuration=selection.Configuration;
                AttachmentBuildIntake.RefreshPoints(app,model,project,cancel.Token,Report);
                selection.ValidateDocument();
                if(model.GetUpdateStamp()!=stamp||selection.Configuration!=configuration)
                    throw new InvalidOperationException("CAD changed while refreshing references. Check the definition again.");
                Save();
                RefreshLists();
            }
            var output=NewFolder("joint-definition")+".json";
            await WorkerRun("joint-definition",output);
            status.Text="Reviewed definition is complete: "+output;
        }
    }
}
