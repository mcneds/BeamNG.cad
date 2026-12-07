using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class CompanionBodyExclusionReceipt
    {
        public int Version => 1;
        public string Operation => "component.excludeCopiedBodies";
        public string ComponentId { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public bool Recovered { get; internal set; }
        public string[] RemovedSourceBodyIds { get; internal set; }
        public string[] RemainingSourceBodyIds { get; internal set; }
        public string[] RemainingWorkingBodyIds { get; internal set; }
        public string InputSourceProjectSha256 { get; internal set; }
        public string InputWorkingProjectSha256 { get; internal set; }
        public string InputPreviousReceiptSha256 { get; internal set; }
        public string InputReceiptSha256 { get; internal set; }
        public string SavedSourceProjectSha256 { get; internal set; }
        public string SavedWorkingProjectSha256 { get; internal set; }
        public string SavedReceiptSha256 { get; internal set; }
        public string BackupDirectory { get; internal set; }
    }

    public sealed class CompanionBodyExclusion
    {
        private readonly PinnedCadProject context;
        private readonly AssociationAssembly operation;
        private readonly AssociationAssembly.Receipt staged;
        private readonly VehicleProject linkedSource;
        private readonly ComponentDefinition component;
        private readonly string workingPin, receiptPath, previousPath, previousPin;
        private readonly string[] sourceKeys;
        private readonly ModelDoc2 sourceModel;
        private readonly int sourceStamp;
        private bool consumed;

        public string ComponentId => component.Id;
        public bool IsRecovery => previousPath != null;
        public string SourceProjectSha256 { get; }
        public string WorkingProjectSha256 => workingPin;
        public string ReceiptSha256 { get; }
        public string[] SelectedSourceBodyIds => sourceKeys.Select(FrameSelection.BodyIdFromReferenceKey).OrderBy(id => id, StringComparer.Ordinal).ToArray();

        public static CompanionBodyExclusion Begin(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, string componentId, CancellationToken token)
        {
            var context = new PinnedCadProject(app, projectPath, expectedProjectSha256, document, configuration, token);
            return new CompanionBodyExclusion(app, context, expectedProjectSha256, componentId);
        }

        private CompanionBodyExclusion(ISldWorks app, PinnedCadProject context, string pin, string id)
        {
            this.context = context;
            workingPin = pin;
            component = context.Project.Components.SingleOrDefault(c => c.Id == id) ??
                throw new InvalidOperationException("missing_component: select a saved working-copy group.");
            receiptPath = CompanionAssemblyLink.Find(context.Project) ??
                throw new InvalidOperationException("missing_companion: open the tracked working copy.");
            ReceiptSha256 = ModPackage.Hash(receiptPath);
            var active = CompanionAssemblyLink.ReadIdentity(receiptPath);
            if (ComponentAssignments.SameDocument(context.Selection.Document, active.PreviousAssembly))
            {
                previousPath = Path.Combine(Path.GetDirectoryName(active.Assembly), "previous-working-assembly.json");
                previousPin = ModPackage.Hash(previousPath);
            }
            if (!CompanionAssemblyLink.TrySourceBodyRemoval(context.Project, component, out var path, out staged, out var recovering)
                || !ComponentAssignments.SameDocument(path, receiptPath) || (recovering != null) != IsRecovery)
                throw new InvalidOperationException("wrong_companion: reopen the tracked working copy and select its copied group.");
            if (staged.SourceComponents == null)
                throw new InvalidOperationException("Use Update companion assembly to establish source tracking before removing copied bodies.");
            operation = new AssociationAssembly(app, context.Model);
            sourceKeys = operation.SourceBodyKeysForRemoval(context.Project, staged, component);
            if (IsRecovery && !new HashSet<string>(sourceKeys).SetEquals(AssociationAssembly.RecoveryRemovalKeys(staged, recovering, id)))
                throw new InvalidOperationException("Select the bodies omitted by the last companion update to recover them in this working copy.");
            AssociationAssembly.RequireSavedCompanion(context.Model);
            SourceProjectSha256 = ModPackage.Hash(staged.SourceProject);
            linkedSource = VehicleProject.Load(staged.SourceProject);
            if (!ComponentAssignments.SameDocument(linkedSource.SourceDocument, staged.SourceDocument))
                throw new InvalidOperationException("Repair the companion link to the original source assembly.");
            try
            {
                sourceModel = operation.OpenAssembly(staged.SourceDocument, out _);
                operation.Activate(sourceModel);
                new AssociationAssembly(app, sourceModel).StageSourceBodyRemoval(linkedSource, staged, id, sourceKeys, IsRecovery);
                sourceStamp = sourceModel.GetUpdateStamp();
            }
            finally { operation.Activate(context.Model); }
            operation.StageWorkingBodyRemoval(context.Project, staged, id, sourceKeys);
            VerifyPins();
        }

        private void VerifyPins()
        {
            context.VerifyContext();
            context.VerifyPin();
            if (!ComponentAssignments.SameDocument(CompanionAssemblyLink.Find(context.Project), receiptPath) ||
                ModPackage.Hash(staged.SourceProject) != SourceProjectSha256 || ModPackage.Hash(receiptPath) != ReceiptSha256 ||
                (IsRecovery && ModPackage.Hash(previousPath) != previousPin))
                throw new InvalidOperationException("stale_companion: the linked source project or receipt changed. Review the removal again.");
        }

        public CompanionBodyExclusionReceipt Commit()
        {
            VerifyPins();
            if (consumed) throw new InvalidOperationException("expired_edit: review the exclusion again.");
            consumed = true;
            // A stable lock order covers source and working-project publication and rollback.
            var paths = new[] { linkedSource.FilePath, context.Project.FilePath }.OrderBy(p => p, StringComparer.OrdinalIgnoreCase).ToArray();
            return VehicleProject.WithProjectLock(paths[0], () => VehicleProject.WithProjectLock(paths[1], CommitUnderLock));
        }

        private CompanionBodyExclusionReceipt CommitUnderLock()
        {
            VerifyPins();
            if (sourceModel.GetUpdateStamp() != sourceStamp || sourceModel.ConfigurationManager.ActiveConfiguration.Name != staged.Configuration)
                throw new InvalidOperationException("stale_source: the linked source CAD changed. Review the removal again.");
            AssociationAssembly.RequireSavedCompanion(context.Model);
            var original = CompanionAssemblyLink.Read(IsRecovery ? previousPath : receiptPath);
            var selected = operation.SourceBodyKeysForRemoval(context.Project, original, component);
            if (!new HashSet<string>(sourceKeys).SetEquals(selected))
                throw new InvalidOperationException("stale_selection: select the reviewed copied bodies and begin again.");
            var backup = operation.CommitFocusedBodyEdit(context.Project, linkedSource, staged, receiptPath, ComponentId, sourceKeys, IsRecovery);
            return new CompanionBodyExclusionReceipt {
                ComponentId=ComponentId, Document=context.Selection.Document, Configuration=context.Selection.Configuration,
                Recovered=IsRecovery, InputPreviousReceiptSha256=previousPin, BackupDirectory=backup, RemovedSourceBodyIds=SelectedSourceBodyIds,
                RemainingSourceBodyIds=linkedSource.Components.Single(c => c.Id==ComponentId).BodyIds.OrderBy(x => x,StringComparer.Ordinal).ToArray(),
                RemainingWorkingBodyIds=component.BodyIds.OrderBy(x => x,StringComparer.Ordinal).ToArray(),
                InputSourceProjectSha256=SourceProjectSha256, InputWorkingProjectSha256=workingPin, InputReceiptSha256=ReceiptSha256,
                SavedSourceProjectSha256=ModPackage.Hash(linkedSource.FilePath), SavedWorkingProjectSha256=ModPackage.Hash(context.Project.FilePath),
                SavedReceiptSha256=ModPackage.Hash(receiptPath)
            };
        }
    }
}
