using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using BeamNG.Cad.Diagnostics;
namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class PreparationFile
    {
        [DataMember] public string Format = "beamng-cad-preparation";
        [DataMember] public int Version = 1;
        [DataMember] public string SourceDocument;
        [DataMember] public List<FrameAssignment> Assignments = new List<FrameAssignment>();
        internal string Revision { get; private set; }
        public static string FileName(string assembly) => assembly + ".truemesh-prep.json";
        public static PreparationFile Load(string assembly) => Read(assembly, true);

        internal static PreparationFile Read(string assembly, bool migrate)
        {
            var path = FileName(assembly);
            if (!File.Exists(path)) return new PreparationFile { SourceDocument = assembly };
            PreparationFile file;
            using (var stream = File.OpenRead(path))
            {
                file = JsonFile.Read<PreparationFile>(path);
                if (file == null || file.Assignments == null || file.Assignments.Any(a => a == null || a.Hull == null))
                    throw new InvalidDataException("missing_frame: repair the saved frame definition and hull settings.");
                file.Revision = FramePipeline.ModPackage.Hash(stream);
            }
            if (file.Format != "beamng-cad-preparation" || file.Version != 1) throw new InvalidDataException("Unsupported preparation file.");
            if (!string.Equals(Path.GetFullPath(file.SourceDocument), Path.GetFullPath(assembly), StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException("Preparation file belongs to another assembly. Define the frame selection for this document.");
            // Only editable assignments migrate. Geometry snapshots and archived builds
            // retain their original mapping and provenance.
            if (file.Assignments.Any(a => a.Hull.Orientation != AxisMapping.Standard || a.Hull.CoordinateConvention != AxisMapping.Convention))
            {
                if (!migrate)
                    throw new InvalidDataException("stale_frame: open Frame to review and migrate the saved frame before using the saved selection.");
                File.Copy(path, path + ".coordinates-" + Guid.NewGuid().ToString("N") + ".bak");
                foreach (var assignment in file.Assignments)
                {
                    assignment.Hull.Orientation = AxisMapping.Standard;
                    assignment.Hull.CoordinateConvention = AxisMapping.Convention;
                }
                JsonFile.Write(path, file);
                file.Revision = FramePipeline.ModPackage.Hash(path);
            }
            return file;
        }
        public FrameAssignment Frame(string configuration) => Assignments.FirstOrDefault(a => a.Configuration == configuration && a.Role == "frame");
        public void Save(FrameAssignment frame)
        {
            Assignments.RemoveAll(a => a.Configuration == frame.Configuration && a.Role == frame.Role);
            Assignments.Add(frame); JsonFile.Write(FileName(SourceDocument), this);
            Revision = FramePipeline.ModPackage.Hash(FileName(SourceDocument));
        }
    }
    [DataContract] internal sealed class FrameAssignment
    {
        // Capture feedback only; saved body references remain the durable identity.
        public int SelectedItemCount;
        public string CaptureSummary(int bodyCount)=>SelectedItemCount+" selected items -> "+bodyCount+" unique bodies";
        [DataMember] public string Id = Guid.NewGuid().ToString("N");
        [DataMember] public string Role = "frame";
        [DataMember] public string Configuration;
        [DataMember] public List<SelectionReference> Selections = new List<SelectionReference>();
        [DataMember] public HullOptions Hull = new HullOptions();
    }
    [DataContract] internal sealed class SelectionReference
    {
        [DataMember] public string Kind;
        [DataMember] public string Reference;
        [DataMember] public string ComponentReference;
        [DataMember] public string Name;
    }
    [DataContract] internal sealed class HullOptions
    {
        internal const int MinimumGrid = 2, MaximumGrid = 100, MaximumDistance = 1000, MaximumProxy = 1000000;
        internal const decimal MinimumProxy = 0.001m;

        internal void ValidateForEditor()
        {
            Validate();
            if (new[] { Offset, Weld, SymmetryMergeDistance }.Any(v => v > MaximumDistance))
                throw new InvalidDataException("Use hull distances from 0 to 1000 metres.");
            if (new[] { ProxyDivisor, ProxyOffsetRatio }.Any(v => v < (double)MinimumProxy || v > MaximumProxy))
                throw new InvalidDataException("Use a proxy divisor and offset ratio from 0.001 to 1000000.");
        }
        [DataMember] public int Width = 3;
        [DataMember] public int Height = 5;
        [DataMember] public int Length = 7;
        [DataMember] public double Offset = 0.01;
        [DataMember] public double Weld = 0.15;
        [DataMember] public double ProxyDivisor = 7;
        [DataMember] public double ProxyOffsetRatio = 100;
        [DataMember] public bool Symmetry = false;
        [DataMember] public bool SymmetryBisectFlip = false;
        [DataMember] public double SymmetryMergeDistance = 0.0001;
        // Right-handed rotations only. All bodies use this same mapping, with no centering.
        [DataMember] public string Orientation = AxisMapping.Standard;
        [DataMember] public string CoordinateConvention = AxisMapping.Convention;
        // DataContract deserialization does not run field initializers. Preserve
        // the generator defaults when loading older saved assignments.
        [OnDeserializing]
        private void Defaults(StreamingContext context)
        {
            Width=3; Height=5; Length=7; Offset=0.01; Weld=0.15;
            ProxyDivisor=7; ProxyOffsetRatio=100; SymmetryMergeDistance=0.0001;
            Orientation="XYZ";
        }
        public void Validate()
        {
            if (new[] { Width, Height, Length }.Any(v => v < MinimumGrid || v > MaximumGrid))
                throw new InvalidDataException("Grid dimensions must be integers from 2 to 100.");
            if (Symmetry && Width % 2 == 0)
                throw new InvalidDataException("X symmetry needs an odd width grid (3, 5, 7, ...).");
            AxisMapping.Matrix(Orientation);
            if (new[] { Offset, Weld, SymmetryMergeDistance }.Any(v => double.IsNaN(v) || double.IsInfinity(v) || v < 0))
                throw new InvalidDataException("Hull distances must be finite and non-negative.");
            if (new[] { ProxyDivisor, ProxyOffsetRatio }.Any(v => double.IsNaN(v) || double.IsInfinity(v) || v <= 0))
                throw new InvalidDataException("Proxy divisor and offset ratio must be finite and positive.");
        }
    }
    [DataContract] internal sealed class SavedSheetDensity
    {
        internal const string FileName = "provisional-properties.json";
        [DataMember(Name="density_kg_m3")] public double Density;
        [DataMember(Name="provisional_surface_bodies")] public string[] BodyIds;
        public bool Contains(string id) => Array.IndexOf(BodyIds, id) >= 0;
        internal static SavedSheetDensity Read(string directory)
        {
            if (string.IsNullOrWhiteSpace(directory)) return null;
            var path = Path.Combine(directory, FileName);
            if (!File.Exists(path)) return null;
            var settings = JsonFile.Read<SavedSheetDensity>(path);
            if (settings.BodyIds == null || settings.BodyIds.Length == 0) return null;
            if (!(settings.Density > 0) || double.IsInfinity(settings.Density))
                throw new InvalidDataException("Invalid saved provisional sheet density: " + path);
            return settings;
        }
    }

    [DataContract] internal sealed class GeometryPackage
    {
        [DataMember] public string Format = "beamng-cad-frame-geometry";
        [DataMember] public int Version = 1;
        [DataMember] public string SourceDocument;
        [DataMember] public string Configuration;
        [DataMember] public string Units = "metres";
        [DataMember] public string CoordinateSystem = "assembly";
        [DataMember] public string MaterialSource = "solidworks";
        [DataMember] public FrameAssignment Assignment;
        [DataMember] public List<MeshRecord> Meshes = new List<MeshRecord>();
    }
    [DataContract] internal sealed class MeshRecord
    {
        [DataMember] public string Id;
        [DataMember] public string File;
        [DataMember] public string Component;
        [DataMember] public string Body;
        [DataMember] public string SourceDocument;
        [DataMember] public string Configuration;
        [DataMember] public string ComponentReference;
        [DataMember] public string BodyReference;
        [DataMember] public double? MassKg;
        [DataMember] public string MassSource;
        [DataMember(EmitDefaultValue=false)] public double[] NativeUnitDensityProperties,NativeCenterAssembly;
        [DataMember(EmitDefaultValue=false)] public double[][] NativeAxesAssembly;
        [DataMember(EmitDefaultValue=false)] public string TessellationSource;
        [DataMember(EmitDefaultValue=false)] public string BodyKind;
        [DataMember(EmitDefaultValue=false)] public double? SurfaceAreaM2;
        [DataMember(EmitDefaultValue=false)] public double? DensityKgM3;
        [DataMember(EmitDefaultValue=false)] public string ProjectSheetMaterial;
        [DataMember(EmitDefaultValue=false)] public string ProjectBodyMaterial;
        [DataMember(EmitDefaultValue=false)] public List<AppearanceRange> AppearanceGroups;
    }
    [DataContract] internal sealed class AppearanceRange
    {
        [DataMember] public uint StartTriangle;
        [DataMember] public uint TriangleCount;
        [DataMember] public VisualAppearance Appearance;
    }
    [DataContract] internal sealed class VisualAppearance
    {
        [DataMember] public double[] BaseColor;
        [DataMember] public double Roughness;
        [DataMember] public double Metallic;
        [DataMember] public string Source;
        [DataMember(EmitDefaultValue=false)] public string TextureFile;
        [DataMember(EmitDefaultValue=false)] public string Limitation;
    }
    internal static class JsonFile
    {
        public static T Read<T>(string path)
        { using (var stream = File.OpenRead(path)) return (T)new DataContractJsonSerializer(typeof(T)).ReadObject(stream); }
        public static void Write<T>(string path, T value)
            => SavedFile.Write(path, stream => new DataContractJsonSerializer(typeof(T)).WriteObject(stream, value));
    }

    internal static class SavedFile
    {
        public static void Write(string path, Action<Stream> serialize)
        {
            path = Path.GetFullPath(path);
            var directory = Path.GetDirectoryName(path);
            string temporary = null;
            var stage = DiagnosticStage.OpenTemporaryFile;
            try
            {
                Directory.CreateDirectory(directory);
                var candidate = Path.Combine(directory, Path.GetRandomFileName());
                using (var stream = new FileStream(candidate, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    temporary = candidate;
                    stage = DiagnosticStage.SerializeFile;
                    serialize(stream);
                }
                stage = DiagnosticStage.PublishFile;
                if (File.Exists(path)) File.Replace(temporary, path, path + ".bak");
                else File.Move(temporary, path);
            }
            catch (Exception failure)
            {
                // Only remove a file we created. Cleanup must not replace the save error.
                using var operation = DiagnosticLog.BeginIfRunning(DiagnosticOperationKind.SavedFileWrite, stage);
                try { if (temporary != null) File.Delete(temporary); }
                catch (Exception cleanup) when (cleanup is IOException || cleanup is UnauthorizedAccessException ||
                                                cleanup is System.Security.SecurityException)
                {
                    operation?.ReturnCode(DiagnosticStage.CleanupTemporaryFile, cleanup.HResult);
                }
                operation?.Fail(failure);
                throw;
            }
        }
    }
}
