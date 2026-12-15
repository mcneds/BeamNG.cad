using BeamNG.Cad.UI;
using System;
using System.Collections.Generic;
using System.Linq;
using System.Windows.Forms;
using System.Windows.Media;
using System.Windows.Media.Media3D;
using Wpf = System.Windows;

namespace BeamNG.Cad.Standalone
{
    internal sealed class NamedPoint
    {
        public string Id { get; set; }
        public string Owner { get; set; }
        public double[] Position { get; set; }
        internal Point3D Location => new Point3D(Position[0], Position[1], Position[2]);
        public override string ToString() => Owner == null ? Id : Id + "  (" + Owner + ")";
    }

    // Draw in screen space so marker size and hit tolerance stay fixed while orbiting.
    internal sealed class PointOverlay : Wpf.FrameworkElement
    {
        private readonly OrbitViewport view;
        private readonly NamedPoint[] points;
        private readonly Func<NamedPoint, bool> visible;
        private readonly Pen outline = new Pen(Brushes.Black, 1.5);
        internal NamedPoint Selection { get; set; }

        internal PointOverlay(OrbitViewport view, NamedPoint[] points, Func<NamedPoint, bool> visible)
        {
            this.view = view;
            this.points = points;
            this.visible = visible;
            view.AttachOverlay(this);
            view.ViewChanged += InvalidateVisual;
        }

        private IEnumerable<(NamedPoint point, Wpf.Point pixel)> Projected()
        {
            foreach (var point in points)
                if (visible(point) && view.Project(point.Location, out var pixel))
                    yield return (point, pixel);
        }

        internal NamedPoint[] Hits(Wpf.Point pixel)
        {
            return Projected().Where(row => (row.pixel - pixel).Length <= 8)
                .OrderBy(row => (row.pixel - pixel).Length)
                .ThenBy(row => row.point.Id, StringComparer.Ordinal)
                .Select(row => row.point).ToArray();
        }

        protected override void OnRender(DrawingContext context)
        {
            foreach (var row in Projected().OrderBy(row => row.point == Selection))
            {
                bool active = row.point == Selection;
                double radius = active ? 7 : 5;
                context.DrawEllipse(active ? Brushes.Orange : Brushes.Aqua, outline, row.pixel, radius, radius);
            }
        }
    }

    internal sealed partial class Workspace
    {
        internal readonly TreeView PointTree = new TreeView { Dock = DockStyle.Fill, HideSelection = false,
            AccessibleName = "Visible named points", CheckBoxes = true, ShowLines = false, FullRowSelect = true };
        internal readonly ComboBox Candidates = new ComboBox { Dock = DockStyle.Top,
            DropDownStyle = ComboBoxStyle.DropDownList, Visible = false, AccessibleName = "Overlapping points" };
        internal readonly CheckBox ShowPoints = new CheckBox { Text = "Named points", AutoSize = true };

        private void AddPointBrowser(NamedPoint[] points, SplitContainer browser, FlowLayoutPanel tools)
        {
            if (points == null || points.Length == 0) return;
            var owners = Components.Nodes.Cast<TreeNode>().ToDictionary(node => node.Name);
            var nodes = points.ToDictionary(point => point.Id, point =>
                new TreeNode(point.ToString()) { Name = point.Id, Tag = point, Checked = true });
            bool OwnerVisible(NamedPoint point) => point.Owner == null || owners[point.Owner].Checked;
            var overlay = new PointOverlay(View, points, point => OwnerVisible(point) && nodes[point.Id].Checked)
                { Visibility = Wpf.Visibility.Collapsed };
            browser.Panel2.Controls.Add(PointTree);
            browser.Panel2.Controls.Add(Candidates);
            tools.Controls.Add(ShowPoints);

            void ClearChoices()
            {
                if (Candidates.Items.Count == 0) return;
                Candidates.Visible = false;
                Candidates.Items.Clear();
                if (overlay.Selection == null && Components.SelectedNode != null)
                    UpdateSelection(Components.SelectedNode);
            }

            void ClearPoint()
            {
                PointTree.SelectedNode = null;
                overlay.Selection = null;
                overlay.InvalidateVisual();
                ClearChoices();
                if (Components.SelectedNode != null) UpdateSelection(Components.SelectedNode);
            }

            void RefreshPoints()
            {
                var previous = overlay.Selection;
                ClearPoint();
                PointTree.BeginUpdate();
                try
                {
                    PointTree.Nodes.Clear();
                    foreach (var point in points)
                        if (OwnerVisible(point)) PointTree.Nodes.Add(nodes[point.Id]);
                    if (ShowPoints.Checked && previous != null && OwnerVisible(previous))
                        PointTree.SelectedNode = nodes[previous.Id];
                }
                finally { PointTree.EndUpdate(); }
            }

            ShowPoints.CheckedChanged += (sender, e) =>
            {
                browser.Panel2Collapsed = !ShowPoints.Checked;
                overlay.Visibility = ShowPoints.Checked ? Wpf.Visibility.Visible : Wpf.Visibility.Collapsed;
                RefreshPoints();
            };
            Components.AfterCheck += (sender, e) => RefreshPoints();
            Components.AfterSelect += (sender, e) =>
            {
                if (overlay.Selection?.Owner != e.Node.Name) ClearPoint();
            };
            void SelectPoint(TreeNode node)
            {
                var point = (NamedPoint)node.Tag;
                overlay.Selection = point;
                if (point.Owner != null) Components.SelectedNode = owners[point.Owner];
                overlay.InvalidateVisual();
                ClearChoices();
                status.Text = node.Checked
                    ? $"  {point.Id}    |    {point.Owner ?? "Unassigned"}    |    Vehicle XYZ (m)   " +
                        string.Join(", ", point.Position.Select(x => x.ToString("G8")))
                    : $"  {point.Id} is hidden. Check its box to show it.";
            }
            PointTree.AfterSelect += (sender, e) => SelectPoint(e.Node);
            PointTree.AfterCheck += (sender, e) =>
            {
                ClearChoices();
                if (PointTree.SelectedNode == e.Node) SelectPoint(e.Node);
                else overlay.InvalidateVisual();
            };
            Candidates.SelectedIndexChanged += (sender, e) =>
            {
                if (Candidates.SelectedItem is NamedPoint chosen)
                    PointTree.SelectedNode = nodes[chosen.Id];
            };
            View.ViewChanged += ClearChoices;
            View.PickOverlay = pixel =>
            {
                if (!ShowPoints.Checked) return false;
                ClearPoint();
                var hits = overlay.Hits(pixel);
                if (hits.Length == 0) return false;
                if (hits.Length == 1)
                    PointTree.SelectedNode = nodes[hits[0].Id];
                else
                {
                    Candidates.Items.Add($"Choose one of {hits.Length} points");
                    Candidates.Items.AddRange(hits);
                    Candidates.SelectedIndex = 0;
                    Candidates.Visible = true;
                    status.Text = "  Several points overlap here. Choose one above the point list.";
                }
                return true;
            };
        }
    }
}
