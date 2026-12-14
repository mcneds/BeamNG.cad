using System;
using System.Collections.Generic;
using System.IO;
using BeamNG.Cad.FramePipeline;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.Preparation
{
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
            throw new InvalidDataException("unrelated_link: the selected project is outside this companion's revision history.");
        }

        // Keep the reviewed inputs read-locked through activation. This saved-input
        // boundary can also be exercised without creating a native CAD session.
        internal sealed class PinnedLink : IDisposable
        {
            private readonly List<IDisposable> pins = new List<IDisposable>();
            internal readonly SavedProjectOpening Request, Working;
            internal readonly AssociationAssembly.Receipt Latest;
            internal readonly string Path, Hash, Association;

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

            public void Dispose()
            {
                for (var index = pins.Count - 1; index >= 0; index--) pins[index].Dispose();
                pins.Clear();
            }
        }

        private static ModelDoc2 OpenAssembly(ISldWorks app, PinnedLink link)
        {
            var path = link.Latest.Assembly;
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
                return document;
            }
            catch
            {
                if (alreadyOpen == null && document != null && !document.GetSaveFlag()) app.CloseDoc(document.GetTitle());
                if (previous != null) app.ActivateDoc3(previous.GetTitle(), false, 0, ref error);
                throw;
            }
        }

        public static CompanionOpening Open(ISldWorks app, string projectPath, string expectedProjectSha256,
            string expectedReceiptSha256 = null, string expectedProjectId = null, string expectedNamespace = null)
        {
            PinnedCadProject.RequireOwningSta(app);
            using var link = new PinnedLink(projectPath, expectedProjectSha256, expectedReceiptSha256,
                expectedProjectId, expectedNamespace);
            var model = OpenAssembly(app, link);
            return new CompanionOpening {
                RequestProject=link.Request.ProjectPath, RequestProjectSha256=link.Request.ProjectSha256, Association=link.Association,
                ReceiptPath=link.Path, ReceiptSha256=link.Hash, SourceDocument=link.Latest.SourceDocument, SourceProject=link.Latest.SourceProject,
                ActiveAssembly=model.GetPathName(), ActiveConfiguration=model.ConfigurationManager.ActiveConfiguration.Name,
                WorkingProject=link.Working, NativeResult=new AssociationAssembly.Result {Document=model, Project=link.Working.Project, ReceiptPath=link.Path}
            };
        }
    }
}
