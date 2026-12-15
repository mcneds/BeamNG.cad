using System;
using System.Collections.Generic;
using System.Collections.ObjectModel;
using System.IO;
using System.Linq;
using BeamNG.Cad.UI;

namespace BeamNG.Cad.Preparation
{
    public sealed class PreferenceReview
    {
        internal PreferenceReview() { }
        public int Version => 1;
        public string Operation => "settings.inspect";
        public string Path { get; internal set; }
        public string Sha256 { get; internal set; }
        public IReadOnlyDictionary<string,string> Values { get; internal set; }
        internal ExporterSettings Owner;
    }

    public sealed class PreferenceReceipt
    {
        internal PreferenceReceipt() { }
        public int Version => 1;
        public string Operation => "settings.apply";
        public string Path { get; internal set; }
        public string ReviewedSha256 { get; internal set; }
        public string PreviousSha256 { get; internal set; }
        public string SavedSha256 { get; internal set; }
        public bool BuildDirectoryChecked { get; internal set; }
        public string[] ChangedFields { get; internal set; }
        public IReadOnlyDictionary<string,string> Values { get; internal set; }
        public string[] CleanupPending { get; internal set; }
    }

    public static class WorkstationPreferences
    {
        private static readonly string[] Fields = {
            nameof(ExporterSettings.GameDirectory), nameof(ExporterSettings.ModsDirectory),
            nameof(ExporterSettings.PythonExecutable), nameof(ExporterSettings.CalibrationPythonExecutable),
            nameof(ExporterSettings.HarnessProfile), nameof(ExporterSettings.BlenderExecutable),
            nameof(ExporterSettings.CgalPythonExecutable), nameof(ExporterSettings.FrameSource),
            nameof(ExporterSettings.FrameOutput), nameof(ExporterSettings.SaveBuildReports)
        };

        private static void RequireVersion(int version)
        {
            if (version != 1) throw new ArgumentException("unsupported_version: use workstation settings version 1.");
        }

        private static bool Absolute(string path) => !string.IsNullOrWhiteSpace(path) &&
            System.IO.Path.IsPathRooted(path) && System.IO.Path.GetPathRoot(path).Length >= 3;

        public static PreferenceReview Inspect(string path, bool currentUser = false, int version = 1)
        {
            RequireVersion(version);
            if (currentUser ? path != null : !Absolute(path) || Directory.Exists(path) || !path.EndsWith(".xml",StringComparison.OrdinalIgnoreCase) ||
                path.EndsWith(".projects.xml",StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("invalid_store: supply an absolute settings XML filename or explicitly select the current user with a null path.");
            try
            {
                var settings = new ExporterSettings(currentUser ? null : System.IO.Path.GetFullPath(path));
                if (settings.LoadError != null) throw new InvalidDataException(settings.LoadError);
                return Review(settings);
            }
            catch (InvalidDataException error)
            {
                throw new InvalidDataException("invalid_settings: repair the preferences file before inspecting it.", error);
            }
        }

        internal static PreferenceReview Review(ExporterSettings settings)
        {
            return new PreferenceReview {
                Path = settings.PreferencePath, Sha256 = settings.PreferenceRevision, Owner = settings,
                Values = Snapshot(settings)
            };
        }

        internal static IReadOnlyDictionary<string,string> Snapshot(ExporterSettings settings) =>
            new ReadOnlyDictionary<string,string>(Fields.ToDictionary(key=>key,
                key=>(string)typeof(ExporterSettings).GetProperty(key).GetValue(settings) ?? ""));

        public static PreferenceReceipt Apply(PreferenceReview review, IReadOnlyDictionary<string,string> changes,
            bool checkBuildDirectory = false, int version = 1)
        {
            RequireVersion(version);
            if (review?.Owner == null || changes == null || review.Owner.PreferencePath != review.Path)
                throw new ArgumentException("missing_review: inspect the preferences to edit and supply changed fields.");
            if (review.Owner.LoadError != null)
                throw new InvalidDataException("invalid_settings: repair the preferences file before applying changes.");
            var edits = new Dictionary<string,string>(StringComparer.Ordinal);
            foreach (var item in changes)
            {
                if (!Fields.Contains(item.Key) || item.Value == null || edits.ContainsKey(item.Key))
                    throw new ArgumentException("invalid_field: supply one non-null string per supported preference.");
                var value = item.Value.Trim();
                if (value.Length != 0 && value.IndexOfAny(System.IO.Path.GetInvalidPathChars()) >= 0)
                    throw new ArgumentException("invalid_path: choose a path without invalid characters.", item.Key);
                if (item.Key == nameof(ExporterSettings.SaveBuildReports))
                {
                    if (value != "true" && value != "false")
                        throw new ArgumentException("invalid_flag: specify true or false for SaveBuildReports.");
                }
                else if (value.Length > 0 || item.Key == "GameDirectory" || item.Key == "ModsDirectory")
                {
                    string error = null;
                    if (!Absolute(value)) error="Choose an absolute path.";
                    else if (item.Key=="GameDirectory" && !File.Exists(System.IO.Path.Combine(value,"BeamNG.drive.exe")))
                        error="Choose the folder containing BeamNG.drive.exe.";
                    else if (item.Key=="ModsDirectory" && (!Directory.Exists(value) ||
                        !string.Equals(new DirectoryInfo(value).Name,"mods",StringComparison.OrdinalIgnoreCase)))
                        error="Choose an existing BeamNG user mods folder.";
                    else if (item.Key.EndsWith("Executable",StringComparison.Ordinal) && !File.Exists(value))
                        error="Choose an existing executable.";
                    else if ((item.Key=="FrameSource" || item.Key=="HarnessProfile") && !Directory.Exists(value))
                        error="Choose an existing directory.";
                    else if (item.Key=="FrameOutput" && File.Exists(value))
                        error="Choose a directory instead of a file.";
                    if (error != null) throw new ArgumentException("invalid_path: "+item.Key+". "+error,item.Key);
                    if (item.Key=="FrameOutput")
                    {
                        value=System.IO.Path.GetFullPath(value);
                        review.Owner.ValidateBuildDirectory(value);
                    }
                }
                edits.Add(item.Key,value);
            }
            if (checkBuildDirectory && (!edits.TryGetValue("FrameOutput",out var output) || string.IsNullOrEmpty(output)))
                throw new ArgumentException("missing_output: choose a build directory to check.");
            return review.Owner.ApplyPreferences(review,edits,checkBuildDirectory);
        }
    }
}
