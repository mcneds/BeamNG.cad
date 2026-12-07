using System;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.UI;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    /// <summary>Publish a pinned vehicle capture from the owning SolidWorks STA and its message loop.</summary>
    public static class SolidWorksCaptureApi
    {
        public static Task<string> PublishAsync(ISldWorks app, string projectPath, string assemblyPath,
            string configuration, string outputDirectory, CancellationToken cancellation, string settingsPath = null)
            => PublishAsync(app, projectPath, assemblyPath, configuration, outputDirectory, cancellation, settingsPath, null);

        public static async Task<string> PublishAsync(ISldWorks app, string projectPath, string assemblyPath,
            string configuration, string outputDirectory, CancellationToken cancellation, string settingsPath,
            IProgress<string> progress)
        {
            if (Thread.CurrentThread.GetApartmentState() != ApartmentState.STA)
                throw new InvalidOperationException("wrong_thread: dispatch native capture on the SolidWorks owning STA.");
            cancellation.ThrowIfCancellationRequested();
            var model = app?.ActiveDoc as ModelDoc2;
            if (model == null || !ComponentAssignments.SameDocument(model.GetPathName(), assemblyPath))
                throw new InvalidOperationException("wrong_document: activate the requested assembly.");
            var selection = new FrameSelection(app, model, true);
            selection.ValidateDocument();
            if (!String.Equals(selection.Configuration, configuration, StringComparison.Ordinal))
                throw new InvalidOperationException("wrong_configuration: activate the requested assembly configuration.");
            var project = VehicleProject.Load(projectPath);
            if (!ComponentAssignments.SameDocument(project.SourceDocument, assemblyPath))
                throw new InvalidOperationException("wrong_document: the selected project is bound to another assembly.");
            var previous = SynchronizationContext.Current;
            try
            {
                if (!(previous is WindowsFormsSynchronizationContext))
                    SynchronizationContext.SetSynchronizationContext(new WindowsFormsSynchronizationContext());
                using (var workflow = new ComponentWorkflow(app, model, new ExporterSettings(settingsPath), true, project) { CaptureProgress = progress })
                    return await workflow.CaptureFromAutomation(assemblyPath, configuration,
                        Path.GetFullPath(outputDirectory), cancellation);
            }
            finally { SynchronizationContext.SetSynchronizationContext(previous); }
        }
    }
}
