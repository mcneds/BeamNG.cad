using BeamNG.Cad.Standalone;
using BeamNG.Cad.UI;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

public static class DesktopChecks
{
    private static void Require(bool condition, string message)
    {
        if (!condition) throw new InvalidOperationException(message);
    }

    private static void Wait(Task operation)
    {
        while (!operation.IsCompleted)
        {
            Application.DoEvents();
            Thread.Sleep(10);
        }
        operation.GetAwaiter().GetResult();
    }

    private static void Click(Control form, string name)
    {
        var button = (Button)form.Controls.Find(name, true).Single();
        Require(button.Enabled, name + " disabled");
        typeof(Button).GetMethod("OnClick", BindingFlags.Instance | BindingFlags.NonPublic)
            .Invoke(button, new object[] { EventArgs.Empty });
    }

    private static Dictionary<string, object> Edit(VehicleScene scene)
    {
        var frame = scene.Components.Single(c => c.Id == "frame");
        frame.Name = scene.Components.Single(c => c.Id == "panel_floor").Name;
        Dictionary<string, object> change = null;
        using (var form = new Workspace(scene, value => change = value))
        {
            var tree = form.Components;
            var points = form.PointTree;
            Require(tree.Handle != IntPtr.Zero && points.Handle != IntPtr.Zero, "Missing tree handles");
            Require(tree.Nodes.Count == 33, "Roadster component inventory");
            var floor = tree.Nodes["panel_floor"];
            Require(tree.Nodes["frame"].Text != floor.Text, "Ambiguous labels");
            var view = form.View;
            view.Measure(new System.Windows.Size(800, 600));
            view.Arrange(new System.Windows.Rect(0, 0, 800, 600));
            view.UpdateLayout();
            var center = new System.Windows.Point(400, 300);
            view.Pick(center);
            Require(tree.SelectedNode == floor, "Floor selection");
            form.ToggleSelected();
            tree.SelectedNode = tree.Nodes["frame"];
            view.Pick(center);
            Require(!floor.Checked && tree.SelectedNode != floor, "Hidden floor picked");
            floor.Checked = true;
            view.Pick(center);
            Require(tree.SelectedNode == floor, "Floor restore");
            form.ShowPoints.Checked = true;
            Require(points.Nodes.Count == 70, $"Named points {points.Nodes.Count} {scene.PointError}");
            var hub = points.Nodes["FL.hub"];
            var shaft = points.Nodes["fl_halfshaft.outer_joint"];
            points.SelectedNode = hub;
            Require(view.Project(((NamedPoint)hub.Tag).Location, out var pixel), "Hub projection");
            view.Pick(pixel);
            Require(points.SelectedNode == null && form.Candidates.Items.Contains(shaft.Tag)
                && form.Candidates.Items.Contains(hub.Tag), "Coincident points");
            form.Candidates.SelectedItem = shaft.Tag;
            Require(points.SelectedNode == shaft && tree.SelectedNode.Name == "fl_halfshaft", "Shaft selection");
            form.ShowPoints.Checked = false;
            tree.SelectedNode = tree.Nodes["accessory"];
            Click(form, "EditSeatCamera");
            var editor = (SeatCameraEditor)form.Controls.Find("SeatCamera", true).Single();
            Click(editor, "UseSelectedSeat");
            editor.Controls.OfType<NumericUpDown>().Single().Value = 650;
            Click(editor, "SaveCamera");
        }
        Require(change != null && (string)change["componentId"] == "accessory", "Edit owner");
        return change;
    }

    public static void Run(string root, string installed)
    {
        Require(Path.GetDirectoryName(typeof(Desktop).Assembly.Location) == installed, "Wrong host assembly");
        var parent = Path.Combine(root, "parent", "capture.json");
        var rejected = Path.Combine(root, "rejected");
        var child = Path.Combine(root, "edited capture");
        using (var app = new Desktop())
        {
            Wait(app.Run("open", parent));
            Require(app.Scene != null, app.Status);
            var original = app.Scene;
            Wait(app.Run("open", Path.Combine(root, "foreign", "capture.json")));
            Require(app.Status.Contains("missing_component") && app.Scene == original, app.Status);
            Wait(app.Run("open", Path.Combine(root, "height", "capture.json")));
            Require(app.Status.Contains("Seat height must be") && app.Scene == original, app.Status);
            Console.WriteLine("PASS invalid saved owner and height preserve the open capture");
            var change = Edit(app.Scene);
            Console.WriteLine("PASS installed viewer, duplicate labels, picking, visibility and seat editor");
            var pin = app.Scene.Snapshot;
            app.Scene.Snapshot = new string('0', 64);
            Wait(app.Run("edit", rejected, change));
            Require(app.Status.Contains("snapshot_mismatch") && !Directory.Exists(rejected), app.Status);
            app.Scene.Snapshot = pin;
            var invalid = new Dictionary<string, object>(change) { ["componentId"] = "foreign" };
            Wait(app.Run("edit", rejected, invalid));
            Require(app.Status.Contains("missing_component") && !Directory.Exists(rejected), app.Status);
            Wait(app.Run("edit", child, change));
            Require(app.Scene.Snapshot != pin && app.Scene.Camera?.HeightM == .65, app.Status);
        }
        using (var app = new Desktop())
        {
            Wait(app.Run("open", Path.Combine(child, "capture.json")));
            Require(app.Scene?.Camera?.ComponentId == "accessory" && app.Scene.Camera.HeightM == .65, app.Status);
            var build = app.Run("export", rejected);
            Require(app.Status == "Building vehicle...", "Missing progress");
            app.Cancel();
            Wait(build);
            Require(app.Status == "Cancelled." && !Directory.Exists(rejected), app.Status);
            Console.WriteLine("PASS stale pin, foreign owner, child reopen and cancellation");
            Wait(app.Run("export", Path.Combine(root, "export")));
            Require(app.Status.StartsWith("Exported "), app.Status);
        }
    }
}
