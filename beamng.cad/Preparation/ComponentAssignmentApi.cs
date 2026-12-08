using System;
using System.Linq;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class AssignmentInspectionReceipt
    {
        public int Version => 1;
        public string Operation => "component.showAssignment";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public string ComponentId { get; internal set; }
        public string Role { get; internal set; }
        public string[] BodyIds { get; internal set; }
        public string[] SelectionNames { get; internal set; }
        public bool ZoomRequested { get; internal set; }
    }

    public static class ComponentAssignmentApi
    {
        public static AssignmentInspectionReceipt Show(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, string componentId, string role, bool zoom, CancellationToken token)
        {
            if (role != "physical" && role != "appearance")
                throw new ArgumentException("invalid_role: select physical or appearance.", nameof(role));
            var context = new PinnedCadProject(app, projectPath, expectedProjectSha256, document, configuration, token);
            var component = context.Project.Components.SingleOrDefault(c => c.Id == componentId);
            if (component == null)
                throw new InvalidOperationException("missing_component: reload the project and select a saved component.");
            var appearance = role == "appearance";
            FrameAssignment assignment;
            try { assignment = AssignmentInspection.Capture(component, appearance); }
            catch (InvalidOperationException e) { throw new InvalidOperationException("missing_assignment: " + e.Message, e); }
            try { AssignmentInspection.CheckDocument(component, appearance, document); }
            catch (InvalidOperationException e) { throw new InvalidOperationException("wrong_document: " + e.Message, e); }
            if (assignment.Configuration != configuration)
                throw new InvalidOperationException("wrong_configuration: activate " + assignment.Configuration + " to inspect " + component.Name + ".");
            var selection = context.Selection;
            var previous = new SelectionSnapshot(context.Model);
            try
            {
                string[] bodies;
                try { bodies = selection.BodyIds(assignment).OrderBy(id => id, StringComparer.Ordinal).ToArray(); }
                catch (InvalidOperationException e) { throw StaleAssignment(component, role, e.Message); }
                if (bodies.Length == 0 || (!appearance && component.BodyIds?.Count > 0 &&
                    !bodies.SequenceEqual(component.BodyIds.OrderBy(id => id, StringComparer.Ordinal))))
                    throw StaleAssignment(component, role, "The resolved body set has changed.");
                context.VerifyContext();
                context.VerifyPin();
                try { selection.Show(assignment); }
                catch (InvalidOperationException e) { throw StaleAssignment(component, role, e.Message); }
                context.VerifyContext();
                context.VerifyPin();
                if (zoom) context.Model.ViewZoomToSelection();
                context.Model.GraphicsRedraw2();
                return new AssignmentInspectionReceipt { ProjectId = context.Project.Identity.Id, InputProjectSha256 = expectedProjectSha256,
                    ComponentId = componentId, Role = role, Document = document, Configuration = configuration, BodyIds = bodies,
                    SelectionNames = assignment.Selections.Select(s => s.Name).ToArray(), ZoomRequested = zoom };
            }
            catch { previous.Dispose(); throw; }
        }

        private static InvalidOperationException StaleAssignment(ComponentDefinition component, string role, string detail)
            => new InvalidOperationException("stale_assignment: repair the " + role + " CAD assignment for " + component.Name + ". " + detail);
    }
}
