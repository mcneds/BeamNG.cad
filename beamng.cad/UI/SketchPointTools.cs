using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Drawing;
using System.Linq;
using System.Runtime.InteropServices;
using System.Windows.Forms;
using SolidWorks.Interop.sldworks;
using SolidWorks.Interop.swconst;

namespace BeamNG.Cad.UI
{
    internal sealed class MountPointMarker
    {
        internal string Id;
        internal double[] Position;
        internal bool Parent, Selected, Pickable;
    }

    internal sealed class SketchPointTools : IDisposable
    {
        private const int Sketches = (int)swUserPreferenceToggle_e.swDisplaySketches;
        private const int NoOption = (int)swUserPreferenceOption_e.swDetailingNoOptionSpecified;
        private static readonly int[] PointFilters = { (int)swSelectType_e.swSelSKETCHPOINTS, (int)swSelectType_e.swSelEXTSKETCHPOINTS };
        private readonly ISldWorks app;
        private readonly ModelDoc2 model;
        private readonly Control owner;
        private readonly Timer timer = new Timer { Interval = 80 };
        private readonly List<Marker> markers = new List<Marker>();
        private DAssemblyDocEvents_Event documentEvents;
        private DModelViewEvents_Event viewEvents;
        private ModelView view;
        private MarkerInput input;
        private readonly List<SketchPointGraphics> renderers = new List<SketchPointGraphics>();
        private ProjectedMarker[] projection = Array.Empty<ProjectedMarker>();
        private PointF[] framePositions = Array.Empty<PointF>();
        private bool[] frameSelection = Array.Empty<bool>();
        private SketchPointGraphics.MarkerShape[] frameShapes = Array.Empty<SketchPointGraphics.MarkerShape>();
        private int drawnCount;
        private int markerGeneration;
        private Action<string[]> mountPicked;
        private string mountConfiguration;
        private bool rendered, rendering, releasingGraphics;
        private long startupDeadline;
        private string graphicsError;
        private int displayMode, stamp;
        private bool faded, sketchesHidden, filterWasApplied, displayApplied;
        private int[] previousFilters;
        private bool stopping, updating;
        private bool cleanupPending;

        private sealed class Marker
        {
            internal byte[] Reference;
            internal double[] Position;
            internal bool Selected;
            internal bool LineEndpointOnly;
            internal string MountId;
            internal SketchPointGraphics.MarkerShape Shape;
            internal bool Pickable;
        }

        private struct ProjectedMarker
        {
            internal Marker Marker;
            internal PointF Pixel;
            internal double Depth;
        }

        public SketchPointTools(ISldWorks app, ModelDoc2 model, Control owner)
        {
            this.app = app;
            this.model = model;
            this.owner = owner;
            timer.Tick += (sender, args) => Update();
        }

        private bool ViewportActive => input != null;
        private string ViewLabel => mountPicked == null ? "Sketch points view" : "Fastener point picking";
        public bool Showing => ViewportActive && mountPicked == null;
        internal bool ShowingMountPoints => ViewportActive && mountPicked != null;
        public bool Filtering => previousFilters != null;
        public bool IncludeLineEndpoints { get; private set; }
        public event Action Changed;
        public event Action<string> Failed;

        public void ShowPoints(bool enabled)
        {
            if (enabled == Showing) return;
            if (enabled && ShowingMountPoints) throw new InvalidOperationException("Close the fastener editor before showing sketch points.");
            if (!enabled)
            {
                RestoreView();
                UpdateControls();
                return;
            }
            var extension = model.Extension;
            if (model.SketchManager.ActiveSketch != null)
                throw new InvalidOperationException("Finish editing the 3D sketch to use Sketch points view.");
            if (!extension.GetUserPreferenceToggle(Sketches, NoOption) ||
                extension.GetUserPreferenceToggle((int)swUserPreferenceToggle_e.swViewDisplayHideAllTypes, NoOption))
                throw new InvalidOperationException("Enable View > Hide/Show > Sketches in SolidWorks first.");
            try
            {
                ReadMarkers();
                if (!markers.Any(IsIncluded))
                    throw new InvalidOperationException(markers.Count > 0
                        ? "Enable Include line endpoints to show points from this sketch."
                        : "Show a 3D sketch with sketch points, circles or straight lines first.");
                StartViewport();
            }
            catch
            {
                RestoreView();
                throw;
            }
            finally { UpdateControls(); }
        }

        internal void ShowMountPoints(IReadOnlyList<MountPointMarker> points, Action<string[]> picked)
        {
            if (points.Count == 0)
            {
                StopMountPoints();
                return;
            }
            if (picked == null) throw new ArgumentNullException(nameof(picked));
            if (!ShowingMountPoints) Reset();
            try
            {
                if (model.SketchManager.ActiveSketch != null)
                    throw new InvalidOperationException("Finish editing the sketch before picking fastener points.");
                if (cleanupPending || !CadContextMatches() || ViewportActive && !ViewMatches())
                    throw new InvalidOperationException("The SolidWorks view or CAD context changed. Reopen the fastener editor to pick updated points.");
                drawnCount = 0;
                markerGeneration++;
                markers.Clear();
                foreach (var point in points)
                    markers.Add(new Marker
                    {
                        MountId = point.Id,
                        Position = point.Position,
                        Shape = point.Parent ? SketchPointGraphics.MarkerShape.Parent : SketchPointGraphics.MarkerShape.Child,
                        Selected = point.Selected,
                        Pickable = point.Pickable
                    });
                mountPicked = picked;
                if (ViewportActive)
                {
                    ResizeBuffers();
                    model.GraphicsRedraw2();
                }
                else
                {
                    mountConfiguration = CurrentConfiguration();
                    if (string.IsNullOrWhiteSpace(mountConfiguration) || mountConfiguration == "??Config??")
                        throw new InvalidOperationException("Activate an assembly configuration before picking fastener points.");
                    StartViewport();
                }
            }
            catch
            {
                RestoreView();
                throw;
            }
            finally { UpdateControls(); }
        }

        internal void StopMountPoints()
        {
            if (ShowingMountPoints) Reset();
        }

        private void StartViewport()
        {
            view = model.ActiveView as ModelView;
            if (view == null) throw new InvalidOperationException("Open the assembly graphics view first.");
            displayMode = view.DisplayMode;
            input = new MarkerInput(new IntPtr(view.GetViewHWndx64()), ViewLabel, HitTest, QueuePick);
            ResizeBuffers();
            stamp = model.GetUpdateStamp();
            startupDeadline = Stopwatch.GetTimestamp() + Stopwatch.Frequency;
            viewEvents = view;
            viewEvents.GraphicsRenderPostNotify += RenderMarkers;
            model.GraphicsRedraw2();
            CompleteStartup();
        }

        private void ResizeBuffers()
        {
            if (projection.Length >= markers.Count) return;
            projection = new ProjectedMarker[markers.Count];
            framePositions = new PointF[markers.Count];
            frameSelection = new bool[markers.Count];
            frameShapes = new SketchPointGraphics.MarkerShape[markers.Count];
        }

        public void FilterSelection(bool enabled)
        {
            if (enabled == Filtering) return;
            if (enabled && ShowingMountPoints) throw new InvalidOperationException("Close the fastener editor before filtering sketch point selection.");
            if (!enabled)
            {
                RestoreFilters();
                UpdateControls();
                return;
            }
            filterWasApplied = app.GetApplySelectionFilter();
            previousFilters = app.GetSelectionFilters() as int[] ?? Array.Empty<int>();
            try
            {
                if (previousFilters.Length > 0) app.SetSelectionFilters(previousFilters, false);
                app.SetSelectionFilters(PointFilters, true);
                app.SetApplySelectionFilter(true);
            }
            catch
            {
                RestoreFilters();
                throw;
            }
            finally { UpdateControls(); }
        }

        public void SetIncludeLineEndpoints(bool enabled)
        {
            if (enabled == IncludeLineEndpoints) return;
            IncludeLineEndpoints = enabled;
            try
            {
                if (Showing)
                {
                    drawnCount = 0;
                    model.GraphicsRedraw2();
                }
            }
            finally { Changed?.Invoke(); }
        }

        private bool IsIncluded(Marker marker) => IncludeLineEndpoints || !marker.LineEndpointOnly;

        private void ReadMarkers()
        {
            var seen = new Dictionary<string, Marker>();
            ReadFeatures((Feature)model.FirstFeature(), null, seen);
            var assembly = (AssemblyDoc)model;
            foreach (var component in (assembly.GetComponents(false) as object[] ?? Array.Empty<object>()).OfType<Component2>())
            {
                if (component.IsHidden(true) || component.GetModelDoc2() == null) continue;
                var visible = true;
                for (var parent = component.GetParent(); parent != null; parent = parent.GetParent())
                    if (parent.IsHidden(true)) { visible = false; break; }
                if (visible) ReadFeatures(component.FirstFeature(), component.GetTotalTransform(true) ?? component.Transform2, seen);
            }
        }

        private void ReadFeatures(Feature first, MathTransform transform, Dictionary<string, Marker> seen, bool subfeatures = false)
        {
            for (var feature = first; feature != null; feature = subfeatures ? (Feature)feature.GetNextSubFeature() : (Feature)feature.GetNextFeature())
            {
                var type = feature.GetTypeName2();
                // Component features are traversed with their instance transform.
                if (type == "Reference" || type == "ReferencePattern") continue;
                if (type == "3DProfileFeature" && !feature.IsSuppressed() &&
                    feature.Visible == (int)swVisibilityState_e.swVisibilityStateShown && feature.GetSpecificFeature2() is Sketch sketch)
                {
                    foreach (var point in (sketch.GetSketchPoints2() as object[] ?? Array.Empty<object>()).OfType<SketchPoint>())
                        if (point.Type == (int)swSketchPointType_e.swSketchPointType_User) AddMarker(point, transform, seen);
                    foreach (var segment in sketch.GetSketchSegments() as object[] ?? Array.Empty<object>())
                    {
                        if (segment is SketchArc arc && arc.IsCircle() != 0 && arc.GetCenterPoint2() is SketchPoint center)
                            AddMarker(center, transform, seen);
                        else if (segment is SketchLine line)
                        {
                            if (line.GetStartPoint2() is SketchPoint start) AddMarker(start, transform, seen, lineEndpointOnly: true);
                            if (line.GetEndPoint2() is SketchPoint end) AddMarker(end, transform, seen, lineEndpointOnly: true);
                        }
                    }
                }
                ReadFeatures((Feature)feature.GetFirstSubFeature(), transform, seen, true);
            }
        }

        private void AddMarker(SketchPoint point, MathTransform transform, Dictionary<string, Marker> seen, bool lineEndpointOnly = false)
        {
            var reference = model.Extension.GetPersistReference3(point) as byte[];
            if (reference == null || reference.Length == 0) return;
            var key = Convert.ToBase64String(reference);
            if (seen.TryGetValue(key, out var existing))
            {
                existing.LineEndpointOnly &= lineEndpointOnly;
                return;
            }
            var position = new[] { point.X, point.Y, point.Z };
            if (transform != null)
            {
                var math = (MathUtility)app.GetMathUtility();
                var local = (MathPoint)math.CreatePoint(position);
                position = (double[])((MathPoint)local.MultiplyTransform(transform)).ArrayData;
            }
            var marker = new Marker { Reference = reference, Position = position, LineEndpointOnly = lineEndpointOnly };
            seen.Add(key, marker);
            markers.Add(marker);
        }

        private void CompleteStartup()
        {
            if (graphicsError != null) throw new InvalidOperationException(graphicsError);
            if (!rendered)
            {
                if (Stopwatch.GetTimestamp() >= startupDeadline)
                    throw new InvalidOperationException(ShowingMountPoints
                        ? "Fastener point picking needs a synchronized SolidWorks graphics frame."
                        : "Sketch points view needs a synchronized SolidWorks graphics frame. Select sketch points only is still available.");
                return;
            }
            if (displayApplied) return;
            var extension = model.Extension;
            if (Showing)
            {
                sketchesHidden = extension.SetUserPreferenceToggle(Sketches, NoOption, false);
                if (!sketchesHidden) throw new InvalidOperationException("SolidWorks could not hide the sketch linework.");
            }
            displayApplied = true;
            view.DisplayMode = (int)swViewDisplayMode_e.swViewDisplayMode_Shaded;
            faded = extension.SetTopLevelTransparency(true);
            if (!faded) Failed?.Invoke(ViewLabel + " is active. SolidWorks could not fade the assembly.");
            model.GraphicsRedraw2();
            stamp = model.GetUpdateStamp();
        }

        private int RenderMarkers()
        {
            if (releasingGraphics)
            {
                renderers.RemoveAll(renderer => renderer.Release());
                return 0;
            }
            if (rendering || stopping || cleanupPending || !ViewportActive || graphicsError != null) return 0;
            rendering = true;
            drawnCount = 0;
            try
            {
                var size = input.ViewSize;
                if (size.Width == 0 || size.Height == 0) return 0;
                if (SketchPointGraphics.wglGetCurrentContext() == IntPtr.Zero)
                {
                    if (rendered) graphicsError = "SolidWorks stopped providing a graphics frame for " + ViewLabel + ".";
                    return 0;
                }
                var renderer = renderers.Find(candidate => candidate.IsCurrent);
                if (renderer == null)
                {
                    renderer = new SketchPointGraphics();
                    renderers.Add(renderer);
                }
                var count = 0;
                foreach (var marker in markers)
                {
                    if (!IsIncluded(marker)) continue;
                    var point = marker.Position;
                    view.ProjectModelPoint(point[0], point[1], point[2], out var x, out var y, out var z);
                    if (double.IsNaN(x) || double.IsNaN(y) || double.IsNaN(z) || double.IsInfinity(z) ||
                        x < 0 || x >= size.Width || y < 0 || y >= size.Height) continue;
                    projection[count++] = new ProjectedMarker { Marker = marker, Pixel = new PointF((float)x, (float)y), Depth = z };
                }
                // Draw nearer points last so overlapping markers and picking agree.
                Array.Sort(projection, 0, count, FartherFirst);
                for (var i = 0; i < count; i++)
                {
                    framePositions[i] = projection[i].Pixel;
                    frameSelection[i] = projection[i].Marker.Selected;
                    frameShapes[i] = projection[i].Marker.Shape;
                }
                renderer.Draw(framePositions, frameSelection, frameShapes, count, size);
                drawnCount = count;
                rendered = true;
            }
            catch (Exception error) when (error is COMException || error is NotSupportedException || error is InvalidOperationException)
            {
                graphicsError = ViewLabel + " cannot draw in the current SolidWorks graphics mode. " + error.Message;
            }
            finally { rendering = false; }
            return 0;
        }

        private static readonly IComparer<ProjectedMarker> FartherFirst =
            Comparer<ProjectedMarker>.Create((left, right) => right.Depth.CompareTo(left.Depth));

        private static float DistanceSquared(PointF point, Point pixel)
        {
            var x = point.X - pixel.X;
            var y = point.Y - pixel.Y;
            return x * x + y * y;
        }

        private static bool IsHit(ProjectedMarker candidate, Point pixel)
        {
            var marker = candidate.Marker;
            if (marker.MountId != null && !marker.Pickable) return false;
            var radius = SketchPointGraphics.MarkerRadius(marker.Shape) + 1;
            if (marker.Shape == SketchPointGraphics.MarkerShape.Child)
                return Math.Abs(candidate.Pixel.X - pixel.X) + Math.Abs(candidate.Pixel.Y - pixel.Y) <= radius;
            // Pick a parent ring by its center as well as its outline.
            return DistanceSquared(candidate.Pixel, pixel) <= radius * radius;
        }

        private Marker HitTest(Point pixel)
        {
            var best = float.PositiveInfinity;
            Marker hit = null;
            for (var i = 0; i < drawnCount; i++)
            {
                if (!IsHit(projection[i], pixel)) continue;
                var distance = DistanceSquared(projection[i].Pixel, pixel);
                if (distance > best) continue;
                best = distance;
                hit = projection[i].Marker;
            }
            return hit;
        }

        private string[] MountHits(Point pixel) => projection.Take(drawnCount)
            .Where(candidate => candidate.Marker.MountId != null && IsHit(candidate, pixel))
            .OrderBy(candidate => DistanceSquared(candidate.Pixel, pixel))
            .ThenBy(candidate => candidate.Depth)
            .Select(candidate => candidate.Marker.MountId).Distinct().ToArray();

        private void QueuePick(Marker marker, bool append, Point pixel)
        {
            var viewport = input;
            if (!owner.IsHandleCreated || owner.IsDisposed) return;
            var generation = markerGeneration;
            var mountIds = marker.MountId == null ? null : MountHits(pixel);
            try
            {
                owner.BeginInvoke((Action)(() =>
                {
                    if (input != viewport || markerGeneration != generation || cleanupPending || graphicsError != null || !IsIncluded(marker)) return;
                    if (mountIds == null) Pick(marker, append);
                    else PickMount(mountIds);
                }));
            }
            catch (InvalidOperationException)
            {
                // The owning window can close between the native input event and dispatch.
            }
        }

        private void PickMount(string[] ids)
        {
            try
            {
                if (!CadContextMatches() || !ViewMatches())
                {
                    StopMountPoints();
                    Failed?.Invoke("The SolidWorks view or CAD context changed. Reopen the fastener editor to pick updated points.");
                    return;
                }
                if (ids.Length > 0) mountPicked?.Invoke(ids);
            }
            catch (Exception error) when (error is COMException || error is InvalidOperationException)
            {
                StopMountPoints();
                Failed?.Invoke(error.Message);
            }
        }

        private void Pick(Marker marker, bool append)
        {
            try
            {
                if (model.GetUpdateStamp() != stamp)
                {
                    Reset();
                    Failed?.Invoke("CAD changed. Reopen Sketch points view to pick from the updated sketch.");
                    return;
                }
                var point = model.Extension.GetObjectByPersistReference3(marker.Reference, out var error) as SketchPoint;
                var selection = (SelectionMgr)model.SelectionManager;
                if (point == null || error != 0 || !point.Select4(append, selection.CreateSelectData()))
                    throw new InvalidOperationException("SolidWorks could not select this sketch point.");
                if (!append) foreach (var item in markers) item.Selected = false;
                marker.Selected = !marker.Selected;
                model.GraphicsRedraw2();
            }
            catch (Exception error) when (error is COMException || error is InvalidOperationException)
            { Failed?.Invoke(error.Message); }
        }

        private string CurrentConfiguration() => model.ConfigurationManager?.ActiveConfiguration?.Name;

        private bool CadContextMatches()
        {
            var active = app.ActiveDoc;
            return active != null &&
                (ReferenceEquals(active, model) || app.IsSame(active, model) == (int)swObjectEquality.swObjectSame) &&
                model.SketchManager.ActiveSketch == null &&
                (!ViewportActive || model.GetUpdateStamp() == stamp) &&
                (!ShowingMountPoints || string.Equals(CurrentConfiguration(), mountConfiguration, StringComparison.Ordinal));
        }

        private bool ViewMatches() => model.ActiveView is ModelView activeView &&
            new IntPtr(activeView.GetViewHWndx64()) == input?.Handle;

        private void Update()
        {
            if (updating || stopping) return;
            updating = true;
            try
            {
                if (cleanupPending)
                {
                    var wasPicking = ShowingMountPoints;
                    cleanupPending = false;
                    Reset();
                    if (wasPicking) Failed?.Invoke("Viewport picking paused for the SolidWorks save.");
                    return;
                }
                if (!CadContextMatches())
                {
                    var wasPicking = ShowingMountPoints;
                    Reset();
                    if (wasPicking) Failed?.Invoke("CAD changed. Reopen the fastener editor to pick updated points.");
                    return;
                }
                if (!ViewportActive || rendering) return;
                if (!ViewMatches())
                {
                    var wasPicking = ShowingMountPoints;
                    Reset();
                    if (wasPicking) Failed?.Invoke("The SolidWorks view changed. Restart viewport picking in the active view.");
                    return;
                }
                CompleteStartup();
                if (Showing && markers.Any(m => m.Selected) && ((SelectionMgr)model.SelectionManager).GetSelectedObjectCount2(-1) == 0)
                {
                    foreach (var marker in markers) marker.Selected = false;
                    model.GraphicsRedraw2();
                }
            }
            catch (Exception error) when (error is COMException || error is InvalidOperationException)
            {
                try { RestoreView(); }
                catch (COMException restoreError) { Failed?.Invoke(restoreError.Message); }
                UpdateControls();
                Failed?.Invoke(error.Message);
            }
            finally { updating = false; }
        }

        private void RestoreView()
        {
            try
            {
                try
                {
                    if (viewEvents != null)
                    {
                        releasingGraphics = true;
                        try { if (renderers.Count > 0) model.GraphicsRedraw2(); }
                        finally
                        {
                            releasingGraphics = false;
                            viewEvents.GraphicsRenderPostNotify -= RenderMarkers;
                        }
                    }
                }
                finally
                {
                    try { input?.Dispose(); }
                    finally { RestoreNativeView(); }
                }
            }
            finally
            {
                input = null;
                view = null;
                viewEvents = null;
                mountPicked = null;
                mountConfiguration = null;
                faded = sketchesHidden = displayApplied = rendered = false;
                graphicsError = null;
                drawnCount = 0;
                projection = Array.Empty<ProjectedMarker>();
                framePositions = Array.Empty<PointF>();
                frameSelection = Array.Empty<bool>();
                frameShapes = Array.Empty<SketchPointGraphics.MarkerShape>();
                markers.Clear();
            }
        }

        private void RestoreNativeView()
        {
            try
            {
                if (faded) model.Extension.SetTopLevelTransparency(false);
            }
            finally
            {
                try
                {
                    if (sketchesHidden) model.Extension.SetUserPreferenceToggle(Sketches, NoOption, true);
                }
                finally
                {
                    if (displayApplied && view != null)
                    {
                        view.DisplayMode = displayMode;
                        model.GraphicsRedraw2();
                    }
                }
            }
        }

        private void RestoreFilters()
        {
            if (previousFilters == null) return;
            try
            {
                var applied = app.GetSelectionFilters() as int[] ?? Array.Empty<int>();
                if (applied.Length > 0) app.SetSelectionFilters(applied, false);
                if (previousFilters.Length > 0) app.SetSelectionFilters(previousFilters, true);
                app.SetApplySelectionFilter(filterWasApplied);
            }
            finally { previousFilters = null; }
        }

        private void UpdateControls()
        {
            var active = ViewportActive || Filtering;
            timer.Enabled = active;
            if (active && documentEvents == null)
            {
                documentEvents = (DAssemblyDocEvents_Event)model;
                documentEvents.FileSaveNotify += BeforeSave;
                documentEvents.FileSaveAsNotify2 += BeforeSave;
            }
            else if (!active && documentEvents != null)
            {
                documentEvents.FileSaveNotify -= BeforeSave;
                documentEvents.FileSaveAsNotify2 -= BeforeSave;
                documentEvents = null;
            }
            Changed?.Invoke();
        }

        private int BeforeSave(string path)
        {
            if (!stopping && !cleanupPending && (ViewportActive || Filtering))
            {
                // SolidWorks can replay its current view after saving. Keep the
                // original settings until the next UI tick can restore them too.
                cleanupPending = true;
                drawnCount = 0;
                try { RestoreNativeView(); }
                catch (COMException error) { Failed?.Invoke(error.Message); }
            }
            return 0;
        }

        public void Reset()
        {
            if (stopping || !ViewportActive && !Filtering) return;
            cleanupPending = false;
            StopModes();
            UpdateControls();
        }

        private void StopModes()
        {
            stopping = true;
            try
            {
                try { RestoreFilters(); }
                finally { RestoreView(); }
            }
            catch (COMException error) { Failed?.Invoke(error.Message); }
            finally { stopping = false; }
        }

        public void Dispose()
        {
            Reset();
            timer.Dispose();
        }

        private sealed class MarkerInput : NativeWindow, IDisposable
        {
            private const int LeftDown = 0x0201, LeftUp = 0x0202, DoubleClick = 0x0203;
            private const int ControlModifier = 0x0008;
            private readonly Func<Point, Marker> hitTest;
            private readonly Action<Marker, bool, Point> pick;
            private Marker pressed;
            private Point pressPosition;

            internal MarkerInput(IntPtr viewport, string title, Func<Point, Marker> hitTest, Action<Marker, bool, Point> pick)
            {
                if (viewport == IntPtr.Zero || GetWindowThreadProcessId(viewport, out var process) == 0 ||
                    process != GetCurrentProcessId())
                    throw new InvalidOperationException(title + " requires the add-in to be running inside the SolidWorks graphics window.");
                this.hitTest = hitTest;
                this.pick = pick;
                AssignHandle(viewport);
            }

            internal Size ViewSize => SketchPointGraphics.ClientSize(Handle);

            protected override void WndProc(ref Message message)
            {
                if (message.Msg == LeftDown || message.Msg == DoubleClick)
                {
                    pressPosition = CursorPosition(message.LParam);
                    pressed = hitTest(pressPosition);
                    if (pressed != null) return;
                }
                else if (message.Msg == LeftUp && pressed != null)
                {
                    var marker = pressed;
                    pressed = null;
                    var position = CursorPosition(message.LParam);
                    var drag = SystemInformation.DragSize;
                    if (Math.Abs(position.X - pressPosition.X) <= drag.Width / 2 &&
                        Math.Abs(position.Y - pressPosition.Y) <= drag.Height / 2 &&
                        ReferenceEquals(marker, hitTest(position)))
                        pick(marker, (message.WParam.ToInt64() & ControlModifier) != 0, position);
                    return;
                }
                else if (message.Msg == 0x001F) pressed = null; // WM_CANCELMODE
                base.WndProc(ref message);
            }

            private static Point CursorPosition(IntPtr value)
            {
                var packed = value.ToInt64();
                return new Point(unchecked((short)packed), unchecked((short)(packed >> 16)));
            }

            public void Dispose()
            {
                pressed = null;
                ReleaseHandle();
            }

            [DllImport("user32.dll")] private static extern uint GetWindowThreadProcessId(IntPtr handle, out uint process);
            [DllImport("kernel32.dll")] private static extern uint GetCurrentProcessId();
        }
    }
}
