using System;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class VisualAssignmentReceipt
    {
        public int Version => 1;
        public string Operation => "component.saveVisualAssignment";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string ComponentId { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public string[] SelectionNames { get; internal set; }
        public string[] VisualBodyIds { get; internal set; }
        public string[] PhysicalBodyIds { get; internal set; }
        public string PackageState { get; internal set; }
    }

    public sealed class VisualAssignmentEdit
    {
        private readonly PinnedCadProject context;
        private readonly ComponentDefinition component;
        private readonly FrameAssignment captured;
        private readonly string[] visualBodyIds;
        private readonly string pin;
        private bool consumed;

        public static VisualAssignmentEdit Begin(ISldWorks app,string projectPath,string expectedProjectSha256,
            string document,string configuration,string componentId,CancellationToken token)
        {
            var context=new PinnedCadProject(app,projectPath,expectedProjectSha256,document,configuration,token);
            return new VisualAssignmentEdit(context,expectedProjectSha256,componentId);
        }

        private VisualAssignmentEdit(PinnedCadProject context,string pin,string componentId)
        {
            this.context=context;
            this.pin=pin;
            component=context.Project.Components.SingleOrDefault(c=>c.Id==componentId && !string.IsNullOrEmpty(componentId)) ??
                throw new InvalidOperationException("missing_component: reload the project and select the component to edit.");
            if (CoiloverAppearance.IsConfigured(component))
                throw new InvalidOperationException("configured_coilover: turn off Generate spring geometry in Coilover appearance before replacing the whole shock appearance.");
            if (context.Project.Driveline?.Shafts.Any(s=>s.Component==component.Id && !string.IsNullOrEmpty(s.Member))==true)
                throw new InvalidOperationException("moving_shaft_members: keep the members' physical meshes or assign separate appearance groups for each section.");
            captured=context.Selection.Capture();
            visualBodyIds=context.Selection.BodyIds(captured).OrderBy(id=>id,StringComparer.Ordinal).ToArray();
        }

        public VisualAssignmentReceipt Commit()
        {
            context.VerifyContext();
            if (consumed) throw new InvalidOperationException("expired_edit: begin a fresh visual assignment.");
            consumed=true;
            return VehicleProject.WithProjectLock(context.Project.FilePath, () =>
            {
                context.VerifyPin();
                context.Selection.VerifyCurrentSelection(captured,visualBodyIds);
                context.VerifyContext();
                if (CoiloverAppearance.Supported(component)) component.AppearanceCoilover?.Pieces?.Clear();
                ComponentAssignments.Appearance(component,captured,context.Selection.Document);
                context.Project.Save();
                return new VisualAssignmentReceipt {
                    ProjectId=context.Project.Identity.Id, InputProjectSha256=pin,
                    SavedProjectSha256=ModPackage.Hash(context.Project.FilePath), ComponentId=component.Id,
                    Document=component.AppearanceSourceDocument, Configuration=component.AppearanceConfiguration,
                    SelectionNames=captured.Selections.Select(s=>s.Name).ToArray(), VisualBodyIds=visualBodyIds,
                    PhysicalBodyIds=component.BodyIds?.ToArray() ?? Array.Empty<string>(), PackageState=component.AppearancePackageState
                };
            });
        }
    }
}
