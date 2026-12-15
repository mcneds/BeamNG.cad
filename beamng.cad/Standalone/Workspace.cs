using BeamNG.Cad.UI;
using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Runtime.CompilerServices;
using System.Text;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using System.Windows.Forms.Integration;
using System.Windows.Media;
using System.Windows.Media.Media3D;

[assembly: InternalsVisibleTo("WorkspaceChecks")]
[assembly: InternalsVisibleTo("DesktopChecks")]

namespace BeamNG.Cad.Standalone
{
    internal sealed class VehicleScene
    {
        public Component[] Components { get; set; }
        public NamedPoint[] Points { get; set; }
        public string PointError { get; set; }
        public CameraSettings Camera { get; set; }
        public string Configuration { get; set; }
        public string ProjectId { get; set; }
        public string Snapshot { get; set; }
        public bool Neutral { get; set; }
        public PointRequest[] Requests { get; set; }

        internal sealed class Component
        {
            public string Id { get; set; }
            public string Name { get; set; }
            public Body[] Bodies { get; set; }
        }

        internal sealed class Body
        {
            public string Id { get; set; }
            public string Vertices { get; set; }
        }

        internal sealed class CameraSettings
        {
            public string ComponentId { get; set; }
            public double HeightM { get; set; }
        }

        internal static VehicleScene Read()
        {
            var serializer = new JavaScriptSerializer { MaxJsonLength = 16 * 1024 * 1024 };
            using (var input = new StreamReader(Console.OpenStandardInput(), Encoding.UTF8))
                return serializer.Deserialize<VehicleScene>(input.ReadToEnd());
        }
    }

    internal sealed partial class Workspace : Form
    {
        internal readonly TreeView Components = new TreeView
        {
            Dock = DockStyle.Left, Width = 260, CheckBoxes = true, HideSelection = false,
            AccessibleName = "Visible components", ShowLines = false, FullRowSelect = true
        };
        internal readonly OrbitViewport View = new OrbitViewport(true);
        private readonly Model3DGroup scene = new Model3DGroup();
        private readonly Dictionary<Model3D, TreeNode> owners = new Dictionary<Model3D, TreeNode>();
        private readonly Dictionary<string, Model3DGroup> groups = new Dictionary<string, Model3DGroup>();
        private readonly Dictionary<string, string> names;
        private readonly VehicleScene.CameraSettings camera;
        private readonly Material normal = new DiffuseMaterial(Brushes.LightSteelBlue);
        private readonly Material selected = new DiffuseMaterial(Brushes.Orange);
        private readonly Button visibility = new Button { Text = "Hide selected", AutoSize = true };
        private readonly Label status = new Label { Dock = DockStyle.Bottom, Height = 26 };
        private readonly Panel properties = new Panel { Dock = DockStyle.Right, Width = 370, AutoScroll = true, Visible = false };
        private readonly Button edit = new Button { Name = "EditSeatCamera", Text = "Seat camera...", AutoSize = true };
        private string selection;

        private readonly Action<Dictionary<string, object>> saveEdit;

        internal Workspace(VehicleScene data) : this(data, WriteEdit) { }

        internal Workspace(VehicleScene data, Action<Dictionary<string, object>> saveEdit)
        {
            this.saveEdit = saveEdit;
            Text = "Vehicle workspace | " + data.Configuration;
            Size = new System.Drawing.Size(1080, 720);
            MinimumSize = new System.Drawing.Size(760, 440);
            StartPosition = FormStartPosition.CenterScreen;
            names = data.Components.ToDictionary(component => component.Id, component => component.Name);
            camera = data.Camera;
            if (camera != null && (camera.ComponentId == null || !names.ContainsKey(camera.ComponentId)))
                throw new InvalidDataException("The saved seat component is missing.");

            var host = new ElementHost { Dock = DockStyle.Fill, Child = View };
            var tools = new FlowLayoutPanel { Dock = DockStyle.Top, AutoSize = true };
            var fit = new Button { Text = "Fit view", AutoSize = true };
            var show = new Button { Text = "Show all", AutoSize = true };
            tools.Controls.AddRange(new Control[] { fit, visibility, show });
            if (!data.Neutral) tools.Controls.Add(edit);
            var browser = new SplitContainer { Dock = DockStyle.Left, Width = 260,
                Orientation = Orientation.Horizontal, Size = new System.Drawing.Size(260, 620),
                SplitterDistance = 350, Panel2Collapsed = true };
            Components.Dock = DockStyle.Fill;
            browser.Panel1.Controls.Add(Components);
            Controls.AddRange(new Control[] { host, properties, browser, status, tools });

            var repeated = new HashSet<string>(names.Values.GroupBy(name => name)
                .Where(group => group.Count() > 1).Select(group => group.Key));
            scene.Children.Add(new AmbientLight(Color.FromRgb(105, 108, 115)));
            scene.Children.Add(new DirectionalLight(Colors.White, new Vector3D(-1, 1, -2)));
            foreach (var component in data.Components)
            {
                string label = repeated.Contains(component.Name)
                    ? component.Name + " [" + component.Id + "]" : component.Name;
                var node = new TreeNode(label) { Name = component.Id, Checked = true };
                Components.Nodes.Add(node);
                var group = new Model3DGroup();
                groups.Add(component.Id, group);
                foreach (var body in component.Bodies)
                {
                    var model = new GeometryModel3D(Mesh(body), normal) { BackMaterial = normal };
                    group.Children.Add(model);
                    owners.Add(model, node);
                }
                scene.Children.Add(group);
            }

            // Fit the complete vehicle once. Hiding a component keeps the camera stationary.
            var bounds = scene.Bounds;
            double diagonal = new Vector3D(bounds.SizeX, bounds.SizeY, bounds.SizeZ).Length;
            if (bounds.IsEmpty || diagonal <= 0) throw new InvalidDataException("Empty vehicle scene.");
            var center = bounds.Location + new Vector3D(bounds.SizeX, bounds.SizeY, bounds.SizeZ) * .5;
            var offset = new TranslateTransform3D(-center.X, -center.Y, -center.Z);
            var scale = new ScaleTransform3D();
            scene.Transform = new Transform3DGroup { Children = { offset, scale } };
            View.SizeChanged += (sender, e) =>
            {
                var size = e.NewSize;
                if (size.Width > 0 && size.Height > 0)
                    scale.ScaleX = scale.ScaleY = scale.ScaleZ =
                        1.45 / diagonal * Math.Min(1, size.Height / size.Width);
            };
            View.Visual.Content = scene;
            View.Picked += model => Components.SelectedNode = owners[model];
            Components.AfterSelect += (sender, e) =>
            {
                if (selection != null) Highlight(selection, normal);
                selection = e.Node.Name;
                Highlight(selection, selected);
                UpdateSelection(e.Node);
            };
            Components.AfterCheck += (sender, e) =>
            {
                var group = groups[e.Node.Name];
                if (e.Node.Checked) scene.Children.Add(group);
                else scene.Children.Remove(group);
                if (e.Node.Name == selection) UpdateSelection(e.Node);
            };
            visibility.Click += (sender, e) => ToggleSelected();
            View.KeyDown += (sender, e) =>
            {
                if (e.Key == System.Windows.Input.Key.H) ToggleSelected();
            };
            show.Click += (sender, e) =>
            {
                foreach (TreeNode node in Components.Nodes)
                    if (!node.Checked) node.Checked = true;
            };
            fit.Click += (sender, e) => View.Reset();
            edit.Click += (sender, e) => EditCamera();
            Resize += (sender, e) => browser.Width = Math.Min(260, Math.Max(140, ClientSize.Width - 600));
            Components.SelectedNode = Components.Nodes[0];
            if (data.PointError != null)
                tools.Controls.Add(new Label { Text = data.PointError, AutoSize = true,
                    MaximumSize = new System.Drawing.Size(480, 0) });
            else
                AddPointBrowser(data.Points, browser, tools);
            ShowPoints.Checked = data.Neutral && data.Points?.Length > 0;
            if (data.Neutral && data.Requests?.Length > 0)
            {
                var guide = new PointAssignmentPanel(data.Requests, data.Points,
                    () => PointTree.SelectedNode?.Tag as NamedPoint,
                    owner =>
                    {
                        var target = Components.Nodes[owner];
                        target.Checked = true;
                        Components.SelectedNode = target;
                        target.EnsureVisible();
                    });
                guide.Finished += choices =>
                {
                    using (var output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)))
                        output.Write(new JavaScriptSerializer().Serialize(choices));
                    Close();
                };
                properties.Controls.Add(guide);
                properties.Visible = true;
            }
        }

        private static MeshGeometry3D Mesh(VehicleScene.Body body)
        {
            byte[] bytes = Convert.FromBase64String(body.Vertices);
            if (bytes.Length == 0 || bytes.Length % 36 != 0)
                throw new InvalidDataException("Incomplete triangles in " + body.Id);
            var mesh = new MeshGeometry3D();
            using (var reader = new BinaryReader(new MemoryStream(bytes)))
            {
                while (reader.BaseStream.Position < bytes.Length)
                    mesh.Positions.Add(new Point3D(reader.ReadSingle(), reader.ReadSingle(), reader.ReadSingle()));
            }
            mesh.Freeze();
            return mesh;
        }

        private void Highlight(string id, Material material)
        {
            foreach (GeometryModel3D model in groups[id].Children)
                model.Material = model.BackMaterial = material;
        }

        private void UpdateSelection(TreeNode node)
        {
            visibility.Text = node.Checked ? "Hide selected" : "Show selected";
            status.Text = $"  {node.Name}    |    {groups[node.Name].Children.Count} bodies    |    " +
                "Drag to orbit, scroll to zoom, H to toggle visibility.";
        }

        internal void ToggleSelected()
        {
            var node = Components.SelectedNode;
            if (node != null) node.Checked = !node.Checked;
        }

        private void EditCamera()
        {
            if (!edit.Enabled) return;
            var editor = new SeatCameraEditor(names, camera?.ComponentId, camera?.HeightM ?? .4)
            {
                Name = "SeatCamera", Dock = DockStyle.Top
            };
            var useSelection = new Button { Name = "UseSelectedSeat", Text = "Use selected component", AutoSize = true };
            useSelection.Click += (sender, e) => editor.SelectComponent(Components.SelectedNode.Name);
            editor.Controls.Add(useSelection);
            editor.Controls.SetChildIndex(useSelection, 2);

            var actions = new FlowLayoutPanel { AutoSize = true, WrapContents = false };
            var save = new Button { Name = "SaveCamera", Text = "Save copy and close", AutoSize = true };
            var cancel = new Button { Name = "CancelCamera", Text = "Cancel", AutoSize = true };
            save.Click += (sender, e) =>
            {
                saveEdit(CameraChange(editor));
                Close();
            };
            cancel.Click += (sender, e) =>
            {
                properties.Visible = false;
                editor.Dispose();
                edit.Enabled = true;
            };
            actions.Controls.AddRange(new Control[] { save, cancel });
            editor.Controls.Add(actions);
            properties.Controls.Add(editor);
            properties.Visible = true;
            edit.Enabled = false;
        }

        private static Dictionary<string, object> CameraChange(SeatCameraEditor editor)
        {
            var change = new Dictionary<string, object>
            {
                ["parameter"] = "seatCamera", ["componentId"] = editor.ComponentId
            };
            if (editor.ComponentId != null) change["heightM"] = editor.HeightM;
            return change;
        }

        private static void WriteEdit(Dictionary<string, object> change)
        {
            using (var output = new StreamWriter(Console.OpenStandardOutput(), new UTF8Encoding(false)))
                output.Write(new JavaScriptSerializer().Serialize(change));
        }

        [STAThread]
        private static int Main(string[] args)
        {
            try
            {
                Application.EnableVisualStyles();
                if (args.Contains("--desktop") || !Console.IsInputRedirected)
                {
                    using (var desktop = new Desktop())
                        Application.Run(desktop);
                    return 0;
                }
                using (var workspace = new Workspace(VehicleScene.Read()))
                    Application.Run(workspace);
                return 0;
            }
            catch (Exception error)
            {
                Console.Error.WriteLine(error.Message);
                return 1;
            }
        }
    }
}
