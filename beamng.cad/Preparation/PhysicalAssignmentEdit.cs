using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class PhysicalAssignmentReceipt
    {
        public int Version => 1;
        public string Operation => "component.editPhysicalAssignment";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string ComponentId { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public string Mode { get; internal set; }
        public string[] SelectedBodyIds { get; internal set; }
        public string[] PreviousBodyIds { get; internal set; }
        public string[] BodyIds { get; internal set; }
        public int SelectedItemCount { get; internal set; }
    }

    public sealed class PhysicalAssignmentEdit
    {
        private readonly PinnedCadProject context;
        private readonly ComponentDefinition component;
        private readonly string document, configuration, pin, mode;
        private readonly FrameAssignment captured;
        private readonly string[] selectedIds;
        private bool consumed;

        public string ComponentId => component.Id;
        public string[] SelectedBodyIds => (string[])selectedIds.Clone();

        public static PhysicalAssignmentEdit Begin(ISldWorks app,string projectPath,string expectedProjectSha256,
            string document,string configuration,string componentId,string mode,CancellationToken token)
            => new PhysicalAssignmentEdit(new PinnedCadProject(app,projectPath,expectedProjectSha256,document,configuration,token),
                expectedProjectSha256,document,configuration,componentId,mode);

        private PhysicalAssignmentEdit(PinnedCadProject context,string pin,string document,string configuration,string id,string mode)
        {
            this.context=context; this.pin=pin; this.document=document; this.configuration=configuration; this.mode=mode;
            if (mode!="replace" && mode!="wholeComponents" && mode!="append" && mode!="remove" && mode!="clear")
                throw new ArgumentException("invalid_mode: choose replace, wholeComponents, append, remove or clear.", nameof(mode));
            component = context.Project.Components.SingleOrDefault(c=>c.Id==id && !string.IsNullOrEmpty(id)) ??
                throw new InvalidOperationException("missing_component: reload the project and select the component to edit.");
            ValidateTarget();
            captured = CaptureSelection();
            selectedIds = captured==null ? Array.Empty<string>() : Sorted(context.Selection.BodyIds(captured));
        }

        private bool IsAssignment => mode=="replace" || mode=="wholeComponents" || mode=="append";
        private static string[] Sorted(IEnumerable<string> ids) => ids.OrderBy(id=>id,StringComparer.Ordinal).ToArray();

        private void ValidateTarget()
        {
            if (component.Template=="calibrated_frame" || component.MvpRole=="frame")
                throw new InvalidOperationException("calibrated_frame: edit the saved frame selection in the Frame workflow.");
            if (!CompanionAssemblyLink.IsWorkingCopy(context.Project)) return;
            if (IsAssignment) throw new InvalidOperationException("source_project: assign bodies in the source project, then update the working copy.");
            var sourceTracked=CompanionAssemblyLink.TrySourceBodyRemoval(context.Project,component,out _,out var receipt,out _);
            var group=receipt?.Groups.SingleOrDefault(g=>g.Id==component.Id);
            if ((mode=="remove" && sourceTracked) || (mode=="clear" && group?.Scopes?.ContainsKey("cad")==true &&
                !AssociationAssembly.KeepsReplacement(group)))
                throw new InvalidOperationException("working_copy_exclusion: use Remove selected and confirm the linked source and working-copy changes.");
        }

        private FrameAssignment CaptureSelection()
        {
            if (mode=="clear") return null;
            return mode=="wholeComponents" ? context.Selection.CaptureOwningComponents() : context.Selection.Capture();
        }

        public PhysicalAssignmentReceipt Commit()
        {
            context.VerifyContext();
            context.VerifyPin();
            if (consumed) throw new InvalidOperationException("expired_edit: begin a fresh assignment edit.");
            consumed=true;
            ValidateTarget();
            if (captured!=null) context.Selection.VerifyCurrentSelection(captured,selectedIds,mode=="wholeComponents");
            var before=Sorted(component.BodyIds ?? new List<string>());
            bool save=true;
            if (IsAssignment)
            {
                var group=captured;
                if (mode=="append" && component.Selections?.Count>0)
                {
                    group=ComponentAssignments.CombinedPhysical(component,captured,document);
                    if (before.Length>0 && !before.SequenceEqual(Sorted(context.Selection.BodyIds(AssignmentInspection.Capture(component,false)))))
                        throw new InvalidOperationException("stale_assignment: repair the saved physical group before appending bodies.");
                }
                var ids=ComponentAssignments.PhysicalBodyIds(context.Project,context.Selection,group);
                ComponentAssignments.Physical(context.Project,component,group,ids,document);

            }
            else if (mode=="clear") ComponentAssignments.ClearPhysical(component);
            else
            {
                AssignmentInspection.CheckDocument(component,false,document);
                var saved=AssignmentInspection.Capture(component,false);
                var bodies=context.Selection.BodyReferences(saved);
                save=ComponentAssignments.RemovePhysical(context.Project,component,bodies,selectedIds,document)>0;
            }

            return VehicleProject.WithProjectLock(context.Project.FilePath, () =>
            {
                context.VerifyContext();
                context.VerifyPin();
                if (save) context.Project.Save();
                return new PhysicalAssignmentReceipt { ProjectId=context.Project.Identity.Id, InputProjectSha256=pin,
                    SavedProjectSha256=ModPackage.Hash(context.Project.FilePath), Document=document, Configuration=configuration,
                    Mode=mode, ComponentId=component.Id, PreviousBodyIds=before, SelectedBodyIds=SelectedBodyIds,
                    BodyIds=Sorted(component.BodyIds), SelectedItemCount=captured?.SelectedItemCount ?? 0 };
            });
        }
    }
}
