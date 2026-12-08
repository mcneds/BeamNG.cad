using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Security.Cryptography;
using System.Threading;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.Preparation
{
    // Begin retains the selected native references while the UI asks for a name and capture mode.
    public sealed class MountPointCapture
    {
        private readonly FrameSelection selection;
        private readonly MountAnchors resolver;
        private readonly MountAnchor[] picks;
        private readonly string document, configuration, componentId, projectPath;
        private readonly byte[] projectHash;
        private readonly int thread;
        private bool committed;
        public int Count => picks.Length;
        public bool CanUseMidpoint => Count == 2 && MountAnchors.CanCreateMidpoint(picks[0], picks[1]);

        public static MountPointCapture Begin(ISldWorks app, string projectPath, string document,
            string configuration, string componentId)
        {
            PinnedCadProject.RequireOwningSta(app);
            return new MountPointCapture(app, projectPath, document, configuration, componentId);
        }

        private MountPointCapture(ISldWorks app, string path, string document, string configuration, string componentId)
        {
            thread = Thread.CurrentThread.ManagedThreadId;
            this.document = document;
            this.configuration = configuration;
            this.componentId = componentId;
            projectPath = Path.GetFullPath(path);
            var project = VehicleProject.Load(projectPath);
            projectHash = project.OpenedSha256();
            var model = app.ActiveDoc as ModelDoc2;
            if (model == null || !ComponentAssignments.SameDocument(project.SourceDocument, document) ||
                !ComponentAssignments.SameDocument(model.GetPathName(), document))
                throw new InvalidOperationException("wrong_document: activate the saved assembly " + document + ".");
            selection = new FrameSelection(app, model);
            ValidateContext();
            var owner = project.Components.SingleOrDefault(component => component.Id == componentId);
            if (owner == null)
                throw new InvalidOperationException("missing_component: select a saved component in the requested project.");
            if (!string.IsNullOrEmpty(owner.Configuration) && owner.Configuration != configuration)
                throw new InvalidOperationException("wrong_configuration: activate the component configuration " + owner.Configuration + ".");
            resolver = new MountAnchors(app, model);
            picks = resolver.CapturePoints(owner);
        }

        private byte[] ProjectHash()
        {
            using var hash = SHA256.Create();
            using var input = File.OpenRead(projectPath);
            return hash.ComputeHash(input);
        }

        private void ValidateContext()
        {
            if (Thread.CurrentThread.ManagedThreadId != thread)
                throw new InvalidOperationException("wrong_thread: finish capture on the original SolidWorks thread.");
            try { selection.ValidateDocument(); }
            catch (InvalidOperationException error)
            {
                throw new InvalidOperationException("wrong_document: reactivate " + document + " and select the mount points again.", error);
            }
            if (selection.Configuration != configuration)
                throw new InvalidOperationException("wrong_configuration: activate " + configuration + " and select the mount points again.");
        }

        public MountCaptureReceipt Commit(string name, bool midpoint)
        {
            ValidateContext();
            if (committed) throw new InvalidOperationException("already_saved: inspect the previously returned anchor IDs.");
            if (midpoint && !CanUseMidpoint)
                throw new InvalidOperationException("invalid_midpoint: select two points on the same CAD component or two assembly datums.");
            return VehicleProject.WithProjectLock(projectPath, () => CommitUnderLock(name, midpoint));
        }

        private MountCaptureReceipt CommitUnderLock(string name, bool midpoint)
        {
            var project = VehicleProject.Load(projectPath);
            if (!project.OpenedSha256().SequenceEqual(projectHash))
                throw new InvalidOperationException("stale_project: reload the project and select the mount points again.");
            var points = midpoint ? new[] { resolver.CreateMidpoint(picks[0], picks[1]) }
                : picks.Select(point => point.CopyForResolution()).ToArray();
            if (!midpoint) foreach (var point in points) resolver.Update(point);
            var prefix = string.IsNullOrWhiteSpace(name) ? "Mount" : name.Trim();
            var names = new HashSet<string>(project.Anchors.Where(a => a.ComponentId == componentId).Select(a => a.Name),
                StringComparer.CurrentCultureIgnoreCase);
            var number = 1;
            foreach (var point in points)
            {
                if (points.Length == 1) point.Name = prefix;
                else do { point.Name = prefix + " " + number++; } while (!names.Add(point.Name));
            }
            ValidateContext();
            if (!ProjectHash().SequenceEqual(projectHash))
                throw new InvalidOperationException("stale_project: reload the project and select the mount points again.");
            project.Anchors.AddRange(points);
            project.Save();
            committed = true;
            return new MountCaptureReceipt(document, configuration, componentId, projectHash,
                points.Select(point => point.Id).ToArray());
        }
    }

    public sealed class MountCaptureReceipt
    {
        public int Version => 1;
        public string Operation => "component.captureMountPoints";
        public string Document { get; }
        public string Configuration { get; }
        public string ComponentId { get; }
        public string InputProjectSha256 { get; }
        private readonly string[] anchorIds;
        public string[] AnchorIds => (string[])anchorIds.Clone();

        internal MountCaptureReceipt(string document, string configuration, string component, byte[] inputHash, string[] ids)
        {
            Document = document;
            Configuration = configuration;
            ComponentId = component;
            InputProjectSha256 = BitConverter.ToString(inputHash).Replace("-", "").ToLowerInvariant();
            anchorIds = (string[])ids.Clone();
        }
    }
}
