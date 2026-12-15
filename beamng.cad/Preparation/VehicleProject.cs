using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.Serialization;
using System.Text.RegularExpressions;
using System.Threading;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.Preparation
{
    [DataContract] internal sealed class VehicleCalibrationSelection
    {
        [DataMember] public string Name;
        [DataMember] public string File;
        [DataMember] public string Sha256;

        internal static (string File,string Sha256) VersionOf(VehicleCalibrationSelection selection)=>
            (selection?.File,selection?.Sha256);
    }

    [DataContract] internal sealed class SeatCameraSettings
    {
        [DataMember] public string ComponentId;
        [DataMember] public double HeightM;
        internal static (string, double) State(SeatCameraSettings settings) =>
            (settings?.ComponentId, settings?.HeightM ?? 0);
    }

    [DataContract] internal sealed class ProjectIdentity
    {
        [DataMember(Name="id")] public string Id;
        [DataMember(Name="namespace")] public string Namespace;
        public static ProjectIdentity Create(string name)
        {
            var id=Guid.NewGuid().ToString("N");
            var slug=Regex.Replace((name??"vehicle").ToLowerInvariant(),"[^a-z0-9]+","_").Trim('_');
            if(slug.Length==0 || !char.IsLetter(slug[0]))slug="vehicle_"+slug;
            if(slug.Length>32)slug=slug.Substring(0,32).TrimEnd('_');
            return new ProjectIdentity {Id=id,Namespace=slug+"_"+id.Substring(0,8)};
        }
        public void Validate()
        {
            if(!Regex.IsMatch(Id??"","^[0-9a-f]{32}$") || !Regex.IsMatch(Namespace??"","^[a-z][a-z0-9_]{1,45}$"))
                throw new InvalidDataException("Invalid project/package identity.");
        }
    }

    [DataContract] internal sealed class VehicleProject : IExtensibleDataObject
    {
        public ExtensionDataObject ExtensionData { get; set; }
        [DataMember] public int Version=3;
        [DataMember] public string SourceDocument;
        [DataMember] public ProjectIdentity Identity;
        [DataMember] public string LastBuildReceipt="";
        [DataMember] public string FrameBuildReceipt="";
        [DataMember] public string PhysicsBuildReceipt="";
        [DataMember] public string TemplateDefinitionPath="";
        [DataMember] public string PhysicsTemplateReceipt="";
        [DataMember] public List<ComponentDefinition> Components=new List<ComponentDefinition>();
        [DataMember] public List<MountAnchor> Anchors=new List<MountAnchor>();
        [DataMember(EmitDefaultValue=false)] public List<LimitStrap> LimitStraps;
        internal IEnumerable<string> StrapAnchors => (LimitStraps ?? Enumerable.Empty<LimitStrap>()).SelectMany(s=>new[]{s.AnchorA,s.AnchorB});
        [DataMember] public List<MountConnection> Connections=new List<MountConnection>();
        [DataMember] public List<MvpTemplateChoice> MvpTemplates=new List<MvpTemplateChoice>();
        [DataMember] public JointWorkspace JointWorkspace=new JointWorkspace();
        [DataMember(EmitDefaultValue=false)] public Driveline Driveline;
        // Populated only on the worker's build snapshot.
        [DataMember(EmitDefaultValue=false)] public Dictionary<string,string> OptionalAttachmentGeometryIssues;
        [DataMember(EmitDefaultValue=false)] public List<string> AttachmentFallbackApprovals;
        [DataMember(EmitDefaultValue=false)] public VehicleCalibrationSelection VehicleCalibration;
        private byte[] openedBytes;
        private object saveAttempt;
        internal object SaveAttempt => saveAttempt ??= new object();
        [DataMember(EmitDefaultValue=false)] public SeatCameraSettings SeatCamera;
        private (string, double) savedSeatCamera;
        private string savedStraps;
        private Dictionary<string,string> savedBrakeSettings;
        private Dictionary<string,ComponentDefinition> savedPhysicalInputs;
        private (string File,string Sha256) savedVehicleCalibration;
        public string FilePath {get;private set;}
        public string ProfilePath=>FilePath+".profile.json";
        internal VehicleProject Snapshot()
        {
            using(var stream=new MemoryStream())
            {
                var serializer=new System.Runtime.Serialization.Json.DataContractJsonSerializer(typeof(VehicleProject));
                serializer.WriteObject(stream,this);stream.Position=0;
                var snapshot=(VehicleProject)serializer.ReadObject(stream);
                snapshot.FilePath=FilePath;
                snapshot.openedBytes=openedBytes;
                snapshot.savedVehicleCalibration=savedVehicleCalibration;
                snapshot.savedSeatCamera=savedSeatCamera;
                snapshot.savedStraps=savedStraps;
                snapshot.savedBrakeSettings=savedBrakeSettings;
                snapshot.savedPhysicalInputs=savedPhysicalInputs;
                return snapshot;
            }
        }
        internal IEnumerable<MountAnchor> ActiveMountAnchors()
        {
            var attached=new HashSet<string>(Components.Where(c=>c.WeldedToFrame||c.FixedToFrame).Select(c=>c.Id));
            var rackMotion=JointWorkspace.RackMotion;
            var referenced=ReferencedMountAnchorIds();
            var inactiveEnds=new HashSet<string>(Anchors.Where(a=>attached.Contains(a.ComponentId)).Select(a=>a.Id));
            var active=new HashSet<string>(Connections.Where(c=>!inactiveEnds.Contains(c.AnchorB)).SelectMany(c=>new[]{c.AnchorA,c.AnchorB}));
            active.UnionWith(StrapAnchors);
            active.UnionWith(JointWorkspace.Bindings.Select(b=>b.AnchorId));
            active.UnionWith(JointWorkspace.Joints.SelectMany(j=>j.AnchorIds));
            var optional=new HashSet<string>();
            if(Driveline!=null)
            {
                var requirements=Driveline.DatumRequirements();
                var legacy=Driveline.Version<BeamNG.Cad.Preparation.Driveline.FixedAxisVersion;
                foreach(var endpoint in Driveline.Endpoints)
                {
                    requirements.TryGetValue(endpoint.Id,out var level);
                    (level>=1||legacy?active:optional).Add(endpoint.Anchor);
                    (level>=2||legacy?active:optional).Add(endpoint.AxisAnchor);
                }
                active.UnionWith(Anchors.Where(a=>optional.Contains(a.Id)&&a.Status=="resolved").Select(a=>a.Id));
                active.UnionWith(Driveline.Shafts.Where(s=>s.Measurement!=null).SelectMany(s=>s.Measurement.References));
            }
            if(rackMotion!=null&&JointWorkspace.Mode=="authored"&&JointWorkspace.RackAxisSource==RackMotionSettings.AxisPoints)
            {
                active.Add(rackMotion.AxisPointAId);
                active.Add(rackMotion.AxisPointBId);
            }
            var dormant=new HashSet<string>(Connections.Where(c=>inactiveEnds.Contains(c.AnchorB)).SelectMany(c=>new[]{c.AnchorA,c.AnchorB}));
            dormant.UnionWith(optional);
            return Anchors.Where(a=>(a.GeneratedSource!="auto_connect"||referenced.Contains(a.Id))&&
                (active.Contains(a.Id)||(!IsRackAxisPoint(a.Id)&&!attached.Contains(a.ComponentId)&&!dormant.Contains(a.Id))));
        }
        internal HashSet<string> ReferencedMountAnchorIds()
        {
            var ids=new HashSet<string>(Connections.SelectMany(c=>new[]{c.AnchorA,c.AnchorB}));
            ids.UnionWith(StrapAnchors);
            ids.UnionWith(JointWorkspace.Bindings.Select(b=>b.AnchorId));
            ids.UnionWith(JointWorkspace.Joints.SelectMany(j=>j.AnchorIds));
            if(Driveline!=null)
            {
                ids.UnionWith(Driveline.Endpoints.SelectMany(e=>new[]{e.Anchor,e.AxisAnchor}));
                ids.UnionWith(Driveline.Shafts.Where(s=>s.Measurement!=null).SelectMany(s=>s.Measurement.References));
            }
            if(JointWorkspace.RackMotion is RackMotionSettings rack)
                ids.UnionWith(new[]{rack.AxisPointAId,rack.AxisPointBId});
            return ids;
        }
        internal bool IsRackAxisPoint(string id)=>JointWorkspace.RackMotion?.ContainsAnchor(id)==true;
        public static string PathFor(string document)=>document+".beamng-project.json";
        public static VehicleProject Load(string path) => ReadRevision(path,File.ReadAllBytes(path));

        internal string OpenedRevision => openedBytes == null ? null :
            BitConverter.ToString(OpenedSha256()).Replace("-", "").ToLowerInvariant();

        internal byte[] OpenedSha256()
        {
            using var hash=System.Security.Cryptography.SHA256.Create();
            return hash.ComputeHash(openedBytes);
        }

        private static VehicleProject ReadRevision(string path,byte[] bytes)
        {
            using var stream=new MemoryStream(bytes,false);
            var project=(VehicleProject)new System.Runtime.Serialization.Json.DataContractJsonSerializer(typeof(VehicleProject)).ReadObject(stream);
            project.openedBytes=bytes;
            if(project.Version!=2 && project.Version!=3 && project.Version!=4)throw new InvalidDataException("Unsupported vehicle project.");
            project.Identity.Validate();project.FilePath=Path.GetFullPath(path);
            project.Components=project.Components??new List<ComponentDefinition>();
            project.Anchors=project.Anchors??new List<MountAnchor>();
            project.Connections=project.Connections??new List<MountConnection>();
            project.MvpTemplates=project.MvpTemplates??new List<MvpTemplateChoice>();
            project.JointWorkspace=project.JointWorkspace??new JointWorkspace();
            project.JointWorkspace.Normalize();
            project.Driveline?.Normalize();
            foreach(var component in project.Components)NormalizePhysicalInputs(component);
            project.RememberPhysicalInputs();
            return project;
        }

        private static void NormalizePhysicalInputs(ComponentDefinition component)
        {
            component.Representation=component.Representation??
                (!string.IsNullOrEmpty(component.VisualParentId)&&component.SurfaceMassMode=="ignore"?"visual_only":"physical");
            component.MassPolicy=component.MassPolicy??"cad";
            if(string.IsNullOrEmpty(component.SurfaceMaterialFallback))component.SurfaceMaterialFallback=null;
            else if(component.SurfaceMaterialFallback!=ComponentDefinition.Steel4130SheetMaterial)
                throw new InvalidDataException(component.Name+": Unknown project sheet material.");
            var materials=component.BodyMaterialFallbacks;
            if(materials?.Count==0)component.BodyMaterialFallbacks=null;
            else if(materials!=null && (materials.Any(e=>e==null || string.IsNullOrWhiteSpace(e.BodyId) ||
                BodyMaterialFallback.Label(e.Material)==null) || materials.Select(e=>e.BodyId).Distinct().Count()!=materials.Count))
                throw new InvalidDataException(component.Name+": Invalid or duplicate project body material.");
        }

        private void RememberPhysicalInputs()
        {
            savedVehicleCalibration=VehicleCalibrationSelection.VersionOf(VehicleCalibration);
            savedSeatCamera=SeatCameraSettings.State(SeatCamera);
            savedStraps=VehicleConfiguration.State(LimitStraps);
            savedBrakeSettings=Components.ToDictionary(c=>c.Id,c=>VehicleConfiguration.State(c.Brake));
            savedPhysicalInputs=Components.ToDictionary(c=>c.Id,c=>new ComponentDefinition
            {
                Thickness=c.Thickness,SurfaceMassMode=c.SurfaceMassMode,Representation=c.Representation,
                SurfaceMaterialFallback=c.SurfaceMaterialFallback,
                MassPolicy=c.MassPolicy,CustomMassKg=c.CustomMassKg,VisualParentId=c.VisualParentId,
                VisualParentMemberId=c.VisualParentMemberId,MassAcknowledgement=c.MassAcknowledgement,
                FrameAttachment=c.FrameAttachment,WeldReviewFingerprint=c.WeldReviewFingerprint,
                CoiloverMassMaterials=c.CoiloverMassMaterials?.Select(e=>new CoiloverMassMaterial{BodyId=e.BodyId,Material=e.Material}).ToList(),
                BodyMaterialFallbacks=c.BodyMaterialFallbacks?.Select(e=>new BodyMaterialFallback{BodyId=e.BodyId,Material=e.Material}).ToList()
            });
        }

        private void MergePhysicalInputs(VehicleProject persisted)
        {
            if(savedPhysicalInputs==null||persisted?.Components==null||persisted.Identity.Id!=Identity.Id)return;
            var latest=persisted.Components.ToDictionary(c=>c.Id);
            var adopt=new List<Action>();
            var localCamera=SeatCameraSettings.State(SeatCamera);
            var diskCamera=SeatCameraSettings.State(persisted.SeatCamera);
            if(diskCamera!=savedSeatCamera && diskCamera!=localCamera)
            {
                if(localCamera!=savedSeatCamera)
                    throw new InvalidOperationException("Seat camera settings changed elsewhere. Reopen the project and try again.");
                adopt.Add(()=>SeatCamera=persisted.SeatCamera);
            }
            var diskStraps=VehicleConfiguration.State(persisted.LimitStraps);
            if (diskStraps!=savedStraps && diskStraps!=VehicleConfiguration.State(LimitStraps))
            {
                if (VehicleConfiguration.State(LimitStraps)!=savedStraps)
                    throw new InvalidOperationException("Limit straps changed elsewhere. Reload before editing.");
                adopt.Add(()=>LimitStraps=persisted.LimitStraps);
            }
            var localCalibration=VehicleCalibrationSelection.VersionOf(VehicleCalibration);
            var diskCalibration=VehicleCalibrationSelection.VersionOf(persisted.VehicleCalibration);
            if(diskCalibration!=savedVehicleCalibration&&diskCalibration!=localCalibration)
            {
                if(localCalibration!=savedVehicleCalibration)
                    throw new InvalidOperationException("Vehicle calibration was edited elsewhere. Reload the project before choosing a record.");
                adopt.Add(()=>VehicleCalibration=persisted.VehicleCalibration);
            }
            foreach(var current in Components)
            {
                if(!savedPhysicalInputs.TryGetValue(current.Id,out var opened)||!latest.TryGetValue(current.Id,out var disk))continue;
                NormalizePhysicalInputs(disk);
                void Merge<T>(T before,T local,T saved,Action<T> apply,string label)
                {
                    var equal=EqualityComparer<T>.Default;
                    if(equal.Equals(saved,before)||equal.Equals(local,saved))return;
                    if(!equal.Equals(local,before))throw new InvalidOperationException(current.Name+": "+label+
                        " was edited elsewhere. Reload the project before changing this input.");
                    adopt.Add(()=>apply(saved));
                }
                Merge(opened.Thickness,current.Thickness,disk.Thickness,v=>current.Thickness=v,"sheet thickness");
                Merge(opened.SurfaceMassMode,current.SurfaceMassMode,disk.SurfaceMassMode,v=>current.SurfaceMassMode=v,"sheet mass mode");
                Merge(opened.SurfaceMaterialFallback,current.SurfaceMaterialFallback,disk.SurfaceMaterialFallback,
                    v=>current.SurfaceMaterialFallback=v,"project sheet material");
                Merge(savedBrakeSettings[current.Id],VehicleConfiguration.State(current.Brake),VehicleConfiguration.State(disk.Brake),
                    v=>current.Brake=disk.Brake,"brake settings");
                Merge(opened.Representation,current.Representation,disk.Representation,v=>current.Representation=v,"representation");
                Merge(opened.MassPolicy,current.MassPolicy,disk.MassPolicy,v=>current.MassPolicy=v,"mass policy");
                Merge(opened.CustomMassKg,current.CustomMassKg,disk.CustomMassKg,v=>current.CustomMassKg=v,"custom mass");
                Merge(CoiloverMassMaterial.State(opened.CoiloverMassMaterials),CoiloverMassMaterial.State(current.CoiloverMassMaterials),
                    CoiloverMassMaterial.State(disk.CoiloverMassMaterials),v=>current.CoiloverMassMaterials=disk.CoiloverMassMaterials,"coilover body materials");
                Merge(BodyMaterialFallback.State(opened.BodyMaterialFallbacks),BodyMaterialFallback.State(current.BodyMaterialFallbacks),
                    BodyMaterialFallback.State(disk.BodyMaterialFallbacks),v=>current.BodyMaterialFallbacks=disk.BodyMaterialFallbacks,"project body materials");
                Merge((opened.VisualParentId,opened.VisualParentMemberId),(current.VisualParentId,current.VisualParentMemberId),
                    (disk.VisualParentId,disk.VisualParentMemberId),v=>{current.VisualParentId=v.Item1;current.VisualParentMemberId=v.Item2;},"visual parent");
                Merge(opened.MassAcknowledgement,current.MassAcknowledgement,disk.MassAcknowledgement,
                    v=>current.MassAcknowledgement=v,"excluded mass review");
                Merge((opened.FrameAttachment,opened.WeldReviewFingerprint),(current.FrameAttachment,current.WeldReviewFingerprint),
                    (disk.FrameAttachment,disk.WeldReviewFingerprint),v=>{current.FrameAttachment=v.Item1;current.WeldReviewFingerprint=v.Item2;
                        current.WeldSeams=disk.WeldSeams;},"frame attachment review");
            }
            foreach(var apply in adopt)apply();
        }
        public static VehicleProject CreateFresh(string document,string path,MvpCatalog catalog,string authoringMode)
            => CreateFromDocument(document,path,catalog,authoringMode,CancellationToken.None);

        internal static VehicleProject CreateFromDocument(string document,string path,MvpCatalog catalog,string authoringMode,CancellationToken token)
        {
            if(string.IsNullOrWhiteSpace(document)||!File.Exists(document))throw new InvalidOperationException("Save the source assembly first.");
            path=Path.GetFullPath(path);
            if(File.Exists(path)||File.Exists(path+".profile.json"))throw new IOException("Choose a new project filename. Existing work is preserved.");
            var label=Path.GetFileNameWithoutExtension(document);
            var fresh=new VehicleProject {FilePath=path,SourceDocument=Path.GetFullPath(document),Identity=ProjectIdentity.Create(label)};
            if(authoringMode=="authored")fresh.InitializeNativeLayout();
            else fresh.JointWorkspace.Mode="legacy";
            catalog.AddMissingGroups(fresh);
            var profile=new ModProfile {Name=label,Brand="",Author="",Description="Generated from CAD.",Configuration="CAD vehicle",PreviewImage=""};
            return SaveFreshPair(fresh,profile,token);
        }
        public static VehicleProject Open(string document)
        {
            if(string.IsNullOrWhiteSpace(document)||!File.Exists(document))throw new InvalidOperationException("Save the assembly before creating a vehicle project.");
            var path=PathFor(Path.GetFullPath(document));
            if(File.Exists(path))return Load(path);
            var profile=ModProfile.Load(ModProfile.DefaultPath);
            var project=new VehicleProject {SourceDocument=Path.GetFullPath(document),FilePath=path,Identity=ProjectIdentity.Create(profile.Name)};
            project.Save();
            // Missing old thumbnails must not prevent creation of a new project.
            if(!File.Exists(profile.PreviewImage))profile.PreviewImage="";
            profile.Save(project.ProfilePath);
            return project;
        }
        public static VehicleProject ForDocument(string document,string selectedPath)
        {
            if(File.Exists(selectedPath))
            {
                var selected=Load(selectedPath);
                if(string.Equals(selected.SourceDocument,document,StringComparison.OrdinalIgnoreCase))return selected;
            }
            return Open(document);
        }
        internal static T WithProjectLock<T>(string projectPath, Func<T> commit)
        {
            using var sha = System.Security.Cryptography.SHA256.Create();
            var key = sha.ComputeHash(System.Text.Encoding.UTF8.GetBytes(Path.GetFullPath(projectPath).ToUpperInvariant()));
            using var mutex = new System.Threading.Mutex(false, "BeamNG.Cad.VehicleCalibration." + BitConverter.ToString(key));
            try { mutex.WaitOne(); } catch (System.Threading.AbandonedMutexException) { }
            try { return commit(); }
            finally { mutex.ReleaseMutex(); }
        }

        public void Save()
        {
            WithProjectLock(FilePath, () => {
                try { SaveUnderLock(); return true; }
                finally { saveAttempt=null; }
            });
        }

        private static byte[] StateBytes(VehicleProject project)
        {
            using var stream=new MemoryStream();
            new System.Runtime.Serialization.Json.DataContractJsonSerializer(typeof(VehicleProject)).WriteObject(stream,project);
            return stream.ToArray();
        }

        private static InvalidOperationException Stale() =>
            new InvalidOperationException("stale_project: reload the changed project before saving this edit.");

        private VehicleProject ReadBeforeSave()
        {
            if (!File.Exists(FilePath)) {
                if (openedBytes!=null) throw Stale();
                return null;
            }
            if (openedBytes==null) throw Stale();
            var bytes=File.ReadAllBytes(FilePath);
            var disk=ReadRevision(FilePath,bytes);
            if (disk.Identity.Id!=Identity.Id || disk.Identity.Namespace!=Identity.Namespace) throw Stale();
            if (bytes.SequenceEqual(openedBytes)) return disk;

            // Replay only changes the existing merge policy understands on an isolated baseline.
            // Any other changed field (including unknown extension data) requires a fresh draft.
            var baseline=ReadRevision(FilePath,openedBytes);
            // Deletion guards ran against this draft's references. New camera/strap settings
            // must be reviewed before a stale draft can remove their component or mount.
            if (SeatCameraSettings.State(baseline.SeatCamera)!=SeatCameraSettings.State(disk.SeatCamera) ||
                VehicleConfiguration.State(baseline.LimitStraps)!=VehicleConfiguration.State(disk.LimitStraps))
                throw Stale();
            baseline.MergePhysicalInputs(disk);
            if (baseline.Version==2 && disk.Version==3) baseline.Version=3;
            if (LastBuildReceipt==disk.LastBuildReceipt) baseline.LastBuildReceipt=disk.LastBuildReceipt;
            if (FrameBuildReceipt==disk.FrameBuildReceipt) baseline.FrameBuildReceipt=disk.FrameBuildReceipt;
            if (!StateBytes(baseline).SequenceEqual(StateBytes(disk))) throw Stale();
            return disk;
        }

        internal void AcceptMovingMembers(MovingMemberReceipt receipt)
        {
            var saved = receipt.Saved;
            if (receipt.InputSha256 != OpenedRevision || receipt.ProjectId != Identity.Id ||
                !ComponentAssignments.SameDocument(saved.FilePath, FilePath)) throw Stale();
            var owner = Components.Single(c => c.Id == receipt.ComponentId);
            var result = saved.Components.Single(c => c.Id == owner.Id);
            JointWorkspace = saved.JointWorkspace;
            owner.AppearancePackageState = result.AppearancePackageState;
            owner.AppearancePackageError = result.AppearancePackageError;
            Version = saved.Version;
            openedBytes = saved.openedBytes;
        }

        internal void AcceptFrameAttachments(FrameAttachmentReceipt receipt)
        {
            var saved = receipt.Saved;
            if (receipt.InputSha256 != OpenedRevision || receipt.ProjectId != Identity.Id ||
                !ComponentAssignments.SameDocument(saved.FilePath, FilePath)) throw Stale();
            foreach (var id in receipt.ChangedIds)
            {
                var component = Components.Single(c=>c.Id==id);
                var accepted = saved.Components.Single(c=>c.Id==id);
                component.FrameAttachment = accepted.FrameAttachment;
                component.WeldReviewFingerprint = accepted.WeldReviewFingerprint;
                // A future three-way merge must compare against this accepted pair.
                if (savedPhysicalInputs.TryGetValue(id, out var baseline))
                {
                    baseline.FrameAttachment = accepted.FrameAttachment;
                    baseline.WeldReviewFingerprint = accepted.WeldReviewFingerprint;
                }
            }
            openedBytes = saved.openedBytes;
            Version = saved.Version;
        }

        internal VehicleProject ReloadSameProject()
        {
            var current=Load(FilePath);
            if (current.Identity.Id!=Identity.Id || current.Identity.Namespace!=Identity.Namespace) throw Stale();
            return current;
        }

        internal void PlanBuildSelection(SavedFileBatch files, string receipt)
        {
            LastBuildReceipt=receipt;
            PlanSave(files);
        }

        internal void PlanSave(SavedFileBatch files) => SaveUnderLock(files:files);

        private void SaveUnderLock(VehicleProject forkSource=null, SavedFileBatch files=null)
        {
            Identity.Validate();
            // Back up the on-disk version, even after an in-memory clone/migration.
            var previous=ReadBeforeSave();
            if (Components.Any(c=>string.IsNullOrWhiteSpace(c?.Id)) || Components.Select(c=>c.Id).Distinct().Count()!=Components.Count)
                throw new InvalidOperationException("Each saved component needs a unique ID.");
            if (previous!=null && !previous.openedBytes.SequenceEqual(openedBytes))
            {
                var merged=(VehicleProject)MemberwiseClone();
                merged.Components=Components.Select(c=>c.CopyForMerge()).ToList();
                merged.MergePhysicalInputs(previous);
                VehicleConfiguration.ValidateSave(merged,previous);
                MergePhysicalInputs(previous);
            }
            else VehicleConfiguration.ValidateSave(this,previous ?? forkSource);
            void KeepOriginal(string path)
            {
                if (File.Exists(path)) return;
                if (files==null) File.Copy(FilePath,path);
                else files.Plan(path,null,previous.openedBytes);
            }
            if(previous?.Version==2) KeepOriginal(FilePath+".v2.bak");
            if(Driveline!=null&&previous!=null)
            {
                var oldVersion=previous.Version;
                if(oldVersion==3) KeepOriginal(FilePath+".v3.bak");
                if(Driveline.Version>=Driveline.FixedAxisVersion&&previous.Driveline!=null&&previous.Driveline.Version<Driveline.FixedAxisVersion)
                {
                    var backup=FilePath+".driveline-v"+previous.Driveline.Version+".bak";
                    KeepOriginal(backup);
                }
            }
            Version=Driveline==null?Math.Max(3,Version):4;Driveline?.Normalize();JointWorkspace=JointWorkspace??new JointWorkspace();JointWorkspace.Normalize();
            if (files!=null)
            {
                using var input=openedBytes==null?null:new MemoryStream(openedBytes,false);
                files.Plan(FilePath,input==null?null:ModPackage.Hash(input),StateBytes(this));
                return;
            }
            JsonFile.Write(FilePath,this);
            openedBytes=File.ReadAllBytes(FilePath);
            RememberPhysicalInputs();
        }
        internal void ReloadVehicleCalibration()
        {
            VehicleCalibration=ReloadSameProject().VehicleCalibration;
            savedVehicleCalibration=VehicleCalibrationSelection.VersionOf(VehicleCalibration);
        }

        public void SelectBuild(string receipt)
        {
            var current=ReloadSameProject();current.LastBuildReceipt=receipt;current.Save();LastBuildReceipt=receipt;
        }
        public void SelectFrameBuild(string receipt)
        {
            var current=ReloadSameProject();current.FrameBuildReceipt=receipt;current.LastBuildReceipt=receipt;current.Save();
            FrameBuildReceipt=receipt;LastBuildReceipt=receipt;
        }
        private static VehicleProject SaveFreshPair(VehicleProject fresh,ModProfile profile,CancellationToken token,VehicleProject forkSource=null)
        {
            var destination=fresh.FilePath;
            return WithProjectLock(destination,() => {
                var profilePath=destination+".profile.json";
                if(File.Exists(destination)||Directory.Exists(destination)||File.Exists(profilePath)||Directory.Exists(profilePath))
                    throw new IOException("destination_occupied: choose a new project filename and profile location.");
                var directory=Path.GetDirectoryName(destination);
                Directory.CreateDirectory(directory);
                var staging=Path.Combine(directory,".fresh-project-"+Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(staging);
                bool publishedProfile=false;
                try
                {
                    fresh.FilePath=Path.Combine(staging,"project.json");
                    fresh.SaveUnderLock(forkSource);
                    profile.Save(fresh.ProfilePath);
                    // The project filename is published last so readers see a complete pair.
                    token.ThrowIfCancellationRequested();
                    File.Move(fresh.ProfilePath,profilePath);
                    publishedProfile=true;
                    File.Move(fresh.FilePath,destination);
                    publishedProfile=false;
                    return fresh;
                }
                finally
                {
                    fresh.FilePath=destination;
                    if(publishedProfile) File.Delete(profilePath);
                    Directory.Delete(staging,true);
                }
            });
        }

        public VehicleProject Fork(string path)
        {
            if(File.Exists(path)||File.Exists(path+".profile.json"))throw new IOException("Choose a new project filename and profile location.");
            var source=ReloadSameProject();
            var profile=ModProfile.Load(ProfilePath);
            return SaveFreshPair(source.CreateCopy(path,profile.Name),profile,CancellationToken.None,source);
        }

        internal VehicleProject CreateCopy(string path,string name)
        {
            var copy=Snapshot();
            copy.FilePath=Path.GetFullPath(path);
            copy.openedBytes=null;
            copy.Identity=ProjectIdentity.Create(name);
            copy.LastBuildReceipt="";copy.FrameBuildReceipt="";copy.PhysicsBuildReceipt="";copy.PhysicsTemplateReceipt="";
            return copy;
        }

        internal void PlanCopy(SavedFileBatch files, VehicleProject source) => SaveUnderLock(source,files);

        private void InitializeNativeLayout()
        {
            JointWorkspace.Mode="authored";
            Driveline=new Driveline {Version=Driveline.FixedAxisVersion};
            JointWorkspace.RackMotion=new RackMotionSettings {AxisSource=RackMotionSettings.Unconfigured};
        }
        public VehicleProject StartFresh(string path,MvpCatalog catalog,bool requiredGroups)
            => CreateFromLayout(path,catalog,requiredGroups,ModProfile.Load(ProfilePath),CancellationToken.None);

        internal VehicleProject CreateFromLayout(string path,MvpCatalog catalog,bool requiredGroups,ModProfile profile,CancellationToken token)
        {
            path=Path.GetFullPath(path);
            if(File.Exists(path)||File.Exists(path+".profile.json"))throw new IOException("Choose a new project filename. Existing projects are preserved.");
            var fresh=new VehicleProject {FilePath=path,SourceDocument=SourceDocument,Identity=ProjectIdentity.Create(profile.Name),
                MvpTemplates=catalog.SuspensionSets.Select(s=>new MvpTemplateChoice {Category=s.Id,Template=catalog.Selected(this,s).Id}).ToList()};
            if(requiredGroups){fresh.InitializeNativeLayout();catalog.AddMissingGroups(fresh);}
            return SaveFreshPair(fresh,profile,token);
        }
    }

    [DataContract] internal sealed class ComponentDefinition : IExtensibleDataObject
    {
        internal ComponentDefinition CopyForMerge() => (ComponentDefinition)MemberwiseClone();
        public ExtensionDataObject ExtensionData { get; set; }
        internal const string WeldReviewRequired = "review-required";
        public string Label=>Name+" ["+(string.IsNullOrEmpty(MvpRole)?Template:MvpRole)+"] | "+RepresentationLabel;
        public string RepresentationLabel=>Representation=="visual_only"?"Visual only · "+(MassPolicy=="exclude"?"mass excluded"+ (string.IsNullOrEmpty(MassAcknowledgement)?" — review required":""):MassPolicy=="custom"?CustomMassKg.ToString("G4")+" kg added to parent":SurfaceMassMode=="ignore"?"CAD solid mass; surface mass excluded"+(string.IsNullOrEmpty(MassAcknowledgement)?" — review required":""):"CAD mass added to parent"):MassPolicy=="exclude"?"Physical · zero mass — review required":MassPolicy=="custom"?"Physical · "+CustomMassKg.ToString("G4")+" kg":SurfaceMassMode=="ignore"?"Physical · excluded surface mass — review required":"Physical";
        public string AssignmentLabel=>Label+" | "+AssignmentSummary;
        public string AssignmentSummary {get;set;}="CAD: missing | Visual: missing";
        [DataMember] public string Id=Guid.NewGuid().ToString("N");
        [DataMember] public string Name="Component";
        [DataMember] public string Template="bulk";
        [DataMember] public string MvpRole="";
        [DataMember] public string Configuration;
        [DataMember] public List<SelectionReference> Selections=new List<SelectionReference>();
        [DataMember] public List<string> BodyIds=new List<string>();
        [DataMember] public string GeometryDirectory;
        [DataMember(EmitDefaultValue=false)] public BrakeComponentSettings Brake;
        [DataMember(EmitDefaultValue=false)] public string CadSourceDocument;
        [DataMember] public string AppearanceDirectory;
        [DataMember] public List<SelectionReference> AppearanceSelections=new List<SelectionReference>();
        [DataMember] public string AppearanceConfiguration;
        [DataMember(EmitDefaultValue=false)] public string AppearanceSourceDocument;
        [DataMember(EmitDefaultValue=false)] public string AppearancePackageState;
        [DataMember(EmitDefaultValue=false)] public string AppearancePackageError;
        [DataMember] public double[] AppearanceTransform;
        [DataMember(EmitDefaultValue=false)] public CoiloverAppearance AppearanceCoilover;
        [DataMember(EmitDefaultValue=false)] public SteeringAppearance SteeringAppearance;
        [DataMember(EmitDefaultValue=false)] public CoiloverSpring CoiloverSpring;
        [DataMember(EmitDefaultValue=false)] public List<WheelBodyRole> WheelBodyRoles;
        [DataMember(EmitDefaultValue=false)] public List<CoiloverMassMaterial> CoiloverMassMaterials;
        [DataMember(EmitDefaultValue=false)] public List<BodyMaterialFallback> BodyMaterialFallbacks;
        [DataMember] public HullOptions Hull=new HullOptions();
        [DataMember] public double Spacing=0;
        [DataMember] public double Thickness=0;
        [DataMember] public string SurfaceMassMode="thickness";
        [DataMember(EmitDefaultValue=false)] public string SurfaceMaterialFallback;
        internal const string Steel4130SheetMaterial = "steel_4130";
        internal const string Steel4130SheetMaterialLabel = "4130 steel (7,850 kg/m³)";
        internal const double Steel4130SheetDensity = 7850;
        internal bool CanUseSheetMaterialFallback => Template!="calibrated_frame"&&!WeldedToFrame;
        internal bool UseSheetMaterialFallback(BodyMaterial material) =>
            CanUseSheetMaterialFallback && MassPolicy=="cad" && SurfaceMassMode!="ignore" &&
            SurfaceMaterialFallback==Steel4130SheetMaterial && material?.ReadState==MaterialAuditState.Missing;
        internal bool CanUseBodyMaterialFallback => CanUseSheetMaterialFallback && MassPolicy=="cad";
        internal BodyMaterialFallback UnassignedBodyMaterial(BodyMaterial material,bool isSurface) =>
            CanUseBodyMaterialFallback && material?.ReadState==MaterialAuditState.Missing && (!isSurface || SurfaceMassMode!="ignore")
                ? BodyMaterialFallbacks?.FirstOrDefault(e=>e.BodyId==material.BodyId) : null;
        [DataMember] public string VisualParentId="";
        [DataMember] public string Representation="physical",MassPolicy="cad",VisualParentMemberId="",MassAcknowledgement="";
        [DataMember] public double CustomMassKg;
        [DataMember] public bool AutoConnectNormalFlip;
        [DataMember(EmitDefaultValue=false)] public string FrameAttachment;
        [DataMember(EmitDefaultValue=false)] public List<WeldSeam> WeldSeams;
        [DataMember(EmitDefaultValue=false)] public string WeldReviewFingerprint;
        public bool WeldedToFrame=>FrameAttachment=="welded";
        public bool FixedToFrame=>FrameAttachment=="fixed";
        internal bool IsFixedDrivelineHousing=>FixedToFrame&&Driveline.IsHousingRole(MvpRole);
        [DataMember] public string Method="auto";
        [DataMember] public double Alpha=0;
        [DataMember] public double WrapOffset=0;
    }
    [DataContract] internal sealed class BodyMaterialFallback
    {
        [DataMember] public string BodyId;
        [DataMember] public string Material;

        internal double Density => Material==ComponentDefinition.Steel4130SheetMaterial ? ComponentDefinition.Steel4130SheetDensity : 2700;
        internal static string Label(string material) =>
            material==ComponentDefinition.Steel4130SheetMaterial ? ComponentDefinition.Steel4130SheetMaterialLabel :
            material=="aluminum_6061" ? CoiloverMassMaterial.Label(material) : null;

        internal static string State(IEnumerable<BodyMaterialFallback> entries) => string.Join("|",
            (entries ?? Enumerable.Empty<BodyMaterialFallback>()).OrderBy(e=>e.BodyId,StringComparer.Ordinal)
            .Select(e=>e.BodyId+":"+e.Material));
    }
    [DataContract] internal sealed class WeldSeam
    {
        [DataMember] public string SupportBodyId;
        [DataMember] public double[][] Path;
    }
    [DataContract] internal sealed class SteeringAppearance
    {
        [DataMember] public bool Enabled;
        [DataMember] public double[] Pivot,Axis,Up;
        [DataMember] public string SourceHash,FitMethod;
        [DataMember] public double Radius,FitResidual;
        [DataMember(EmitDefaultValue=false)] public SteeringWheelAxisBinding AxisBinding;

        internal SteeringAppearance WithEnabled(bool enabled)
        {
            var copy=(SteeringAppearance)MemberwiseClone();
            copy.Enabled=enabled;
            return copy;
        }
    }
    [DataContract] internal sealed class MountConnection
    {
        public const string WholeFastener = "whole_fastener";
        public string Label=>Name+" ["+Template+"]";
        [DataMember] public string Id=Guid.NewGuid().ToString("N");
        [DataMember] public string Name="Attachment";
        [DataMember] public string AnchorA;
        [DataMember] public string AnchorB;
        [DataMember] public string Template="breakable_fastener";
        [DataMember] public double Spring=0;
        [DataMember] public double Damping=0;
        [DataMember] public double Strength=4000;
        [DataMember(EmitDefaultValue=false)] public string StrengthBasis;
        [DataMember(EmitDefaultValue=false)] public double? ReleaseExtension;
        // Empty means this fastener alone. Shared keys are explicit linked release sets.
        [DataMember] public string ReleaseSet="";
        [DataMember] public double AttachmentLength=0.006;
        [DataMember(EmitDefaultValue=false)] public string GeneratedSource,GeneratedKey,GeneratedHash;
        [DataMember] public bool UserEdited;
        [DataMember(EmitDefaultValue=false)] public double[] SupportPosition,Normal;

        // Force interpretation and optional release travel do not change the approved CAD site.
        internal bool SameProposalSettings(MountConnection other) =>
            Name == other.Name && AnchorA == other.AnchorA && AnchorB == other.AnchorB &&
            Template == other.Template && Spring == other.Spring && Damping == other.Damping &&
            Strength == other.Strength && AttachmentLength == other.AttachmentLength &&
            (ReleaseSet ?? "") == (other.ReleaseSet ?? "");
    }
}
