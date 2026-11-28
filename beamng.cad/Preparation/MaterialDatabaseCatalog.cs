using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Text;
using System.Xml;
using System.Xml.Linq;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    // Each operation takes a fresh inventory of SolidWorks' registered paths.
    // Only the picker catalogue is cached across operations. Applying a choice
    // and capturing calibration evidence both read the current library bytes.
    internal sealed class MaterialDatabaseCatalog
    {
        private sealed class PickerLibrary
        {
            public long Length;
            public DateTime LastWriteUtc;
            public NativeMaterialChoice[] Choices;
            public int AmbiguousNames;
        }

        private static readonly Dictionary<string, PickerLibrary> pickerCache =
            new Dictionary<string, PickerLibrary>(StringComparer.OrdinalIgnoreCase);
        private readonly HashSet<string> paths = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        private readonly Dictionary<string, string> aliases = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
        private readonly List<string> unavailable = new List<string>();

        public IReadOnlyList<string> CatalogueWarnings { get; private set; } = Array.Empty<string>();

        internal MaterialDatabaseCatalog(IEnumerable<string> registeredPaths)
        {
            foreach (var path in registeredPaths)
            {
                if (string.IsNullOrWhiteSpace(path)) continue;
                if (!File.Exists(path))
                {
                    unavailable.Add("Library unavailable: " + path);
                    continue;
                }

                var fullPath = Path.GetFullPath(path);
                if (!paths.Add(fullPath)) continue;
                AddAlias(Path.GetFileName(fullPath), fullPath);
                AddAlias(Path.GetFileNameWithoutExtension(fullPath), fullPath);
            }
        }

        public static MaterialDatabaseCatalog Capture(ISldWorks app)
        {
            var registered = app.GetMaterialDatabases() as IEnumerable;
            return new MaterialDatabaseCatalog(registered?.OfType<string>() ?? Enumerable.Empty<string>());
        }

        private void AddAlias(string name, string fullPath)
        {
            if (!aliases.TryGetValue(name, out var previous)) aliases.Add(name, fullPath);
            else if (!StringComparer.OrdinalIgnoreCase.Equals(previous, fullPath)) aliases[name] = null;
        }

        public bool TryResolve(string database, out string canonicalPath)
        {
            canonicalPath = null;
            if (string.IsNullOrWhiteSpace(database)) return false;
            if (Path.IsPathRooted(database))
            {
                var fullPath = Path.GetFullPath(database);
                if (!paths.Contains(fullPath) && !File.Exists(fullPath)) return false;
                canonicalPath = fullPath;
                return true;
            }
            return aliases.TryGetValue(Path.GetFileName(database), out canonicalPath) && canonicalPath != null;
        }

        public string Resolve(string database)
        {
            if (TryResolve(database, out var path)) return path;
            throw new InvalidOperationException("Material database is unavailable or ambiguous: " + database);
        }

        public string RequireAssignable(NativeMaterialChoice choice)
        {
            var path = Resolve(choice.Database);
            var filename = Path.GetFileName(path);
            if (!aliases.TryGetValue(filename, out var registered) ||
                !StringComparer.OrdinalIgnoreCase.Equals(registered, path))
                throw new InvalidOperationException("The material library is not uniquely registered in SolidWorks: " + path);

            var library = ReadLibrary(path);
            var entry = library.FindAssignableEntry(choice.Name);
            if (!string.IsNullOrEmpty(choice.EntryHash) && Fingerprint(entry) != choice.EntryHash)
                throw new InvalidOperationException("The selected material changed on disk. Open the picker again to review it.");
            return path;
        }

        public IReadOnlyList<NativeMaterialChoice> GetChoices()
        {
            var choices = new List<NativeMaterialChoice>();
            var warnings = new List<string>(unavailable);
            foreach (var path in paths.OrderBy(p => p, StringComparer.OrdinalIgnoreCase))
            {
                var filename = Path.GetFileName(path);
                if (!aliases.TryGetValue(filename, out var registered) || registered == null)
                {
                    warnings.Add("Library name is ambiguous: " + path);
                    continue;
                }

                try
                {
                    var library = GetPickerLibrary(path);
                    choices.AddRange(library.Choices);
                    if (library.AmbiguousNames > 0)
                        warnings.Add(filename + " has " + library.AmbiguousNames + " ambiguous material names.");
                }
                catch (Exception e) when (e is IOException || e is UnauthorizedAccessException || e is XmlException)
                {
                    warnings.Add("Could not read " + filename + ": " + e.Message);
                }
            }
            CatalogueWarnings = warnings.AsReadOnly();
            return choices.OrderBy(c => c.Name, StringComparer.CurrentCultureIgnoreCase)
                .ThenBy(c => c.Database, StringComparer.OrdinalIgnoreCase).ToArray();
        }

        private static PickerLibrary GetPickerLibrary(string path)
        {
            var file = new FileInfo(path);
            var length = file.Length;
            var lastWrite = file.LastWriteTimeUtc;
            lock (pickerCache)
            {
                if (pickerCache.TryGetValue(path, out var cached) &&
                    cached.Length == length && cached.LastWriteUtc == lastWrite)
                    return cached;

                var library = ReadLibrary(path);
                var choices = new List<NativeMaterialChoice>();
                var ambiguous = 0;
                foreach (var entries in library.AssignableEntries)
                {
                    var entry = MaterialLibrary.UniqueEntryOrDefault(entries);
                    if (entry == null)
                    {
                        ambiguous++;
                        continue;
                    }
                    choices.Add(new NativeMaterialChoice
                    {
                        Database = path,
                        Name = (string)entry.Attribute("name"),
                        Category = string.Join(" / ", entry.Ancestors().Where(a => a.Name.LocalName == "classification")
                            .Reverse().Select(a => (string)a.Attribute("name")).Where(n => !string.IsNullOrWhiteSpace(n))),
                        EntryHash = Fingerprint(entry)
                    });
                }
                var result = new PickerLibrary { Length = length, LastWriteUtc = lastWrite,
                    Choices = choices.ToArray(), AmbiguousNames = ambiguous };
                pickerCache[path] = result;
                return result;
            }
        }

        internal static MaterialLibrary ReadLibrary(string path)
        {
            var bytes = File.ReadAllBytes(path);
            using (var stream = new MemoryStream(bytes))
            using (var reader = XmlReader.Create(stream, new XmlReaderSettings { DtdProcessing = DtdProcessing.Prohibit, XmlResolver = null }))
                return new MaterialLibrary(XDocument.Load(reader), Hash(bytes));
        }

        internal static string Fingerprint(XElement entry)
            => Hash(Encoding.UTF8.GetBytes(entry.ToString(SaveOptions.DisableFormatting)));

        private static string Hash(byte[] bytes)
        {
            using (var hash = SHA256.Create())
                return BitConverter.ToString(hash.ComputeHash(bytes)).Replace("-", "").ToLowerInvariant();
        }
    }

    internal sealed class MaterialLibrary
    {
        private readonly ILookup<string, XElement> entries;
        private ILookup<string, XElement> assignableEntries;
        public string DatabaseHash { get; }

        internal MaterialLibrary(XDocument document, string hash)
        {
            DatabaseHash = hash;
            entries = document.Descendants().Where(e => e.Name.LocalName == "material")
                .ToLookup(e => (string)e.Attribute("name"), StringComparer.Ordinal);
        }

        internal ILookup<string, XElement> AssignableEntries => assignableEntries ??
            (assignableEntries = entries.Where(group => !string.IsNullOrWhiteSpace(group.Key)).SelectMany(group => group)
                .ToLookup(e => (string)e.Attribute("name"), StringComparer.OrdinalIgnoreCase));

        public XElement FindEntry(string name)
            => UniqueEntry(entries[name], name);

        public XElement FindAssignableEntry(string name)
            => UniqueEntry(AssignableEntries[name], name);

        private static XElement UniqueEntry(IEnumerable<XElement> matches, string name)
            => UniqueEntryOrDefault(matches)
                ?? throw new InvalidDataException("Material entry is missing or ambiguous: " + name);

        internal static XElement UniqueEntryOrDefault(IEnumerable<XElement> matches)
        {
            using (var enumerator = matches.GetEnumerator())
            {
                if (!enumerator.MoveNext()) return null;
                var entry = enumerator.Current;
                return enumerator.MoveNext() ? null : entry;
            }
        }
    }
}
