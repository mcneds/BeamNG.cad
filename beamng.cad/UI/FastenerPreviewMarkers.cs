using System;
using System.Collections.Generic;
using System.Drawing;
using System.Runtime.InteropServices;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    internal sealed class FastenerPreviewMarkers : IDisposable
    {
        private readonly ModelDoc2 model;
        private readonly ModelView view;
        private readonly DModelViewEvents_Event viewEvents;
        private readonly List<SketchPointGraphics> renderers = new List<SketchPointGraphics>();
        private double[][] points = Array.Empty<double[]>();
        private PointF[] pixels = Array.Empty<PointF>();
        private bool[] selected = Array.Empty<bool>();
        private bool[] support = Array.Empty<bool>();
        private bool releasing;
        private bool subscribed;

        internal FastenerPreviewMarkers(ModelDoc2 model) : this(model, model.ActiveView as ModelView) { }

        internal FastenerPreviewMarkers(ModelDoc2 model, ModelView view)
        {
            this.model = model;
            this.view = view;
            viewEvents = view;
        }

        internal string GraphicsError { get; private set; }
        internal bool HasGraphicsFrame { get; private set; }

        internal void Show(double[][] positions, bool[] supportPositions = null)
        {
            if (viewEvents == null) return;
            points = positions;
            support = supportPositions ?? Array.Empty<bool>();
            if (pixels.Length < points.Length)
            {
                pixels = new PointF[points.Length];
                selected = new bool[points.Length];
            }
            if (!subscribed && points.Length > 0)
            {
                viewEvents.GraphicsRenderPostNotify += Draw;
                subscribed = true;
            }
            if (subscribed) model.GraphicsRedraw2();
        }

        private int Draw()
        {
            if (releasing)
            {
                renderers.RemoveAll(renderer => renderer.Release());
                return 0;
            }
            if (points.Length == 0 || GraphicsError != null || SketchPointGraphics.wglGetCurrentContext() == IntPtr.Zero)
                return 0;
            try
            {
                var size = SketchPointGraphics.ClientSize(new IntPtr(view.GetViewHWndx64()));
                if (size.Width == 0 || size.Height == 0) return 0;
                HasGraphicsFrame = true;
                var count = 0;
                for (var i = 0; i < points.Length; i++)
                {
                    var point = points[i];
                    view.ProjectModelPoint(point[0], point[1], point[2], out var x, out var y, out _);
                    if (x >= 0 && x < size.Width && y >= 0 && y < size.Height)
                    {
                        selected[count] = i < support.Length && support[i];
                        pixels[count++] = new PointF((float)x, (float)y);
                    }
                }
                if (count == 0) return 0;
                var renderer = renderers.Find(candidate => candidate.IsCurrent);
                if (renderer == null)
                {
                    renderer = new SketchPointGraphics();
                    renderers.Add(renderer);
                }
                renderer.Draw(pixels, selected, count, size);
            }
            catch (Exception error) when (error is COMException || error is NotSupportedException || error is InvalidOperationException)
            { GraphicsError = error.Message; }
            return 0;
        }

        public void Dispose()
        {
            if (!subscribed) return;
            releasing = true;
            try { model.GraphicsRedraw2(); }
            catch (COMException) { }
            finally
            {
                viewEvents.GraphicsRenderPostNotify -= Draw;
                subscribed = false;
            }
        }
    }
}
