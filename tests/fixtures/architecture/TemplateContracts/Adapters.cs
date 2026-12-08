// Only external project/native collaborators are replaced. Selection, catalog
// deserialization and group planning execute the linked production owner.
using System.Collections.Generic;

namespace BeamNG.Cad.FramePipeline { internal static class UnusedNamespace {} }

namespace BeamNG.Cad.Preparation
{
    internal sealed class VehicleProject
    {
        public List<MvpTemplateChoice> MvpTemplates=new List<MvpTemplateChoice>();
        public List<ComponentDefinition> Components=new List<ComponentDefinition>();
        public Driveline Driveline;
    }
    internal sealed class ComponentDefinition
    {
        public string Id,Name,MvpRole,Template;
    }
    internal static class ComponentAssignments
    {
        internal static string State(VehicleProject project,ComponentDefinition component,bool visual)=>"saved";
    }
    internal sealed class DriveOwner { public string Component; }
    internal sealed class Driveline
    {
        public const int FixedAxisVersion=3;
        public int Version;
        public List<DriveOwner> Endpoints=new List<DriveOwner>();
        public List<DriveOwner> Shafts=new List<DriveOwner>();
        internal static bool IsDriveRole(string role)=>false;
        internal static bool IsLegacyShaftRole(string role)=>false;
        internal IEnumerable<string> ReferenceIssues(VehicleProject project)=>new string[0];
    }
}
