using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Threading;
using System.Threading.Tasks;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    internal enum MaterialAuditState { Unavailable, Missing, Invalid, Ready }

    internal sealed class MaterialAuditRow
    {
        public string GroupId { get; internal set; }
        public string GroupName { get; internal set; }
        public BodyMaterial Material { get; internal set; }
        public string BodyId => Material?.BodyId;
        public string Component => Material?.Component;
        public string Body => Material?.Body;
        public string Configuration => Material?.Configuration ?? AssignmentConfiguration;
        public string MaterialName => Material?.Name;
        public string Assignment => MaterialName == null ? null : Material.Assignment;
        public string Database => Material?.Database;
        public string Issue { get; internal set; }
        public bool IsSurface { get; internal set; }
        public bool IsRequiredForFrame { get; internal set; }
        public bool NeedsThickness { get; internal set; }
        public bool MaterialOptional { get; internal set; }
        public bool? OwningPartSaved { get; internal set; }
        public string MaterialUse { get; internal set; }
        public string ProjectMassMaterial { get; internal set; }
        public MaterialAuditState State => Material?.ReadState ?? MaterialAuditState.Unavailable;

        internal string Document { get; set; }
        internal string AssemblyConfiguration { get; set; }
        internal string AssignmentConfiguration { get; set; }
        internal string ProjectId { get; set; }
        internal (string Document,string Configuration,string Body) TargetKey { get; set; }
    }

    internal static class ProjectMaterialAudit
    {
        private const string SheetThicknessIssue = "Set a positive material thickness for the welded sheet.";
        private const string ComponentSheetThicknessIssue = "Set a positive sheet thickness to use CAD mass.";

        private sealed class Group
        {
            public ComponentDefinition Component { get; }
            public FrameAssignment Frame { get; }
            public string Id => Component?.Id ?? Frame.Id;
            public string Name => Component?.Name ?? "Frame";
            public string Configuration => Frame?.Configuration ?? Component?.Configuration;
            public bool IsFrame => Frame != null || Component.Template == "calibrated_frame";
            public bool IsWelded => Component?.WeldedToFrame == true;
            public bool MaterialOptional => Component?.Representation == "visual_only" && Component.MassPolicy == "exclude";
            public string MaterialUse
            {
                get
                {
                    if (IsFrame) return "Frame calibration";
                    if (IsWelded) return "Welded panel calibration";
                    if (Component.MassPolicy == "custom") return "Custom mass";
                    if (MaterialOptional) return "Visual only, mass excluded";
                    if (Component.MassPolicy == "exclude") return "Mass excluded";
                    return "CAD mass";
                }
            }

            public Group(ComponentDefinition component, FrameAssignment frame = null)
            {
                Component = component;
                Frame = frame;
            }

            public Dictionary<string,Tuple<Component2,Body2>> ReadBodies(FrameSelection selection)
            {
                if (Frame == null)
                    AssignmentInspection.CheckDocument(Component, false, selection.Document);
                var bodies = selection.MaterialAuditBodies(Frame ?? AssignmentInspection.Capture(Component, false));
                if (bodies.Count == 0)
                    throw new InvalidOperationException("The saved CAD assignment has no available bodies.");
                if (Frame == null && Component.BodyIds?.Count > 0 && !new HashSet<string>(Component.BodyIds).SetEquals(bodies.Keys))
                    throw new InvalidOperationException("CAD body ownership changed. Review its assignment.");
                return bodies;
            }
        }

        private static IEnumerable<Group> Groups(FrameAssignment frame, VehicleProject project, bool frameOnly)
        {
            var components = project?.Components ?? Enumerable.Empty<ComponentDefinition>();
            ComponentDefinition linkedFrame = null;
            if (frame != null)
            {
                var frames = components.Where(c => c.Template == "calibrated_frame");
                linkedFrame = frames.FirstOrDefault(c => c.Id == frame.Id) ??
                    frames.FirstOrDefault(c => c.Configuration == frame.Configuration);
                yield return new Group(linkedFrame, frame);
            }
            foreach (var component in components)
                if (component != linkedFrame && (!frameOnly || component.Template == "calibrated_frame" || component.WeldedToFrame))
                    yield return new Group(component);
        }

        internal static async Task<IReadOnlyList<MaterialAuditRow>> ReadAsync(ISldWorks app, ModelDoc2 model,
            FrameAssignment frame, VehicleProject project, bool frameOnly, CancellationToken token)
        {
            var frameSelection = new FrameSelection(app, model);
            var groupSelection = new FrameSelection(app, model, true);
            frameSelection.ValidateDocument();
            var document = frameSelection.Document;
            var configuration = frameSelection.Configuration;
            var stamp = model.GetUpdateStamp();
            var reader = new SolidWorksMaterials(app);
            var results = new List<MaterialAuditRow>();
            foreach (var group in Groups(frame, project, frameOnly).ToArray())
            {
                token.ThrowIfCancellationRequested();
                frameSelection.ValidateDocument();
                if (model.GetUpdateStamp() != stamp || frameSelection.Configuration != configuration)
                    throw new InvalidOperationException("CAD changed while checking materials. Refresh the material status.");

                MaterialAuditRow Row() => new MaterialAuditRow
                {
                    GroupId = group.Id,
                    GroupName = group.Name,
                    IsRequiredForFrame = group.IsFrame || group.IsWelded,
                    MaterialOptional = group.MaterialOptional,
                    MaterialUse = group.MaterialUse,
                    Document = document,
                    AssemblyConfiguration = configuration,
                    AssignmentConfiguration = group.Configuration,
                    ProjectId = project?.Identity?.Id
                };

                Dictionary<string,Tuple<Component2,Body2>> bodies = null;
                try { bodies = group.ReadBodies(group.IsFrame ? frameSelection : groupSelection); }
                catch (Exception error) when (IsReadError(error))
                {
                    var row = Row();
                    row.Issue = error.Message;
                    results.Add(row);
                }
                if (bodies != null)
                {
                    foreach (var entry in bodies)
                    {
                        token.ThrowIfCancellationRequested();
                        var row = Row();
                        var pair = entry.Value;
                        try
                        {
                            row.IsSurface = pair.Item2.GetType() == (int)swBodyType_e.swSheetBody;
                            row.TargetKey = FrameSelection.MaterialBodyKey(pair.Item1, pair.Item2);
                            row.Material = reader.Read(pair.Item1, pair.Item2, entry.Key);
                            if (pair.Item1.GetModelDoc2() is ModelDoc2 part)
                                row.OwningPartSaved = !part.GetSaveFlag() && !string.IsNullOrWhiteSpace(part.GetPathName());
                            DescribeMaterial(group, row);
                        }
                        catch (Exception error) when (IsReadError(error))
                        {
                            row.Issue = error.Message;
                        }
                        results.Add(row);
                    }
                }
                // Yield only when the caller has supplied a native UI dispatcher.
                var context = SynchronizationContext.Current;
                if (context != null && context.GetType() != typeof(SynchronizationContext)) await Task.Yield();
            }
            token.ThrowIfCancellationRequested();
            frameSelection.ValidateDocument();
            if (model.GetUpdateStamp() != stamp || frameSelection.Configuration != configuration)
                throw new InvalidOperationException("CAD changed while checking materials. Refresh the material status.");
            return results;
        }

        internal static Tuple<Component2,Body2> ResolveBodyTarget(ISldWorks app, ModelDoc2 model, FrameAssignment frame,
            VehicleProject project, MaterialAuditRow row)
            => ResolveTargets(app, model, frame, project, new[] { row }).Single();

        internal static List<Tuple<Component2,Body2>> ResolveTargets(ISldWorks app, ModelDoc2 model, FrameAssignment frame,
            VehicleProject project, IEnumerable<MaterialAuditRow> rows)
        {
            var selection = new FrameSelection(app, model, true);
            selection.ValidateDocument();
            var document = selection.Document;
            var configuration = selection.Configuration;
            var groups = Groups(frame, project, false).ToArray();
            var result = new List<Tuple<Component2,Body2>>();
            foreach (var selected in rows.GroupBy(row => row.GroupId))
            {
                var group = groups.SingleOrDefault(item => item.Id == selected.Key);
                if (group == null || selected.Any(row => string.IsNullOrEmpty(row.BodyId) ||
                    !ComponentAssignments.SameDocument(row.Document, document) || row.AssemblyConfiguration != configuration ||
                    row.ProjectId != project?.Identity?.Id))
                    throw new InvalidOperationException("The selected material rows are stale. Refresh the material status.");

                var bodies = group.ReadBodies(selection);
                foreach (var row in selected)
                {
                    if (!bodies.TryGetValue(row.BodyId, out var pair) || FrameSelection.MaterialBodyKey(pair.Item1, pair.Item2) != row.TargetKey)
                        throw new InvalidOperationException(row.GroupName + ": the selected CAD body changed. Refresh the material status.");
                    var kind = pair.Item2.GetType();
                    var expectedKind = row.IsSurface ? swBodyType_e.swSheetBody : swBodyType_e.swSolidBody;
                    if (kind != (int)expectedKind)
                        throw new InvalidOperationException(row.GroupName + ": the selected body type changed. Refresh the material status.");
                    result.Add(pair);
                }
            }
            return result;
        }

        internal static string[] ReadPreparationIssues(string frameGeometryDirectory, VehicleProject capturedProject,
            bool includeFrame, bool includeWelds)
        {
            var issues = new List<string>();
            if (includeFrame) ReadExportIssues("Frame", frameGeometryDirectory, null, issues);
            if (includeWelds && capturedProject?.Components != null)
                foreach (var panel in capturedProject.Components.Where(c => c.WeldedToFrame).OrderBy(c => c.Name))
                    ReadExportIssues(panel.Name, panel.GeometryDirectory, panel, issues);
            return issues.ToArray();
        }

        private static void ReadExportIssues(string group, string directory, ComponentDefinition panel, List<string> issues)
        {
            try
            {
                if (string.IsNullOrWhiteSpace(directory))
                    throw new InvalidDataException("Capture the current CAD geometry and materials.");
                var geometry = JsonFile.Read<GeometryPackage>(Path.Combine(directory, "geometry.json"));
                var meshes = geometry?.Meshes;
                if (meshes == null || meshes.Count == 0)
                    throw new InvalidDataException("The captured geometry has no CAD bodies.");
                if (panel != null && (meshes.Count != 1 || panel.BodyIds?.Count != 1 || meshes[0].Id != panel.BodyIds[0]))
                    issues.Add(group + ": assign one flat sheet or plate body per welded group and recapture it.");
                if (panel != null && NeedsSheetThickness(panel) && meshes.Any(mesh => mesh.BodyKind == "surface"))
                    issues.Add(group + ": " + SheetThicknessIssue);

                var path = Path.Combine(directory, "material-snapshot.json");
                if (panel == null && geometry.MaterialSource != "solidworks" && !File.Exists(path))
                    return;
                if (!File.Exists(path))
                    throw new InvalidDataException("The captured SolidWorks material snapshot is missing. Export the selected bodies again.");
                var snapshot = JsonFile.Read<MaterialSnapshot>(path);
                if (snapshot?.Format != "solidworks-body-materials" || snapshot.Version != 1 || snapshot.Units != "SI")
                    throw new InvalidDataException("Unsupported SolidWorks material snapshot.");
                var entries = (snapshot.Bodies ?? new List<BodyMaterial>()).Where(body => body != null).ToLookup(body => body.BodyId);
                if (entries.Any(entry => string.IsNullOrEmpty(entry.Key) || entry.Count() != 1) ||
                    meshes.Count != entries.Count || meshes.Any(mesh => !entries.Contains(mesh.Id)))
                    issues.Add(group + ": captured materials do not exactly cover the selected CAD bodies.");
                foreach (var body in entries.SelectMany(entry => entry).Where(body => !string.IsNullOrEmpty(body.Error)))
                    issues.Add(group + " / " + body.Component + " / " + body.Body + ": " + body.Error);
            }
            catch (Exception error) when (IsReadError(error))
            {
                issues.Add(group + ": " + error.Message);
            }
        }

        internal static MaterialAuditRow DescribeSnapshot(ComponentDefinition component, FrameAssignment frame,
            BodyMaterial material, bool surface)
        {
            var group = new Group(component, component == null ? frame : null);
            var row = new MaterialAuditRow { GroupId = group.Id, GroupName = group.Name, Material = material,
                MaterialUse = group.MaterialUse, MaterialOptional = group.MaterialOptional, IsSurface = surface };
            DescribeMaterial(group, row);
            return row;
        }

        private static void DescribeMaterial(Group group, MaterialAuditRow row)
        {
            row.NeedsThickness = row.IsSurface && NeedsAuditThickness(group);
            if (row.IsSurface && group.Component?.IsFixedDrivelineHousing == true &&
                group.Component.SurfaceMassMode == "ignore" &&
                (string.IsNullOrEmpty(group.Component.MassPolicy) || group.Component.MassPolicy == "cad"))
            {
                row.MaterialOptional = true;
                row.MaterialUse = "Surface mass excluded";
            }
            if (group.Component?.MassPolicy=="cad" && CoiloverMassMaterial.IsCoilover(group.Component.MvpRole) &&
                (!row.IsSurface || group.Component.SurfaceMassMode!="ignore"))
            {
                var saved=group.Component.CoiloverMassMaterials?.FirstOrDefault(e=>e.BodyId==row.BodyId);
                row.ProjectMassMaterial=CoiloverMassMaterial.Label(saved?.Material);
                if (row.ProjectMassMaterial!=null)row.MaterialOptional=true;
            }
            if (row.ProjectMassMaterial==null)
            {
                var fallback=group.Component?.UnassignedBodyMaterial(row.Material,row.IsSurface);
                row.ProjectMassMaterial=BodyMaterialFallback.Label(fallback?.Material);
                if (row.ProjectMassMaterial!=null)row.MaterialOptional=true;
            }
            if (row.IsSurface && row.ProjectMassMaterial==null &&
                group.Component?.UseSheetMaterialFallback(row.Material)==true)
            {
                row.ProjectMassMaterial=ComponentDefinition.Steel4130SheetMaterialLabel;
                row.MaterialOptional=true;
            }
            row.Issue = row.ProjectMassMaterial==null ? row.Material.Error : null;
            if (row.NeedsThickness)
            {
                var issue = group.IsWelded ? SheetThicknessIssue : ComponentSheetThicknessIssue;
                row.Issue = row.Issue == null ? issue : row.Issue + System.Environment.NewLine + issue;
            }
        }

        private static bool NeedsAuditThickness(Group group)
        {
            var component = group.Component;
            if (component == null) return false;
            if (group.IsWelded) return NeedsSheetThickness(component);
            return (string.IsNullOrEmpty(component.MassPolicy) || component.MassPolicy == "cad") &&
                component.SurfaceMassMode != "ignore" && InvalidThickness(component.Thickness);
        }

        private static bool NeedsSheetThickness(ComponentDefinition panel)
            => panel.SurfaceMassMode == "ignore" || InvalidThickness(panel.Thickness);

        private static bool InvalidThickness(double value)
            => value <= 0 || double.IsNaN(value) || double.IsInfinity(value);

        private static bool IsReadError(Exception error)
            => error is InvalidOperationException || error is COMException || error is IOException || error is InvalidDataException ||
                error is UnauthorizedAccessException || error is SerializationException || error is ArgumentException ||
                error is FormatException || error is NotSupportedException;
    }
}
