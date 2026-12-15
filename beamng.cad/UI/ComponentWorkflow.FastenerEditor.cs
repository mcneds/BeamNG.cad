using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Runtime.InteropServices;
using System.Runtime.Serialization;
using System.Threading.Tasks;
using System.Windows.Forms;
using System.Windows.Media.Media3D;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private FastenerEditor fastenerEditor;
        private VehicleProject fastenerProject;
        private string fastenerConfiguration;
        private bool fastenerGraphicsStopped, fastenerMarkersActive, changingFastenerViewport;

        private void OpenFastenerEditor(bool edit)
        {
            if (IsBusy) return;
            if (fastenerEditor != null)
            {
                RefreshFastenerEditor();
                if (fastenerEditor != null)
                {
                    if (fastenerEditor.WindowState == FormWindowState.Minimized)
                        fastenerEditor.WindowState = FormWindowState.Normal;
                    fastenerEditor.Activate();
                    return;
                }
            }
            if (!TryAttachmentConfiguration(out var configuration))
            {
                status.Text = "Activate the project assembly and configuration to edit fasteners.";
                return;
            }
            var existing = edit ? connections.SelectedItem as MountConnection : null;
            if (edit && existing == null)
            {
                status.Text = "Select a saved fastener to edit.";
                return;
            }

            sketchPointTools.Reset();
            var window = new FastenerEditor(FastenerOwners(configuration), existing, NativeFasteners,
                FindFastenerPoint(existing?.AnchorA), FindFastenerPoint(existing?.AnchorB), NextFastenerName())
                { ReviewedTemplate = !string.IsNullOrWhiteSpace(project.TemplateDefinitionPath) };
            var contextTimer = new Timer { Interval = 250 };

            window.PicksChanged += () => UpdateFastenerViewport(window);
            window.CaptureRequested += isParent => CaptureFastenerPoint(window,isParent);
            window.SaveRequested += () => SaveFastener(window);
            window.Disposed += (s, e) =>
            {
                contextTimer.Dispose();
                if (!ReferenceEquals(window, fastenerEditor)) return;
                StopFastenerViewport();
                fastenerEditor = null;
                fastenerProject = null;
                fastenerConfiguration = null;
                fastenerGraphicsStopped = false;
                if (!IsBusy && !IsDisposed && !Disposing) RefreshSavedAttachmentPreview();
            };
            contextTimer.Tick += (s, e) =>
            {
                if (!IsBusy && !FastenerContextMatches()) window.Close();
            };
            fastenerEditor = window;
            fastenerProject = project;
            fastenerConfiguration = configuration;
            RefreshSavedAttachmentPreview();
            var screen = Screen.FromControl(this).WorkingArea;
            window.StartPosition = FormStartPosition.Manual;
            window.Location = new Point(Math.Max(screen.Left, screen.Right - window.Width - 12), screen.Top + 40);
            window.Show(this);
            contextTimer.Start();
            UpdateFastenerViewport(window);
        }

        private bool FastenerContextMatches() => ReferenceEquals(project, fastenerProject) &&
            TryAttachmentConfiguration(out var active) && active == fastenerConfiguration;

        private bool NativeFasteners => project.JointWorkspace.Mode == "authored";

        private bool FastenerOwnerAvailable(ComponentDefinition owner, string configuration) =>
            owner != null && owner.Representation != "visual_only" &&
            (string.IsNullOrEmpty(owner.Configuration) || owner.Configuration == configuration) &&
            ComponentAssignments.State(project, owner, false) == "saved";

        private FastenerEditor.Owner[] FastenerOwners(string configuration)
        {
            var connected = new HashSet<string>(project.Connections.SelectMany(c => new[]{c.AnchorA, c.AnchorB}));
            var referenced = project.ReferencedMountAnchorIds();
            var anchors = project.Anchors.Where(a => (!project.IsRackAxisPoint(a.Id) || connected.Contains(a.Id)) &&
                (a.GeneratedSource != "auto_connect" || referenced.Contains(a.Id)) && FrameAttachments.SavedFastenerPosition(a))
                .ToLookup(a => a.ComponentId);
            var available = project.Components.Where(c => FastenerOwnerAvailable(c, configuration)).ToArray();
            var supported = SupportedFastenerParents(project,available);
            return available
                .Select(c => new FastenerEditor.Owner(c.Id, c.Name, c.Template == "calibrated_frame" || c.MvpRole == "frame",
                    c.FixedToFrame || c.WeldedToFrame, anchors[c.Id].ToArray())
                    { IsPanel = AutoConnectPanel(c), HasSupportedMounts = supported.Contains(c.Id) }).ToArray();
        }

        private static HashSet<string> SupportedFastenerParents(VehicleProject project, ComponentDefinition[] available)
        {
            var supported = new HashSet<string>(available.Where(c => c.Template == "calibrated_frame").Select(c => c.Id));
            if (supported.Count != 1 || project.JointWorkspace.Mode != "authored") return new HashSet<string>();
            var physical = new HashSet<string>(available.Select(c => c.Id));
            var groups = FrameAttachments.SavedFastenerLinks(project,physical,out _).GroupBy(l => l.Child)
                .Where(g => g.All(l => l.Issue == null)).ToArray();
            int previous;
            do
            {
                previous = supported.Count;
                foreach (var group in groups.Where(g => !supported.Contains(g.Key)))
                {
                    var points = group.Where(l => supported.Contains(l.Parent)).Select(l => l.Position).ToArray();
                    if (HasSpanningSites(points)) supported.Add(group.Key);
                }
            } while (previous != supported.Count);
            return supported;
        }

        private static bool HasSpanningSites(double[][] points)
        {
            if (points.Length < 3) return false;
            var first = points[0];
            var directions = points.Skip(1).Select(p => new Vector3D(p[0]-first[0],p[1]-first[1],p[2]-first[2])).ToArray();
            var axis = directions.OrderByDescending(v => v.LengthSquared).First();
            return axis.Length > 1e-8 && directions.Any(v => Vector3D.CrossProduct(axis,v).Length > axis.Length * 1e-8);
        }

        private void RefreshFastenerEditor()
        {
            var window = fastenerEditor;
            if (window == null || window.IsDisposed || IsBusy) return;
            if (!FastenerContextMatches())
            {
                window.Close();
                return;
            }
            window.ReviewedTemplate = !string.IsNullOrWhiteSpace(project.TemplateDefinitionPath);
            window.ConfigureOwners(FastenerOwners(fastenerConfiguration), NativeFasteners);
        }

        private void UpdateFastenerEditorBusy()
        {
            var window = fastenerEditor;
            if (window == null || window.IsDisposed) return;
            window.SetBusy(IsBusy);
            if (IsBusy) StopFastenerViewport();
            else RefreshFastenerEditor();
        }

        private void UpdateFastenerViewport(FastenerEditor window)
        {
            if (window.IsDisposed || !ReferenceEquals(window, fastenerEditor) || IsBusy || fastenerGraphicsStopped) return;
            if (!FastenerContextMatches())
            {
                window.Close();
                return;
            }

            var markers = new List<MountPointMarker>();
            Mark(window.ParentOwner, window.ParentPointId, true);
            Mark(window.ChildOwner, window.ChildPointId, false);
            if (markers.Count == 0)
            {
                StopFastenerViewport();
                window.SetViewportStatus("Choose a component with saved points to show its markers.");
                return;
            }
            changingFastenerViewport = true;
            try
            {
                window.SetViewportStatus(window.PickParent == null
                    ? "Use Pick parent or Pick child to change a point."
                    : "Click a " + (window.PickParent == true ? "parent" : "child") +
                        " marker to pick. Use the SolidWorks view controls to orbit, pan or zoom.");
                sketchPointTools.ShowMountPoints(markers, ids =>
                {
                    if (!ReferenceEquals(window, fastenerEditor) || IsBusy) return;
                    if (FastenerContextMatches()) window.Pick(ids);
                    else window.Close();
                });
                fastenerMarkersActive = sketchPointTools.ShowingMountPoints;
            }
            catch (Exception error) when (error is COMException || error is InvalidOperationException || error is NotSupportedException)
            {
                fastenerGraphicsStopped = true;
                StopFastenerViewport();
                window.SetViewportStatus("Viewport picking unavailable. Use the filtered point lists. " + error.Message);
            }
            finally { changingFastenerViewport = false; }

            void Mark(FastenerEditor.Owner owner, string selected, bool parent)
            {
                if (owner == null) return;
                var candidates = new HashSet<string>(window.CandidatePoints(parent).Select(point => point.Id));
                var visible = window.CandidatePoints(parent).Concat(owner.Points.Where(point => point.Id == selected))
                    .GroupBy(point => point.Id).Select(group => group.First());
                foreach (var point in visible)
                    markers.Add(new MountPointMarker
                    {
                        Id = point.Id,
                        Position = AxisMapping.ToCad(point.Position, AxisMapping.Standard),
                        Parent = parent,
                        Selected = selected == point.Id,
                        Pickable = window.PickParent == parent && candidates.Contains(point.Id)
                    });
            }
        }

        private void StopFastenerViewport()
        {
            fastenerMarkersActive = false;
            sketchPointTools.StopMountPoints();
        }

        private void FastenerViewportChanged()
        {
            if (changingFastenerViewport || !fastenerMarkersActive || sketchPointTools.ShowingMountPoints) return;
            fastenerMarkersActive = false;
            fastenerGraphicsStopped = true;
            fastenerEditor?.SetViewportStatus("Viewport picking stopped. Use the filtered point lists.");
        }

        private void ReportSketchPointFailure(string message)
        {
            if (fastenerEditor == null) status.Text = message;
            else fastenerEditor.SetViewportStatus(sketchPointTools.ShowingMountPoints
                ? message : "Viewport picking stopped. Use the filtered point lists. " + message);
        }

        private void RunSketchPointTool(Action change)
        {
            if (fastenerEditor == null) Run(() => { change(); return Task.CompletedTask; });
            else
            {
                jointsPanel.SetSketchTools(sketchPointTools.Showing, sketchPointTools.Filtering, sketchPointTools.IncludeLineEndpoints);
                status.Text = "Close the fastener editor to change sketch point tools.";
            }
        }

        private string NextFastenerName()
        {
            var names = new HashSet<string>(project.Connections.Select(c => c.Name), StringComparer.OrdinalIgnoreCase);
            var name = "Fastener";
            for (var number = 2; names.Contains(name); number++) name = "Fastener " + number;
            return name;
        }

        private void SaveFastener(FastenerEditor window)
        {
            if (IsBusy || window.IsDisposed || !ReferenceEquals(window, fastenerEditor)) return;
            if (!FastenerContextMatches()) { window.Close(); return; }
            var persisted = false;
            try
            {
                if (!ResolveDraft() || IsBusy || window.IsDisposed) return;
                if (!FastenerContextMatches()) { window.Close(); return; }
                var draft = window.Draft();
                var parent = ValidateFastenerPoint(draft.AnchorA, window.ParentOwnerId, "parent",window.CapturedPoint(true));
                var child = ValidateFastenerPoint(draft.AnchorB, window.ChildOwnerId, "child",window.CapturedPoint(false));
                var owners = FastenerOwners(fastenerConfiguration);
                var issue = FastenerEditor.PairIssue(owners.FirstOrDefault(o => o.Id == parent.ComponentId),
                    owners.FirstOrDefault(o => o.Id == child.ComponentId), parent, child);
                if (issue != null) throw new InvalidOperationException(issue);
                if (string.IsNullOrWhiteSpace(draft.Name)) draft.Name = NextFastenerName();

                var originals = project.Connections;
                if(originals.Any(c=>c.Id!=draft.Id&&((c.AnchorA==draft.AnchorA&&c.AnchorB==draft.AnchorB)||
                    (c.AnchorA==draft.AnchorB&&c.AnchorB==draft.AnchorA))))
                    throw new InvalidOperationException("These two saved mounting points already have a fastener.");
                var updated = new List<MountConnection>(originals);
                var replacedEnds=new HashSet<string>();
                if (window.IsEditing)
                {
                    var index = updated.FindIndex(c => c.Id == window.ConnectionId);
                    if (index < 0) throw new InvalidOperationException("This fastener was removed. Open a saved fastener to edit.");
                    var original = updated[index];
                    draft.GeneratedSource = original.GeneratedSource;
                    draft.GeneratedKey = original.GeneratedKey;
                    draft.GeneratedHash = original.GeneratedHash;
                    if(draft.AnchorA==original.AnchorA&&draft.AnchorB==original.AnchorB)
                    {
                        draft.SupportPosition = original.SupportPosition;
                        draft.Normal = original.Normal;
                    }
                    else replacedEnds.UnionWith(new[]{original.AnchorA,original.AnchorB});
                    draft.UserEdited = original.UserEdited || original.GeneratedSource != "auto_connect" ||
                        !original.SameProposalSettings(draft);
                    updated[index] = draft;
                }
                else updated.Add(draft);
                var previousAnchors=project.Anchors;
                project.Connections = updated;
                var used=project.ReferencedMountAnchorIds();
                project.Anchors = previousAnchors.Where(a=>a.GeneratedSource!="auto_connect"||!replacedEnds.Contains(a.Id)||used.Contains(a.Id))
                    .Concat(new[]{parent,child}.Where(point=>!previousAnchors.Any(a=>a.Id==point.Id))).ToList();
                try { PersistProject(); }
                catch { project.Connections = originals; project.Anchors=previousAnchors; throw; }
                persisted = true;

                var message = "Saved " + draft.Name + ".";
                if (!window.IsEditing)
                {
                    window.ContinueAfterSave(NextFastenerName());
                    window.SetFeedback(message + " Pick the next parent point.");
                }
                RefreshLists();
                if (window.IsEditing) window.Close();
                ProjectChanged?.Invoke();
                status.Text = message;
            }
            catch (Exception error) when (error is InvalidOperationException || error is COMException ||
                error is IOException || error is UnauthorizedAccessException || error is SerializationException)
            {
                var message = (persisted ? "Fastener saved. Refresh failed. " : "") + error.Message;
                if (window.IsDisposed) status.Text = message;
                else window.SetFeedback(message, error: true);
            }
        }

        private void CaptureFastenerPoint(FastenerEditor window,bool isParent)
        {
            if(IsBusy||!ReferenceEquals(window,fastenerEditor)||!FastenerContextMatches())return;
            try
            {
                var ownerId=isParent?window.ParentOwnerId:window.ChildOwnerId;
                var group=project.Components.FirstOrDefault(c=>c.Id==ownerId);
                if(!FastenerOwnerAvailable(group,fastenerConfiguration))throw new InvalidOperationException("Choose a component with saved physical CAD.");
                var service=new MountAnchors(app,model);
                var side=isParent?"parent":"child";
                var point=service.Capture(group,NextFastenerName()+" "+side);
                window.SetCapturedPoint(isParent,point);
                window.SetFeedback("Captured the "+side+" point for this fastener.");
            }
            catch(Exception error) when(error is InvalidOperationException||error is COMException)
            { window.SetFeedback(error.Message,error:true); }
        }

        private MountAnchor ValidateFastenerPoint(string id, string ownerId, string side,MountAnchor captured)
        {
            var anchor = captured?.Id==id?captured:FindFastenerPoint(id);
            if (!FrameAttachments.SavedFastenerPosition(anchor) || anchor.ComponentId != ownerId ||
                !FastenerOwnerAvailable(project.Components.FirstOrDefault(c => c.Id == ownerId), fastenerConfiguration))
                throw new InvalidOperationException("The " + side + " point is unavailable. Repair it or choose another saved point.");
            if (anchor.References?.Count>0)new MountAnchors(app,model).Update(anchor);
            return anchor;
        }
    }
}
