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

    private static void CheckMarker(BeamNG.Cad.UI.OrbitViewport view, NamedPoint point)
    {
        Check(view.Project(point.Location, out var pixel), "Cannot project " + point.Id);
        var bitmap = new System.Windows.Media.Imaging.RenderTargetBitmap(
            (int)view.ActualWidth, (int)view.ActualHeight, 96, 96, PixelFormats.Pbgra32);
        view.UpdateLayout();
        bitmap.Render(view);
        var sample = new byte[4];
        bitmap.CopyPixels(new System.Windows.Int32Rect((int)pixel.X, (int)pixel.Y, 1, 1), sample, 4, 0);
        Check(sample[2] == 255 && sample[1] == 165 && sample[0] == 0, "Missing selected marker " + point.Id);
    }

    private static void Click(Control root, string text)
    {
        var button = root.Controls.Find(text, true).Single();
        typeof(Button).GetMethod("OnClick", System.Reflection.BindingFlags.Instance |
            System.Reflection.BindingFlags.NonPublic).Invoke(button, new object[] { EventArgs.Empty });
    }

    private static void CheckNeutral(VehicleScene data)
    {
        using (var form = new Workspace(data))
        {
            var view = form.View;
            view.Measure(new System.Windows.Size(800, 600));
            view.Arrange(new System.Windows.Rect(0, 0, 800, 600));
            view.UpdateLayout();
            var components = form.Components;
            var markers = form.PointTree;
            Check(components.Handle != IntPtr.Zero && markers.Handle != IntPtr.Zero, "Neutral tree handles");
            Check(form.ShowPoints.Checked && markers.Nodes.Count == 70, "Neutral inventory");
            Check(form.Controls.Find("EditSeatCamera", true).Length == 0, "Neutral session exposed capture editing");
            var floor = components.Nodes["panel_floor"];
            components.SelectedNode = floor;
            var hub = markers.Nodes["FL.hub"];
            var shaft = markers.Nodes["fl_halfshaft.outer_joint"];
            var reference = (NamedPoint)hub.Tag;
            markers.SelectedNode = hub;
            Check(reference.Owner == null && components.SelectedNode == floor, "Raw point inferred an owner");
            Check(view.Project(reference.Location, out var pixel), "Missing raw marker");
            view.Pick(pixel);
            Check(markers.SelectedNode == null && form.Candidates.Items.Contains(hub.Tag)
                && form.Candidates.Items.Contains(shaft.Tag), "Raw coincident IDs were merged");
            form.Candidates.SelectedItem = shaft.Tag;
            Check(markers.SelectedNode == shaft && components.SelectedNode == floor, "Explicit raw choice");
            CheckMarker(view, (NamedPoint)shaft.Tag);
            components.Nodes["fl_halfshaft"].Checked = false;
            Check(markers.Nodes[shaft.Name] == shaft, "Hiding a group hid an unassigned reference");
        }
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
            if (data.Requests != null)
            {
                using (var form = new Workspace(data))
                {
                    Check(form.Components.Handle != IntPtr.Zero && form.PointTree.Handle != IntPtr.Zero, "Tree handles");
                    var requests = (ListBox)form.Controls.Find("Requests", true).Single();
                    Check(requests.Items.Count == 70, "Missing guided requests");
                    var finish = form.Controls.Find("SaveAssignments", true).Single();
                    foreach (string action in new[] { "MatchNames", "MirrorPoints", "ReuseHubs", "PickPoint",
                        "ReuseSource", "ReusePoint", "ClearPoint", "SaveAssignments" })
                    {
                        var control = form.Controls.Find(action, true).Single();
                        Check(!string.IsNullOrWhiteSpace(control.AccessibleDescription), "Missing help for " + action);
                    }
                    Check(!finish.Enabled, "Unresolved save");
                    int actions = 0;
                    if (data.Requests.Any(r => r.Repair != null))
                    {
                        string held = data.Points.Length == 47 ? "FR.upper_ball" : "FL.hub";
                        Check(requests.SelectedItem.ToString().StartsWith(held + "  |  "), "First held pickup");
                        Check(!form.Controls.Find("MatchNames", true).Single().Enabled, "Stale direct match");
                        form.PointTree.SelectedNode = form.PointTree.Nodes[held];
                        Click(form, "PickPoint");
                        actions++;
                    }
                    foreach (var (name, mode) in new[] { ("MatchNames", "point"), ("MirrorPoints", "mirror"), ("ReuseHubs", "reuse") })
                    {
                        var button = form.Controls.Find(name, true).Single();
                        if (!button.Enabled) continue;
                        int count = requests.Items.Cast<string>().Count(row => row.Contains("  |  proposed " + mode + " "));
                        Check(count > 0 && button.Text.EndsWith("(" + count + ")"),
                            "Every proposal needs a visible owner and source before accepting " + mode);
                        Click(form, name);
                        actions++;
                        if (mode == "point" && form.PointTree.Nodes.ContainsKey("measurement 42"))
                        {
                            Check(requests.SelectedItem.ToString().StartsWith("FL.upper_ball  |  "), "Arbitrary point request");
                            form.PointTree.SelectedNode = form.PointTree.Nodes["measurement 42"];
                            Click(form, "PickPoint");
                            actions++;
                        }
                        if (!finish.Enabled)
                        {
                            string current = requests.SelectedItem.ToString().Split(' ')[0];
                            Check(form.Components.SelectedNode.Name == data.Requests.Single(r => r.Id == current).Owner,
                                "Missing active owner for " + current);
                        }
                    }
                    Check(finish.Enabled, "Incomplete assignments");
                    Console.Error.WriteLine("Review actions " + actions);
                    if (data.Points.Length == 46 && !data.Requests.Any(r => r.Repair != null))
                    {
                        requests.SelectedIndex = Array.FindIndex(data.Requests, r => r.Id == "FL.hub");
                        Click(form, "ClearPoint");
                        Check(!finish.Enabled, "Clearing a source must block save");
                        Check(requests.Items.Cast<string>().Count(item => item.Contains("unresolved")) == 3,
                            "A hub must release the opposite hub and both dependent shaft ends");
                        foreach (string action in new[] { "MatchNames", "MirrorPoints", "ReuseHubs" })
                            Click(form, action);
                        Check(finish.Enabled, "Could not replace cleared assignments");
                    }
                    Click(form, "SaveAssignments");
                }
                return 0;
            }
            if (data.Neutral)
            {
                CheckNeutral(data);
                return 0;
            }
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
                form.ShowPoints.Checked = true;
                var markers = form.PointTree;
                Check(markers.Handle != IntPtr.Zero && markers.Nodes.Count == 70, "Point inventory");
                Check(markers.Nodes["unknown"] == null, "Unknown point alias");
                var pointIds = markers.Nodes.Cast<TreeNode>().Select(node => node.Name).ToArray();
                foreach (var id in pointIds)
                {
                    var node = markers.Nodes[id];
                    var point = (NamedPoint)node.Tag;
                    markers.SelectedNode = node;
                    Check(tree.SelectedNode.Name == point.Owner, "Unexpected owner for " + id);
                    Check(view.Project(point.Location, out var pixel), "Marker outside fitted view " + id);
                    view.Pick(pixel);
                    if (markers.SelectedNode == null)
                    {
                        Check(form.Candidates.Items.Contains(point), "Missing point choice for " + id);
                        form.Candidates.SelectedItem = point;
                    }
                    Check(markers.SelectedNode == node && tree.SelectedNode.Name == point.Owner, "Wrong pick " + id);
                }

                foreach (var corner in new[] { "FL", "FR", "RL", "RR" })
                {
                    var wheel = corner.ToLowerInvariant() + "_wheel";
                    var shaft = corner.ToLowerInvariant() + "_halfshaft";
                    var hub = markers.Nodes[corner + ".hub"];
                    var outer = markers.Nodes[shaft + ".outer_joint"];
                    markers.SelectedNode = hub;
                    Check(tree.SelectedNode.Name == wheel, "Hub owner");
                    CheckMarker(view, (NamedPoint)hub.Tag);
                    Check(view.Project(((NamedPoint)hub.Tag).Location, out var pixel), "Hub not projected");
                    view.Pick(pixel);
                    Check(markers.SelectedNode == null && form.Candidates.Items.Contains(outer.Tag)
                        && form.Candidates.Items.Contains(hub.Tag), "Ambiguous pick at " + corner);
                    form.Candidates.SelectedItem = outer.Tag;
                    Check(markers.SelectedNode == outer && tree.SelectedNode.Name == shaft, "Endpoint owner");
                    outer.Checked = false;
                    view.Pick(pixel);
                    Check(!form.Candidates.Items.Contains(outer.Tag) && markers.SelectedNode != outer,
                        "Hidden endpoint still pickable");
                    Check(tree.Nodes[shaft].Checked, "Hiding a point hid its component");
                    outer.Checked = true;
                    tree.Nodes[shaft].Checked = false;
                    Check(markers.Nodes[outer.Name] == null, "Hidden markers");
                    view.Pick(pixel);
                    if (markers.SelectedNode == null)
                    {
                        Check(!form.Candidates.Items.Contains(outer.Tag), "Hidden choice retained");
                        form.Candidates.SelectedItem = hub.Tag;
                    }
                    Check(markers.SelectedNode == hub, "Hub missing after hiding shaft");
                    tree.Nodes[shaft].Checked = true;
                    Check(markers.SelectedNode == hub && markers.Nodes[outer.Name] == outer, "Restore lost identity");
                    view.Pick(pixel);
                    Check(form.Candidates.Items.Contains(outer.Tag), "Restore lost choices");
                    view.Navigate(System.Windows.Input.Key.Right);
                    Check(form.Candidates.Items.Count == 0, "Orbit left stale choices");
                    view.Reset();
                }
                var selected = markers.Nodes["FL.shock_top"];
                markers.SelectedNode = selected;
                var location = ((NamedPoint)selected.Tag).Location;
                Check(view.Project(location, out var before), "Missing initial projection");
                view.Navigate(System.Windows.Input.Key.Left);
                view.Navigate(System.Windows.Input.Key.Add);
                Check(view.Project(location, out var after) && (after - before).Length > 1,
                    "Orbit and zoom did not move marker");
                Check(markers.SelectedNode == selected, "Orbit lost selection");
                CheckMarker(view, (NamedPoint)selected.Tag);
                view.Measure(new System.Windows.Size(490, 660));
                view.Arrange(new System.Windows.Rect(0, 0, 490, 660));
                view.UpdateLayout();
                view.Reset();
                Check(markers.SelectedNode == selected, "Resize lost selected point");
                Check(view.Project(((NamedPoint)selected.Tag).Location, out var moved), "Resized projection");
                view.Pick(moved);
                if (markers.SelectedNode == null) form.Candidates.SelectedItem = selected.Tag;
                Check(markers.SelectedNode == selected, "Wrong owner after resize");
                CheckMarker(view, (NamedPoint)selected.Tag);
                form.ShowPoints.Checked = false;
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
