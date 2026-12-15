using System;
using System.IO;
using System.Linq;
using System.Xml.Linq;
using System.Collections.Generic;
using BeamNG.Cad.Preparation;
namespace BeamNG.Cad.UI
{
    internal sealed class SelectedProjectUnavailableException : IOException
    {
        public string ProjectPath {get;}
        public SelectedProjectUnavailableException(string path,Exception error)
            :base("The saved project selected for this assembly could not be opened: "+path+". "+error.Message+" No other project was substituted.",error){ProjectPath=path;}
    }
    internal sealed class ExporterSettings
    {
        private readonly string m_Path;
        private readonly bool defaultStore;
        private readonly string local;
        private Dictionary<string,string> loaded;
        private sealed class Choice
        {
            public string Path;
            public string Id;
            public string Namespace;
        }
        private readonly Dictionary<string,Choice> changedProjects=new Dictionary<string,Choice>(StringComparer.OrdinalIgnoreCase);
        internal string SettingsPath => defaultStore ? null : m_Path;
        private string ProjectsPath=>m_Path+".projects.xml";
        public string GameDirectory { get; set; } = "";
        public string ModsDirectory { get; set; } = "";
        public string PythonExecutable { get; set; } = "";
        public string CalibrationPythonExecutable { get; set; } = "";
        public string HarnessProfile { get; set; } = "";
        public string LastCalibrationGeneration { get; set; } = "";
        public string BlenderExecutable { get; set; } = "";
        public string CgalPythonExecutable { get; set; } = "";
        public string FrameSource { get; set; } = "";
        public string FrameOutput { get; set; } = "";
        public string SaveBuildReports { get; set; } = "false";
        public string VerificationMode { get; set; } = "quick";
        public string LastBuildReceipt { get; set; } = "";
        public string LastProjectPath { get; set; } = "";
        public string LoadError { get; private set; }
        public ExporterSettings(string path) : this(path, Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData)) { }
        private ExporterSettings(string path, string local)
        {
            this.local = local;
            defaultStore = path == null;
            m_Path = path ?? Path.Combine(local, "beamng.cad", "settings.xml");
            var source = m_Path;
            if (path == null && !File.Exists(source)) source = Path.Combine(local, "TrueMeshExporter", "settings.xml");
            if (File.Exists(source)) try
            {
                using var input = File.OpenRead(source);
                if (source == m_Path) PreferenceRevision = FramePipeline.ModPackage.Hash(input);
                input.Position = 0;
                var root = XDocument.Load(input).Root;
                if (root == null || (root.Name != "TrueMeshExporterSettings" && root.Name != "BeamNGCadSettings")
                    || !new[] { "1", "2" }.Contains((string)root.Attribute("version")))
                    throw new InvalidDataException("Unsupported settings format.");
                foreach (var p in Values()) p.SetValue(this, (string)root.Element(p.Name) ?? (string)p.GetValue(this));
            }
            catch (Exception e) when (e is IOException || e is System.Xml.XmlException || e is UnauthorizedAccessException)
            { LoadError = "Could not load settings: " + e.Message; }
            if (path == null) PopulateDefaults();
            loaded=Values().ToDictionary(p=>p.Name,p=>(string)p.GetValue(this));
        }
        private static System.Reflection.PropertyInfo[] Values() => typeof(ExporterSettings).GetProperties()
            .Where(p => p.PropertyType == typeof(string) && p.Name != nameof(LoadError)).ToArray();
        public ExporterSettings Reload()=>new ExporterSettings(defaultStore ? null : m_Path, local);
        private static Dictionary<string,Choice> ReadProjects(XElement root)
        {
            if(root==null||root.Name!="BeamNGCadProjects"||(string)root.Attribute("version")!="1")throw new InvalidDataException("Unsupported saved project selection format.");
            var result=new Dictionary<string,Choice>(StringComparer.OrdinalIgnoreCase);
            foreach(var item in root.Element("SelectedProjects")?.Elements("Project")??Enumerable.Empty<XElement>())
            {
                var document=(string)item.Attribute("document");var path=(string)item.Attribute("path");
                if(string.IsNullOrWhiteSpace(document)||string.IsNullOrWhiteSpace(path))throw new InvalidDataException("Incomplete saved project selection.");
                result[Path.GetFullPath(document)]=new Choice {Path=path,Id=(string)item.Attribute("id"),Namespace=(string)item.Attribute("namespace")};
            }
            return result;
        }
        private Dictionary<string,Choice> ReadProjects()=>File.Exists(ProjectsPath)?ReadProjects(XDocument.Load(ProjectsPath).Root):new Dictionary<string,Choice>(StringComparer.OrdinalIgnoreCase);
        public void SelectProject(VehicleProject project)
        {
            // Only explicit project choices belong here. Saving a build from an
            // older modeless window must not replace the assembly's active choice.
            changedProjects[Path.GetFullPath(project.SourceDocument)]=new Choice {Path=project.FilePath,Id=project.Identity.Id,Namespace=project.Identity.Namespace};
            LastProjectPath=project.FilePath;
        }
        private Choice Remembered(string document)
        {
            if(changedProjects.TryGetValue(document,out var pending))return pending;
            ReadProjects().TryGetValue(document,out var saved);
            return saved;
        }
        internal SavedProjectOpening ResumeSaved(string document)
        {
            document=Path.GetFullPath(document);
            var choice=Remembered(document);
            if(choice!=null)return SavedProjectOpening.Open(choice.Path,choice.Id,requiredDocument:document,expectedNamespace:choice.Namespace);
            if(File.Exists(LastProjectPath))
            {
                var last=VehicleProject.Load(LastProjectPath);
                if(ComponentAssignments.SameDocument(last.SourceDocument,document))
                    return SavedProjectOpening.Open(last.FilePath,last.Identity.Id,requiredDocument:document,expectedNamespace:last.Identity.Namespace);
            }
            return SavedProjectOpening.Open(VehicleProject.PathFor(document),requiredDocument:document);
        }
        public VehicleProject ProjectForDocument(string document)
        {
            document=Path.GetFullPath(document);
            // Frame/mod windows can outlive a project switch in Components.
            var choice=Remembered(document);
            if(choice!=null)
            {
                var path=choice.Path;
                try
                {
                    var project=VehicleProject.Load(path);
                    if((choice.Id!=null && project.Identity.Id!=choice.Id) || (choice.Namespace!=null && project.Identity.Namespace!=choice.Namespace))throw new InvalidDataException("The selected project identity changed.");
                    if(!ComponentAssignments.SameDocument(project.SourceDocument,document))throw new InvalidDataException("It belongs to a different CAD document.");
                    return project;
                }
                catch(Exception e) when(e is IOException||e is InvalidDataException||e is UnauthorizedAccessException||e is System.Runtime.Serialization.SerializationException||e is ArgumentException)
                {throw new SelectedProjectUnavailableException(path,e);}
            }
            // Migrate the former global selection once for each document. The
            // default adjacent project remains available as an explicit choice.
            var selected=VehicleProject.ForDocument(document,LastProjectPath);
            SelectProject(selected);Save();return selected;
        }
        private string EffectiveModsDirectory(string configured)
        {
            if (!defaultStore || !string.IsNullOrEmpty(configured)) return configured;
            var mods = Path.Combine(local, "BeamNG", "BeamNG.drive", "current", "mods");
            return Directory.Exists(mods) ? mods : configured;
        }
        private void PopulateDefaults()
        {
            if (HarnessProfile.Length == 0) HarnessProfile = Path.Combine(local, "beamng.cad", "verification-profile");
            ModsDirectory = EffectiveModsDirectory(ModsDirectory);
            if (FrameOutput.Length == 0) FrameOutput = Path.Combine(local, "beamng.cad", "builds");
        }
        // A build choice only updates the two recent paths. Preserve unrelated
        // edits, including pending project choices in another modeless window.
        internal string SelectionModsDirectory(ExporterSettings latest) =>
            ModsDirectory == loaded[nameof(ModsDirectory)] ? latest.ModsDirectory : ModsDirectory;

        internal Action PlanBuildSelection(SavedFileBatch files, string receipt, string project, string reviewedMods)
        {
            using var pin = File.Exists(m_Path) ? File.OpenRead(m_Path) : null;
            var latest = Reload();
            if (LoadError != null || latest.LoadError != null)
                throw new InvalidDataException("invalid_settings: reopen and repair preferences before selecting a package.");
            if (SelectionModsDirectory(latest) != reviewedMods ||
                latest.LastBuildReceipt != loaded[nameof(LastBuildReceipt)] ||
                (project != null && latest.LastProjectPath != loaded[nameof(LastProjectPath)]))
                throw new InvalidDataException("stale_settings: reopen the manager to review the other window's selection.");
            var root = pin == null
                ? new XElement("BeamNGCadSettings", new XAttribute("version", "2"),
                    Values().Select(p => new XElement(p.Name, (string)p.GetValue(latest) ?? "")))
                : XDocument.Load(m_Path).Root;
            root.SetElementValue(nameof(LastBuildReceipt), receipt);
            if (project != null) root.SetElementValue(nameof(LastProjectPath), project);
            files.Plan(m_Path, pin == null ? null : SavedFileBatch.Pin(m_Path), SerializeSettings(root));
            // Adopt the exact snapshot that was committed, only after the entire batch
            // succeeds. Keep unrelated edits in this window pending for its own Save.
            latest.LastBuildReceipt = receipt;
            if (project != null) latest.LastProjectPath = project;
            return () => {
                RefreshPreferenceRevision();
                foreach (var property in Values())
                {
                    var key = property.Name;
                    var value = (string)property.GetValue(latest);
                    if (key == nameof(LastBuildReceipt) || (project != null && key == nameof(LastProjectPath)) ||
                        (string)property.GetValue(this) == loaded[key])
                        property.SetValue(this, value);
                    loaded[key] = value;
                }
            };
        }

        private static XElement ProjectChoices(Dictionary<string,Choice> projects) =>
            new XElement("BeamNGCadProjects",new XAttribute("version","1"),
                new XElement("SelectedProjects",projects.OrderBy(p=>p.Key,StringComparer.OrdinalIgnoreCase)
                    .Select(p=>new XElement("Project",new XAttribute("document",p.Key),new XAttribute("path",p.Value.Path),p.Value.Id==null?null:new XAttribute("id",p.Value.Id),p.Value.Namespace==null?null:new XAttribute("namespace",p.Value.Namespace)))));

        internal Action PlanCopySelection(SavedFileBatch files, VehicleProject source, VehicleProject copy)
        {
            var document = Path.GetFullPath(source.SourceDocument);
            var pin = SavedFileBatch.Pin(ProjectsPath);
            var choices = ReadProjects();
            if (changedProjects.ContainsKey(document) ||
                (choices.TryGetValue(document, out var selected)
                    ? !ComponentAssignments.SameDocument(selected.Path, source.FilePath) ||
                      (selected.Id != null && selected.Id != source.Identity.Id) ||
                      (selected.Namespace != null && selected.Namespace != source.Identity.Namespace)
                    : !ComponentAssignments.SameDocument(ResumeSaved(document).ProjectPath, source.FilePath)))
                throw new InvalidDataException("stale_selection: select the source project for this assembly before copying.");
            var accept = PlanBuildSelection(files, "", copy.FilePath, SelectionModsDirectory(Reload()));
            choices[document] = new Choice {Path=copy.FilePath, Id=copy.Identity.Id, Namespace=copy.Identity.Namespace};
            files.Plan(ProjectsPath, pin, SerializeSettings(ProjectChoices(choices)));
            return accept;
        }

        // Per-window validation runs after the mandatory readback, while the batch can
        // still restore every file. It may refuse the selection but cannot waive a check.
        internal Action<SavedProjectOpening> ValidatePublishedCopy { get; set; }

        internal void VerifyCopySelection(SavedProjectOpening copy, FramePipeline.PackageCopyReceipt result)
        {
            var current = Reload();
            var choice = current.Remembered(Path.GetFullPath(copy.SourceDocument));
            if (current.LoadError != null || current.LastProjectPath != copy.ProjectPath ||
                current.LastBuildReceipt != "" || choice?.Path != copy.ProjectPath ||
                choice.Id != copy.ProjectId || choice.Namespace != copy.VehicleNamespace)
                throw new InvalidDataException("stale_selection: reopen the project and review the latest assembly selection.");
            result.SettingsSha256 = SavedFileBatch.Pin(m_Path);
            result.ChoicesSha256 = SavedFileBatch.Pin(ProjectsPath);
            ValidatePublishedCopy?.Invoke(copy);
        }

        private static byte[] SerializeSettings(XElement root)
        {
            using var bytes = new MemoryStream();
            new XDocument(root).Save(bytes);
            return bytes.ToArray();
        }

        internal string PreferencePath => Path.GetFullPath(m_Path);
        internal string PreferenceRevision { get; private set; }

        private void RefreshPreferenceRevision()
        {
            // A concurrent lock after a successful save must not turn it into a reported failure.
            try { PreferenceRevision = SavedFileBatch.Pin(m_Path); }
            catch (Exception error) when (error is IOException || error is UnauthorizedAccessException)
            { PreferenceRevision = null; }
        }

        private static bool SameOrBelow(string path, string root)
        {
            string Normalize(string value) => value.TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar)
                + Path.DirectorySeparatorChar;
            return Normalize(path).StartsWith(Normalize(root), StringComparison.OrdinalIgnoreCase);
        }

        private static string ResolveExistingAncestors(string path)
        {
            var missing = new Stack<string>();
            var directory = new DirectoryInfo(path);
            while (!directory.Exists && directory.Parent is DirectoryInfo parent)
            {
                missing.Push(directory.Name.TrimEnd(' ', '.'));
                directory = parent;
            }
            var resolved = directory.Exists
                ? FramePipeline.PackageDeliveryInputs.ResolveDirectory(directory.FullName)
                : directory.FullName;
            foreach (var name in missing)
                resolved = Path.Combine(resolved, name);
            return resolved;
        }

        internal void ValidateBuildDirectory(string output)
        {
            var settings = PreferencePath;
            var projects = Path.GetFullPath(ProjectsPath);
            bool Conflicts(string candidate, string preferences, string selection) =>
                SameOrBelow(candidate, preferences) || SameOrBelow(candidate, preferences + ".bak") ||
                SameOrBelow(candidate, selection) || SameOrBelow(candidate, selection + ".bak");

            var conflicts = Conflicts(output, settings, projects);
            if (!conflicts)
            {
                // Project selections and both backups live beside the settings file.
                var parent = ResolveExistingAncestors(Path.GetDirectoryName(settings));
                conflicts = Conflicts(ResolveExistingAncestors(output),
                    Path.Combine(parent, Path.GetFileName(settings)), Path.Combine(parent, Path.GetFileName(projects)));
            }
            if (conflicts)
                throw new ArgumentException("invalid_path: choose a build folder outside the preferences and project selection files and their backups.", nameof(output));
        }

        private static void ValidateDirectories(string game, string mods, bool requireModsName)
        {
            if (string.IsNullOrWhiteSpace(mods)) return;
            mods = ResolveExistingAncestors(Path.GetFullPath(mods.Trim()));
            if (requireModsName && !string.Equals(new DirectoryInfo(mods).Name, "mods", StringComparison.OrdinalIgnoreCase))
                throw new ArgumentException("invalid_path: select a folder that resolves to a directory named mods.", nameof(ModsDirectory));
            if (string.IsNullOrWhiteSpace(game)) return;
            game = ResolveExistingAncestors(Path.GetFullPath(game.Trim()));
            if (SameOrBelow(mods, game))
                throw new ArgumentException("The mods folder must be outside the game installation.");
        }

        internal PreferenceReceipt ApplyPreferences(PreferenceReview review, Dictionary<string,string> edits, bool checkBuildDirectory)
        {
            InvalidDataException Conflict() => new InvalidDataException("stale_settings: reopen Settings and review changes from the other window.");
            var files = new SavedFileBatch(Conflict, "settings_recovery_required");
            ExporterSettings latest;
            string[] changed;
            string previous;
            using (var pin = File.Exists(m_Path) ? File.OpenRead(m_Path) : null)
            {
                try { latest = Reload(); }
                catch (InvalidDataException error)
                {
                    throw new InvalidDataException("invalid_settings: repair the preferences file before applying changes.", error);
                }
                if (latest.LoadError != null)
                    throw new InvalidDataException("invalid_settings: repair the preferences file before applying changes.");
                previous = latest.PreferenceRevision;
                if ((pin == null) != (previous == null) || (previous == null && review.Sha256 != null)) throw Conflict();
                var current = WorkstationPreferences.Snapshot(latest);
                if (edits.Keys.Any(name => current[name] != review.Values[name])) throw Conflict();
                changed = edits.Keys.Where(name => current[name] != edits[name]).OrderBy(name => name, StringComparer.Ordinal).ToArray();
                foreach (var name in changed) typeof(ExporterSettings).GetProperty(name).SetValue(latest, edits[name]);
                if (edits.ContainsKey(nameof(GameDirectory)) || edits.ContainsKey(nameof(ModsDirectory)))
                    ValidateDirectories(latest.GameDirectory, latest.ModsDirectory, requireModsName:true);
                if (changed.Length > 0)
                {
                    var root = pin == null
                        ? new XElement("BeamNGCadSettings", new XAttribute("version", "2"),
                            Values().Select(p => new XElement(p.Name, (string)p.GetValue(latest) ?? "")))
                        : XDocument.Load(pin).Root;
                    foreach (var name in changed) root.SetElementValue(name, edits[name]);
                    files.Plan(m_Path, previous, SerializeSettings(root));
                }
            }
            if (changed.Length > 0) Directory.CreateDirectory(Path.GetDirectoryName(PreferencePath));
            ExporterSettings saved = null;
            var retained = files.Commit(() => {
                using var pin = File.Exists(m_Path) ? File.OpenRead(m_Path) : null;
                saved = Reload();
                if (saved.LoadError != null || (changed.Length == 0 && previous != saved.PreferenceRevision)) throw Conflict();
                var readback = WorkstationPreferences.Snapshot(saved);
                if (edits.Any(edit => edit.Value.Length > 0 && readback[edit.Key] != edit.Value)) throw Conflict();
                if (edits.ContainsKey(nameof(GameDirectory)) || edits.ContainsKey(nameof(ModsDirectory)))
                    ValidateDirectories(saved.GameDirectory, saved.ModsDirectory, requireModsName:true);
                if (edits.TryGetValue(nameof(FrameOutput), out var output) && output.Length != 0)
                    ValidateBuildDirectory(saved.FrameOutput);
                if (checkBuildDirectory) FramePipeline.BuildStorage.EnsureDirectory(saved.FrameOutput);
            });
            foreach (var property in Values())
            {
                var name = property.Name;
                var value = (string)property.GetValue(saved);
                // Retain unrelated local edits, including pending choices in modeless windows.
                if (edits.ContainsKey(name) || (string)property.GetValue(this) == loaded[name])
                    property.SetValue(this, value);
                loaded[name] = value;
            }
            PreferenceRevision = saved.PreferenceRevision;
            return new PreferenceReceipt {
                Path = PreferencePath, ReviewedSha256 = review.Sha256, PreviousSha256 = previous,
                SavedSha256 = saved.PreferenceRevision, ChangedFields = changed, BuildDirectoryChecked = checkBuildDirectory,
                Values = WorkstationPreferences.Snapshot(saved), CleanupPending = retained
            };
        }

        public void Save()
        {
            // Modeless windows hold independent settings snapshots. Preserve fields
            // changed by another window when this instance did not edit them.
            var preferencesPin = changedProjects.Count == 0 ? null : SavedFileBatch.Pin(m_Path);
            var latest = File.Exists(m_Path) ? XDocument.Load(m_Path).Root : null;
            var properties = Values();
            var pathsEdited = GameDirectory != loaded[nameof(GameDirectory)] || ModsDirectory != loaded[nameof(ModsDirectory)];
            var merged = properties.ToDictionary(p => p.Name, p =>
            {
                var value = (string)p.GetValue(this);
                return loaded[p.Name] == value ? (string)latest?.Element(p.Name) ?? value : value;
            });
            // Refuse an unsafe pair before changing the open editor, settings or project choices.
            var game = merged[nameof(GameDirectory)];
            var mods = EffectiveModsDirectory(merged[nameof(ModsDirectory)]);
            if (pathsEdited) ValidateDirectories(game, mods, requireModsName:false);
            var root = new XElement("BeamNGCadSettings", new XAttribute("version", "2"),
                properties.Select(p => new XElement(p.Name, merged[p.Name] ?? "")));
            // Keep per-document choices separately so an already-running older
            // add-in cannot erase them when saving its legacy settings format.
            if(changedProjects.Count>0)
            {
                var projectsPin = SavedFileBatch.Pin(ProjectsPath);
                var projects=ReadProjects();
                foreach(var choice in changedProjects)projects[choice.Key]=choice.Value;
                var selection=ProjectChoices(projects);
                Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(m_Path)));
                var files = new SavedFileBatch(
                    () => new InvalidDataException("stale_settings: reopen the project and check the latest selection."),
                    "settings_recovery_required");
                files.Plan(ProjectsPath, projectsPin, SerializeSettings(selection));
                files.Plan(m_Path, preferencesPin, SerializeSettings(root));
                var retained = files.Commit(() => { });
                if (retained.Length > 0)
                    System.Diagnostics.Trace.TraceWarning("Settings saved. Check retained files " + string.Join(", ", retained));
            }
            else SavedFile.Write(m_Path, new XDocument(root).Save);
            foreach (var property in properties) property.SetValue(this, merged[property.Name]);
            LoadError = null;
            loaded=Values().ToDictionary(p=>p.Name,p=>(string)p.GetValue(this));
            changedProjects.Clear();
            RefreshPreferenceRevision();
        }
    }
}
