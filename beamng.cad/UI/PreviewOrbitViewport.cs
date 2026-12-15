using System;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Media3D;

namespace BeamNG.Cad.UI
{
    // Both hosts present a scene centered at the origin. The host owns model identity.
    internal sealed class OrbitViewport : Border
    {
        private readonly PerspectiveCamera camera;
        private readonly Viewport3D view;
        private Point? pressed;
        private Point previous;
        private bool moved;
        private double yaw, pitch, distance;
        internal ModelVisual3D Visual { get; }
        internal event Action<Model3D> Picked;
        internal event Action Resetting;
        internal event Action ViewChanged;
        internal Func<Point, bool> PickOverlay { get; set; }

        internal void AttachOverlay(FrameworkElement overlay)
        {
            Child = null;
            overlay.IsHitTestVisible = false;
            Child = new Grid { Children = { view, overlay } };
            SizeChanged += (sender, e) => ViewChanged?.Invoke();
        }

        internal bool Project(Point3D location, out Point pixel)
        {
            pixel = default;
            if (view.ActualWidth <= 0 || view.ActualHeight <= 0) return false;
            var position = Visual.Content.Transform.Transform(location);
            if (Vector3D.DotProduct(position - camera.Position, camera.LookDirection)
                <= camera.NearPlaneDistance * camera.LookDirection.Length) return false;
            return Visual.TransformToAncestor(view).TryTransform(position, out pixel)
                && pixel.X >= 0 && pixel.X <= view.ActualWidth && pixel.Y >= 0 && pixel.Y <= view.ActualHeight;
        }

        internal OrbitViewport(bool allowPicking)
            : this(new Viewport3D(), new PerspectiveCamera(), new ModelVisual3D(), allowPicking) { }

        internal OrbitViewport(Viewport3D view, PerspectiveCamera camera, ModelVisual3D visual, bool allowPicking)
        {
            this.view = view;
            this.camera = camera;
            Visual = visual;
            camera.FieldOfView = 45;
            camera.NearPlaneDistance = .001;
            camera.FarPlaneDistance = 100;
            camera.UpDirection = new Vector3D(0, 0, 1);
            Background = new SolidColorBrush(Color.FromRgb(24, 29, 36));
            Focusable = true;
            Child = view;
            view.Camera = camera;
            view.IsHitTestVisible = allowPicking;
            view.Children.Add(Visual);
            RenderOptions.SetEdgeMode(view, EdgeMode.Aliased);
            MouseLeftButtonDown += (sender, e) =>
            {
                Focus();
                if (!CaptureMouse()) return;
                previous = e.GetPosition(this);
                pressed = previous;
                moved = false;
            };
            LostMouseCapture += (sender, e) => pressed = null;
            MouseMove += (sender, e) =>
            {
                if (!pressed.HasValue) return;
                var next = e.GetPosition(this);
                if (!moved && allowPicking && (next - pressed.Value).Length < 4) return;
                moved = true;
                yaw -= (next.X - previous.X) * .01;
                pitch += (next.Y - previous.Y) * .01;
                previous = next;
                UpdateCamera();
            };
            MouseLeftButtonUp += (sender, e) =>
            {
                var point = e.GetPosition(view);
                bool click = pressed.HasValue && !moved && (point - pressed.Value).Length < 4;
                ReleaseMouseCapture();
                if (allowPicking && click) Pick(point);
            };
            MouseWheel += (sender, e) =>
            {
                distance *= Math.Exp(-e.Delta / 120.0 * .12);
                UpdateCamera();
                e.Handled = true;
            };
            KeyDown += (sender, e) => e.Handled = Navigate(e.Key);
            Reset();
        }

        internal void Pick(Point point)
        {
            if (PickOverlay?.Invoke(point) == true) return;
            var hit = VisualTreeHelper.HitTest(view, point) as RayMeshGeometry3DHitTestResult;
            if (hit != null) Picked?.Invoke(hit.ModelHit);
        }

        internal bool Navigate(Key key)
        {
            switch (key)
            {
                case Key.Left: yaw -= .1; break;
                case Key.Right: yaw += .1; break;
                case Key.Up: pitch += .1; break;
                case Key.Down: pitch -= .1; break;
                case Key.Add:
                case Key.OemPlus: distance *= .85; break;
                case Key.Subtract:
                case Key.OemMinus: distance /= .85; break;
                case Key.Home: Reset(); return true;
                default: return false;
            }
            UpdateCamera();
            return true;
        }

        internal void Reset()
        {
            yaw = -.7;
            pitch = .45;
            distance = 2;
            UpdateCamera();
            Resetting?.Invoke();
        }

        private void UpdateCamera()
        {
            pitch = Math.Max(-1.45, Math.Min(1.45, pitch));
            distance = Math.Max(.15, Math.Min(20, distance));
            camera.Position = new Point3D(distance * Math.Cos(pitch) * Math.Cos(yaw),
                distance * Math.Cos(pitch) * Math.Sin(yaw), distance * Math.Sin(pitch));
            camera.LookDirection = new Point3D() - camera.Position;
            ViewChanged?.Invoke();
        }
    }
}
