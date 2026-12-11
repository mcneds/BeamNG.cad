using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Runtime.Serialization.Json;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class MvpRole
    {
        [DataMember(Name="id")] public string Id;
        [DataMember(Name="label")] public string Label {get;set;}
        [DataMember(Name="representation")] public string Representation;
        [DataMember(Name="generator")] public string Generator {get;set;}
        [DataMember(Name="required")] public bool Required {get;set;}
        [DataMember(Name="repeatable")] public bool Repeatable {get;set;}
        [DataMember(Name="hardpoints")] public List<string> Hardpoints {get;set;}
    }
    [DataContract] internal sealed class MvpTemplateChoice
    {
        [DataMember] public string Category;
        [DataMember] public string Template;
    }
    [DataContract] internal sealed class MvpTemplateOption
    {
        [DataMember(Name="id")] public string Id {get;set;}
        [DataMember(Name="label")] public string Label {get;set;}
        [DataMember(Name="roles")] public List<string> Roles {get;set;}
        [DataMember(Name="hardpoints")] public Dictionary<string,List<string>> Hardpoints {get;set;}
        [DataMember(Name="joint_requests")] public List<JointRequest> JointRequests {get;set;}
    }
    [DataContract] internal sealed class JointRequest
    {
        [DataMember(Name="id")] public string Id;
        [DataMember(Name="label")] public string Label {get;set;}
        [DataMember(Name="role")] public string Role;
        [DataMember(Name="marker")] public string Marker;
        public override string ToString()=>Label;
    }
    [DataContract] internal sealed class MvpTemplateSet
    {
        [DataMember(Name="id")] public string Id {get;set;}
        [DataMember(Name="label")] public string Label {get;set;}
        [DataMember(Name="default")] public string Default {get;set;}
        [DataMember(Name="options")] public List<MvpTemplateOption> Options {get;set;}
    }
    [DataContract] internal sealed class MvpCatalog
    {
        [DataMember(Name="mvp_roles")] public List<MvpRole> Roles {get;set;}
        [DataMember(Name="mvp_base_roles")] public List<string> BaseRoles {get;set;}
        [DataMember(Name="mvp_template_sets")] public List<MvpTemplateSet> TemplateSets {get;set;}
        internal IEnumerable<MvpTemplateSet> SuspensionSets => TemplateSets.Where(s => s.Id == "front_suspension" || s.Id == "rear_suspension");
        internal string SourceSha256 { get; private set; }
        public static MvpCatalog Load()
        {
            var path=Path.Combine(Path.GetDirectoryName(typeof(MvpCatalog).Assembly.Location),"FramePipeline","template_catalog.json");
            using(var stream=File.OpenRead(path))
            using(var sha=System.Security.Cryptography.SHA256.Create())
            {
                var hash=BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
                stream.Position=0;
                var catalog=(MvpCatalog)new DataContractJsonSerializer(typeof(MvpCatalog),new DataContractJsonSerializerSettings {UseSimpleDictionaryFormat=true}).ReadObject(stream);
                catalog.SourceSha256=hash;
                return catalog;
            }
        }
        public MvpTemplateOption Selected(VehicleProject project,MvpTemplateSet set)
        {
            if(project==null)throw new ArgumentNullException(nameof(project));
            if(set==null||!TemplateSets.Contains(set))throw new InvalidDataException("Unknown vehicle template category.");
            var choices=project.MvpTemplates??new List<MvpTemplateChoice>();
            var categories=new HashSet<string>();
            foreach(var choice in choices)
                if(choice==null||!categories.Add(choice.Category)||!TemplateSets.Any(s=>s.Id==choice.Category))
                    throw new InvalidDataException("Unknown or duplicate vehicle template category. Review the saved template choices.");
            var chosen=choices.SingleOrDefault(c=>c.Category==set.Id);
            var id=chosen==null?set.Default:chosen.Template;
            var selected=set.Options.SingleOrDefault(o=>o.Id==id);
            if(selected==null)throw new InvalidDataException("Unknown "+set.Label+" template: "+id);
            var known=new HashSet<string>(Roles.Select(role=>role.Id));
            var referenced=BaseRoles.Concat(selected.Roles)
                .Concat((IEnumerable<string>)selected.Hardpoints?.Keys??Enumerable.Empty<string>())
                .Concat((selected.JointRequests??new List<JointRequest>()).Select(request=>request.Role));
            var unknown=referenced.Where(role=>!known.Contains(role)).Distinct().ToList();
            if(unknown.Count!=0)
                throw new InvalidDataException("Unknown role in vehicle template "+id+": "+string.Join(", ",unknown));
            return selected;
        }
        public List<MvpRole> ActiveRoles(VehicleProject project)
        {
            var ids=new HashSet<string>(BaseRoles.Concat(TemplateSets.SelectMany(s=>Selected(project,s).Roles)));
            ids.UnionWith(project.Components.Where(c=>IsLegacyBrakeRole(c.MvpRole)).Select(c=>c.MvpRole));
            var hardpoints=TemplateSets.Select(s=>Selected(project,s)).Where(o=>o.Hardpoints!=null).SelectMany(o=>o.Hardpoints).ToDictionary(p=>p.Key,p=>p.Value);
            var graphShafts=project.Driveline?.Version>=Driveline.FixedAxisVersion;
            return Roles.Where(r=>(ids.Contains(r.Id)||project.Driveline!=null&&Driveline.IsDriveRole(r.Id))&&
                (!graphShafts||!Driveline.IsLegacyShaftRole(r.Id)||project.Components.Any(c=>c.MvpRole==r.Id))).Select(r=>new MvpRole {Id=r.Id,Label=r.Label,Representation=r.Representation,Generator=r.Generator,
                Required=r.Required&&!(project.Driveline!=null&&Driveline.IsDriveRole(r.Id)),Repeatable=r.Repeatable||project.Driveline!=null&&Driveline.IsDriveRole(r.Id),Hardpoints=project.Driveline!=null&&Driveline.IsDriveRole(r.Id)?new List<string>():hardpoints.TryGetValue(r.Id,out var points)?points:r.Hardpoints}).ToList();
        }
        private static bool IsLegacyBrakeRole(string role)=>
            role=="fl_brake"||role=="fr_brake"||role=="rl_brake"||role=="rr_brake";
        internal IEnumerable<MvpRole> AssignableRoles(VehicleProject project)=>ActiveRoles(project)
            .Where(r=>!Driveline.IsLegacyShaftRole(r.Id)&&!IsLegacyBrakeRole(r.Id));
        public List<JointRequest> JointRequests(VehicleProject project)
        {
            var result=TemplateSets.SelectMany(s=>Selected(project,s).JointRequests??new List<JointRequest>()).ToList();
            foreach(var c in project.Components.Where(c=>project.Driveline==null&&((c.MvpRole??"").EndsWith("_halfshaft")||c.MvpRole=="front_propshaft"||c.MvpRole=="cvt_output_shaft")))
            {
                foreach(var end in new[]{c.MvpRole.EndsWith("_halfshaft")?"inner_joint":"input_joint",c.MvpRole.EndsWith("_halfshaft")?"outer_joint":"output_joint"})
                {
                    var marker=c.MvpRole=="front_propshaft"?(end=="input_joint"?"rear_joint":"front_joint"):end;
                    result.Add(new JointRequest {Id=c.Id+"."+end,Role=c.MvpRole,Label=c.Name+" "+end.Replace('_',' '),Marker=marker});
                }
            }
            return result;
        }
        internal static JointRequest OppositeRequest(IReadOnlyList<JointRequest> requests,JointRequest request)
        {
            if(string.IsNullOrEmpty(request.Marker)||request.Role==null||request.Role.Length<4||request.Role[2]!='_')return null;
            var corner=request.Role.Substring(0,2);
            string opposite;
            switch(corner)
            {
                case "fl":opposite="fr";break;
                case "fr":opposite="fl";break;
                case "rl":opposite="rr";break;
                case "rr":opposite="rl";break;
                default:return null;
            }
            var role=opposite+request.Role.Substring(2);
            if(request.Role==corner+"_halfshaft"&&(request.Marker=="inner_joint"||request.Marker=="outer_joint"))
            {
                // Halfshaft requests are keyed by CAD component ID. Require an
                // unambiguous owner on each side for the same endpoint.
                var pair=requests.Where(r=>(r.Role==request.Role||r.Role==role)&&r.Marker==request.Marker).Take(3).ToArray();
                return pair.Length==2&&pair.Count(r=>r.Role==request.Role)==1?pair.Single(r=>r.Role==role):null;
            }
            if(!request.Id.StartsWith(corner.ToUpperInvariant()+".",StringComparison.Ordinal)||request.Id.Length<4)return null;
            var id=opposite.ToUpperInvariant()+request.Id.Substring(2);
            return requests.FirstOrDefault(r=>r.Id==id&&r.Role==role&&r.Marker==request.Marker);
        }
        public string Checklist(VehicleProject project)
        {
            var lines=new List<string> {string.Join(" | ",SuspensionSets.Select(s=>s.Label+": "+Selected(project,s).Label)),"Tags retain CAD ownership; they do not certify geometry, joints or vehicle behavior. Optional roles may be absent.","Use Refresh tagged CAD to export a reusable inventory and current mounting references.",""};
            var active=ActiveRoles(project);
            foreach(var role in active)
            {
                var assigned=project.Components.Where(c=>c.MvpRole==role.Id || (role.Id=="frame" && c.Template=="calibrated_frame")).ToList();
                var saved=assigned.Count(c=>ComponentAssignments.State(project,c,false)=="saved");
                var optionalAttachments=role.Id=="panel"||role.Id=="accessory";
                var state=assigned.Count==0?(role.Required?"MISSING":"OPTIONAL"):assigned.Count>1&&!role.Repeatable?"DUPLICATE":
                    saved==assigned.Count?"CAD SAVED":optionalAttachments&&saved>0?"SOME CAD SAVED":
                    optionalAttachments&&!role.Required?"OPTIONAL":"CAD NEEDED";
                lines.Add(state+" | "+role.Label+" | "+string.Join(", ",assigned.Select(c=>c.Name))+" | "+role.Generator);
                if(optionalAttachments)lines.Add("    Review frame attachments in Joints under Fasteners.");
                else if(role.Hardpoints.Count>0)lines.Add("    Required hardpoints: "+string.Join(", ",role.Hardpoints));
                if(project.Driveline==null && assigned.Count>1 && (role.Id=="front_propshaft" || role.Id=="cvt_output_shaft"))
                    lines.Add("    Review ordered shaft_chains in the template: one CAD group per section, joint centres, plunge and carrier supports. List order does not define the chain.");
            }
            if(project.Driveline!=null)lines.AddRange(project.Driveline.ReferenceIssues(project).Select(s=>"DRIVELINE: "+s));
            var driveOwners=new HashSet<string>(project.Driveline?.Endpoints.Select(e=>e.Component)??Enumerable.Empty<string>());
            if(project.Driveline!=null)driveOwners.UnionWith(project.Driveline.Shafts.Select(s=>s.Component));
            var untagged=project.Components.Where(c=>string.IsNullOrEmpty(c.MvpRole)&&c.Template!="calibrated_frame"&&!driveOwners.Contains(c.Id)).ToList();
            if(untagged.Count>0)lines.Add("UNTAGGED: "+string.Join(", ",untagged.Select(c=>c.Name)));
            foreach(var c in project.Components.Where(c=>!string.IsNullOrEmpty(c.MvpRole)&&!active.Any(r=>r.Id==c.MvpRole)))lines.Add("OUTSIDE CURRENT SETUP: "+c.Name+" ["+c.MvpRole+"] - selection retained");
            return string.Join(System.Environment.NewLine,lines);
        }
        public void AddMissingGroups(VehicleProject project)
        {
            ValidatedGroups.Create(this,project).Apply(project);
        }

        // Catalog options and saved choices remain editable records. Only a
        // completely checked selection may plan changes to the component list.
        private sealed class ValidatedGroups
        {
            private readonly string[][] required;
            private ValidatedGroups(string[][] required) { this.required=required; }
            internal static ValidatedGroups Create(MvpCatalog catalog,VehicleProject project)
            {
                var required=catalog.ActiveRoles(project).Where(role=>role.Required)
                    .Select(role=>new[] {role.Id,role.Label,role.Representation=="calibrated_frame"?"calibrated_frame":role.Representation=="panel"?"panel":"auto"}).ToArray();
                return new ValidatedGroups(required);
            }
            internal void Apply(VehicleProject project)
            {
                var additions=required.Where(role=>!project.Components.Any(component=>component.MvpRole==role[0]))
                    .Select(role=>new ComponentDefinition {MvpRole=role[0],Name=role[1],Template=role[2]}).ToList();
                project.Components.AddRange(additions);
            }
        }
    }
}
