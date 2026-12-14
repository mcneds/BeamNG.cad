using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    // Guidance from saved contracts only. The compiler still validates geometry,
    // current CAD references, materials and the mounting definition at generation.
    internal sealed class VehicleReadiness
    {
        public string Title,Detail,ActionText,Stage,ComponentId;
        internal bool OpenLinkedCompanion;
        public string DrivelineTargetKind,DrivelineTargetId;
        public bool CanGenerateFrame;
        public bool OpenAppearances;
        public bool OpenSuspensionSetup;
        public bool OpenPhysicalProperties;
        public readonly List<string> MissingCad=new List<string>();
        public int MissingHardpoints;

        public static VehicleReadiness Evaluate(VehicleProject project,MvpCatalog catalog,string configuration)
        {
            if(project==null)return new VehicleReadiness {Title="Choose a vehicle project",Detail="Open saved work or start a new project from your assembly.",Stage="Project",ActionText="Choose project"};
            var workspace=JointWorkspace.ForCurrentAssembly(project);
            if(!string.IsNullOrWhiteSpace(project.PhysicsTemplateReceipt)&&workspace.Mode!="authored")
                return new VehicleReadiness {Title="Using imported physics",Detail="Assign your appearances in Components. Physical regeneration is a separate operation.",Stage="Components",ActionText="Assign appearances",CanGenerateFrame=true,OpenAppearances=true};
            var vehicle=workspace.Mode=="authored"||project.Driveline!=null||!string.IsNullOrWhiteSpace(project.TemplateDefinitionPath)||project.Components.Any(c=>!string.IsNullOrWhiteSpace(c.MvpRole)&&c.MvpRole!="frame");
            if(!vehicle)return FramePreflight(); // Preserve the calibrated frame-only route.

            var result=new VehicleReadiness();
            foreach(var role in catalog.ActiveRoles(project).Where(r=>r.Required))
            {
                var owners=project.Components.Where(c=>c.MvpRole==role.Id||(role.Id=="frame"&&c.Template=="calibrated_frame")).ToList();
                if(owners.Count==0)
                {
                    result.MissingCad.Add(role.Label+" (group missing)");
                    if(result.Stage==null)result.Stage="Project";
                }
                else
                {
                    bool HasCurrentCad(ComponentDefinition component)=>ComponentAssignments.State(project,component,false)=="saved"&&
                        (string.IsNullOrEmpty(configuration)||component.Configuration==configuration);
                    if(role.Id=="panel"&&owners.Any(HasCurrentCad))continue;
                    var needsCad=owners.FirstOrDefault(c=>!HasCurrentCad(c));
                    var duplicate=owners.Count>1&&!role.Repeatable;
                    if(needsCad==null&&!duplicate)continue;
                    result.MissingCad.Add(role.Label);
                    if(result.Stage==null)
                    {
                        result.Stage="Components";
                        result.ComponentId=(needsCad??owners[0]).Id;
                        if(duplicate)result.Detail="Resolve the duplicate "+role.Label+" groups so this role has one owner.";
                        else if(role.Id=="frame")result.Detail="Choose Use saved frame to link the frame selection saved in Frame.";
                    }
                }
            }
            if(result.MissingCad.Count>0)
            {
                result.Title="Assign required component bodies ("+result.MissingCad.Count+")";
                result.Detail=(result.Detail??("Start with "+result.MissingCad[0]+". Assign separate CAD groups to bodies that move independently."))+" Then bind the actual joints and hardpoints before frame generation.";
                result.ActionText=result.Stage=="Project"?"Add required groups":"Assign required bodies";
                return result;
            }
            foreach(var wheel in project.Components.Where(c=>WheelBodyRole.IsWheel(c.MvpRole)))
            {
                var issue=WheelBodyRole.Issue(wheel.WheelBodyRoles,wheel.BodyIds,wheel.Representation,wheel.MassPolicy);
                if(issue!=null)return new VehicleReadiness {Title="Review wheel body roles",Detail=wheel.Name+": "+issue,
                    Stage="Materials",ActionText="Open Physical properties",ComponentId=wheel.Id,OpenPhysicalProperties=true};
            }
            if(workspace.Mode=="authored")
            {
                string firstHardpoint=null;
                var requests=catalog.JointRequests(project);
                foreach(var request in requests)
                {
                    var bindings=workspace.Bindings.Where(b=>b.Request==request.Id).ToList();
                    var owner=SavedRequestOwner(project,request);
                    if(bindings.Count==1&&owner!=null&&bindings[0].ComponentId==owner.Id&&BindingReviewed(project,workspace,requests,bindings[0]))continue;
                    result.MissingHardpoints++;
                    if(firstHardpoint==null)firstHardpoint=request.Label;
                }
                var pending=workspace.Joints.Count(JointNeedsReview);
                if(result.MissingHardpoints>0||pending>0)
                {
                    result.Title="Review actual joints and hardpoints";
                    result.Detail=result.MissingHardpoints+" required hardpoints need binding or repair. "+pending+" joints need review.";
                    if(firstHardpoint!=null)result.Detail+=" Start with "+firstHardpoint+".";
                    result.Stage="Joints";result.ActionText="Complete joints and hardpoints";return result;
                }
                var rack=RackOwner(project);
                var rackIssue=RackSetupIssue(project,workspace,rack,requests);
                if(rackIssue!=null)
                    return new VehicleReadiness {Title="Complete steering rack setup",Detail=rackIssue,Stage="Joints",
                        ActionText="Open Suspension Setup",ComponentId=rack?.Id,OpenSuspensionSetup=true};
            }
            else if(string.IsNullOrWhiteSpace(project.TemplateDefinitionPath)||!File.Exists(project.TemplateDefinitionPath))
                return new VehicleReadiness {Title="Supply the actual mounting definition",Detail="Use Open joint definition in Project tools to load your reviewed template JSON or switch to Authored CAD joints.",Stage="Project",ActionText="Open mounting definition setup"};
            if(project.Driveline!=null)
            {
                var issue=project.Driveline.ReferenceIssueDetails(project).FirstOrDefault();
                if(issue.Message!=null)return new VehicleReadiness {Title=issue.EngineAxis?"Set engine crankshaft axis":"Review driveline setup",
                    Detail=issue.Message,Stage="Driveline",ActionText="Review driveline graph",
                    DrivelineTargetKind=issue.TargetKind,DrivelineTargetId=issue.TargetId};
            }
            return FramePreflight();
        }
        internal static bool JointNeedsReview(JointDefinition joint)=>
            (joint.Status!="approved"&&joint.Status!="positioning_only")||!string.IsNullOrEmpty(joint.Issue);

        internal static ComponentDefinition RackOwner(VehicleProject project)
        {
            var owners=project.Components.Where(c=>c.MvpRole=="steering_rack").Take(2).ToArray();
            return owners.Length==1?owners[0]:null;
        }

        internal static string RackSetupIssue(VehicleProject project,JointWorkspace workspace,ComponentDefinition rack,IReadOnlyList<JointRequest> requests)
        {
            if(rack==null||rack.Representation=="visual_only")return "Assign one physical steering rack group in Components.";
            var source=workspace.RackAxisSource;
            if(source==RackMotionSettings.Unconfigured)return "Choose and save the rack's slide direction source.";
            if(workspace.Parameters.TryGetValue(RackMotionSettings.HalfTravelParameter,out var travel)&&!RackMotionSettings.IsHalfTravel(travel))
                return "Set rack half travel between 0.001 and 0.15 metres.";
            if(workspace.Parameters.TryGetValue(RackMotionSettings.SpeedParameter,out var speed)&&!RackMotionSettings.IsSpeed(speed))
                return "Set rack speed between 0.005 and 0.5 metres per second.";
            var members=workspace.Members.Where(m=>m.ComponentId==rack.Id).ToArray();
            if(!HasRackBodyPartition(rack,members))
                return "Assign each steering rack body once to housing or rack, then save classifications.";
            if(workspace.RackMotion?.FixedHousingMemberId!=null)
            {
                var housingIssue=RackFixedHousingIssue(project,workspace,rack,workspace.RackMotion.FixedHousingMemberId);
                if(housingIssue!=null)return housingIssue;
            }

            var memberIds=new HashSet<string>(members.Select(m=>m.Id));
            var rackJoints=workspace.Joints.Where(j=>j.Status!="positioning_only"&&j.ParentMember!=j.ChildMember&&
                memberIds.Contains(j.ParentMember)&&memberIds.Contains(j.ChildMember)).ToArray();
            if(source==RackMotionSettings.NativeMate)
            {
                var approved=rackJoints.Where(j=>j.Kind=="prismatic"&&j.Status=="approved"&&string.IsNullOrEmpty(j.Issue)).ToArray();
                if(approved.Length!=1)return "Scan and approve a translation-only native mate between the housing and rack.";
                if(approved[0].HasLimits)return "Set rack half travel here and mark the native limit as positioning only.";
                return RackAxisProblem(approved[0].Axis);
            }
            if(source!=RackMotionSettings.TieRodPoints&&source!=RackMotionSettings.AxisPoints)
                return "Choose a supported source for the rack's slide direction.";
            if(rackJoints.Length>0)return "Mark the native rack mate Positioning only in Joints to use points for rack motion.";

            var left=RackTiePoint(project,workspace,requests,"FL.tie_inner");
            var right=RackTiePoint(project,workspace,requests,"FR.tie_inner");
            if(!FinitePoint(left)||!FinitePoint(right))return "Capture or repair both inner tie-rod centres in Joints.";
            var span=Difference(left,right);
            if(source==RackMotionSettings.TieRodPoints)return RackAxisProblem(span);

            var first=RackAxisPoint(project,rack.Id,workspace.RackMotion.AxisPointAId);
            var second=RackAxisPoint(project,rack.Id,workspace.RackMotion.AxisPointBId);
            if(first==null||second==null)return "Capture or repair both rack axis points in Suspension Setup.";
            var direction=Difference(first.Position,second.Position);
            var axisIssue=RackAxisProblem(direction);
            if(axisIssue!=null)return axisIssue;
            return Math.Abs(span.Zip(direction,(a,b)=>a*b).Sum()/Length(direction))<1e-8
                ?"The tie-rod centres need separation along the slide direction to constrain rack rotation.":null;
        }

        internal static string RackFixedHousingIssue(VehicleProject project,JointWorkspace workspace,ComponentDefinition rack,string memberId)
        {
            var members=workspace.Members.Where(m=>m.ComponentId==rack?.Id).ToArray();
            if(rack==null||string.IsNullOrEmpty(memberId)||!HasRackBodyPartition(rack,members)||
                members.Single(m=>m.Kind=="housing").Id!=memberId)
                return "Review the housing and rack body classifications before fixing the housing to the chassis.";
            var occurrenceRefs=members.Single(m=>m.Kind=="housing").Selections.Select(selection=>selection.ComponentReference).Distinct().ToArray();
            if(occurrenceRefs.Length==0||occurrenceRefs.Any(string.IsNullOrEmpty))
                return "Recapture the housing CAD bodies before using their fixed placement.";
            if(string.IsNullOrEmpty(workspace.ScanHash)||workspace.ScanConfiguration!=rack.Configuration)
                return "Refresh the native mate scan for the steering rack configuration in Joints.";
            foreach(var occurrence in occurrenceRefs)
            {
                var placements=workspace.Placements.Where(p=>p.ComponentId==rack.Id&&p.ComponentReference==occurrence).ToArray();
                if(placements.Length!=1||!placements[0].Fixed||
                    !string.IsNullOrEmpty(placements[0].MemberId)&&placements[0].MemberId!=memberId)
                    return "Fix the housing occurrence in SolidWorks and refresh the native mate scan in Joints.";
            }
            var anchors=new HashSet<string>(project.Anchors.Where(a=>a.ComponentId==rack.Id).Select(a=>a.Id));
            if(project.Connections.Any(connection=>anchors.Contains(connection.AnchorA)||anchors.Contains(connection.AnchorB)))
                return "Use the reviewed rack fasteners or remove those connections before using the fixed CAD housing.";
            return null;
        }

        private static bool HasRackBodyPartition(ComponentDefinition rack,MovingMember[] members)=>
            members.Length==2&&members.Count(m=>m.Kind=="housing")==1&&members.Count(m=>m.Kind=="rack")==1&&
            members.All(m=>!string.IsNullOrEmpty(m.Id)&&m.BodyIds.Count>0)&&members[0].Id!=members[1].Id&&
            members.SelectMany(m=>m.BodyIds).OrderBy(id=>id,StringComparer.Ordinal).SequenceEqual(rack.BodyIds.Distinct().OrderBy(id=>id,StringComparer.Ordinal))&&
            rack.BodyIds.Count==rack.BodyIds.Distinct().Count();

        internal static MountAnchor RackAxisPoint(VehicleProject project,string owner,string id)=>
            string.IsNullOrEmpty(id)?null:project.Anchors.FirstOrDefault(a=>a.Id==id&&a.ComponentId==owner&&
                a.Status=="resolved"&&string.IsNullOrEmpty(a.GeneratedSource)&&FinitePoint(a.Position));

        internal static string RackAxisProblem(double[] direction)
        {
            var length=FinitePoint(direction)?Length(direction):0;
            if(double.IsInfinity(length)||length<1e-8)return "Choose two distinct rack axis points or repair the reviewed mate axis.";
            return Math.Abs(direction[0])/length<.5?"The rack axis must point predominantly across the vehicle.":null;
        }
        private static bool FinitePoint(double[] point)=>point?.Length==3&&point.All(value=>!double.IsNaN(value)&&!double.IsInfinity(value));
        private static double Length(double[] direction)=>Math.Sqrt(direction.Sum(value=>value*value));
        internal static double[] Difference(double[] first,double[] second)=>second.Zip(first,(a,b)=>a-b).ToArray();

        private static double[] RackTiePoint(VehicleProject project,JointWorkspace workspace,IReadOnlyList<JointRequest> requests,string id)
        {
            var request=requests.FirstOrDefault(r=>r.Id==id);
            if(request==null)return null;
            var owner=SavedRequestOwner(project,request);
            var bindings=workspace.Bindings.Where(b=>b.Request==id).Take(2).ToArray();
            if(owner==null||bindings.Length!=1||bindings[0].ComponentId!=owner.Id||
                !BindingReviewed(project,workspace,requests,bindings[0]))return null;
            var binding=bindings[0];
            if(!string.IsNullOrEmpty(binding.MirrorRequest))
            {
                var source=workspace.Bindings.First(b=>b.Request==binding.MirrorRequest);
                var point=project.Anchors.First(a=>a.Id==source.AnchorId).Position;
                return new[]{-point[0],point[1],point[2]};
            }
            if(!string.IsNullOrEmpty(binding.JointId)&&binding.Point=="center")
                return workspace.Joints.First(j=>j.Id==binding.JointId).Center;
            return project.Anchors.FirstOrDefault(a=>a.Id==binding.AnchorId)?.Position;
        }

        internal static ComponentDefinition SavedRequestOwner(VehicleProject project,JointRequest request)
        {
            var owner=project.Components.FirstOrDefault(c=>request.Id.StartsWith(c.Id+".",StringComparison.Ordinal));
            if(owner!=null)return owner;
            var roleOwners=project.Components.Where(c=>c.MvpRole==request.Role).Take(2).ToArray();
            return roleOwners.Length==1?roleOwners[0]:null;
        }

        internal static JointRequest MirrorSource(VehicleProject project,JointWorkspace workspace,IReadOnlyList<JointRequest> requests,JointRequest target)
        {
            var opposite=MvpCatalog.OppositeRequest(requests,target);
            if(opposite==null)return null;
            var sourceOwner=SavedRequestOwner(project,opposite);
            var targetOwner=SavedRequestOwner(project,target);
            if(sourceOwner?.MvpRole!=opposite.Role||targetOwner?.MvpRole!=target.Role||sourceOwner.Id==targetOwner.Id||
                sourceOwner.Representation=="visual_only"||targetOwner.Representation=="visual_only")return null;
            var sources=workspace.Bindings.Where(b=>b.Request==opposite.Id).Take(2).ToArray();
            if(sources.Length!=1)return null;
            var source=sources[0];
            if(source.ComponentId!=sourceOwner.Id||!string.IsNullOrEmpty(source.MirrorRequest)||
                !string.IsNullOrEmpty(source.GeneratedSource)||(!string.IsNullOrEmpty(source.JointId)&&source.Point!="anchor"))return null;
            var anchor=project.Anchors.FirstOrDefault(a=>a.Id==source.AnchorId);
            if(anchor?.Position?.Length!=3||anchor.Position.Any(p=>double.IsNaN(p)||double.IsInfinity(p))||
                !string.IsNullOrEmpty(anchor.GeneratedSource)||!BindingReviewed(project,workspace,requests,source))return null;
            return opposite;
        }

        internal static bool BindingReviewed(VehicleProject project,JointWorkspace workspace,IReadOnlyList<JointRequest> requests,HardpointBinding binding)
        {
            if(binding.Status!="resolved")return false;
            if(!string.IsNullOrEmpty(binding.JointId))
            {
                var joint=workspace.Joints.FirstOrDefault(j=>j.Id==binding.JointId);
                if(joint==null||joint.Status!="approved"||!string.IsNullOrEmpty(joint.Issue)||(joint.Parent!=binding.ComponentId&&joint.Child!=binding.ComponentId))return false;
            }
            if(!string.IsNullOrEmpty(binding.MirrorRequest))
            {
                var target=requests.FirstOrDefault(r=>r.Id==binding.Request);
                return binding.Point=="mirror"&&string.IsNullOrEmpty(binding.AnchorId)&&target!=null&&
                    MirrorSource(project,workspace,requests,target)?.Id==binding.MirrorRequest;
            }
            if(!string.IsNullOrEmpty(binding.JointId)&&binding.Point!="anchor")return true;
            var anchor=project.Anchors.FirstOrDefault(a=>a.Id==binding.AnchorId);
            return anchor!=null&&anchor.Status=="resolved"&&anchor.ComponentId==binding.ComponentId;
        }
        private static VehicleReadiness FramePreflight()=>new VehicleReadiness {
            Title="Review the frame and run generation preflight",Detail="Saved setup is ready for the next checks. Generation still validates current CAD, materials and mounting geometry; preview alone is not calibration.",
            Stage="Frame",ActionText="Review frame / calibration",CanGenerateFrame=true};
    }
}
