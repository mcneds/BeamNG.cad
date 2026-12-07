using System;
using System.IO;
using System.Runtime.Serialization.Json;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.UI;

namespace BeamNG.Cad.Preparation
{
    public sealed class SavedProjectOpening
    {
        public int Version => 1;
        public string Operation => "project.openSaved";
        public string Selection { get; private set; } = "explicit";
        internal VehicleProject Project { get; private set; }
        public string ProjectId => Project.Identity.Id;
        public string VehicleNamespace => Project.Identity.Namespace;
        public string ProjectPath => Project.FilePath;
        public string ProjectSha256 { get; private set; }
        public string SourceDocument => Project.SourceDocument;
        public string ProfilePath => Project.ProfilePath;
        public string ProfileSha256 { get; private set; }
        public string ProfileSource => ProfileSha256 == null ? "defaults" : "saved";
        public string ProfileName { get; private set; }
        public string ProfileConfiguration { get; private set; }

        private SavedProjectOpening() { }

        public static SavedProjectOpening Open(string projectPath, string expectedId = null,
            string expectedProjectSha256 = null, string expectedProfileSha256 = null, string requiredDocument = null,
            string expectedNamespace = null)
        {
            if (string.IsNullOrWhiteSpace(projectPath) || !File.Exists(projectPath))
                throw new FileNotFoundException("missing_project: locate the saved vehicle project.", projectPath);
            var project = VehicleProject.Load(projectPath);
            // VehicleProject retains the exact loaded bytes for its stale-save guard.
            var projectHash = BitConverter.ToString(project.OpenedSha256()).Replace("-", "").ToLowerInvariant();
            CheckPin(expectedProjectSha256, projectHash, "stale_project");
            if ((expectedId != null && expectedId != project.Identity.Id)
                || (expectedNamespace != null && expectedNamespace != project.Identity.Namespace))
                throw new InvalidDataException("wrong_identity: review the project selected at this path.");
            if (string.IsNullOrWhiteSpace(project.SourceDocument))
                throw new InvalidDataException("missing_association: select a project with a saved source assembly.");
            if (requiredDocument != null && !ComponentAssignments.SameDocument(project.SourceDocument, requiredDocument))
                throw new InvalidDataException("wrong_document: activate the assembly belonging to this project: " + project.SourceDocument);

            // Hash and deserialize one profile buffer even if its path is replaced later.
            using var profileBytes = File.Exists(project.ProfilePath)
                ? new MemoryStream(File.ReadAllBytes(project.ProfilePath), false) : null;
            var profileHash = profileBytes == null ? null : ModPackage.Hash(profileBytes);
            CheckPin(expectedProfileSha256, profileHash, "stale_profile");
            if (profileBytes != null) profileBytes.Position = 0;
            var profile = profileBytes == null ? new ModProfile()
                : (ModProfile)new DataContractJsonSerializer(typeof(ModProfile)).ReadObject(profileBytes);
            return new SavedProjectOpening {
                Project = project, ProjectSha256 = projectHash, ProfileSha256 = profileHash,
                ProfileName = profile.Name, ProfileConfiguration = profile.Configuration
            };
        }

        public static SavedProjectOpening Resume(string document, string settingsPath = null)
        {
            if (string.IsNullOrWhiteSpace(document) || !File.Exists(document))
                throw new FileNotFoundException("missing_document: select the saved source assembly.", document);
            var result = new ExporterSettings(settingsPath).ResumeSaved(document);
            result.Selection = "assembly";
            return result;
        }

        private static void CheckPin(string expected, string actual, string blocker)
        {
            if (expected != null && !string.Equals(expected, actual, StringComparison.OrdinalIgnoreCase))
                throw new InvalidDataException(blocker + ": review the saved project and profile again.");
        }
    }
}
