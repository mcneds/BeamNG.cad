using System;
using System.Collections.Generic;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class CadMaterialOption
    {
        internal CadMaterialOption(NativeMaterialChoice choice) => Choice = choice;
        internal NativeMaterialChoice Choice { get; }
        public string Name => Choice.Name;
        public string Database => Choice.Database;
        public string Category => Choice.Category;
        public string EntrySha256 => Choice.EntryHash;
    }

    public sealed class CadMaterialReview
    {
        internal CadMaterialReview(CadMaterialContext context, string scope, string groupId,
            MaterialAuditRow[] rows, string[] bodyIds, BulkMaterialAssignment reviewed, MaterialDatabaseCatalog catalog)
        {
            Context = context;
            Scope = scope;
            GroupId = groupId;
            Rows = rows;
            BodyIds = Array.AsReadOnly(bodyIds);
            Fingerprint = reviewed.ScopeFingerprint;
            PartScope = reviewed.ScopePreview;
            IncludesPartTargets = reviewed.HasPartTargets;
            Targets = Array.AsReadOnly(reviewed.TargetLabels);
            using var hash = SHA256.Create();
            ScopeSha256 = BitConverter.ToString(hash.ComputeHash(Encoding.UTF8.GetBytes(
                reviewed.ScopeFingerprint))).Replace("-", "").ToLowerInvariant();
            Choices = Array.AsReadOnly(catalog.GetChoices().Select(choice => new CadMaterialOption(choice)).ToArray());
            Warnings = Array.AsReadOnly(catalog.CatalogueWarnings.ToArray());
        }

        internal CadMaterialContext Context { get; }
        internal string Fingerprint { get; }
        internal MaterialAuditRow[] Rows { get; }
        public int Version => 1;
        public string Operation => "material.reviewCadAssignment";
        public string Document => Context.Document;
        public string Configuration => Context.Configuration;
        public int UpdateStamp => Context.Stamp;
        public string ProjectId => Context.Project?.Identity.Id;
        public string ProjectSha256 => Context.ProjectSha256;
        public string FrameSha256 => Context.FrameSha256;
        public string Scope { get; }
        public string GroupId { get; }
        public string ScopeSha256 { get; }
        public bool IncludesPartTargets { get; }
        public string PartScope { get; }
        public IReadOnlyList<string> BodyIds { get; }
        public IReadOnlyList<string> Targets { get; }
        public IReadOnlyList<CadMaterialOption> Choices { get; }
        public IReadOnlyList<string> Warnings { get; }
    }

    public sealed class CadMaterialAssignmentReceipt
    {
        internal CadMaterialAssignmentReceipt(CadMaterialReview review, CadMaterialOption material,
            BulkMaterialResult result, (string Id, (string Document, string Configuration, string Body) Key)[] selected)
        {
            Review = review;
            Material = material;
            Result = result;
            AffectedBodyIds = Array.AsReadOnly(selected.Where(item => result.AffectedKeys.Contains(item.Key))
                .Select(item => item.Id).Distinct().OrderBy(id => id, StringComparer.Ordinal).ToArray());
            SavedProjectSha256 = result.Error?.StartsWith("stale_project:", StringComparison.Ordinal) == true ? null : review.ProjectSha256;
        }

        internal BulkMaterialResult Result { get; }
        public string SavedProjectSha256 { get; internal set; }
        public IReadOnlyList<string> CleanupPending { get; internal set; } = Array.Empty<string>();
        public IReadOnlyList<string> InvalidatedGroups { get; internal set; } = Array.Empty<string>();
        public int Version => 1;
        public string Operation => "material.applyCadAssignment";
        public CadMaterialReview Review { get; }
        public CadMaterialOption Material { get; }
        public IReadOnlyList<string> AffectedBodyIds { get; }
        public IReadOnlyList<string> Assigned => Result.Applied.AsReadOnly();
        public IReadOnlyList<string> AlreadyAssigned => Result.AlreadyAssigned.AsReadOnly();
        public IReadOnlyList<string> Unconfirmed => Result.Remaining.AsReadOnly();
        public IReadOnlyList<string> Warnings => Result.Warnings.AsReadOnly();
        public string Error => Result.Error;
        public bool MayHaveWritten => Result.MayHaveWritten;
        public bool Cancelled => Result.Cancelled;
        public int RebuildCount => Result.RebuildCount;
    }

    public static class CadMaterialAssignment
    {
        public static CadMaterialReview Review(ISldWorks app, string document, string configuration,
            int updateStamp, string scope, CancellationToken token, string projectPath = null, string projectId = null,
            string projectSha256 = null, string groupId = null, CadMaterialInspection audit = null,
            IReadOnlyList<CadMaterialBody> bodies = null, int version = 1)
        {
            CadMaterialContext.RequireVersion(version);
            var fromAudit = scope == "audit";
            var frame = scope == "frame";
            var component = scope == "component";
            if (!fromAudit && !frame && !component && scope != "selection" && scope != "solidSelection")
                throw new ArgumentException("invalid_scope: choose audit, selection, solidSelection, frame or component.");
            if (!frame && string.IsNullOrWhiteSpace(projectPath))
                throw new ArgumentException("missing_project: specify the saved project, identity and SHA-256.");
            if ((frame || component) != (groupId != null) ||
                (frame && (projectPath != null || projectId != null || projectSha256 != null)) ||
                (!fromAudit && (audit != null || bodies != null)))
                throw new ArgumentException("wrong_owner: supply only the owner and targets for this scope.");
            var context = new CadMaterialContext(app, document, configuration, updateStamp,
                projectPath, projectId, projectSha256, frame || fromAudit, token);
            MaterialAuditRow[] rows = null;
            if (fromAudit)
            {
                if (audit == null || audit.Snapshot != null || bodies == null || bodies.Count == 0 || audit.ProjectId != projectId ||
                    audit.ProjectSha256 != projectSha256 || !ReferenceEquals(context.Model, audit.Context.Model) ||
                    !ComponentAssignments.SameDocument(audit.Context.Project.FilePath, context.Project.FilePath))
                    throw new ArgumentException("stale_audit: select rows from the open project's current material audit.");
                audit.Context.VerifyHost(app, token);
                rows = bodies.Select(body => CadMaterialAudit.RequireRow(audit, body)).ToArray();
                if (rows.Distinct().Count() != rows.Length)
                    throw new ArgumentException("duplicate_target: select each audited row once.");
            }
            var targets = Resolve(app, context, scope, groupId, rows);
            context.Selection.RequireBodyOwners(targets);
            var ids = Ids(context, targets);
            using var plan = new BulkMaterialAssignment(app, context.Model, targets, AllowSurfaces(scope));
            var receipt = new CadMaterialReview(context, scope, groupId, rows, ids, plan, MaterialDatabaseCatalog.Capture(app));
            context.Verify(token);
            return receipt;
        }

        private static bool AllowSurfaces(string scope) => scope == "selection" || scope == "audit";

        private static string[] Ids(CadMaterialContext context, List<Tuple<Component2, Body2>> targets)
            => targets.Select(pair => context.Selection.BodyId(pair.Item1, pair.Item2))
                .Distinct().OrderBy(id => id, StringComparer.Ordinal).ToArray();

        private static List<Tuple<Component2, Body2>> Resolve(ISldWorks app, CadMaterialContext context,
            string scope, string groupId, MaterialAuditRow[] rows)
        {
            var selection = context.Selection;
            if (scope == "audit")
                return ProjectMaterialAudit.ResolveTargets(app, context.Model, context.Frame, context.Project, rows);
            if (scope == "selection") return selection.SnapshotBodies(selection.Capture());
            using var quiet = new MaterialUiUpdateScope(app);
            quiet.Track(context.Model);
            if (scope == "component")
            {
                var component = context.RequireComponent(groupId);
                return selection.ComponentMaterialBodies(AssignmentInspection.Capture(component, false), component.BodyIds, false);
            }
            return selection.MaterialBodies(scope == "frame" ? context.RequireFrame(groupId) : null);
        }

        public static async Task<CadMaterialAssignmentReceipt> ApplyAsync(ISldWorks app, CadMaterialReview review,
            CadMaterialOption material, CancellationToken token, Action<int,int,string> progress = null,
            Action<string> status = null, int version = 1)
        {
            CadMaterialContext.RequireVersion(version);
            if (review == null || material == null || !review.Choices.Contains(material) ||
                string.IsNullOrWhiteSpace(material.EntrySha256))
                throw new ArgumentException("unreviewed_material: choose an entry from this material review.");
            var context = review.Context;
            context.VerifyHost(app, token);
            var targets = Resolve(app, context, review.Scope, review.GroupId, review.Rows);
            context.Selection.RequireBodyOwners(targets);
            if (!review.BodyIds.SequenceEqual(Ids(context, targets)))
                throw new InvalidOperationException("stale_selection: review the changed CAD selection again.");
            var selected = targets.Select(pair => (Id: context.Selection.BodyId(pair.Item1, pair.Item2),
                Key: FrameSelection.MaterialBodyKey(pair.Item1, pair.Item2))).ToArray();
            using var assignment = new BulkMaterialAssignment(app, context.Model, targets, AllowSurfaces(review.Scope));
            assignment.RequireReviewedScope(context.Model, context.Configuration, review.Fingerprint);
            context.Verify(token);
            assignment.Status = status;
            assignment.VerifySavedOwners = context.VerifySavedOwners;
            var result = await assignment.ApplyAsync(material.Choice, progress, token);
            var receipt = new CadMaterialAssignmentReceipt(review, material, result, selected);
            CadMaterialInvalidation.Save(receipt);
            return receipt;
        }
    }
}
