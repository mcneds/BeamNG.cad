using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization.Json;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class FrameBodyMoveReceipt
    {
        public int Version => 1;
        public string Operation => "frame.moveBodies";
        public string Destination { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public string ProjectId { get; internal set; }
        public string FrameId { get; internal set; }
        public string FrameGroupId { get; internal set; }
        public string TabsGroupId { get; internal set; }
        public string[] MovedBodyIds { get; internal set; }
        public string[] FrameBodyIds { get; internal set; }
        public string[] TabsBodyIds { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string InputPreparationSha256 { get; internal set; }
        public string SavedPreparationSha256 { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        internal PreparationFile Saved { get; set; }
    }

    public sealed class FrameBodyMove
    {
        private readonly PinnedCadProject context;
        private readonly FrameSelection selection;
        private readonly PreparationFile preparation;
        private readonly FrameAssignment frame, picked;
        private readonly string preparationFile, preparationSha256, projectSha256;
        private readonly ComponentDefinition frameGroup, tabsGroup;
        private readonly Dictionary<string, SelectionReference> frameBodies, tabsBodies;
        private readonly string[] moved;
        private readonly bool toTabs;
        private readonly int stamp;
        private bool consumed;

        public string Summary { get; }
        public string[] MovedBodyIds => moved.ToArray();
        public string FrameGroupId => frameGroup.Id;
        public string TabsGroupId => tabsGroup.Id;

        public static FrameBodyMove Begin(ISldWorks app, string document, string configuration, int updateStamp,
            string frameId, string preparationSha256, string projectPath, string projectId, string projectSha256,
            string destination, CancellationToken token, int version = 1)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: use frame move version 1.");
            if (destination != "tabs" && destination != "frame")
                throw new ArgumentException("invalid_destination: select tabs or frame.");
            if (new[] { document, configuration, frameId, preparationSha256, projectPath, projectId, projectSha256 }
                .Any(string.IsNullOrWhiteSpace))
                throw new ArgumentException("missing_owner: supply the saved assembly, configuration, frame, project and both revisions.");
            return new FrameBodyMove(app, document, configuration, updateStamp, frameId, preparationSha256,
                projectPath, projectId, projectSha256, destination == "tabs", token);
        }

        private FrameBodyMove(ISldWorks app, string document, string configuration, int updateStamp, string frameId,
            string digest, string projectPath, string projectId, string projectRevision, bool toTabs, CancellationToken token)
        {
            this.toTabs = toTabs;
            context = new PinnedCadProject(app, projectPath, projectRevision, document, configuration, token);
            selection = new FrameSelection(app, context.Model);
            stamp = updateStamp;
            preparationFile = PreparationFile.FileName(document);
            preparationSha256 = digest;
            projectSha256 = projectRevision;
            Verify();
            var project = context.Project;
            if (project.Identity.Id != projectId || project.OpenedRevision != projectRevision)
                throw new InvalidOperationException("wrong_project: reload the reviewed source project and revision.");
            if (CompanionAssemblyLink.IsWorkingCopy(project))
                throw new InvalidOperationException("source_project: move bodies in the source project then update the working copy.");
            preparation = PreparationFile.Read(document, false);
            var frames = preparation.Assignments.Where(f => f.Role == "frame" && f.Configuration == configuration).ToArray();
            if (preparation.Revision != digest || frames.Length != 1 || frames[0].Id != frameId) throw Stale();
            frame = frames[0];
            frameGroup = SavedFrame.FrameOwner(project, frame.Id);
            if (frameGroup == null || frameGroup.Representation == "visual_only")
                throw new InvalidOperationException("missing_frame: use the saved frame in Components before moving bodies.");
            var tabs = project.Components.Where(c => string.Equals(c.Name, "Tabs", StringComparison.OrdinalIgnoreCase)).ToArray();
            if (tabs.Length > 1 || (tabs.Length == 0 && !toTabs) ||
                tabs.Any(c => c == frameGroup || !c.FixedToFrame || c.Representation == "visual_only"))
                throw new InvalidOperationException("invalid_tabs: assign one physical Tabs group fixed to the frame.");
            tabsGroup = tabs.SingleOrDefault() ?? new ComponentDefinition {
                Name = "Tabs", MvpRole = "accessory", FrameAttachment = "fixed"
            };

            RequireSource(frameGroup);
            if (tabsGroup.Selections?.Count > 0) RequireSource(tabsGroup);
            frameBodies = Resolve(frame);
            CheckGroup(frameGroup, frameBodies);
            tabsBodies = tabsGroup.Selections?.Count > 0
                ? Resolve(AssignmentInspection.Capture(tabsGroup, false), true) : new Dictionary<string, SelectionReference>();
            if (tabs.Length > 0) CheckGroup(tabsGroup, tabsBodies);
            if (frameBodies.Keys.Intersect(tabsBodies.Keys).Any())
                throw new InvalidOperationException("ambiguous_owner: resolve duplicate Frame and Tabs body assignments.");
            picked = selection.Capture();
            var selected = Resolve(picked);
            moved = Sorted(selected.Keys);
            var from = toTabs ? frameBodies : tabsBodies;
            var to = toTabs ? tabsBodies : frameBodies;
            if (moved.Length == 0 || moved.Any(id => !from.ContainsKey(id)))
                throw new InvalidOperationException("wrong_owner: select only bodies assigned to " + (toTabs ? "Frame." : "Tabs."));
            if (toTabs && moved.Length == frameBodies.Count)
                throw new InvalidOperationException("empty_frame: keep at least one structural body in Frame.");
            CheckDependencies(project, selected);
            foreach (var id in moved)
            {
                to.Add(id, from[id]);
                from.Remove(id);
            }
            Summary = string.Join(System.Environment.NewLine, moved.Select(id => selected[id].Name));
            Verify();
        }

        private static string[] Sorted(IEnumerable<string> ids) => ids.OrderBy(id => id, StringComparer.Ordinal).ToArray();
        private static InvalidDataException Stale() =>
            new InvalidDataException("stale_frame: reload the preparation and both component assignments.");

        private void Verify()
        {
            context.VerifyContext();
            context.VerifyPin();
            if (stamp != context.Model.GetUpdateStamp())
                throw new InvalidOperationException("stale_document: review the changed assembly again.");
            if (SavedFileBatch.Pin(preparationFile) != preparationSha256) throw Stale();
        }

        private Dictionary<string, SelectionReference> Resolve(FrameAssignment assignment, bool tabs = false)
        {
            var resolver = tabs ? context.Selection : selection;
            if (tabs) resolver.RequireBodyOwners(resolver.SnapshotBodies(assignment));
            else resolver.VerifiedFrameBodyIds(assignment);
            var bodies = resolver.BodyReferences(assignment);
            if (!new HashSet<string>(ComponentAssignments.PhysicalBodyIds(context.Project, resolver, assignment)).SetEquals(bodies.Keys))
                throw new InvalidOperationException("generated_bodies: choose original CAD bodies for the frame and Tabs.");
            return bodies;
        }

        private void RequireSource(ComponentDefinition group)
        {
            if (group.Configuration != selection.Configuration ||
                !ComponentAssignments.SameDocument(ComponentAssignments.Source(group, false), selection.Document))
                throw new InvalidOperationException("wrong_owner: reassign " + group.Name + " in the active assembly and configuration.");
        }

        private void CheckGroup(ComponentDefinition group, Dictionary<string, SelectionReference> expected)
        {
            if (string.IsNullOrWhiteSpace(group.Id) || context.Project.Components.Count(c => c.Id == group.Id) != 1 ||
                group.BodyIds == null || !Sorted(group.BodyIds).SequenceEqual(Sorted(expected.Keys)) ||
                (expected.Count > 0 && !Sorted(Resolve(AssignmentInspection.Capture(group, false), group == tabsGroup).Keys).SequenceEqual(Sorted(expected.Keys))))
                throw new InvalidOperationException("stale_owner: review the CAD assignment for " + group.Name + " in Components.");
        }

        private static HashSet<string> ChangedOwners(ComponentDefinition owner, IEnumerable<string> after)
        {
            var changed = new HashSet<string>(owner.Selections.Select(row =>
                row.Kind == "component" ? row.Reference : row.ComponentReference));
            changed.SymmetricExceptWith(after);
            return changed;
        }

        private void CheckDependencies(VehicleProject project, Dictionary<string, SelectionReference> selected)
        {
            var locked = new HashSet<string>(project.JointWorkspace.Members.SelectMany(m => m.BodyIds ?? new List<string>()));
            locked.UnionWith(project.Components.Where(c => c.WeldedToFrame).SelectMany(c => c.WeldSeams ?? new List<WeldSeam>())
                .Select(s => s.SupportBodyId));
            var references = new HashSet<string>(selected.Values.Select(p => p.ComponentReference + "|" + p.Reference));
            var used = project.ReferencedMountAnchorIds();
            var source = toTabs ? frameGroup : tabsGroup;
            if (source.BodyMaterialFallbacks?.Any(row => moved.Contains(row.BodyId)) == true ||
                source.CoiloverMassMaterials?.Any(row => moved.Contains(row.BodyId)) == true ||
                source.WheelBodyRoles?.Any(row => moved.Contains(row.BodyId)) == true)
                throw new InvalidOperationException("body_in_use: clear per-body material or wheel assignments before moving the body.");
            if (moved.Any(locked.Contains) || project.Anchors.Any(a =>
                (used.Contains(a.Id) || a.GeneratedSource != "auto_connect") &&
                a.BodyReferences?.Any(r => references.Contains(a.ComponentReference + "|" + r)) == true))
                throw new InvalidOperationException("body_in_use: reassign the saved weld, moving member or CAD point before moving this body.");
            var from = toTabs ? frameBodies : tabsBodies;
            var to = toTabs ? tabsBodies : frameBodies;
            var movedOccurrences = new HashSet<string>(selected.Values.Select(row => row.ComponentReference));
            var retained = new HashSet<string>(from.Where(row => !selected.ContainsKey(row.Key))
                .Select(row => row.Value.ComponentReference));
            var destination = toTabs ? tabsGroup : frameGroup;
            var received = new HashSet<string>(to.Values.Select(row => row.ComponentReference));
            received.UnionWith(movedOccurrences);
            // Both assignments become leaf body selections and lose cached geometry.
            // A whole subassembly can disappear even on the receiving side.
            foreach (var point in project.Anchors)
            {
                if (point.ComponentReference == null || (point.GeneratedSource == "auto_connect" && !used.Contains(point.Id)))
                    continue;
                if ((point.ComponentId == source.Id && !retained.Contains(point.ComponentReference)) ||
                    (point.ComponentId == destination.Id && !received.Contains(point.ComponentReference)))
                    throw new InvalidOperationException("point_in_use: reassign the mounting point to a retained part occurrence before moving bodies.");
            }

            // Splitting an occurrence changes the scanner's unique owner even
            // when the original group still contains some of the same part.
            var occurrences = ChangedOwners(source, retained);
            occurrences.UnionWith(ChangedOwners(destination, received));
            var removeTabs = !toTabs && moved.Length == tabsBodies.Count;
            bool Obsolete(string owner, string reference) =>
                (removeTabs && owner == tabsGroup.Id) || occurrences.Contains(reference) ||
                (occurrences.Count > 0 && string.IsNullOrEmpty(reference) && (owner == frameGroup.Id || owner == tabsGroup.Id));
            if (project.JointWorkspace.Placements.Any(item => Obsolete(item.ComponentId, item.ComponentReference)) ||
                project.JointWorkspace.Mates.SelectMany(mate => mate.Entities).Any(item => Obsolete(item.ComponentId, item.ComponentReference)))
                throw new InvalidOperationException("scan_in_use: move the bodies in the source project before scanning mates, then rescan and review the affected joints.");
            if (!removeTabs) return;

            var id = tabsGroup.Id;
            if (project.Anchors.Any(a => a.ComponentId == id && (used.Contains(a.Id) || a.GeneratedSource != "auto_connect")) ||
                project.Components.Any(c => c.VisualParentId == id) || tabsGroup.AppearanceSelections?.Count > 0 ||
                project.SeatCamera?.ComponentId == id || project.JointWorkspace.Members.Any(m => m.ComponentId == id) ||
                project.JointWorkspace.Joints.Any(j => j.Parent == id || j.Child == id) ||
                project.JointWorkspace.Bindings.Any(b => b.ComponentId == id) ||
                project.Driveline?.Devices.Any(d => d.Component == id) == true ||
                project.Driveline?.Endpoints.Any(e => e.Component == id) == true ||
                project.Driveline?.Shafts.Any(s => s.Component == id) == true)
                throw new InvalidOperationException("tabs_in_use: reassign saved Tabs references or appearance before emptying this group.");
        }

        private void CheckLiveBodies(FrameAssignment assignment, ComponentDefinition owner)
        {
            var resolved = Resolve(assignment, owner == tabsGroup);
            CheckGroup(owner, resolved);
        }

        public FrameBodyMoveReceipt Commit()
        {
            if (consumed) throw new InvalidOperationException("expired_edit: begin a new move.");
            Verify();
            consumed = true;
            selection.VerifyCurrentSelection(picked, moved);
            CheckLiveBodies(frame, frameGroup);
            if (tabsGroup.Selections?.Count > 0) CheckLiveBodies(AssignmentInspection.Capture(tabsGroup, false), tabsGroup);
            var project = context.Project;
            var frameIds = Sorted(frameBodies.Keys);
            var tabsIds = Sorted(tabsBodies.Keys);
            frame.Selections = frameIds.Select(id => frameBodies[id]).ToList();
            if (!project.Components.Contains(tabsGroup)) project.Components.Add(tabsGroup);
            tabsGroup.BodyIds.Clear();
            ComponentAssignments.Physical(project, frameGroup, frame, frameIds.ToList(), selection.Document);
            if (tabsIds.Length == 0)
            {
                project.Anchors.RemoveAll(a => a.ComponentId == tabsGroup.Id && a.GeneratedSource == "auto_connect");
                project.Components.Remove(tabsGroup);
            }
            else ComponentAssignments.Physical(project, tabsGroup, new FrameAssignment {
                Configuration = selection.Configuration, Selections = tabsIds.Select(id => tabsBodies[id]).ToList()
            }, tabsIds.ToList(), selection.Document);

            using var data = new MemoryStream();
            new DataContractJsonSerializer(typeof(PreparationFile)).WriteObject(data, preparation);
            data.Position = 0;
            var receipt = new FrameBodyMoveReceipt {
                Destination = toTabs ? "tabs" : "frame", Document = selection.Document, Configuration = selection.Configuration,
                UpdateStamp = stamp, ProjectId = project.Identity.Id, FrameId = frame.Id, FrameGroupId = frameGroup.Id,
                TabsGroupId = tabsGroup.Id, MovedBodyIds = MovedBodyIds, FrameBodyIds = frameIds, TabsBodyIds = tabsIds,
                InputProjectSha256 = projectSha256, InputPreparationSha256 = preparationSha256,
                SavedPreparationSha256 = ModPackage.Hash(data)
            };
            return VehicleProject.WithProjectLock(project.FilePath, () => {
                Verify();
                var files = new SavedFileBatch(Stale, "frame_recovery_required");
                files.Plan(preparationFile, preparationSha256, data.ToArray());
                project.PlanSave(files);
                Verify();
                receipt.CleanupPending = files.Commit(() => {
                    receipt.Saved = PreparationFile.Read(receipt.Document, false);
                    var saved = VehicleProject.Load(project.FilePath);
                    var savedFrame = saved.Components.Single(c => c.Id == frameGroup.Id);
                    var savedTabs = saved.Components.SingleOrDefault(c => c.Id == tabsGroup.Id);
                    if (receipt.Saved.Revision != receipt.SavedPreparationSha256 ||
                        saved.Identity.Id != receipt.ProjectId || !Sorted(savedFrame.BodyIds).SequenceEqual(frameIds) ||
                        (savedTabs == null) != (tabsIds.Length == 0) ||
                        (savedTabs != null && !Sorted(savedTabs.BodyIds).SequenceEqual(tabsIds))) throw Stale();
                    receipt.SavedProjectSha256 = saved.OpenedRevision;
                });
                return receipt;
            });
        }
    }
}
