using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class SavedFrameReceipt
    {
        public int Version => 1;
        public string Operation { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public string FrameId { get; internal set; }
        public string PreparationSha256 { get; internal set; }
        public string[] BodyIds { get; internal set; }
        public string Summary { get; internal set; }
        public CadMaterialInspection Materials { get; internal set; }
        public int SelectedItemCount { get; internal set; }
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string ComponentId { get; internal set; }
        public string[] PreviousBodyIds { get; internal set; }
        public bool RequiresCalibration => ComponentId != null;
        public string[] CleanupPending { get; internal set; } = Array.Empty<string>();
        public int[] Grid { get; internal set; }
        public double OffsetMetres { get; internal set; }
        public double WeldMetres { get; internal set; }
        public double ProxyDivisor { get; internal set; }
        public double ProxyOffsetRatio { get; internal set; }
        public bool Symmetry { get; internal set; }
        public bool SymmetryBisectFlip { get; internal set; }
        public double SymmetryMergeDistanceMetres { get; internal set; }
        public string Orientation { get; internal set; }
        public string CoordinateConvention { get; internal set; }
    }

    public static class SavedFrame
    {
        internal static ComponentDefinition FrameOwner(VehicleProject project, string frameId)
        {
            var owners = project.Components.Where(c => c.Template == "calibrated_frame" || c.MvpRole == "frame").ToArray();
            if (owners.Length > 1 || owners.Any(c => c.Template != "calibrated_frame" ||
                (!string.IsNullOrWhiteSpace(c.MvpRole) && c.MvpRole != "frame")))
                throw new InvalidOperationException("ambiguous_frame: review the component roles and keep a single calibrated frame.");
            var component = owners.SingleOrDefault();
            if (project.Components.Any(c => c != component && (c.Id == frameId || c.Id == component?.Id)))
                throw new InvalidOperationException("wrong_owner: a different component already uses the frame identity.");
            return component;
        }

        public static SavedFrameReceipt Show(ISldWorks app, string document, string configuration, int stamp,
            string frameId, string preparationSha256, CancellationToken token, int version = 1)
            => Execute(app, document, configuration, stamp, frameId, preparationSha256, token, version, null, null, null);

        public static SavedFrameReceipt Load(ISldWorks app, string document, string configuration, int stamp,
            string frameId, string preparationSha256, CancellationToken token, int version = 1)
            => Execute(app, document, configuration, stamp, frameId, preparationSha256, token, version, null, null, null, load: true);

        public static SavedFrameReceipt Assign(ISldWorks app, string document, string configuration, int stamp,
            string frameId, string preparationSha256, string projectPath, string projectId, string projectSha256,
            CancellationToken token, int version = 1)
        {
            if (string.IsNullOrWhiteSpace(projectPath) || string.IsNullOrWhiteSpace(projectId) || string.IsNullOrWhiteSpace(projectSha256))
                throw new ArgumentException("missing_project: provide the saved project path, ID and SHA-256.");
            return Execute(app, document, configuration, stamp, frameId, preparationSha256, token, version,
                projectPath, projectId, projectSha256);
        }

        private static SavedFrameReceipt Execute(ISldWorks app, string document, string configuration, int stamp,
            string frameId, string preparationSha256, CancellationToken token, int version,
            string projectPath, string projectId, string projectSha256, bool load = false)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: use saved frame version 1.");
            PinnedCadProject.RequireOwningSta(app);
            token.ThrowIfCancellationRequested();
            var model = app.ActiveDoc as ModelDoc2 ?? throw new InvalidOperationException("wrong_document: open the saved assembly.");
            var selection = new FrameSelection(app, model);
            void Verify()
            {
                token.ThrowIfCancellationRequested();
                selection.ValidateDocument();
                if (!ComponentAssignments.SameDocument(document, selection.Document))
                    throw new InvalidOperationException("wrong_document: activate the saved source assembly.");
                if (string.IsNullOrWhiteSpace(configuration) || configuration != selection.Configuration)
                    throw new InvalidOperationException("wrong_configuration: activate the reviewed frame configuration.");
                if (model.GetUpdateStamp() != stamp)
                    throw new InvalidOperationException("stale_document: review the changed model before selecting its frame.");
            }
            Verify();
            var path = PreparationFile.FileName(selection.Document);
            if (!File.Exists(path) || string.IsNullOrWhiteSpace(preparationSha256))
                throw new InvalidOperationException("missing_frame: save the frame and provide the preparation SHA-256.");
            using (var input = File.OpenRead(path))
            {
                if (ModPackage.Hash(input) != preparationSha256)
                    throw new InvalidOperationException("stale_frame: reopen the changed frame and review the selection.");
                var definition = PreparationFile.Read(selection.Document, false);
                var matches = definition.Assignments.Where(a => a.Configuration == configuration && a.Role == "frame").ToArray();
                if (matches.Length != 1 || string.IsNullOrWhiteSpace(frameId) || matches[0].Id != frameId)
                    throw new InvalidOperationException("wrong_frame: review the single saved frame in the active configuration.");
                var frame = matches[0];
                var hull = frame.Hull;
                hull.Validate();
                var receipt = new SavedFrameReceipt {
                    Operation = load ? "frame.loadSaved" : projectPath == null ? "frame.showSaved" : "frame.useSaved",
                    Document = selection.Document, Configuration = configuration, UpdateStamp = stamp,
                    FrameId = frameId, PreparationSha256 = preparationSha256,
                    ProjectId = projectId, InputProjectSha256 = projectSha256,
                    Grid = new[] { hull.Width, hull.Height, hull.Length }, OffsetMetres = hull.Offset, WeldMetres = hull.Weld,
                    ProxyDivisor = hull.ProxyDivisor, ProxyOffsetRatio = hull.ProxyOffsetRatio,
                    Symmetry = hull.Symmetry, SymmetryBisectFlip = hull.SymmetryBisectFlip,
                    SymmetryMergeDistanceMetres = hull.SymmetryMergeDistance,
                    Orientation = hull.Orientation, CoordinateConvention = hull.CoordinateConvention
                };
                PinnedCadProject context = null;
                VehicleProject project = null;
                ComponentDefinition component = null;
                if (projectPath != null)
                {
                    context = new PinnedCadProject(app, projectPath, projectSha256, document, configuration, token);
                    project = context.Project;
                    if (project.OpenedRevision != projectSha256)
                        throw new InvalidOperationException("stale_project: reload the reviewed source project.");
                    if (project.Identity.Id != projectId)
                        throw new InvalidOperationException("wrong_identity: select the source project that owns this frame.");
                    if (CompanionAssemblyLink.IsWorkingCopy(project))
                        throw new InvalidOperationException("source_project: assign the frame in the source project and update the working copy.");
                    component = FrameOwner(project, frame.Id) ?? new ComponentDefinition {
                        Id = frame.Id, Name = "Calibrated frame", Template = "calibrated_frame"
                    };
                    if (component.Selections?.Count > 0 && (component.Configuration != configuration ||
                        !ComponentAssignments.SameDocument(ComponentAssignments.Source(component, false), selection.Document)))
                        throw new InvalidOperationException("wrong_owner: the saved group belongs to another assembly or configuration. Review its source.");
                    // A direct body pick has an identity even before its occurrence is resolved.
                    var direct = (frame.Selections ?? new List<SelectionReference>()).Where(p => p?.Kind == "body")
                        .Select(p => FrameSelection.BodyIdFromReferenceKey(p.ComponentReference + "|" + p.Reference));
                    var conflict = project.Components.FirstOrDefault(c => c != component &&
                        (c.BodyIds ?? new List<string>()).Intersect(direct).Any());
                    if (conflict != null)
                        throw new InvalidOperationException("wrong_owner: selected bodies already belong to " + conflict.Name +
                            ". Review that assignment before loading the frame.");
                    context.VerifyContext();
                    context.VerifyPin();
                }
                var previous = new SelectionSnapshot(model);
                try
                {
                    receipt.BodyIds = selection.VerifiedFrameBodyIds(frame);
                    Verify();
                    if (load)
                    {
                        receipt.Summary = selection.Summary(frame);
                        receipt.Materials = CadMaterialAudit.ReadGroup(app, document, configuration, stamp, "frame", frameId, token);
                        if (receipt.Materials.FrameSha256 != preparationSha256 ||
                            !receipt.BodyIds.SequenceEqual(Sorted(receipt.Materials.Bodies.Select(body => body.BodyId))))
                            throw new InvalidOperationException("stale_frame: reload the frame and review the resolved bodies.");
                        Verify();
                    }
                    else if (projectPath == null)
                    {
                        selection.Show(frame);
                        selection.CheckHighlightedFrame(frame);
                        Verify();
                        receipt.SelectedItemCount = frame.Selections.Count;
                        return receipt;
                    }
                }
                catch { previous.Dispose(); throw; }
                previous.Dispose();
                if (load) return receipt;
                receipt.ComponentId = component.Id;
                receipt.PreviousBodyIds = Sorted(component.BodyIds ?? new List<string>());
                var ids = ComponentAssignments.PhysicalBodyIds(project, selection, frame);
                if (!receipt.BodyIds.SequenceEqual(Sorted(ids)))
                    throw new InvalidOperationException("generated_bodies: remove generated appearance bodies from the frame selection.");
                ComponentAssignments.Physical(project, component, frame, ids, selection.Document);
                component.Hull = hull;
                component.MvpRole = "frame";
                if (!project.Components.Contains(component)) project.Components.Add(component);

                return VehicleProject.WithProjectLock(projectPath, () => {
                    Verify();
                    context.VerifyContext();
                    context.VerifyPin();
                    var files = new SavedFileBatch(() => new InvalidDataException("stale_project: reload the changed project."),
                        "frame_recovery_required");
                    project.PlanSave(files);
                    receipt.CleanupPending = files.Commit(() => {
                        var saved = VehicleProject.Load(projectPath);
                        var group = saved.Components.Single(c => c.Id == component.Id);
                        if (saved.Identity.Id != projectId || group.Configuration != configuration || group.MvpRole != "frame" ||
                            group.Template != "calibrated_frame" || !Sorted(group.BodyIds).SequenceEqual(receipt.BodyIds))
                            throw new InvalidDataException("frame_save_failed: reload the project and review the frame assignment.");
                        receipt.SavedProjectSha256 = saved.OpenedRevision;
                    });
                    return receipt;
                });
            }
        }

        private static string[] Sorted(IEnumerable<string> values) => values.OrderBy(id => id, StringComparer.Ordinal).ToArray();
    }
}
