using System;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.UI;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    internal sealed class PinnedCadProject
    {
        internal readonly ModelDoc2 Model;
        internal readonly FrameSelection Selection;
        internal readonly VehicleProject Project;
        private readonly string document, configuration, projectPath, expectedProjectSha256;
        private readonly int owner, stamp;
        private readonly CancellationToken token;

        [DllImport("kernel32.dll")]
        private static extern uint GetCurrentThreadId();
        [DllImport("user32.dll")]
        private static extern uint GetWindowThreadProcessId(IntPtr window, out uint process);

        internal static void RequireOwningSta(ISldWorks app)
        {
            if (Thread.CurrentThread.GetApartmentState() != ApartmentState.STA)
                throw new InvalidOperationException("wrong_thread: run this operation on the owning SolidWorks STA.");
            if (app == null)
                throw new InvalidOperationException("wrong_document: open the saved assembly in SolidWorks.");
            if (GetWindowThreadProcessId(new IntPtr(((Frame)app.Frame()).GetHWndx64()), out _) != GetCurrentThreadId())
                throw new InvalidOperationException("wrong_thread: run this operation on the owning SolidWorks STA.");
        }

        internal PinnedCadProject(ISldWorks app, string projectPath, string expectedProjectSha256,
            string document, string configuration, CancellationToken token)
        {
            this.projectPath = projectPath;
            this.expectedProjectSha256 = expectedProjectSha256;
            this.document = document;
            this.configuration = configuration;
            this.token = token;
            RequireOwningSta(app);
            token.ThrowIfCancellationRequested();
            VerifyPin();
            Project = VehicleProject.Load(projectPath);
            Model = app?.ActiveDoc as ModelDoc2;
            if (Model == null || !ComponentAssignments.SameDocument(document, Model.GetPathName()) ||
                !ComponentAssignments.SameDocument(document, Project.SourceDocument))
                throw new InvalidOperationException("wrong_document: activate the saved assembly " + document + ".");
            Selection = new FrameSelection(app, Model, true);
            owner = Thread.CurrentThread.ManagedThreadId;
            stamp = Model.GetUpdateStamp();
            VerifyContext();
            VerifyPin();
        }

        internal async Task<T> CaptureComponentAsync<T>(string componentId, ExporterSettings settings, string prefix,
            IProgress<string> progress, Action<ComponentDefinition> applyDraft, Func<ComponentDefinition, string, Task<T>> generate)
        {
            var component = Project.Components.SingleOrDefault(item => item.Id == componentId);
            if (component == null)
                throw new InvalidOperationException("missing_component: reload the project and select a saved component.");
            applyDraft?.Invoke(component);
            if (component.Template == "calibrated_frame")
                throw new InvalidOperationException("calibrated_frame: use the frame workflow for its calibrated representation.");
            if (component.Configuration != configuration)
                throw new InvalidOperationException("wrong_configuration: activate " + component.Configuration + " for " + component.Name + ".");
            if (ComponentAssignments.State(Project, component, false) != "saved")
                throw new InvalidOperationException("missing_assignment: reassign the physical CAD bodies for " + component.Name + " in " + configuration + ".");

            var previous = SynchronizationContext.Current;
            var root = VehicleCadIntake.NewOutputPath(settings, prefix);
            var retained = false;
            try
            {
                if (!(previous is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                await VehicleCadIntake.ExportComponentGeometryAsync(Selection, component, Project, settings, token,
                    message => progress?.Report(message), prefix => Path.Combine(root, prefix + "-" + Guid.NewGuid().ToString("N")));
                VerifyContext();
                var receipt = await generate(component, root);
                return VehicleProject.WithProjectLock(Project.FilePath, () =>
                {
                    VerifyContext();
                    VerifyPin();
                    Project.Save();
                    retained = true;
                    return receipt;
                });
            }
            finally
            {
                SynchronizationContext.SetSynchronizationContext(previous);
                if (!retained && Directory.Exists(root)) Directory.Delete(root, true);
            }
        }

        internal void VerifyPin()
        {
            if (ModPackage.Hash(projectPath) != expectedProjectSha256)
                throw new InvalidOperationException("stale_project: reload the saved project and submit its current SHA-256.");
        }

        internal void VerifyContext()
        {
            token.ThrowIfCancellationRequested();
            if (Thread.CurrentThread.ManagedThreadId != owner)
                throw new InvalidOperationException("wrong_thread: dispatch the request to the original SolidWorks STA.");
            try { Selection.ValidateDocument(); }
            catch (InvalidOperationException e)
            { throw new InvalidOperationException("wrong_document: reactivate " + document + " and refresh again.", e); }
            if (Selection.Configuration != configuration)
                throw new InvalidOperationException("wrong_configuration: activate " + configuration + " and refresh again.");
            if (Model.GetUpdateStamp() != stamp)
                throw new InvalidOperationException("stale_document: the CAD model changed during refresh. Submit a fresh request.");
        }
    }
}
