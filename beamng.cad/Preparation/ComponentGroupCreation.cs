using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    public sealed class ComponentGroupRole
    {
        public string Id { get; internal set; }
        public string Label { get; internal set; }
        public bool AssignsRoleOnCreation { get; internal set; }
    }

    public sealed class ComponentGroupReceipt
    {
        public int Version => 1;
        public string Operation => "component.createGroup";
        public string ProjectId { get; internal set; }
        public string InputProjectSha256 { get; internal set; }
        public string SavedProjectSha256 { get; internal set; }
        public string CatalogSha256 { get; internal set; }
        public string ComponentId { get; internal set; }
        public string Name { get; internal set; }
        public string RequestedRoleId { get; internal set; }
        public string AssignedRoleId { get; internal set; }
        public string Representation { get; internal set; }
    }

    public sealed class ComponentGroupCreation
    {
        private readonly string path, pin;
        private readonly CancellationToken cancellation;
        private readonly MvpRole[] roles;
        public string CatalogSha256 { get; }
        public IReadOnlyList<ComponentGroupRole> Roles { get; }

        public static ComponentGroupCreation Begin(string projectPath, string expectedProjectSha256, CancellationToken token)
            => new ComponentGroupCreation(projectPath, expectedProjectSha256, token);

        private ComponentGroupCreation(string projectPath, string expectedProjectSha256, CancellationToken token)
        {
            path = Path.GetFullPath(projectPath);
            pin = expectedProjectSha256;
            cancellation = token;
            var project = ReadPinnedSource();
            var catalog = MvpCatalog.Load();
            CatalogSha256 = catalog.SourceSha256;
            roles = new[] {new MvpRole {Id="", Label="Unassigned role", Representation="auto"}}
                .Concat(catalog.AssignableRoles(project)).ToArray();
            Roles = Array.AsReadOnly(roles.Select(r => new ComponentGroupRole {
                Id=r.Id, Label=r.Label, AssignsRoleOnCreation=r.Repeatable
            }).ToArray());
        }

        private VehicleProject ReadPinnedSource()
        {
            cancellation.ThrowIfCancellationRequested();
            if (ModPackage.Hash(path) != pin)
                throw new InvalidOperationException("stale_project: reload the source project and review the new group.");
            var project = VehicleProject.Load(path);
            if (CompanionAssemblyLink.IsWorkingCopy(project))
                throw new InvalidOperationException("source_project: create the group in the linked source project.");
            return project;
        }

        public ComponentGroupReceipt Create(string requestedName, string roleId)
        {
            var role = roles.SingleOrDefault(r => r.Id == roleId) ??
                throw new ArgumentException("invalid_role: select a role offered for this project.", nameof(roleId));
            return VehicleProject.WithProjectLock(path, () => {
                var project = ReadPinnedSource();
                var created = ComponentAssignments.CreateNamedGroup(project, role, requestedName);
                cancellation.ThrowIfCancellationRequested();
                project.Save();
                return new ComponentGroupReceipt {
                    ProjectId=project.Identity.Id, InputProjectSha256=pin, SavedProjectSha256=ModPackage.Hash(path),
                    CatalogSha256=CatalogSha256, ComponentId=created.Id, Name=created.Name, RequestedRoleId=role.Id,
                    AssignedRoleId=created.MvpRole, Representation=created.Template
                };
            });
        }
    }
}
