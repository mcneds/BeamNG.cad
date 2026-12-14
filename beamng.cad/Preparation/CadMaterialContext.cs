using System;
using System.IO;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    internal sealed class CadMaterialContext
    {
        internal readonly ModelDoc2 Model;
        internal readonly FrameSelection Selection;
        internal readonly VehicleProject Project;
        internal readonly string Document, Configuration, ProjectSha256;
        internal readonly int Stamp;
        private readonly int thread;
        private readonly ISldWorks host;
        private readonly string framePath;
        internal readonly FrameAssignment Frame;
        internal readonly string FrameSha256;

        internal CadMaterialContext(ISldWorks app, string document, string configuration, int stamp,
            string projectPath, string projectId, string projectSha256, bool includeFrame, CancellationToken token)
        {
            PinnedCadProject.RequireOwningSta(app);
            token.ThrowIfCancellationRequested();
            thread = Thread.CurrentThread.ManagedThreadId;
            host = app;
            Document = document;
            Configuration = configuration;
            Stamp = stamp;
            if (string.IsNullOrWhiteSpace(document) || string.IsNullOrWhiteSpace(configuration))
                throw new ArgumentException("missing_context: specify the saved assembly and its active configuration.");
            Model = app.ActiveDoc as ModelDoc2 ??
                throw new InvalidOperationException("wrong_document: activate the saved assembly.");
            Selection = new FrameSelection(app, Model, true);
            if (projectPath != null)
            {
                var pinned = new PinnedCadProject(app, projectPath, projectSha256, document, configuration, token);
                Project = pinned.Project;
                ProjectSha256 = projectSha256;
                if (string.IsNullOrWhiteSpace(projectId) || projectId != Project.Identity.Id)
                    throw new InvalidOperationException("wrong_identity: open the project that owns the selected bodies.");
            }
            else if (!includeFrame || projectId != null || projectSha256 != null)
                throw new ArgumentException("missing_project: specify the saved project, ID and SHA-256.");
            Verify(token);
            if (includeFrame)
            {
                framePath = PreparationFile.FileName(Selection.Document);
                FrameSha256 = FrameHash();
                var saved = PreparationFile.Read(Selection.Document, false);
                var frames = saved.Assignments.Where(item => item.Configuration == configuration && item.Role == "frame").ToList();
                if (frames.Count > 1)
                    throw new InvalidOperationException("ambiguous_frame: review the duplicate saved frames in this configuration.");
                Frame = frames.SingleOrDefault();
                Verify(token);
            }
        }

        private string FrameHash() => File.Exists(framePath) ? ModPackage.Hash(framePath) : null;

        internal void VerifyHost(ISldWorks app, CancellationToken token)
        {
            PinnedCadProject.RequireOwningSta(app);
            if (!ReferenceEquals(app, host))
                throw new InvalidOperationException("wrong_host: use the SolidWorks session that produced the material audit.");
            Verify(token);
        }

        internal void Verify(CancellationToken token)
        {
            token.ThrowIfCancellationRequested();
            if (thread != Thread.CurrentThread.ManagedThreadId)
                throw new InvalidOperationException("wrong_thread: return to the owning SolidWorks STA.");
            Selection.ValidateDocument();
            if (!ComponentAssignments.SameDocument(Selection.Document, Document))
                throw new InvalidOperationException("wrong_document: activate the saved assembly and refresh materials.");
            if (Selection.Configuration != Configuration)
                throw new InvalidOperationException("wrong_configuration: activate " + Configuration + " and refresh materials.");
            if (Model.GetUpdateStamp() != Stamp)
                throw new InvalidOperationException("stale_document: CAD changed. Refresh the material targets.");
            VerifySavedOwners();
        }

        // The source part can be active while a bulk edit is in progress.
        // The saved inputs must still match the engineer's review.
        internal void VerifySavedOwners()
        {
            if (Project != null && (!File.Exists(Project.FilePath) || ModPackage.Hash(Project.FilePath) != ProjectSha256))
                throw new InvalidOperationException("stale_project: reload the project and refresh materials.");
            if (framePath != null && FrameHash() != FrameSha256)
                throw new InvalidOperationException("stale_frame: reload the frame and refresh materials.");
        }

        internal FrameAssignment RequireFrame(string id)
        {
            if (Frame == null || string.IsNullOrWhiteSpace(id) || id != Frame.Id)
                throw new InvalidOperationException("missing_frame: reload the saved frame for this configuration.");
            return Frame;
        }

        internal ComponentDefinition RequireComponent(string id)
        {
            var matches = Project.Components.Where(group => group.Id == id).Take(2).ToArray();
            if (string.IsNullOrWhiteSpace(id) || matches.Length != 1 || matches[0].Template == "calibrated_frame")
                throw new InvalidOperationException("missing_component: choose one saved component or use Frame for the calibrated frame.");
            var component = matches[0];
            AssignmentInspection.CheckDocument(component, false, Document);
            if (component.Configuration != Configuration)
                throw new InvalidOperationException("wrong_configuration: activate " + component.Configuration + " for " + component.Name + ".");
            return component;
        }

        internal static void RequireVersion(int version)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: supply request version 1.");
        }
    }
}
