using System;
using System.IO;
using System.Linq;
using System.Runtime.Serialization.Json;
using System.Threading;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    public sealed class FrameHullSettings
    {
        public FrameHullSettings() : this(new HullOptions()) { }
        internal FrameHullSettings(HullOptions value)
        {
            Width = value.Width;
            Height = value.Height;
            Length = value.Length;
            OffsetMetres = value.Offset;
            WeldMetres = value.Weld;
            ProxyDivisor = value.ProxyDivisor;
            ProxyOffsetRatio = value.ProxyOffsetRatio;
            Symmetry = value.Symmetry;
            SymmetryBisectFlip = value.SymmetryBisectFlip;
            SymmetryMergeDistanceMetres = value.SymmetryMergeDistance;
        }

        public int Width { get; set; }
        public int Height { get; set; }
        public int Length { get; set; }
        public double OffsetMetres { get; set; }
        public double WeldMetres { get; set; }
        public double ProxyDivisor { get; set; }
        public double ProxyOffsetRatio { get; set; }
        public bool Symmetry { get; set; }
        public bool SymmetryBisectFlip { get; set; }
        public double SymmetryMergeDistanceMetres { get; set; }
        public string Orientation => AxisMapping.Standard;
        public string CoordinateConvention => AxisMapping.Convention;
        internal HullOptions Options() => new HullOptions {
            Width = Width, Height = Height, Length = Length, Offset = OffsetMetres, Weld = WeldMetres,
            ProxyDivisor = ProxyDivisor, ProxyOffsetRatio = ProxyOffsetRatio,
            Symmetry = Symmetry, SymmetryBisectFlip = SymmetryBisectFlip,
            SymmetryMergeDistance = SymmetryMergeDistanceMetres
        };
    }

    public sealed class FrameDefinitionReceipt
    {
        public int Version => 1;
        public string Operation => "frame.editDefinition";
        public string Mode { get; internal set; }
        public string Document { get; internal set; }
        public string Configuration { get; internal set; }
        public int UpdateStamp { get; internal set; }
        public string FrameId { get; internal set; }
        public string InputSha256 { get; internal set; }
        public string SavedSha256 { get; internal set; }
        public FrameHullSettings Hull { get; internal set; }
        public string[] CapturedBodyIds { get; internal set; }
        public int PreviousReferenceCount { get; internal set; }
        public int SavedReferenceCount { get; internal set; }
        public bool Changed => InputSha256 != SavedSha256;
        public string[] CleanupPending { get; internal set; }
        internal PreparationFile Saved { get; set; }
    }

    public sealed class FrameDefinitionEdit
    {
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly FrameSelection selection;
        private readonly string document, configuration, file, revision, mode;
        private readonly int stamp;
        private readonly CancellationToken token;
        private readonly PreparationFile preparation;
        private readonly FrameAssignment existing, replacement;
        private readonly string[] bodies;
        private bool consumed;

        public string Summary { get; }
        public string FrameId => (replacement ?? existing).Id;
        public string[] CapturedBodyIds => (string[])bodies.Clone();
        public FrameHullSettings Hull => replacement == null ? null : new FrameHullSettings(replacement.Hull);

        public static FrameDefinitionEdit Begin(ISldWorks app, string document, string configuration,
            int updateStamp, string preparationSha256, string frameId, string mode, CancellationToken token,
            FrameHullSettings settings = null, int version = 1)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: use frame edit version 1.");
            if (mode != "capture" && mode != "remove" && mode != "hull")
                throw new ArgumentException("invalid_mode: choose capture, hull or remove.");
            if ((mode == "remove" && settings != null) || (mode == "hull" && settings == null))
                throw new ArgumentException("invalid_hull: supply settings for hull and omit them for removal.");
            return new FrameDefinitionEdit(app, document, configuration, updateStamp, preparationSha256,
                frameId, mode, token, settings);
        }

        private FrameDefinitionEdit(ISldWorks app, string document, string configuration, int stamp, string revision,
            string frameId, string mode, CancellationToken token, FrameHullSettings settings)
        {
            this.app = app;
            this.document = document;
            this.configuration = configuration;
            this.stamp = stamp;
            this.revision = revision;
            this.mode = mode;
            this.token = token;
            PinnedCadProject.RequireOwningSta(app);
            token.ThrowIfCancellationRequested();
            model = app.ActiveDoc as ModelDoc2 ?? throw new InvalidOperationException("wrong_document: open the saved assembly.");
            selection = new FrameSelection(app, model);
            selection.ValidateDocument();
            file = PreparationFile.FileName(selection.Document);
            Verify();
            preparation = PreparationFile.Read(selection.Document, false);
            if (preparation.Revision != revision) throw Stale();
            var matches = preparation.Assignments.Where(item => item.Role == "frame" && item.Configuration == configuration).ToArray();
            if (matches.Length > 1 || matches.Any(item => string.IsNullOrWhiteSpace(item.Id)))
                throw new InvalidDataException("ambiguous_frame: repair the saved frame identity before editing.");
            existing = matches.SingleOrDefault();
            if (existing?.Id != frameId || (existing == null && mode != "capture"))
                throw new InvalidOperationException("wrong_frame: reload the active configuration and its frame ID.");
            bodies = Array.Empty<string>();
            if (mode == "capture")
            {
                replacement = selection.Capture();
                if (existing != null) replacement.Id = existing.Id;
                var resolved = selection.SnapshotBodies(replacement);
                selection.RequireBodyOwners(resolved);
                bodies = resolved.Select(p => selection.BodyId(p.Item1, p.Item2)).OrderBy(id => id, StringComparer.Ordinal).ToArray();
                if (bodies.Length == 0) throw new InvalidOperationException("empty_frame: select solid frame geometry.");
                Summary = selection.Summary(replacement);
            }
            if (mode == "hull") replacement = existing;
            if (replacement != null)
            {
                replacement.Hull = settings?.Options() ?? existing?.Hull ?? new HullOptions();
                try { replacement.Hull.Validate(); }
                catch (InvalidDataException error)
                {
                    throw new InvalidDataException("invalid_hull: " + error.Message, error);
                }
            }
            Verify();
        }

        private static InvalidDataException Stale() => new InvalidDataException(
            "stale_frame: the saved definition changed. Reopen Frame and review it again.");

        private void Verify()
        {
            PinnedCadProject.RequireOwningSta(app);
            token.ThrowIfCancellationRequested();
            selection.ValidateDocument();
            if (!ComponentAssignments.SameDocument(document, selection.Document))
                throw new InvalidOperationException("wrong_document: activate the reviewed assembly.");
            if (string.IsNullOrWhiteSpace(configuration) || configuration != selection.Configuration)
                throw new InvalidOperationException("wrong_configuration: activate the reviewed frame configuration.");
            if (stamp != model.GetUpdateStamp())
                throw new InvalidOperationException("stale_document: review the changed assembly and begin again.");
            if (SavedFileBatch.Pin(file) != revision) throw Stale();
        }

        public FrameDefinitionReceipt Commit()
        {
            if (consumed) throw new InvalidOperationException("expired_edit: begin a new frame edit.");
            Verify();
            consumed = true;
            if (mode == "capture") selection.VerifyCurrentSelection(replacement, bodies);
            var receipt = new FrameDefinitionReceipt {
                Mode = mode, Document = document, Configuration = configuration, UpdateStamp = stamp,
                FrameId = FrameId, InputSha256 = revision, Hull = Hull, CapturedBodyIds = CapturedBodyIds,
                PreviousReferenceCount = existing?.Selections?.Count ?? 0,
                SavedReferenceCount = replacement?.Selections?.Count ?? 0
            };
            if (existing == null) preparation.Assignments.Add(replacement);
            else if (replacement == null) preparation.Assignments.Remove(existing);
            else preparation.Assignments[preparation.Assignments.IndexOf(existing)] = replacement;

            using var data = new MemoryStream();
            new DataContractJsonSerializer(typeof(PreparationFile)).WriteObject(data, preparation);
            var bytes = data.ToArray();
            data.Position = 0;
            receipt.SavedSha256 = ModPackage.Hash(data);
            return VehicleProject.WithProjectLock(file, () => {
                Verify();
                var files = new SavedFileBatch(Stale, "frame_recovery_required");
                files.Plan(file, revision, bytes);
                receipt.CleanupPending = files.Commit(() => {
                    receipt.Saved = PreparationFile.Read(document, false);
                    var frame = receipt.Saved.Frame(configuration);
                    if (receipt.Saved.Revision != receipt.SavedSha256 || frame?.Id != replacement?.Id)
                        throw new InvalidDataException("frame_save_failed: check the saved frame and retry the edit.");
                });
                return receipt;
            });
        }
    }
}
