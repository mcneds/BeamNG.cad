using System;
using System.Collections.Generic;
using System.IO;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
    public sealed class WorkspaceLinkReview
    {
        public int Version => 1;
        public string Operation => "companion.reviewWorkspace";
        public string Destination { get; }
        public string Association { get; }
        public SavedProjectOpening Request { get; }
        public SavedProjectOpening Source { get; }
        public SavedProjectOpening Target { get; }
        public string FamilyReceipt { get; }
        public string FamilySha256 { get; }
        public string SelectedReceipt { get; }
        public string SelectedSha256 { get; }

        internal WorkspaceLinkReview(string destination, string association, SavedProjectOpening request,
            SavedProjectOpening source, SavedProjectOpening target, string family, string familyHash,
            string selected, string selectedHash)
        {
            Destination=destination; Association=association; Request=request; Source=source; Target=target;
            FamilyReceipt=family; FamilySha256=familyHash; SelectedReceipt=selected; SelectedSha256=selectedHash;
        }
    }

    public sealed class WorkspaceLinkOpening
    {
        public int Version => 1;
        public string Operation => "companion.openWorkspace";
        public WorkspaceLinkReview Review { get; }
        public string ActiveAssembly { get; }
        public string ActiveConfiguration { get; }
        internal ModelDoc2 Document { get; }

        internal WorkspaceLinkOpening(WorkspaceLinkReview review, ModelDoc2 document, string path, string configuration)
        {
            Review=review; Document=document;
            ActiveAssembly=path;
            ActiveConfiguration=configuration;
        }
    }

    public sealed class CompanionOpening
    {
        public int Version => 1;
        public string Operation => "companion.openLinked";
        public string RequestProject { get; private set; }
        public string RequestProjectSha256 { get; private set; }
        public string Association { get; private set; }
        public string ReceiptPath { get; private set; }
        public string ReceiptSha256 { get; private set; }
        public string SourceDocument { get; private set; }
        public string SourceProject { get; private set; }
        public string ActiveAssembly { get; private set; }
        public string ActiveConfiguration { get; private set; }
        public SavedProjectOpening WorkingProject { get; private set; }
        internal AssociationAssembly.Result NativeResult { get; private set; }
        private CompanionOpening() { }

        private static string AssociationFor(VehicleProject requested, AssociationAssembly.Receipt latest, string receiptPath)
        {
            if (string.IsNullOrWhiteSpace(latest.SourceDocument))
                throw new InvalidDataException("missing_association: locate a companion receipt that records the source assembly.");
            if (ComponentAssignments.SameDocument(requested.FilePath, latest.SourceProject) &&
                ComponentAssignments.SameDocument(requested.SourceDocument, latest.SourceDocument)) return "source";
            var visited = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            for (var revision = latest; revision != null; revision = CompanionAssemblyLink.PreviousRevision(revision))
            {
                if (!visited.Add(Path.GetFullPath(revision.Assembly))) throw new InvalidDataException("Invalid companion revision cycle.");
                if (ComponentAssignments.SameDocument(requested.FilePath, revision.Project) &&
                    ComponentAssignments.SameDocument(requested.SourceDocument, revision.Assembly))
                    return revision == latest ? "current" : "previous";
            }
            // Older member splits retained a local snapshot without a previous-receipt
            // chain. Use the same verified root resolution as Locate existing companion.
            var snapshotPath = Path.Combine(Path.GetDirectoryName(requested.FilePath), "working-assembly.json");
            if (File.Exists(snapshotPath))
            {
                var snapshot = CompanionAssemblyLink.ReadIdentity(snapshotPath);
                if (ComponentAssignments.SameDocument(snapshot.Project, requested.FilePath) &&
                    ComponentAssignments.SameDocument(snapshot.Assembly, requested.SourceDocument) &&
                    ComponentAssignments.SameDocument(snapshot.SourceProject, latest.SourceProject) &&
                    ComponentAssignments.SameDocument(snapshot.SourceDocument, latest.SourceDocument) &&
                    ComponentAssignments.SameDocument(CompanionAssemblyLink.RootReceipt(snapshotPath, snapshot), receiptPath))
                    return "previous";
            }
            throw new InvalidDataException("unrelated_link: the selected project is outside this companion's revision history. Locate the original companion receipt.");
        }

        // Keep the reviewed inputs read-locked through activation. This saved-input
        // boundary can also be exercised without creating a native CAD session.
        private sealed class PinnedLink : IDisposable
        {
            private readonly List<IDisposable> pins = new List<IDisposable>();
            internal readonly SavedProjectOpening Request, Working;
            internal readonly AssociationAssembly.Receipt Latest;
            internal readonly string Path, Hash, Association;
            internal readonly WorkspaceLinkReview Review;

            internal PinnedLink(string projectPath, string expectedProjectSha256, string expectedReceiptSha256,
                string expectedProjectId, string expectedNamespace)
            {
                if (string.IsNullOrWhiteSpace(expectedProjectSha256))
                    throw new InvalidDataException("missing_project_pin: supply the reviewed project SHA-256.");
                try
                {
                    pins.Add(File.OpenRead(projectPath));
                    Request = SavedProjectOpening.Open(projectPath, expectedProjectId, expectedProjectSha256,
                        expectedNamespace: expectedNamespace);
                    Path = CompanionAssemblyLink.Find(Request.Project) ??
                        throw new InvalidOperationException("missing_link: create or link a companion assembly first.");
                    pins.Add(File.OpenRead(Path));
                    Hash = ModPackage.Hash(Path);
                    if (expectedReceiptSha256 != null && !string.Equals(Hash, expectedReceiptSha256, StringComparison.OrdinalIgnoreCase))
                        throw new InvalidDataException("stale_receipt: review the updated companion revision.");
                    Latest = CompanionAssemblyLink.Read(Path);
                    Association = AssociationFor(Request.Project, Latest, Path);
                    pins.Add(File.OpenRead(Latest.Project));
                    Working = SavedProjectOpening.Open(Latest.Project, requiredDocument: Latest.Assembly);
                }
                catch { Dispose(); throw; }
            }

            private void Pin(string path)
            {
                if (File.Exists(path)) pins.Add(File.OpenRead(path));
            }

            private SavedProjectOpening Project(string path, string document, string sha=null, string id=null, string space=null)
            {
                Pin(path);
                Pin(path+".profile.json");
                return SavedProjectOpening.Open(path,id,sha,requiredDocument:document,expectedNamespace:space);
            }

            // A working family can differ from the source's current selection.
            // Opening the source must also work when the working CAD file was lost.
            internal PinnedLink(string projectPath, string projectHash, string destination, string id, string space, int version)
            {
                if(version!=1 || (destination!="source" && destination!="current"))
                    throw new InvalidDataException("invalid_request: choose source or current with workspace link version 1.");
                if(string.IsNullOrWhiteSpace(projectHash))
                    throw new InvalidDataException("missing_project_pin: supply the reviewed project SHA-256.");
                try
                {
                    try { Request=Project(projectPath,null,projectHash,id,space); }
                    catch (InvalidDataException error) when (error.Message.StartsWith("stale_project:", StringComparison.Ordinal))
                    {
                        throw new InvalidDataException("stale_project: use Open saved project to reload the changed project before reviewing its links.", error);
                    }
                    Pin(Request.ProjectPath+".companion.json");
                    Path=CompanionAssemblyLink.Find(Request.Project);
                    SavedProjectOpening source=Request;
                    Association="unlinked";
                    if(Path!=null)
                    {
                        Pin(Path);
                        Latest=CompanionAssemblyLink.ReadIdentity(Path);
                        Hash=ModPackage.Hash(Path);
                        Association=AssociationFor(Request.Project,Latest,Path);
                        if(Association!="source") source=Project(Latest.SourceProject,Latest.SourceDocument);
                    }
                    string selected=null, selectedHash=null;
                    Working=source;
                    if(destination=="current")
                    {
                        Pin(source.ProjectPath+".companion.json");
                        selected=CompanionAssemblyLink.SelectedReceipt(source.ProjectPath) ??
                            throw new InvalidDataException("missing_link: use Locate existing companion on the source project.");
                        Pin(selected);
                        var choice=CompanionAssemblyLink.Read(selected);
                        if(!ComponentAssignments.SameDocument(choice.SourceProject,source.ProjectPath) ||
                            !ComponentAssignments.SameDocument(choice.SourceDocument,source.SourceDocument))
                            throw new InvalidDataException("unrelated_link: locate a companion belonging to this source project and assembly.");
                        if(!ComponentAssignments.SameDocument(CompanionAssemblyLink.RootReceipt(selected,choice),selected))
                            throw new InvalidDataException("stale_link: locate the original working folder instead of a revision snapshot.");
                        selectedHash=ModPackage.Hash(selected);
                        Working=Project(choice.Project,choice.Assembly);
                    }
                    if(!File.Exists(Working.SourceDocument))
                        throw new FileNotFoundException("missing_document: restore the reviewed assembly before opening it.",Working.SourceDocument);
                    Review=new WorkspaceLinkReview(destination,Association,Request,source,Working,Path,Hash,selected,selectedHash);
                }
                catch { Dispose(); throw; }
            }

            public void Dispose()
            {
                for (var index = pins.Count - 1; index >= 0; index--) pins[index].Dispose();
                pins.Clear();
            }
        }

        private static ModelDoc2 OpenAssembly(ISldWorks app, PinnedLink link, out string activePath, out string configuration)
        {
            var path = link.Working.SourceDocument;
            var previous = app.ActiveDoc as ModelDoc2;
            int error = 0, warning = 0;
            var alreadyOpen = app.GetOpenDocumentByName(path) as ModelDoc2;
            var document = alreadyOpen;
            try
            {
                document = document ?? app.OpenDoc6(path, (int)swDocumentTypes_e.swDocASSEMBLY,
                    (int)swOpenDocOptions_e.swOpenDocOptions_Silent, "", ref error, ref warning) as ModelDoc2;
                if (document == null || !ComponentAssignments.SameDocument(document.GetPathName(), path))
                    throw new IOException("Could not open the linked assembly " + path + " (" + error + ").");
                var active = app.ActivateDoc3(document.GetTitle(), false, 0, ref error);
                if (active == null || app.IsSame(app.ActiveDoc, document) != (int)swObjectEquality.swObjectSame)
                    throw new IOException("Could not activate the linked assembly " + path + " (" + error + ").");
                activePath = document.GetPathName();
                if (!ComponentAssignments.SameDocument(activePath, path))
                    throw new InvalidDataException("wrong_document: reopen the reviewed assembly " + path + ".");
                configuration = document.ConfigurationManager?.ActiveConfiguration?.Name;
                if (string.IsNullOrWhiteSpace(configuration) || configuration == "??Config??")
                    throw new InvalidDataException("missing_configuration: wait for the assembly configuration to load and retry.");
                return document;
            }
            catch
            {
                if (alreadyOpen == null && document != null && !document.GetSaveFlag()) app.CloseDoc(document.GetTitle());
                if (previous != null) app.ActivateDoc3(previous.GetTitle(), false, 0, ref error);
                throw;
            }
        }

        public static WorkspaceLinkReview ReviewWorkspace(string projectPath, string expectedProjectSha256,
            string destination, string expectedProjectId=null, string expectedNamespace=null, int version=1)
        {
            using var link=new PinnedLink(projectPath,expectedProjectSha256,destination,expectedProjectId,expectedNamespace,version);
            return link.Review;
        }

        private static bool SameRevision(SavedProjectOpening left, SavedProjectOpening right) =>
            ComponentAssignments.SameDocument(left.ProjectPath,right.ProjectPath) &&
            left.ProjectSha256==right.ProjectSha256 && left.ProfileSha256==right.ProfileSha256 &&
            left.ProjectId==right.ProjectId && left.VehicleNamespace==right.VehicleNamespace;

        public static WorkspaceLinkOpening OpenWorkspace(ISldWorks app, WorkspaceLinkReview reviewed)
        {
            PinnedCadProject.RequireOwningSta(app);
            if(reviewed==null) throw new InvalidDataException("missing_review: review the workspace link before opening it.");
            var request=reviewed.Request;
            using var link=new PinnedLink(request.ProjectPath,request.ProjectSha256,reviewed.Destination,
                request.ProjectId,request.VehicleNamespace,reviewed.Version);
            var current=link.Review;
            if(reviewed.Association!=current.Association || reviewed.FamilyReceipt!=current.FamilyReceipt ||
                reviewed.FamilySha256!=current.FamilySha256 || reviewed.SelectedReceipt!=current.SelectedReceipt ||
                reviewed.SelectedSha256!=current.SelectedSha256 || !SameRevision(request,current.Request) ||
                !SameRevision(reviewed.Source,current.Source) || !SameRevision(reviewed.Target,current.Target))
                throw new InvalidDataException("stale_link: reopen the Project page and review the source and companion again.");
            var document = OpenAssembly(app, link, out var path, out var configuration);
            return new WorkspaceLinkOpening(current, document, path, configuration);
        }

        public static CompanionOpening Open(ISldWorks app, string projectPath, string expectedProjectSha256,
            string expectedReceiptSha256 = null, string expectedProjectId = null, string expectedNamespace = null)
        {
            PinnedCadProject.RequireOwningSta(app);
            using var link = new PinnedLink(projectPath, expectedProjectSha256, expectedReceiptSha256,
                expectedProjectId, expectedNamespace);
            var model = OpenAssembly(app, link, out var path, out var configuration);
            return new CompanionOpening {
                RequestProject=link.Request.ProjectPath, RequestProjectSha256=link.Request.ProjectSha256, Association=link.Association,
                ReceiptPath=link.Path, ReceiptSha256=link.Hash, SourceDocument=link.Latest.SourceDocument, SourceProject=link.Latest.SourceProject,
                ActiveAssembly=path, ActiveConfiguration=configuration,
                WorkingProject=link.Working, NativeResult=new AssociationAssembly.Result {Document=model, Project=link.Working.Project, ReceiptPath=link.Path}
            };
        }
    }
}
