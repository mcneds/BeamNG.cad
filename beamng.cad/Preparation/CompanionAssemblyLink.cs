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
        }
        private static string LinkPath(string project)=>project+".companion.json";
        public static AssociationAssembly.Receipt Read(string path)
        {
            var value=ReadIdentity(path);
            if(!File.Exists(value.Assembly)||!File.Exists(value.Project)||!File.Exists(value.SourceProject))
                throw new FileNotFoundException("A linked source project or companion file is missing. Restore it or choose the correct companion receipt.");
            return value;
        }
        internal static AssociationAssembly.Receipt ReadIdentity(string path)
        {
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
        public static string Find(VehicleProject project)
        {
            var link=LinkPath(project.FilePath);
            if(File.Exists(link))
            {
                var value=JsonFile.Read<Link>(link);
                if(value==null||value.Format!="beamng-companion-link"||string.IsNullOrWhiteSpace(value.Receipt))throw new InvalidDataException("Invalid companion link.");
                return value.Receipt;
            }
            var adjacent=Path.Combine(Path.GetDirectoryName(project.FilePath),"working-assembly.json");
            if(File.Exists(adjacent))
            {
                var value=Read(adjacent);
                if(ComponentAssignments.SameDocument(value.Project,project.FilePath))return adjacent;
            }
            return null;
        }
        internal static bool IsWorkingCopy(VehicleProject project)
        {
            var path=Find(project);
            return path!=null&&!ComponentAssignments.SameDocument(project.FilePath,ReadIdentity(path).SourceProject);
        }
        public static void Register(string receiptPath)
        {
            receiptPath=Path.GetFullPath(receiptPath);var receipt=Read(receiptPath);
            WriteLinks(receiptPath,receipt);
        }
        private static void WriteLinks(string receiptPath,AssociationAssembly.Receipt receipt)
        {
            var link=new Link {Receipt=receiptPath};
            JsonFile.Write(LinkPath(receipt.SourceProject),link);JsonFile.Write(LinkPath(receipt.Project),link);
        }
        internal static void Promote(string receiptPath,AssociationAssembly.Receipt receipt)
        {
            receiptPath=Path.GetFullPath(receiptPath);
            // Links point to the still-valid previous receipt until the final
            // atomic replacement succeeds. A link write failure cannot advance it.
            WriteLinks(receiptPath,receipt);
            JsonFile.Write(receiptPath,receipt);
        }
        public static void Attach(VehicleProject project,string receiptPath)
        {
            var receipt=Read(receiptPath);
            if(!ComponentAssignments.SameDocument(receipt.SourceProject,project.FilePath)&&!ComponentAssignments.SameDocument(receipt.Project,project.FilePath))
                throw new InvalidOperationException("That companion belongs to another project.");
            Register(receiptPath);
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
            if(receipt==null)return "No companion linked. Create one, or use Update companion assembly to select an existing copy.";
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
