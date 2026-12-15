using System;
using System.IO;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class ViewportReceipt
    {
        internal ViewportReceipt() { }
        public int Version => 1;
        public string Operation => "package.captureViewport";
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string ProjectSha256 { get; internal set; }
        public string ProfilePath { get; internal set; }
        public string ProfileSha256 { get; internal set; }
        public double Scale { get; internal set; }
        public double[] Orientation { get; internal set; }
        public double[] Translation { get; internal set; }
        public string BitmapSha256 { get; internal set; }
        public string PreviewImage { get; internal set; }
        public string PreviewSha256 { get; internal set; }
        public int WidthPixels { get; internal set; }
        public int HeightPixels { get; internal set; }
        public string CleanupPending { get; internal set; }
    }

    public static class ViewportThumbnail
    {
        public static ViewportReceipt Capture(ISldWorks application, SavedProjectOpening review,
            string document, string configuration, int updateStamp, CancellationToken token, int version = 1,
            ModelDoc2 defaultsModel = null, string defaultsPath = null, string defaultsSha256 = null)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: use viewport capture version 1.");
            token.ThrowIfCancellationRequested();
            if (review == null)
            {
                if (defaultsModel == null || string.IsNullOrWhiteSpace(defaultsPath) ||
                    !string.Equals(Path.GetFullPath(defaultsPath), defaultsPath, StringComparison.OrdinalIgnoreCase) ||
                    !defaultsPath.EndsWith(".json", StringComparison.OrdinalIgnoreCase) ||
                    defaultsPath.EndsWith(".beamng-project.json", StringComparison.OrdinalIgnoreCase) ||
                    defaultsPath.EndsWith(".profile.json", StringComparison.OrdinalIgnoreCase))
                    throw new ArgumentException("missing_review: supply the active model and an absolute defaults profile JSON path.");
                // The defaults-only viewport smoke test can also own an external
                // STA connection. No project or persistent assembly references are read.
                if (Thread.CurrentThread.GetApartmentState() != ApartmentState.STA)
                    throw new InvalidOperationException("wrong_thread: capture on the STA with the active model connection.");
                if (application == null || !ReferenceEquals(application.ActiveDoc, defaultsModel) || defaultsModel.GetPathName() != document)
                    throw new InvalidOperationException("wrong_document: reactivate the reviewed model before capturing defaults.");
                if (string.IsNullOrWhiteSpace(configuration) || defaultsModel.ConfigurationManager.ActiveConfiguration.Name != configuration)
                    throw new InvalidOperationException("wrong_configuration: activate the reviewed model configuration.");
                void VerifyDefaults()
                {
                    token.ThrowIfCancellationRequested();
                    if (SavedFileBatch.Pin(defaultsPath) != defaultsSha256) throw PackageProfile.Stale();
                }
                VerifyDefaults();
                return Render(application, defaultsModel, null, defaultsPath, updateStamp, VerifyDefaults);
            }
            if (defaultsModel != null || defaultsPath != null || defaultsSha256 != null)
                throw new ArgumentException("ambiguous_review: select a saved project or application defaults.");
            if (string.IsNullOrWhiteSpace(document) || string.IsNullOrWhiteSpace(configuration))
                throw new ArgumentException("missing_review: open a saved project and supply its assembly and configuration.");
            var context = new PinnedCadProject(application, review.ProjectPath, review.ProjectSha256,
                document, configuration, token);
            if (context.Project.Identity.Id != review.ProjectId || context.Project.Identity.Namespace != review.VehicleNamespace)
                throw new InvalidDataException("wrong_project: select the project belonging to the assembly.");
            void Verify()
            {
                context.VerifyContext();
                context.VerifyPin();
                if (SavedFileBatch.Pin(review.ProfilePath) != review.ProfileSha256) throw PackageProfile.Stale();
            }
            Verify();
            return Render(application, context.Model, review, review.ProfilePath, updateStamp, Verify);
        }

        private static ViewportReceipt Render(ISldWorks app, ModelDoc2 model, SavedProjectOpening review,
            string profilePath, int stamp, Action verify)
        {
            if (!(model.ActiveView is ModelView view))
                throw new InvalidOperationException("missing_view: activate a model view before capturing a thumbnail.");
            var dirty = model.GetSaveFlag();
            var result = new ViewportReceipt {
                Document=model.GetPathName(), Configuration=model.ConfigurationManager.ActiveConfiguration.Name,
                UpdateStamp=stamp, ProjectId=review?.ProjectId, VehicleNamespace=review?.VehicleNamespace,
                ProjectSha256=review?.ProjectSha256, ProfilePath=profilePath, ProfileSha256=SavedFileBatch.Pin(profilePath),
                Scale=view.Scale2, Orientation=((MathTransform)view.Orientation3).ArrayData as double[],
                Translation=((MathVector)view.Translation3).ArrayData as double[]
            };
            void CheckView()
            {
                verify();
                if (model.GetUpdateStamp()!=stamp || !ReferenceEquals(app.ActiveDoc, model) ||
                    !ReferenceEquals(model.ActiveView, view) || model.GetSaveFlag()!=dirty ||
                    model.GetPathName()!=result.Document || model.ConfigurationManager.ActiveConfiguration.Name!=result.Configuration ||
                    view.Scale2!=result.Scale || result.Orientation==null || result.Translation==null ||
                    !result.Orientation.SequenceEqual((double[])((MathTransform)view.Orientation3).ArrayData) ||
                    !result.Translation.SequenceEqual((double[])((MathVector)view.Translation3).ArrayData))
                    throw new InvalidOperationException("stale_view: reactivate the reviewed model and restore the camera before capturing again.");
                if (SavedFileBatch.Pin(profilePath) != result.ProfileSha256) throw PackageProfile.Stale();
                // CAD property reads can dispatch messages, including a cancellation.
                verify();
            }
            CheckView();
            var temporary = Path.Combine(Path.GetTempPath(), "beamng-viewport-" + Guid.NewGuid().ToString("N") + ".bmp");
            try
            {
                model.GraphicsRedraw2();
                CheckView();
                if (!model.SaveBMP(temporary, 0, 0) || !File.Exists(temporary))
                    throw new IOException("capture_failed: make the SolidWorks view visible and try again.");
                CheckView();
                result.BitmapSha256 = ModPackage.Hash(temporary);
                var preview = review == null
                    ? PackagePreview.Render(null, profilePath, temporary, result.BitmapSha256, null)
                    : PackagePreview.Create(review, temporary, result.BitmapSha256);
                try
                {
                    using var image = File.OpenRead(preview.PreviewImage);
                    if (ModPackage.Hash(image) != preview.PreviewSha256)
                        throw new InvalidDataException("stale_preview: capture the current view again.");
                    CheckView();
                }
                catch (Exception error)
                {
                    PackagePreview.Discard(preview.PreviewImage, preview.PreviewSha256, error);
                    throw;
                }
                result.PreviewImage = preview.PreviewImage;
                result.PreviewSha256 = preview.PreviewSha256;
                result.WidthPixels = preview.WidthPixels;
                result.HeightPixels = preview.HeightPixels;
                return result;
            }
            finally
            {
                try { File.Delete(temporary); }
                catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
                {
                    if (result.PreviewImage == null)
                        throw new IOException("cleanup_required: remove the retained viewport bitmap " + temporary, error);
                    result.CleanupPending = temporary;
                }
            }
        }
    }
}
