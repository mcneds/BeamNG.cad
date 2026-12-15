using System;
using System.Collections.Generic;
using System.Linq;
using System.Threading;
using System.Threading.Tasks;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class CadMaterialBody
    {
        internal CadMaterialBody(MaterialAuditRow row) { Row = row; }
        internal MaterialAuditRow Row { get; }
        public string GroupId => Row.GroupId;
        public string GroupName => Row.GroupName;
        public string BodyId => Row.BodyId;
        public string Body => Row.Body;
        public string Component => Row.Component;
        public string Configuration => Row.Configuration;
        public string State => Row.State.ToString();
        public string Material => Row.MaterialName;
        public string Assignment => Row.Assignment;
        public string Database => Row.Database;
        public string DatabaseSha256 => Row.Material?.DatabaseHash;
        public string EntrySha256 => Row.Material?.EntryHash;
        public double? DensityKgPerM3 => Row.Material?.Density;
        public double? YoungPa => Row.Material?.Young;
        public double? ShearPa => Row.Material?.Shear;
        public double? Poisson => Row.Material?.Poisson;
        public double? YieldPa => Row.Material?.Yield;
        public double? UltimatePa => Row.Material?.Ultimate;
        public bool IsSurface => Row.IsSurface;
        public bool NeedsThickness => Row.NeedsThickness;
        public string ProjectMassMaterial => Row.ProjectMassMaterial;
        public string Issue => Row.Issue;
        public string CadError => Row.Material?.Error;
    }

    public sealed class CadMaterialInspection
    {
        internal CadMaterialInspection(CadMaterialContext context, IReadOnlyList<MaterialAuditRow> rows,
            MaterialSnapshot snapshot = null)
        {
            Context = context;
            Findings = rows;
            Bodies = Array.AsReadOnly(rows.Select(row => new CadMaterialBody(row)).ToArray());
            Snapshot = snapshot;
        }

        internal CadMaterialContext Context { get; }
        internal IReadOnlyList<MaterialAuditRow> Findings { get; }
        internal MaterialSnapshot Snapshot { get; }
        public int Version => 1;
        public string Operation => Snapshot == null ? "material.auditCad" : "material.readCadGroup";
        public string ProjectId => Context.Project?.Identity.Id;
        public string ProjectSha256 => Context.ProjectSha256;
        public string Document => Context.Document;
        public string Configuration => Context.Configuration;
        public int UpdateStamp => Context.Stamp;
        public string FrameSha256 => Context.FrameSha256;
        public string MaterialSha256 => Snapshot?.Fingerprint();
        public IReadOnlyList<CadMaterialBody> Bodies { get; }
    }

    public sealed class CadMaterialSelection
    {
        internal CadMaterialSelection(CadMaterialInspection audit, CadMaterialBody target)
        {
            ProjectId = audit.ProjectId;
            ProjectSha256 = audit.ProjectSha256;
            FrameSha256 = audit.FrameSha256;
            Document = audit.Document;
            Configuration = audit.Configuration;
            UpdateStamp = audit.UpdateStamp;
            Target = target;
        }
        public int Version => 1;
        public string Operation => "material.showCadBody";
        public string ProjectId { get; }
        public string ProjectSha256 { get; }
        public string FrameSha256 { get; }
        public string Document { get; }
        public string Configuration { get; }
        public int UpdateStamp { get; }
        public CadMaterialBody Target { get; }
    }

    public static class CadMaterialAudit
    {
        public static async Task<CadMaterialInspection> ReadAsync(ISldWorks app, string projectPath, string projectId,
            string projectSha256, string document, string configuration, int updateStamp, CancellationToken token,
            int version = 1)
        {
            CadMaterialContext.RequireVersion(version);
            if (string.IsNullOrWhiteSpace(projectPath))
                throw new ArgumentException("missing_project: supply the saved project path for a material audit.");
            var context = new CadMaterialContext(app, document, configuration, updateStamp,
                projectPath, projectId, projectSha256, true, token);
            var rows = await ProjectMaterialAudit.ReadAsync(app, context.Model, context.Frame, context.Project, false, token);
            context.Verify(token);
            return new CadMaterialInspection(context, rows);
        }

        public static CadMaterialInspection ReadGroup(ISldWorks app, string document, string configuration, int updateStamp,
            string role, string groupId, CancellationToken token, string projectPath = null, string projectId = null,
            string projectSha256 = null, int version = 1)
        {
            CadMaterialContext.RequireVersion(version);
            if (role != "frame" && role != "component")
                throw new ArgumentException("invalid_role: select a saved frame or component.");
            var context = new CadMaterialContext(app, document, configuration, updateStamp,
                projectPath, projectId, projectSha256, role == "frame", token);
            var component = role == "component" ? context.RequireComponent(groupId) : null;
            var assignment = component == null ? context.RequireFrame(groupId) : AssignmentInspection.Capture(component, false);
            var selection = new FrameSelection(app, context.Model, component != null);
            if (component != null)
            {
                using var quiet = new MaterialUiUpdateScope(app);
                quiet.Track(context.Model);
                selection.SnapshotBodies(assignment);
            }
            var surfaces = new HashSet<string>();
            var snapshot = selection.InspectMaterials(assignment, surfaces);
            if (snapshot.Bodies.Count == 0 || component?.BodyIds?.Count > 0 &&
                !new HashSet<string>(component.BodyIds).SetEquals(snapshot.Bodies.Select(body => body.BodyId)))
                throw new InvalidOperationException("stale_assignment: review the saved group and reassign changed bodies.");
            context.Verify(token);
            var rows = snapshot.Bodies.Select(body => ProjectMaterialAudit.DescribeSnapshot(
                component, assignment, body, surfaces.Contains(body.BodyId))).ToArray();
            return new CadMaterialInspection(context, rows, snapshot);
        }

        internal static MaterialAuditRow RequireRow(CadMaterialInspection audit, CadMaterialBody target)
        {
            if (audit == null || audit.Snapshot != null || target == null || string.IsNullOrEmpty(target.BodyId) ||
                !audit.Bodies.Contains(target))
                throw new ArgumentException("stale_audit: select a resolved body from the current project material audit.");
            return target.Row;
        }

        public static CadMaterialSelection Show(ISldWorks app, CadMaterialInspection audit, CadMaterialBody target,
            CancellationToken token, int version = 1)
        {
            CadMaterialContext.RequireVersion(version);
            var row = RequireRow(audit, target);
            var context = audit.Context;
            context.VerifyHost(app, token);
            var pair = ProjectMaterialAudit.ResolveBodyTarget(app, context.Model, context.Frame, context.Project, row);
            var previous = new SelectionSnapshot(context.Model);
            try
            {
                context.Verify(token);
                context.Model.ClearSelection2(true);
                var manager = (SelectionMgr)context.Model.SelectionManager;
                if (!pair.Item2.Select2(false, manager.CreateSelectData()) || manager.GetSelectedObjectCount2(-1) != 1 ||
                    !(manager.GetSelectedObject6(1, -1) is Body2 selected) ||
                    !(manager.GetSelectedObjectsComponent4(1, -1) is Component2 occurrence) ||
                    context.Selection.BodyId(occurrence, selected) != row.BodyId)
                    throw new InvalidOperationException("selection_failed: show the owning component and retry the selected material row.");
                context.Verify(token);
                return new CadMaterialSelection(audit, target);
            }
            catch { previous.Dispose(); throw; }
        }
    }
}
