using BeamNG.Cad.Standalone;
using System;
using System.Linq;
using System.Windows.Forms;
using System.Windows.Media;
using System.Windows.Media.Media3D;

internal static class WorkspaceChecks
{
    private static void Check(bool pass, string message)
    {
        if (!pass) throw new InvalidOperationException(message);
    }

    private static bool Highlighted(Model3DGroup group)
    {
        return group.Children.Cast<GeometryModel3D>().All(model =>
            ((DiffuseMaterial)model.Material).Brush == Brushes.Orange && model.Material == model.BackMaterial);
    }

    private static void Click(Control root, string text)
    {
        var button = root.Controls.Find(text, true).Single();
        typeof(Button).GetMethod("OnClick", System.Reflection.BindingFlags.Instance |
            System.Reflection.BindingFlags.NonPublic).Invoke(button, new object[] { EventArgs.Empty });
    }

    [STAThread]
    private static int Main()
    {
        try
        {
            var assembly = typeof(Workspace).Assembly;
            Check(!assembly.GetReferencedAssemblies().Any(a =>
                a.Name.StartsWith("SolidWorks", StringComparison.OrdinalIgnoreCase) ||
                a.Name.StartsWith("Xarial", StringComparison.OrdinalIgnoreCase) ||
                a.Name.Equals("beamng.cad", StringComparison.OrdinalIgnoreCase)), "Unexpected native dependency");
            var data = VehicleScene.Read();
            var first = data.Components.Single(c => c.Id == "frame");
            var other = data.Components.Single(c => c.Id == "panel_floor");
            first.Name = other.Name = "Duplicate";
            using (var form = new Workspace(data))
            {
                var tree = form.Components;
                var view = form.View;
                Check(tree.Handle != IntPtr.Zero, "Missing tree handle");
                view.Measure(new System.Windows.Size(800, 600));
                view.Arrange(new System.Windows.Rect(0, 0, 800, 600));
                view.UpdateLayout();
                var scene = (Model3DGroup)view.Visual.Content;
                var groups = scene.Children.OfType<Model3DGroup>().ToList();
                var bodies = groups.SelectMany(group => group.Children.Cast<GeometryModel3D>()).ToList();
                Check(groups.Count == 33 && tree.Nodes.Count == 33 && bodies.Count == 62, "Component count");
                Check(bodies.Sum(body => ((MeshGeometry3D)body.Geometry).Positions.Count) == 28224 * 3,
                    "Triangle count");
                var frame = tree.Nodes["frame"];
                var floor = tree.Nodes["panel_floor"];
                Check(frame.Text != floor.Text, "Ambiguous display names");
                tree.SelectedNode = tree.Nodes["engine"];
                tree.SelectedNode = frame;
                Check(Highlighted(groups.Single(g => g.Children.Count == 16)), "Tree selection missed frame bodies");
                var center = new System.Windows.Point(400, 300);
                view.Pick(center);
                Check(tree.SelectedNode == floor, "Expected a floor hit at the fitted view center");
                var floorGroup = groups.Single(Highlighted);
                Check(((MeshGeometry3D)((GeometryModel3D)floorGroup.Children[0]).Geometry).Positions.Count == 6,
                    "Highlighted the wrong body");
                form.ToggleSelected();
                Check(!floor.Checked && !scene.Children.Contains(floorGroup), "Hide failed");
                tree.SelectedNode = frame;
                view.Pick(center);
                Check(tree.SelectedNode == frame, "Hidden floor still pickable");
                floor.Checked = true;
                view.Pick(center);
                Check(tree.SelectedNode == floor && Highlighted(floorGroup), "Restore failed");
                Click(form, "EditSeatCamera");
                var editor = form.Controls.Find("SeatCamera", true).Cast<BeamNG.Cad.UI.SeatCameraEditor>().Single();
                if (data.Camera == null)
                {
                    Check(editor.ComponentId == null, "Camera must start off");
                    tree.SelectedNode = tree.Nodes["accessory"];
                    Check(editor.ComponentId == null, "Selection silently changed the camera");
                    Click(editor, "UseSelectedSeat");
                    Check(editor.ComponentId == "accessory", "Wrong seat owner");
                    Click(editor, "SaveCamera");
                }
                else
                {
                    Check(editor.ComponentId == "accessory" && editor.HeightM == .4, "Reopening failed");
                    Click(editor, "CancelCamera");
                    Check(editor.IsDisposed, "Camera panel still open after cancellation");
                }
            }
            return 0;
        }
        catch (Exception error)
        {
            Console.Error.WriteLine(error);
            return 1;
        }
    }
}
