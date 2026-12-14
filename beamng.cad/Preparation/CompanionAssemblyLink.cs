using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using System.Text;

namespace BeamNG.Cad.Preparation
{
    internal static class CompanionAssemblyLink
    {
        [DataContract] private sealed class Link
        {
            [DataMember] public string Format="beamng-companion-link";
            [DataMember] public string Receipt;
            [DataMember(EmitDefaultValue=false)] public string SourceProject;
        }
        internal static string LinkPath(string project)=>project+".companion.json";
        internal static byte[] LinkBytes(string receiptPath, string sourceProject)
        {
            using var stream = new MemoryStream();
            new DataContractJsonSerializer(typeof(Link)).WriteObject(stream,
                new Link { Receipt=receiptPath, SourceProject=sourceProject });
            return stream.ToArray();
        }
        public static AssociationAssembly.Receipt Read(string path)
        {
            var value=ReadIdentity(path);
            RequireFile(value.Assembly, "Companion assembly");
            RequireFile(value.Project, "Companion project");
            RequireFile(value.SourceProject, "Source project");
            return value;
        }
        private static void RequireFile(string path, string role)
        {
            if (!File.Exists(path)) throw new FileNotFoundException(role + " is missing: " + (path ?? "(no path recorded)"), path);
        }

        internal static AssociationAssembly.Receipt ReadIdentity(string path)
        {
            RequireFile(path, "Companion link receipt");
            var value=JsonFile.Read<AssociationAssembly.Receipt>(path);
            if(value==null||value.Format!="beamng-association-assembly"||value.Version<1||value.Version>5||value.Status!="completed")
                throw new InvalidDataException("Choose a completed working-assembly.json receipt.");
            return value;
        }
        internal static AssociationAssembly.Receipt PreviousRevision(AssociationAssembly.Receipt current)
        {
            if(string.IsNullOrEmpty(current.PreviousAssembly))return null;
            var path=Path.Combine(Path.GetDirectoryName(current.Assembly),"previous-working-assembly.json");
            if(!File.Exists(path))return null;
            var previous=ReadIdentity(path);
            if(!ComponentAssignments.SameDocument(previous.Assembly,current.PreviousAssembly)||
                !ComponentAssignments.SameDocument(previous.SourceProject,current.SourceProject)||
                !ComponentAssignments.SameDocument(previous.SourceDocument,current.SourceDocument))
                throw new InvalidDataException("The previous receipt does not match this companion's revision history.");
            return previous;
        }
        internal static string SelectedReceipt(string projectPath)
        {
            var link=LinkPath(projectPath);
            if(File.Exists(link))
            {
                var value=JsonFile.Read<Link>(link);
                if(value==null||value.Format!="beamng-companion-link"||string.IsNullOrWhiteSpace(value.Receipt))throw new InvalidDataException("Invalid companion link.");
                return value.Receipt;
            }
            return null;
        }

        public static string Find(VehicleProject project)
        {
            var selected = SelectedReceipt(project.FilePath);
            if (selected != null) return selected;
            var adjacent=Path.Combine(Path.GetDirectoryName(project.FilePath),"working-assembly.json");
            if(File.Exists(adjacent))
            {
                var value=ReadIdentity(adjacent);
                if (ComponentAssignments.SameDocument(value.Project,project.FilePath))
                    return RootReceipt(adjacent, value);
            }
            return null;
        }
        internal static bool IsWorkingCopy(VehicleProject project)
        {
            var path=Find(project);
            return path!=null&&!ComponentAssignments.SameDocument(project.FilePath,ReadIdentity(path).SourceProject);
        }
        internal static bool TrySourceBodyRemoval(VehicleProject project, ComponentDefinition component, out string path, out AssociationAssembly.Receipt receipt,
            out AssociationAssembly.Receipt recoveringFrom)
        {
            path = CompanionAssemblyLink.Find(project);
            receipt = path == null ? null : CompanionAssemblyLink.ReadIdentity(path);
            recoveringFrom = null;
            if (receipt == null || ComponentAssignments.SameDocument(project.FilePath, receipt.SourceProject)) return false;
            if (!ComponentAssignments.SameDocument(project.FilePath, receipt.Project))
            {
                if (!ComponentAssignments.SameDocument(project.SourceDocument, receipt.PreviousAssembly))
                    throw new InvalidOperationException("Use Open companion to switch to the current working copy.");
                recoveringFrom = receipt;
                var previousPath = Path.Combine(Path.GetDirectoryName(receipt.Assembly), "previous-working-assembly.json");
                receipt = CompanionAssemblyLink.Read(previousPath);
                if (!ComponentAssignments.SameDocument(project.FilePath, receipt.Project))
                    throw new InvalidOperationException("The previous working copy is linked to a different project.");
            }
            var group = receipt.Groups.SingleOrDefault(g => g.Id == component.Id);
            if (AssociationAssembly.KeepsReplacement(group)) return false;
            return receipt.SourceComponents?.Any(c => c.Id == component.Id) ?? (group != null);
        }

        public static void Register(string receiptPath)
        {
            receiptPath=Path.GetFullPath(receiptPath);var receipt=Read(receiptPath);
            WithLinkLocks(receipt.SourceProject, receipt.Project, () => { WriteLinks(receiptPath,receipt); return true; });
        }
        // Link writers may already hold project locks. Acquire only the two sidecar
        // locks here, always after project locks and in the same order across processes.
        internal static T WithLinkLocks<T>(string source, string working, Func<T> action)
        {
            var paths = new[] { LinkPath(Path.GetFullPath(source)), LinkPath(Path.GetFullPath(working)) };
            Array.Sort(paths, StringComparer.OrdinalIgnoreCase);
            return VehicleProject.WithProjectLock(paths[0], () => VehicleProject.WithProjectLock(paths[1], action));
        }
        private static void WriteLinks(string receiptPath,AssociationAssembly.Receipt receipt)
        {
            var link=new Link {Receipt=receiptPath, SourceProject=receipt.SourceProject};
            JsonFile.Write(LinkPath(receipt.Project),link);
            JsonFile.Write(LinkPath(receipt.SourceProject),link);
        }
        internal static void RegisterRevision(string receiptPath, AssociationAssembly.Receipt receipt)
        {
            WithLinkLocks(receipt.SourceProject, receipt.Project, () => { WriteRevision(receiptPath,receipt); return true; });
        }
        private static void WriteRevision(string receiptPath, AssociationAssembly.Receipt receipt)
        {
            // Every revision in this working folder uses the same root receipt. Its
            // source may since have selected a different working folder.
            var link = new Link {Receipt=Path.GetFullPath(receiptPath), SourceProject=receipt.SourceProject};
            JsonFile.Write(LinkPath(receipt.Project), link);
            if (!File.Exists(LinkPath(receipt.SourceProject))) JsonFile.Write(LinkPath(receipt.SourceProject), link);
        }

        internal static void Promote(string receiptPath,AssociationAssembly.Receipt receipt)
        {
            receiptPath=Path.GetFullPath(receiptPath);
            // Links point to the still-valid previous receipt until the final
            // atomic replacement succeeds. A link write failure cannot advance it.
            WithLinkLocks(receipt.SourceProject, receipt.Project, () => {
                WriteRevision(receiptPath,receipt);
                JsonFile.Write(receiptPath,receipt);
                return true;
            });
        }
        // Each update saves a snapshot beside its revised assembly. Only the receipt in
        // the original working folder advances when another update is completed.
        internal static string RootReceipt(string path, AssociationAssembly.Receipt receipt)
        {
            var revision = receipt;
            var folder = Path.GetDirectoryName(Path.GetFullPath(revision.Assembly));
            var seen = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            while (!string.IsNullOrEmpty(revision.PreviousAssembly))
            {
                if (!seen.Add(Path.GetFullPath(revision.Assembly))) throw new InvalidDataException("Cyclic companion revision history.");
                var previous = PreviousRevision(revision);
                if (previous == null)
                {
                    // Older member splits wrote only a local snapshot. Their producer always
                    // placed the split directly inside the root, even if its predecessor was elsewhere.
                    var snapshot = ReadIdentity(Path.Combine(folder, "working-assembly.json"));
                    if (!ComponentAssignments.SameDocument(snapshot.Assembly, revision.Assembly) ||
                        !ComponentAssignments.SameDocument(snapshot.SourceProject, revision.SourceProject))
                        throw new InvalidDataException("The saved revision snapshot does not match this companion.");
                    folder = Path.GetDirectoryName(folder);
                    break;
                }
                revision = previous;
                folder = Path.GetDirectoryName(Path.GetFullPath(revision.Assembly));
            }
            var root = Path.Combine(folder, "working-assembly.json");
            if (!ComponentAssignments.SameDocument(root, path))
            {
                var current = ReadIdentity(root);
                if (!ComponentAssignments.SameDocument(current.SourceProject, receipt.SourceProject) ||
                    !ComponentAssignments.SameDocument(current.SourceDocument, receipt.SourceDocument))
                    throw new InvalidDataException("This revision and its original working folder identify different sources.");
            }
            return root;
        }

        internal static bool ConfirmCreation(VehicleProject project, string activeDocument, Func<string,bool> confirm)
        {
            CheckProjectAssembly(project.FilePath, activeDocument);
            RequireFile(activeDocument, "Active CAD assembly");
            var path = Find(project);
            if (path == null) return true;
            if (File.Exists(path))
            {
                var receipt = ReadIdentity(path);
                if (ComponentAssignments.SameDocument(project.FilePath, receipt.SourceProject)) return confirm(receipt.Assembly);
            }
            else
            {
                var saved = JsonFile.Read<Link>(LinkPath(project.FilePath));
                // Legacy sidecars omit the role. Their companion assemblies live inside this working folder.
                var workingFolder = Path.GetDirectoryName(Path.GetFullPath(path)).TrimEnd(Path.DirectorySeparatorChar) + Path.DirectorySeparatorChar;
                bool source = string.IsNullOrEmpty(saved.SourceProject)
                    ? !Path.GetFullPath(activeDocument).StartsWith(workingFolder, StringComparison.OrdinalIgnoreCase)
                    : ComponentAssignments.SameDocument(saved.SourceProject, project.FilePath);
                if (source) return confirm("Missing companion receipt: " + path + "\n\nSource assembly: " + activeDocument + "\nSource project: " + project.FilePath);
            }
            throw new InvalidOperationException("Open the source project to create another companion.");
        }

        internal static AssociationAssembly.Receipt ReviewAttachment(VehicleProject project, string receiptPath)
        {
            var receipt=Read(receiptPath);
            if(!ComponentAssignments.SameDocument(receipt.SourceProject,project.FilePath)&&!ComponentAssignments.SameDocument(receipt.Project,project.FilePath))
                throw new InvalidOperationException("unrelated_link: choose the original working folder for the selected project.");
            var root = RootReceipt(receiptPath, receipt);
            if (!ComponentAssignments.SameDocument(root, receiptPath))
                throw new InvalidDataException("This is a revision snapshot. Select the current companion receipt: " + root);
            RequireFile(receipt.SourceDocument, "Source assembly");
            CheckProjectAssembly(receipt.SourceProject, receipt.SourceDocument);
            CheckProjectAssembly(receipt.Project, receipt.Assembly);
            return receipt;
        }

        internal static VehicleProject CheckProjectAssembly(string projectPath, string assemblyPath)
        {
            var project = VehicleProject.Load(projectPath);
            if (!ComponentAssignments.SameDocument(project.SourceDocument, assemblyPath))
                throw new InvalidDataException("The saved project " + projectPath + " belongs to " +
                    project.SourceDocument + ". The companion receipt identifies " + assemblyPath + ".");
            return project;
        }

        internal static string Serialized(object value,Type type)
        {
            using(var stream=new MemoryStream())
            {
                new DataContractJsonSerializer(type).WriteObject(stream,value);
                return Encoding.UTF8.GetString(stream.ToArray());
            }
        }
        private static readonly HashSet<string> artifacts=new HashSet<string> {"GeometryDirectory","AppearanceDirectory","AppearancePackageState","AppearancePackageError"};
        internal static IEnumerable<FieldInfo> Fields=>typeof(ComponentDefinition).GetFields().Where(f=>f.IsDefined(typeof(DataMemberAttribute),false)&&!artifacts.Contains(f.Name)).OrderBy(f=>f.Name);
        internal static string State(ComponentDefinition c)=>c==null?"null":string.Join("\n",Fields.Select(f=>f.Name+":"+(f.Name=="AppearanceCoilover"?CoiloverState(c.AppearanceCoilover):Serialized(f.GetValue(c),f.FieldType))));
        private static string CoiloverState(CoiloverAppearance value)=>value==null?"null":value.HousingMount+"|"+CoiloverProcedure.SettingsKey(value.Procedure)+"|"+string.Join("|",(value.Pieces??new List<CoiloverMeshAssignment>()).Select(p=>p.Kind+"|"+p.SourceDocument+"|"+p.Configuration+"|"+Serialized(p.Selections,typeof(List<SelectionReference>))+"|"+Serialized(p.BodyIds,typeof(List<string>))));
        internal static (ComponentDefinition[] Added,ComponentDefinition[] Removed,ComponentDefinition[] Changed,
            bool Layout,bool Driveline,bool Order) SourceChanges(AssociationAssembly.Receipt receipt,VehicleProject source)
        {
            var baseline=receipt.SourceComponents??new List<ComponentDefinition>();
            var before=baseline.ToDictionary(c=>c.Id);
            var now=source.Components.ToDictionary(c=>c.Id);
            return (source.Components.Where(c=>!before.ContainsKey(c.Id)).ToArray(),
                baseline.Where(c=>!now.ContainsKey(c.Id)).ToArray(),
                source.Components.Where(c=>before.TryGetValue(c.Id,out var prior)&&State(c)!=State(prior)).ToArray(),
                Serialized(source.MvpTemplates,typeof(List<MvpTemplateChoice>))!=Serialized(receipt.SourceTemplates,typeof(List<MvpTemplateChoice>)),
                Serialized(source.Driveline,typeof(Driveline))!=Serialized(receipt.SourceDriveline,typeof(Driveline)),
                !source.Components.Select(c=>c.Id).SequenceEqual(baseline.Select(c=>c.Id)));
        }
        internal static bool MissingCadAssignment(ComponentDefinition source,ComponentDefinition previous,
            ComponentDefinition companion,AssociationAssembly.Group group)=>source.Selections?.Count>0&&
            (group!=null||previous?.Selections?.Count>0)&&!AssociationAssembly.KeepsReplacement(group)&&
            (!(companion?.Selections?.Count>0)||!(group?.Scopes?.TryGetValue("cad",out var bodies)==true&&bodies?.Length>0));
        public static string Status(VehicleProject current,string receiptPath)=>Describe(current,
            string.IsNullOrEmpty(receiptPath)?null:Read(receiptPath));
        internal static string Describe(VehicleProject current,AssociationAssembly.Receipt receipt)
        {
            if(receipt==null)return "No companion linked. Create one, or use Locate existing companion to choose a saved copy.";
            if(!ComponentAssignments.SameDocument(current.FilePath,receipt.SourceProject)&&!ComponentAssignments.SameDocument(current.FilePath,receipt.Project))
                return "This is an earlier companion revision. Open companion to continue editing the latest revision.";
            if(receipt.SourceComponents==null)return "Existing companion linked. First update will establish assignment tracking; matching groups are retained.";
            var source=ComponentAssignments.SameDocument(current.FilePath,receipt.SourceProject)?current:VehicleProject.Load(receipt.SourceProject);
            var companion=ComponentAssignments.SameDocument(current.FilePath,receipt.Project)?current:VehicleProject.Load(receipt.Project);
            var changes=SourceChanges(receipt,source);
            var added=changes.Added.Length;var removed=changes.Removed.Length;var changed=changes.Changed.Length;
            var layout=changes.Layout||changes.Driveline;
            var order=changes.Order;
            var additions=changes.Added.Select(c=>c.Name).ToArray();
            var replacements=AssociationAssembly.ReplacementIds(receipt).Count;
            var retained=replacements==0?"":" "+replacements+" reviewed replacement groups are owned by the companion and retained during source updates, including full geometry refresh.";
            var missing=source.Components.Where(c=>MissingCadAssignment(c,receipt.SourceComponents.SingleOrDefault(p=>p.Id==c.Id),
                companion.Components.SingleOrDefault(p=>p.Id==c.Id),receipt.Groups.SingleOrDefault(g=>g.Id==c.Id))).Select(c=>c.Name).ToArray();
            if(missing.Length>0)return "Companion assignments need repair: "+string.Join(", ",missing.Take(5))+
                (missing.Length>5?", ...":"")+". Use Update companion assembly to restore them."+retained;
            return (added+removed+changed>0||layout||order?"Companion updates pending: "+added+" added, "+removed+" removed, "+changed+" changed"+(layout?"; vehicle layout changed":"")+(order&&added+removed==0?"; order changed":"")+"."
                +(additions.Length>0?" Added: "+string.Join(", ",additions.Take(5))+(additions.Length>5?", ...":"")+".":"")
                +" Use Update companion assembly to apply saved changes.":"Saved assignments are synchronized. Use Refresh assigned geometry too for shape/material changes inside the same bodies.")+retained;
        }
    }
}
