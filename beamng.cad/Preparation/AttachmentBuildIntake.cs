using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Threading;
using System.Threading.Tasks;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    internal static class AttachmentBuildIntake
    {
        internal static bool CanUseOptionalIntake(ComponentDefinition component)=>
            (component.MvpRole=="panel"||component.MvpRole=="accessory")&&
            component.Representation!="visual_only"&&!component.WeldedToFrame&&!component.FixedToFrame;

        internal static async Task ExportGeometryAsync(FrameSelection selection,ComponentDefinition component,
            string directory,CancellationToken token,Action<string> report)
        {
            if(component.Configuration!=selection.Configuration)
                throw new InvalidOperationException("Activate the component's saved configuration before exporting.");
            var geometry=await selection.ExportComponentPhysicalAsync(AssignmentInspection.Capture(component,false),component,directory,token,report);
            if(!geometry.Meshes.Select(m=>m.Id).OrderBy(id=>id).SequenceEqual(component.BodyIds.OrderBy(id=>id)))
                throw new InvalidOperationException("Component body ownership changed. Replace its assignment.");
            component.GeometryDirectory=directory;
        }

        internal static async Task ExportOptionalAsync(VehicleProject snapshot,ComponentDefinition component,
            FrameSelection selection,Func<Task> capture,Func<string> appearanceOutput,CancellationToken token,Action<string> report)
        {
            var physicalState=ComponentAssignments.State(snapshot,component,false);
            try
            {
                if(physicalState!="saved")throw new InvalidOperationException("Physical CAD assignment is "+physicalState+".");
                await capture();
            }
            catch(Exception error) when(IsIntakeError(error))
            {
                token.ThrowIfCancellationRequested();
                selection.ValidateDocument();
                component.GeometryDirectory=null;
                snapshot.OptionalAttachmentGeometryIssues=snapshot.OptionalAttachmentGeometryIssues??new Dictionary<string,string>();
                snapshot.OptionalAttachmentGeometryIssues[component.Id]=error.Message;
                if(component.AppearanceSelections?.Count>0)
                {
                    var state=ComponentAssignments.State(snapshot,component,true);
                    component.AppearanceDirectory=null;
                    await CaptureFallbackAppearanceAsync(snapshot,component,selection,true,state,appearanceOutput,token,report);
                }
                if(component.AppearanceDirectory==null&&physicalState=="saved")
                    await CaptureFallbackAppearanceAsync(snapshot,component,selection,false,physicalState,appearanceOutput,token,report);
                report(component.Name+": "+snapshot.OptionalAttachmentGeometryIssues[component.Id]);
            }
        }

        private static async Task CaptureFallbackAppearanceAsync(VehicleProject snapshot,ComponentDefinition component,
            FrameSelection selection,bool custom,string state,Func<string> appearanceOutput,CancellationToken token,Action<string> report)
        {
            try
            {
                if(state!="saved")throw new InvalidOperationException("Appearance CAD assignment is "+state+".");
                var assignment=AssignmentInspection.Capture(component,custom);
                var folder=appearanceOutput();
                if(custom)await selection.ExportPhysicalAsync(assignment,folder,token,report);
                else
                {
                    var geometry=await selection.ExportGeometryOnlyAsync(assignment,folder,token);
                    if(!geometry.Meshes.Select(m=>m.Id).OrderBy(id=>id).SequenceEqual(component.BodyIds.OrderBy(id=>id)))
                        throw new InvalidOperationException("Component body ownership changed. Replace its assignment.");
                    component.AppearanceTransform=null;
                }
                component.AppearanceDirectory=folder;
            }
            catch(Exception error) when(IsIntakeError(error))
            {
                token.ThrowIfCancellationRequested();
                selection.ValidateDocument();
                snapshot.OptionalAttachmentGeometryIssues[component.Id]+=" Appearance export: "+error.Message;
            }
        }

        internal static List<MountAnchor> RefreshPoints(ISldWorks app,ModelDoc2 model,VehicleProject snapshot,CancellationToken token,Action<string> report)
        {
            var anchors=new MountAnchors(app,model);
            var repair=new List<MountAnchor>();
            var referenced=snapshot.ReferencedMountAnchorIds();
            foreach(var anchor in snapshot.ActiveMountAnchors())
            {
                token.ThrowIfCancellationRequested();
                try{anchors.Update(anchor);}
                catch(Exception error) when(IsIntakeError(error))
                {
                    anchor.Status="needs_repair";
                    report(anchor.Name+": "+error.Message);
                    if(referenced.Contains(anchor.Id))repair.Add(anchor);
                }
            }
            if(repair.Count==0 && snapshot.LimitStraps!=null)
                foreach(var strap in snapshot.LimitStraps)strap.Validate(snapshot,anchors);
            return repair;
        }

        internal static string RepairMessage(IEnumerable<MountAnchor> repair)=>
            "Repair these saved geometry references in Driveline or Joints before generating: "+
            string.Join(", ",repair.Select(a=>a.Name).Distinct())+".";

        private static bool IsIntakeError(Exception error)=>
            error is InvalidOperationException||error is COMException||error is IOException||error is UnauthorizedAccessException;
    }

    [DataContract] internal sealed class AttachmentBuildReport
    {
        [DataMember] public List<AttachmentFallback> AttachmentFallbacks {get;set;}
        [DataMember(Name="attachment_fallbacks")] public List<AttachmentFallback> ManifestFallbacks {get;set;}
        [DataMember] public List<AttachmentFallback> PendingFallbacks {get;set;}

        internal static int WriteToLog(string path,Action<string> report)
        {
            var result=JsonFile.Read<AttachmentBuildReport>(path);
            var rows=result.AttachmentFallbacks??result.ManifestFallbacks;
            if(rows==null)return 0;
            foreach(var row in rows)
            {
                var treatment=row.Treatment=="fixed"?"Fixed to frame":row.Treatment=="appearance_only"?"Appearance only":"Omitted";
                var excluded=row.Excluded?.Count>0?" Excluded: "+string.Join(", ",row.Excluded)+".":"";
                report(row.Name+" — "+treatment+". "+row.Reason+excluded);
            }
            return rows.Count;
        }
    }

    [DataContract] internal sealed class AttachmentFallback
    {
        [DataMember(Name="name")] public string Name {get;set;}
        [DataMember(Name="treatment")] public string Treatment {get;set;}
        [DataMember(Name="reason")] public string Reason {get;set;}
        [DataMember(Name="excluded")] public List<string> Excluded {get;set;}
        [DataMember(Name="approval_key")] public string ApprovalKey {get;set;}
    }
}
