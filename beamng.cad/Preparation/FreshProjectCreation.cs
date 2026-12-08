using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Threading;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    public sealed class FreshProjectReceipt
    {
        public int Version => 1;
        public string Operation => "project.createFresh";
        public string ProjectPath { get; internal set; }
        public string ProjectId { get; internal set; }
        public string VehicleNamespace { get; internal set; }
        public string Document { get; internal set; }
        public string DocumentSha256 { get; internal set; }
        public string CatalogSha256 { get; internal set; }
        public string SeedProjectSha256 { get; internal set; }
        public string SeedProfileSha256 { get; internal set; }
        public string ProjectSha256 { get; internal set; }
        public string ProfileSha256 { get; internal set; }
        public string AuthoringMode { get; internal set; }
        public string[] ComponentIds { get; internal set; }
        public string[] ComponentRoles { get; internal set; }
        public Dictionary<string,string> TemplateChoices { get; internal set; }
    }

    public sealed class FreshProjectCreation
    {
        public int Version => 1;
        public string Document { get; }
        public string DocumentSha256 { get; }
        public string CatalogSha256 { get; }
        public string SeedProject { get; }
        public string SeedProjectSha256 { get; }
        public string SeedProfileSha256 { get; }

        private FreshProjectCreation(string document,string seedProject)
        {
            if(string.IsNullOrWhiteSpace(document) || !File.Exists(document))
                throw new InvalidOperationException("missing_document: save the source assembly before creating a project.");
            Document=Path.GetFullPath(document);
            DocumentSha256=ModPackage.Hash(Document);
            CatalogSha256=MvpCatalog.Load().SourceSha256;
            if(seedProject==null) return;
            SeedProject=Path.GetFullPath(seedProject);
            if(!File.Exists(SeedProject))
                throw new InvalidOperationException("missing_seed: select a saved layout project.");
            SeedProjectSha256=ModPackage.Hash(SeedProject);
            var profile=SeedProject+".profile.json";
            SeedProfileSha256=File.Exists(profile)?ModPackage.Hash(profile):null;
        }

        public static FreshProjectCreation Review(string document,string seedProject=null)
            => new FreshProjectCreation(document,seedProject);

        private static FileStream OpenPinned(string path,string pin,string blocker)
        {
            if(!File.Exists(path)) throw new InvalidOperationException(blocker);
            var stream=File.OpenRead(path);
            try
            {
                if(ModPackage.Hash(path)!=pin) throw new InvalidOperationException(blocker);
                return stream;
            }
            catch { stream.Dispose();throw; }
        }

        public FreshProjectReceipt Create(string destination,string authoringMode,CancellationToken token,
            IDictionary<string,string> templateChoices=null)
        {
            token.ThrowIfCancellationRequested();
            using var document=OpenPinned(Document,DocumentSha256,"stale_document: review the saved assembly again.");
            var catalog=MvpCatalog.Load();
            if(catalog.SourceSha256!=CatalogSha256)
                throw new InvalidOperationException("stale_catalog: review the current template catalog.");
            using var seedLock=SeedProject==null?null:OpenPinned(SeedProject,SeedProjectSha256,"stale_project: review the saved layout again.");
            var profilePath=SeedProject==null?null:SeedProject+".profile.json";
            using var profileLock=SeedProfileSha256==null?null:OpenPinned(profilePath,SeedProfileSha256,"stale_profile: review the layout profile again.");
            if(SeedProfileSha256==null && File.Exists(profilePath))
                throw new InvalidOperationException("stale_profile: review the newly saved layout profile.");
            if(SeedProject==null && (authoringMode!="authored" && authoringMode!="legacy" || templateChoices?.Count>0)
                || SeedProject!=null && authoringMode!="layout")
                throw new InvalidOperationException("invalid_mode: select authored or legacy for a new assembly, or layout with a seed project.");
            var seed=SeedProject==null?null:VehicleProject.Load(SeedProject);
            if(seed!=null)
            {
                if(!string.Equals(Path.GetFullPath(seed.SourceDocument),Document,StringComparison.OrdinalIgnoreCase))
                    throw new InvalidOperationException("wrong_document: review a layout project bound to the requested assembly.");
                if(templateChoices!=null)
                {
                    foreach(var choice in templateChoices)
                    {
                        var set=catalog.SuspensionSets.SingleOrDefault(s=>s.Id==choice.Key);
                        if(set==null || !set.Options.Any(o=>o.Id==choice.Value))
                            throw new InvalidOperationException("invalid_layout: select a template option from the reviewed catalog.");
                    }
                    foreach(var set in catalog.SuspensionSets)
                    {
                        if(!templateChoices.TryGetValue(set.Id,out var option)) continue;
                        var existing=seed.MvpTemplates.SingleOrDefault(c=>c.Category==set.Id);
                        if(existing==null) seed.MvpTemplates.Add(new MvpTemplateChoice {Category=set.Id,Template=option});
                        else existing.Template=option;
                    }
                }
            }
            var path=Path.GetFullPath(destination);
            return VehicleProject.WithProjectLock(path,() => {
                token.ThrowIfCancellationRequested();
                var created=seed==null?VehicleProject.CreateFromDocument(Document,path,catalog,authoringMode,token):
                    seed.CreateFromLayout(path,catalog,true,profileLock==null?new ModProfile():ModProfile.Load(profilePath),token);
                return new FreshProjectReceipt {
                    ProjectPath=path, ProjectId=created.Identity.Id, VehicleNamespace=created.Identity.Namespace,
                    Document=Document, DocumentSha256=DocumentSha256, CatalogSha256=CatalogSha256,
                    SeedProjectSha256=SeedProjectSha256, SeedProfileSha256=SeedProfileSha256,
                    ProjectSha256=ModPackage.Hash(path), ProfileSha256=ModPackage.Hash(created.ProfilePath),
                    AuthoringMode=created.JointWorkspace.Mode, ComponentIds=created.Components.Select(c=>c.Id).ToArray(),
                    ComponentRoles=created.Components.Select(c=>c.MvpRole).ToArray(),
                    TemplateChoices=catalog.SuspensionSets.ToDictionary(s=>s.Id,s=>catalog.Selected(created,s).Id)
                };
            });
        }
    }
}
