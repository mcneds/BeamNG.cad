using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    public sealed class SavedMassChange
    {
        public string GroupId { get; internal set; }
        public string BodyId { get; internal set; }
        public double? PreviousThicknessM { get; internal set; }
        public double? ThicknessM { get; internal set; }
        public string PreviousMaterial { get; internal set; }
        public string Material { get; internal set; }
        public bool RetiredOverride { get; internal set; }
    }

    public sealed class MassEditReceipt
    {
        public int Version => 1;
        public string Operation { get; internal set; }
        public string Scope { get; internal set; }
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string[] CleanupPending { get; internal set; }
        public SavedMassChange[] Changes { get; internal set; }
        internal VehicleProject SavedProject { get; set; }
    }

    public static class ProjectMassEdit
    {
        public static MassEditReceipt SetSheetThickness(string path, string projectId, string projectSha256,
            string[] groupIds, double thicknessM, int version = 1)
        {
            // The bulk editor accepts 0.01 to 1000 mm.
            if (!(thicknessM >= 0.00001 && thicknessM <= 1))
                throw new ArgumentOutOfRangeException(nameof(thicknessM), "invalid_thickness: enter 0.00001 to 1 metre.");
            var groups = Unique(groupIds);
            return Save(path, projectId, projectSha256, version, "material.setSheetThickness", "groups", project => {
                var changes = new List<SavedMassChange>();
                foreach (var id in groups)
                {
                    var group = Group(project, id);
                    if (group.SurfaceMassMode == "ignore")
                        throw new InvalidOperationException("ignored_sheet: choose a group that uses CAD sheet mass.");
                    changes.Add(new SavedMassChange { GroupId = id, PreviousThicknessM = group.Thickness, ThicknessM = thicknessM });
                    group.Thickness = thicknessM;
                }
                return changes.ToArray();
            });
        }

        public static MassEditReceipt SetCoiloverMaterial(string path, string projectId, string projectSha256,
            IReadOnlyDictionary<string, string[]> targets, string scope, string material, int version = 1)
        {
            if (scope != "bodies" && scope != "groups" || scope == "groups" && material != null ||
                material != null && CoiloverMassMaterial.Label(material) == null)
                throw new ArgumentException("invalid_override: choose steel or aluminum_6061 for bodies, or null to reset bodies or groups.");
            if (targets == null || targets.Count == 0)
                throw new ArgumentException("missing_targets: select a coilover body in each group.");
            var selected = targets.ToDictionary(pair => pair.Key, pair => Unique(pair.Value), StringComparer.Ordinal);
            return Save(path, projectId, projectSha256, version, "material.setCoiloverMaterial", scope, project => {
                var changes = new List<SavedMassChange>();
                foreach (var pair in selected.OrderBy(p => p.Key, StringComparer.Ordinal))
                {
                    var group = Group(project, pair.Key);
                    if (!CoiloverMassMaterial.IsCoilover(group.MvpRole) || group.BodyIds == null ||
                        pair.Value.Any(body => !group.BodyIds.Contains(body)))
                        throw new InvalidOperationException("wrong_body: select assigned bodies from a saved coilover group.");
                    if (group.BodyIds.Any(string.IsNullOrWhiteSpace) || group.BodyIds.Distinct().Count() != group.BodyIds.Count)
                        throw new InvalidOperationException("wrong_body: replace the ambiguous body assignment and refresh materials.");
                    var affected = new HashSet<string>(scope == "groups" ? group.BodyIds : (IEnumerable<string>)pair.Value, StringComparer.Ordinal);
                    if (project.Components.Any(other => other != group && other.BodyIds != null && affected.Overlaps(other.BodyIds)))
                        throw new InvalidOperationException("wrong_body: resolve duplicate physical ownership across components and refresh materials.");
                    var entries = group.CoiloverMassMaterials ?? new List<CoiloverMassMaterial>();
                    if (entries.Any(e => e == null || string.IsNullOrWhiteSpace(e.BodyId) || CoiloverMassMaterial.Label(e.Material) == null) ||
                        entries.Select(e => e.BodyId).Distinct().Count() != entries.Count)
                        throw new InvalidOperationException("invalid_overrides: review the saved coilover assignments and materials.");
                    // Reassignment can leave an override behind on the former group.
                    // Only a whole-group reset may discard it. Its new owner is untouched.
                    if (scope == "groups") affected.UnionWith(entries.Select(e => e.BodyId));
                    else if (entries.Any(e => !group.BodyIds.Contains(e.BodyId)))
                        throw new InvalidOperationException("invalid_overrides: reset the whole group to clear overrides for reassigned bodies.");
                    var updated = entries.Where(e => !affected.Contains(e.BodyId)).ToList();
                    foreach (var body in affected.OrderBy(id => id, StringComparer.Ordinal))
                    {
                        changes.Add(new SavedMassChange { GroupId = pair.Key, BodyId = body, Material = material,
                            RetiredOverride = !group.BodyIds.Contains(body),
                            PreviousMaterial = entries.SingleOrDefault(e => e.BodyId == body)?.Material });
                        if (material != null) updated.Add(new CoiloverMassMaterial { BodyId = body, Material = material });
                    }
                    group.CoiloverMassMaterials = updated.Count == 0 ? null : updated;
                }
                return changes.ToArray();
            });
        }

        private static string[] Unique(string[] ids)
        {
            if (ids == null || ids.Length == 0 || ids.Any(string.IsNullOrWhiteSpace) || ids.Distinct().Count() != ids.Length)
                throw new ArgumentException("invalid_targets: select nonempty, distinct group or body IDs.");
            return ids.OrderBy(id => id, StringComparer.Ordinal).ToArray();
        }

        private static ComponentDefinition Group(VehicleProject project, string id)
        {
            var matches = project.Components.Where(group => group.Id == id).ToArray();
            if (matches.Length != 1 || string.IsNullOrWhiteSpace(id))
                throw new InvalidOperationException("missing_component: refresh materials and choose a unique saved group.");
            if (matches[0].MassPolicy != "cad")
                throw new InvalidOperationException("mass_policy: choose a group using CAD mass.");
            return matches[0];
        }

        private static MassEditReceipt Save(string path, string projectId, string pin, int version, string operation,
            string scope, Func<VehicleProject, SavedMassChange[]> edit)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: supply version 1.");
            InvalidDataException Stale() =>
                new InvalidDataException("stale_project: refresh the material audit before saving.");
            try
            {
                return VehicleProject.WithProjectLock(path, () => {
                    var files = new SavedFileBatch(Stale, "mass_recovery_required");
                    var result = new MassEditReceipt { Operation = operation, Scope = scope, ProjectId = projectId,
                        InputProjectSha256 = pin };
                    using (var file = File.OpenRead(path))
                    {
                        if (ModPackage.Hash(file) != pin) throw Stale();
                        var project = VehicleProject.Load(path);
                        if (project.Identity.Id != projectId)
                            throw new InvalidOperationException("wrong_identity: open the project that owns the material audit.");
                        result.VehicleNamespace = project.Identity.Namespace;
                        result.Changes = edit(project);
                        project.PlanSave(files);
                    }
                    result.CleanupPending = files.Commit(() => {
                        using var saved = File.OpenRead(path);
                        result.SavedProject = VehicleProject.Load(path);
                        if (result.SavedProject.Identity.Id != projectId ||
                            result.SavedProject.Identity.Namespace != result.VehicleNamespace) throw Stale();
                        result.SavedProjectSha256 = ModPackage.Hash(saved);
                    });
                    return result;
                });
            }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            {
                throw new IOException("mass_write_failed: check the project and its backups, close other editors and refresh materials. " +
                    error.Message, error);
            }
        }
    }
}
