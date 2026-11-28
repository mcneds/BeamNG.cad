using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class DrivelineCanvas : Control
    {
        private const float DeviceWidth = 190;
        private const float JunctionWidth = 138;
        private const float PortSpacing = 22;
        private const float ColumnSpacing = 328;
        private const string KeyHelp = "Arrow keys select items. Enter connects sockets. Shift+arrows pan. Ctrl+arrows move a box. Plus and minus zoom. Home fits the graph. Escape cancels.";

        private sealed class Box
        {
            internal string Id, Title, Kind;
            internal bool Junction, NeedsOwner;
            internal readonly List<Socket> Ports = new List<Socket>();
            internal float Width => Junction ? JunctionWidth : DeviceWidth;
            internal float Height => Junction ? 40 : 62 + PortSpacing * (Ports.Count == 0 ? 0 : Ports.Max(p => p.Row) + 1);
        }

        private sealed class Socket
        {
            internal Box Box;
            internal string Endpoint, Label;
            internal bool Input, Missing;
            internal int Row;
        }

        private sealed class Wire
        {
            internal string Id, Label, A, B;
            internal bool Shaft, Bearing, NeedsOwner;
            internal float Bend;
        }

        private struct Hit
        {
            internal string Id;
            internal bool Socket, Input;
        }

        private readonly List<Box> boxes = new List<Box>();
        private readonly List<Wire> wires = new List<Wire>();
        private readonly List<string> keyboardOrder = new List<string>();
        private readonly Dictionary<string, Box> byId = new Dictionary<string, Box>();
        private readonly Dictionary<string, Socket> sockets = new Dictionary<string, Socket>();
        private readonly Dictionary<string, string> descriptions = new Dictionary<string, string>();
        private readonly ToolTip tip = new ToolTip { ShowAlways = true };
        private static readonly Color Ink = Color.FromArgb(28, 45, 57);
        private static readonly Color Torque = Color.FromArgb(49, 97, 128);
        private static readonly Color Shaft = Color.FromArgb(14, 117, 105);
        private static readonly Color Selection = Color.FromArgb(9, 83, 177);
        private static readonly Color Attention = Color.FromArgb(142, 70, 12);

        private Dictionary<string, PointF> positions = new Dictionary<string, PointF>();
        private float scale = 1;
        private PointF origin = new PointF(18, 18);
        private Size cameraSize;
        private bool fitted = true, picking, dropping;
        private string selected, moving, pending, hover;
        private bool panning, shifted, socketPressed;
        private Point press, lastMouse;
        private PointF moveStart, preview;

        internal event Action<string> Selected;
        internal event Action<string, string> ConnectRequested;
        internal event Action<string, PointF> PositionChanged;
        internal event Action<string, PointF, string> ItemDropped;
        internal event Action<string> DeleteRequested;
        internal PointF ViewCenter => new PointF((ClientSize.Width / 2f - origin.X) / scale, (ClientSize.Height / 2f - origin.Y) / scale);

        internal DrivelineCanvas()
        {
            Name = "DrivelineCanvas";
            Dock = DockStyle.Fill;
            SetStyle(ControlStyles.Selectable | ControlStyles.OptimizedDoubleBuffer | ControlStyles.UserPaint |
                ControlStyles.AllPaintingInWmPaint | ControlStyles.ResizeRedraw, true);
            AllowDrop = true;
            TabStop = true;
            BackColor = Color.FromArgb(239, 243, 245);
            AccessibleRole = AccessibleRole.Diagram;
            AccessibleName = "Driveline graph";
            AccessibleDescription = KeyHelp;
            ClientSizeChanged += (s,e) => ResizeView();
            VisibleChanged += (s,e) => ResizeView();
        }

        internal void Bind(Driveline graph, Dictionary<string, PointF> layout, string selectedId)
        {
            positions = layout ?? new Dictionary<string, PointF>();
            boxes.Clear();
            wires.Clear();
            keyboardOrder.Clear();
            byId.Clear();
            sockets.Clear();
            descriptions.Clear();
            if (graph != null) BuildScene(graph);
            if (pending != null && !sockets.ContainsKey(pending)) pending = null;
            if (moving != null && !byId.ContainsKey(moving)) moving = null;
            SelectItem(selectedId);
            Invalidate();
        }

        private void BuildScene(Driveline graph)
        {
            var endpointIds = new HashSet<string>(graph.Endpoints.Select(e => e.Id));
            string EndKey(string id) => DrivelineViewKey.For(graph, "endpoint", id);
            foreach (var device in graph.Devices)
            {
                var box = new Box { Id = DrivelineViewKey.For(graph, "device", device.Id), Title = device.Name, Kind = device.Type, NeedsOwner = string.IsNullOrEmpty(device.Component) };
                if (!AddBox(box)) continue;
                foreach (var direction in new[] { "input", "output" })
                {
                    int row = 0;
                    foreach (var port in device.Ports.Where(p => p.Direction == direction).OrderBy(p => p.Index))
                    {
                        var socket = new Socket { Box = box, Endpoint = EndKey(port.Endpoint), Label = port.Name, Input = direction == "input",
                            Missing = !endpointIds.Contains(port.Endpoint), Row = row++ };
                        box.Ports.Add(socket);
                        if (string.IsNullOrEmpty(socket.Endpoint) || sockets.ContainsKey(socket.Endpoint)) continue;
                        sockets.Add(socket.Endpoint, socket);
                        Describe(socket.Endpoint, box.Title + " / " + socket.Label + (socket.Missing ? " (missing endpoint)" : ""));
                    }
                }
            }
            foreach (var endpoint in graph.Endpoints)
            {
                var key = EndKey(endpoint.Id);
                if (key != null && !sockets.ContainsKey(key))
                    AddBox(new Box { Id = key, Title = endpoint.Name, Kind = "Endpoint", Junction = true, NeedsOwner = string.IsNullOrEmpty(endpoint.Component) });
            }
            foreach (var shaft in graph.Shafts)
                AddWire(new Wire { Id = DrivelineViewKey.For(graph, "shaft", shaft.Id), A = EndKey(shaft.A), B = EndKey(shaft.B), Label = shaft.Name ?? "Shaft section",
                    Shaft = true, NeedsOwner = string.IsNullOrEmpty(shaft.Component) });
            foreach (var link in graph.Connections)
            {
                bool direct = link.Kind == "direct" || link.Kind == "internal";
                AddWire(new Wire { Id = DrivelineViewKey.For(graph, "connection", link.Id), A = EndKey(link.A), B = EndKey(link.B),
                    Label = direct ? "Direct" : link.Kind ?? "Connection", Bearing = link.Kind == "bearing" }, direct ? "Direct connection" : null);
            }
            OrientTorquePaths();
            PlaceBoxes();
            RouteWires();
        }

        private bool AddBox(Box box)
        {
            if (string.IsNullOrEmpty(box.Id) || byId.ContainsKey(box.Id)) return false;
            boxes.Add(box);
            byId.Add(box.Id, box);
            Describe(box.Id, box.Title + " (" + box.Kind + ")" + (box.NeedsOwner ? " · CAD group required" : ""));
            return true;
        }

        private void AddWire(Wire wire, string description = null)
        {
            if (string.IsNullOrEmpty(wire.Id) || descriptions.ContainsKey(wire.Id)) return;
            wires.Add(wire);
            Describe(wire.Id, description ?? wire.Label + (wire.NeedsOwner ? " · Assign Driveshaft" : ""));
        }

        private void Describe(string id, string description)
        {
            descriptions[id] = description;
            keyboardOrder.Add(id);
        }

        // The physical records may store ends in either order. Follow each output to
        // its downstream input before drawing arrows or laying out the device tree.
        private void OrientTorquePaths()
        {
            var incident = wires.Where(w => !w.Bearing)
                .SelectMany(w => new[] { (id: w.A, wire: w), (id: w.B, wire: w) }).ToLookup(pair => pair.id, pair => pair.wire);
            var oriented = new HashSet<Wire>();
            var queue = new Queue<string>(sockets.Values.Where(s => !s.Input).Select(s => s.Endpoint));
            while (queue.Count > 0)
            {
                string from = queue.Dequeue();
                foreach (var wire in incident[from])
                {
                    if (!oriented.Add(wire)) continue;
                    if (wire.B == from) (wire.A, wire.B) = (wire.B, wire.A);
                    if (wire.B != null && !sockets.ContainsKey(wire.B)) queue.Enqueue(wire.B);
                }
            }
        }

        private Box Owner(string endpoint)
        {
            if (endpoint == null) return null;
            if (sockets.TryGetValue(endpoint, out var socket)) return socket.Box;
            return byId.TryGetValue(endpoint, out var box) ? box : null;
        }

        private void PlaceBoxes()
        {
            // If the last other record sharing a name was deleted, the surviving
            // box still owns the position saved under its former qualified key.
            foreach (var box in boxes.Where(b => !positions.ContainsKey(b.Id) && DrivelineViewKey.Kind(b.Id) == null))
            {
                var former = (box.Junction ? "endpoint:" : "device:") + box.Id;
                if (positions.TryGetValue(former, out var saved) && Finite(saved)) positions[box.Id] = saved;
            }
            // Place the graph in torque-flow order. Cycles and disconnected records
            // in an incomplete draft still get their own selectable positions.
            var children = boxes.ToDictionary(b => b, b => new List<Box>());
            var incoming = boxes.ToDictionary(b => b, b => 0);
            var branchOrder = new Dictionary<Box, (int device, int output)>();
            foreach (var wire in wires.Where(w => !w.Bearing))
            {
                var a = Owner(wire.A);
                var b = Owner(wire.B);
                if (a == null || b == null || a == b || children[a].Contains(b)) continue;
                children[a].Add(b);
                incoming[b]++;
                branchOrder[b] = (boxes.IndexOf(a), sockets.TryGetValue(wire.A, out var source) ? source.Row : 0);
            }
            var rank = boxes.ToDictionary(b => b, b => 0);
            var queue = new Queue<Box>(boxes.Where(b => incoming[b] == 0));
            while (queue.Count > 0)
            {
                var current = queue.Dequeue();
                foreach (var child in children[current])
                {
                    rank[child] = Math.Max(rank[child], rank[current] + 1);
                    if (--incoming[child] == 0) queue.Enqueue(child);
                }
            }
            var occupied = boxes.Where(b => positions.TryGetValue(b.Id, out var p) && Finite(p)).Select(Rect).ToList();
            // Fold long paths into bands to use the height of the SolidWorks task pane.
            int columns = Math.Max(2, Math.Min(6, (ClientSize.Width + 48) / 225));
            float bandTop = 0;
            foreach (var band in boxes.GroupBy(b => rank[b] / columns).OrderBy(g => g.Key))
            {
                float bandHeight = 0;
                foreach (var column in band.GroupBy(b => rank[b] % columns))
                {
                    float y = bandTop;
                    foreach (var box in column.OrderBy(b => branchOrder.TryGetValue(b, out var order) ? order : (-1, 0)))
                    {
                        if (!positions.TryGetValue(box.Id, out var saved) || !Finite(saved))
                        {
                            var bounds = new RectangleF(column.Key * ColumnSpacing, y, box.Width, box.Height);
                            while (occupied.Any(other => RectangleF.Inflate(other, 12, 18).IntersectsWith(bounds))) bounds.Y += 34;
                            occupied.Add(bounds);
                            positions[box.Id] = box.Junction ? Center(bounds) : bounds.Location;
                        }
                        y += box.Height + 30;
                    }
                    bandHeight = Math.Max(bandHeight, y - bandTop);
                }
                bandTop += bandHeight + 44;
            }
        }

        private static bool Finite(PointF p) => !float.IsNaN(p.X) && !float.IsInfinity(p.X) && !float.IsNaN(p.Y) && !float.IsInfinity(p.Y);
        private static PointF Center(RectangleF rect) => new PointF(rect.X + rect.Width / 2, rect.Y + rect.Height / 2);
        private RectangleF Rect(Box box)
        {
            var p = moving == box.Id ? preview : positions[box.Id];
            if (box.Junction) p += new SizeF(-box.Width / 2, -box.Height / 2);
            return new RectangleF(p, new SizeF(box.Width, box.Height));
        }
        private static PointF PortPoint(RectangleF rect, Socket socket) =>
            new PointF(socket.Input ? rect.Left : rect.Right, rect.Top + 60 + socket.Row * PortSpacing);
        private bool HasAnchor(string id) => id != null && (sockets.ContainsKey(id) || byId.ContainsKey(id) && byId[id].Junction);
        private PointF Anchor(string id, bool incoming)
        {
            if (sockets.TryGetValue(id, out var socket)) return PortPoint(Rect(socket.Box), socket);
            var rect = Rect(byId[id]);
            return new PointF(incoming ? rect.Left : rect.Right, Center(rect).Y);
        }

        internal PointF PositionOf(string id)
        {
            if (id == null) return ViewCenter;
            if (DrivelineViewKey.Kind(id) == null && HasAnchor("endpoint:" + id)) id = "endpoint:" + id;
            if (byId.TryGetValue(id, out var box)) return Center(Rect(box));
            if (sockets.TryGetValue(id, out var socket)) return PortPoint(Rect(socket.Box), socket);
            var wire = wires.FirstOrDefault(w => w.Id == id);
            if (wire == null) return ViewCenter;
            Ends(wire, out var a, out var b);
            return WireCenter(a, b, wire.Bend);
        }

        private void Ends(Wire wire, out PointF a, out PointF b)
        {
            bool start = HasAnchor(wire.A), end = HasAnchor(wire.B);
            if (start) a = Anchor(wire.A, false);
            else if (end) { a = Anchor(wire.B, true); a.X -= 150; }
            else a = new PointF(0, (boxes.Count == 0 ? 0 : boxes.Max(box => Rect(box).Bottom)) + 42 + 42 * wires.IndexOf(wire));
            b = end ? Anchor(wire.B, true) : new PointF(a.X + 150, a.Y);
        }

        private PointF ToGraph(Point p) => new PointF((p.X - origin.X) / scale, (p.Y - origin.Y) / scale);
        internal PointF ToClient(PointF p) => new PointF(p.X * scale + origin.X, p.Y * scale + origin.Y);

        internal void FitGraph()
        {
            fitted = true;
            cameraSize = Size.Empty;
            ResizeView(explicitFit: true);
        }

        private void ResizeView(bool explicitFit = false)
        {
            var size = ClientSize;
            if (size.Width < 1 || size.Height < 1 || !Visible || size == cameraSize) return;
            // Selecting an item can open the inspector synchronously. Keep the
            // current hit-test transform until the drag or socket pair is complete.
            if (picking || dropping || panning || moving != null || socketPressed || (pending != null && !explicitFit)) return;
            var previous = cameraSize;
            cameraSize = size;
            if (!fitted)
            {
                if (!previous.IsEmpty)
                    origin += new SizeF((size.Width - previous.Width) / 2f, (size.Height - previous.Height) / 2f);
                Invalidate();
                return;
            }
            if (boxes.Count + wires.Count == 0) { scale = 1; origin = new PointF(18, 18); Invalidate(); return; }
            var extents = boxes.Select(Rect).ToList();
            foreach (var wire in wires)
            {
                Ends(wire, out var a, out var b);
                float bend = wire.Bend;
                using (var path = Curve(a, b, bend)) extents.Add(RectangleF.Union(path.GetBounds(), LabelRect(wire, a, b, bend)));
            }
            var area = extents.Aggregate(RectangleF.Union);
            area.Inflate(14, 16);
            scale = Math.Max(.06f, Math.Min(1, Math.Min(ClientSize.Width / area.Width, ClientSize.Height / area.Height)));
            var center = Center(area);
            origin = new PointF(ClientSize.Width / 2f - center.X * scale, ClientSize.Height / 2f - center.Y * scale);
            Invalidate();
        }

        private void ZoomAt(Point location, float multiplier)
        {
            fitted = false;
            var fixedPoint = ToGraph(location);
            scale = Math.Max(.06f, Math.Min(3f, scale * multiplier));
            origin = new PointF(location.X - fixedPoint.X * scale, location.Y - fixedPoint.Y * scale);
            cameraSize = ClientSize;
            Invalidate();
        }

        private static bool Wraps(PointF a, PointF b) => b.X < a.X + 18;
        private void RouteWires()
        {
            var lanes = new List<RectangleF>();
            foreach (var wire in wires)
            {
                Ends(wire, out var a, out var b);
                float middle = (a.Y + b.Y) / 2;
                wire.Bend = middle;
                if (!Wraps(a, b)) continue;
                float left = b.X - 40, right = a.X + 40;
                // Returning branches get separate lanes between rows. This keeps two
                // outputs visually distinct even when their device sockets are adjacent.
                var obstacles = boxes.Select(Rect).Concat(lanes)
                    .Where(r => r.Right > left && r.Left < right).ToArray();
                var candidates = new List<float> { middle };
                foreach (var obstacle in obstacles)
                {
                    candidates.Add(obstacle.Top - 14);
                    candidates.Add(obstacle.Bottom + 23);
                }
                wire.Bend = candidates.Where(y => obstacles.All(r => y <= r.Top - 14 || y >= r.Bottom + 23))
                    .OrderBy(y => Math.Abs(y - middle)).First();
                lanes.Add(new RectangleF(left, wire.Bend - 6, right - left, 12));
            }
        }
        private static PointF WireCenter(PointF a, PointF b, float bend) =>
            new PointF((a.X + b.X) / 2, bend);

        private static GraphicsPath Curve(PointF a, PointF b, float bend)
        {
            var path = new GraphicsPath();
            if (Wraps(a, b))
            {
                path.AddBeziers(new[] { a, new PointF(a.X + 52, a.Y), new PointF(a.X + 52, bend), new PointF(a.X, bend),
                    new PointF(a.X, bend), new PointF(b.X, bend), new PointF(b.X, bend),
                    new PointF(b.X - 52, bend), new PointF(b.X - 52, b.Y), b });
            }
            else
            {
                float handle = Math.Max(25, Math.Min(140, (b.X - a.X) * .45f));
                path.AddBezier(a, new PointF(a.X + handle, a.Y), new PointF(b.X - handle, b.Y), b);
            }
            return path;
        }
        private static RectangleF LabelRect(Wire wire, PointF a, PointF b, float bend)
        {
            var mid = WireCenter(a, b, bend);
            float width = Math.Min(170, Math.Max(38, (wire.Label ?? "").Length * 7 + 12));
            if (wire.NeedsOwner) width = Math.Max(width, 118);
            if (wire.NeedsOwner) return new RectangleF(mid.X - width / 2, mid.Y - 17, width, 34);
            return new RectangleF(mid.X - width / 2, mid.Y - 19, width, 18);
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            var g = e.Graphics;
            if (boxes.Count + wires.Count == 0)
            {
                TextRenderer.DrawText(g, "Add a device or open a driveline template.", Font, ClientRectangle,
                    SystemColors.GrayText, TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.WordBreak);
                return;
            }
            var view = g.Save();
            g.SmoothingMode = SmoothingMode.AntiAlias;
            g.TextRenderingHint = System.Drawing.Text.TextRenderingHint.AntiAliasGridFit;
            g.TranslateTransform(origin.X, origin.Y);
            g.ScaleTransform(scale, scale);
            float typeScale = Math.Min(1.65f, Math.Max(1f, 1f / scale));
            using (var heading = new Font(Font.FontFamily, Font.Size * typeScale, FontStyle.Bold))
            using (var labelFont = new Font(Font.FontFamily, Font.Size * Math.Min(1.35f, typeScale)))
            using (var format = new StringFormat { LineAlignment = StringAlignment.Center, Trimming = StringTrimming.EllipsisCharacter, FormatFlags = StringFormatFlags.NoWrap })
            {
                foreach (var wire in wires) DrawWire(g, wire, format, labelFont);
                if (pending != null && HasAnchor(pending))
                {
                    var start = Anchor(pending, false);
                    var end = ToGraph(lastMouse);
                    using (var path = Curve(start, end, (start.Y + end.Y) / 2))
                    using (var pen = new Pen(Selection, 2 / scale) { DashStyle = DashStyle.Dash }) g.DrawPath(pen, path);
                }
                foreach (var box in boxes) DrawBox(g, box, format, heading, labelFont);
            }
            g.Restore(view);
            if (Focused) ControlPaint.DrawFocusRectangle(g, Rectangle.Inflate(ClientRectangle, -2, -2));
        }

        private void DrawWire(Graphics g, Wire wire, StringFormat format, Font labelFont)
        {
            Ends(wire, out var a, out var b);
            float bend = wire.Bend;
            bool missing = !HasAnchor(wire.A) || !HasAnchor(wire.B);
            Color color = selected == wire.Id ? Selection : missing || wire.NeedsOwner ? Attention : wire.Shaft ? Shaft : Torque;
            using (var path = Curve(a, b, bend))
            using (var pen = new Pen(color, (selected == wire.Id ? 3.4f : 1.8f) / Math.Max(.42f, scale)))
            {
                if (wire.Bearing || missing) pen.DashStyle = DashStyle.Dash;
                if (!wire.Bearing) pen.EndCap = LineCap.ArrowAnchor;
                g.DrawPath(pen, path);
            }
            if (scale < .36 && selected != wire.Id && !wire.Shaft) return;
            var label = LabelRect(wire, a, b, bend);
            using (var surface = new SolidBrush(BackColor))
            using (var ink = new SolidBrush(color))
            {
                g.FillRectangle(surface, label);
                format.Alignment = StringAlignment.Center;
                var name = new RectangleF(label.X, label.Y, label.Width, wire.NeedsOwner ? label.Height / 2 : label.Height);
                g.DrawString(wire.Label, labelFont, ink, name, format);
                if (wire.NeedsOwner)
                {
                    name.Y += name.Height;
                    g.DrawString(missing ? "Missing endpoint" : "Assign CAD", labelFont, ink, name, format);
                }
            }
        }

        private void DrawBox(Graphics g, Box box, StringFormat format, Font heading, Font labelFont)
        {
            var rect = Rect(box);
            bool active = selected == box.Id;
            using (var body = new SolidBrush(Color.White))
            using (var border = new Pen(active ? Selection : box.Junction ? Shaft : Torque, (active ? 3 : 1.4f) / Math.Max(.45f, scale)))
            using (var ink = new SolidBrush(Ink))
            {
                g.FillRectangle(body, rect);
                g.DrawRectangle(border, rect.X, rect.Y, rect.Width, rect.Height);
                float inset = box.Junction ? 11 : 9;
                format.Alignment = StringAlignment.Near;
                var line = new RectangleF(rect.X + inset, rect.Y + 2, rect.Width - inset * 2, box.Junction ? 20 : 25);
                g.DrawString(box.Title ?? box.Kind, heading, ink, line, format);
                line.Y += box.Junction ? 18 : 23;
                g.DrawString(box.NeedsOwner ? box.Kind + " · Assign CAD" : box.Kind, labelFont,
                    box.NeedsOwner ? Brushes.SaddleBrown : Brushes.DimGray, line, format);
                if (box.Junction)
                {
                    return;
                }
                foreach (var socket in box.Ports)
                {
                    var p = PortPoint(rect, socket);
                    DrawSocket(g, p, selected == socket.Endpoint || pending == socket.Endpoint, socket.Missing);
                    var label = new RectangleF(socket.Input ? rect.Left + inset : rect.Left + rect.Width / 2,
                        p.Y - 10, rect.Width / 2 - inset, 20);
                    format.Alignment = socket.Input ? StringAlignment.Near : StringAlignment.Far;
                    g.DrawString(socket.Label ?? "", labelFont, ink, label, format);
                }
            }
        }

        private static void DrawSocket(Graphics g, PointF p, bool active, bool missing)
        {
            float radius = active ? 6 : 4;
            using (var fill = new SolidBrush(active ? Selection : missing ? Attention : Torque))
                g.FillEllipse(fill, p.X - radius, p.Y - radius, radius * 2, radius * 2);
        }

        private Hit HitAt(Point client)
        {
            var p = ToGraph(client);
            float radius = Math.Min(18, Math.Max(8, 8 / scale));
            for (int i = boxes.Count - 1; i >= 0; i--)
            {
                var box = boxes[i];
                var rect = Rect(box);
                if (!RectangleF.Inflate(rect, radius, radius).Contains(p)) continue;
                foreach (var socket in box.Ports)
                    if (socket.Endpoint != null && Near(p, PortPoint(rect, socket), radius))
                        return new Hit { Id = socket.Endpoint, Socket = true, Input = socket.Input };
                if (rect.Contains(p)) return new Hit { Id = box.Id };
            }
            using (var stroke = new Pen(Color.Black, Math.Max(8, 9 / scale)))
                for (int i = wires.Count - 1; i >= 0; i--)
                {
                    var wire = wires[i];
                    Ends(wire, out var a, out var b);
                    float bend = wire.Bend;
                    using (var path = Curve(a, b, bend))
                        if ((scale >= .36 || selected == wire.Id || wire.Shaft) && LabelRect(wire, a, b, bend).Contains(p) || path.IsOutlineVisible(p, stroke))
                            return new Hit { Id = wire.Id };
                }
            return new Hit();
        }

        private static bool Near(PointF a, PointF b, float radius) =>
            (a.X - b.X) * (a.X - b.X) + (a.Y - b.Y) * (a.Y - b.Y) <= radius * radius;

        internal void SelectItem(string id, bool reveal = false)
        {
            selected = id;
            string message = id != null && descriptions.TryGetValue(id, out var title) ? title : "";
            AccessibleDescription = message.Length == 0 ? KeyHelp : message + ". " + KeyHelp;
            if (reveal && message.Length != 0)
            {
                var point = PositionOf(id);
                var screen = Point.Round(ToClient(point));
                if (!Rectangle.Inflate(ClientRectangle, -16, -16).Contains(screen))
                {
                    fitted = false;
                    origin = new PointF(ClientSize.Width / 2f - point.X * scale, ClientSize.Height / 2f - point.Y * scale);
                    cameraSize = ClientSize;
                }
            }
            Invalidate();
        }

        private void Pick(string id, bool reveal = false)
        {
            SelectItem(id, reveal);
            Selected?.Invoke(id);
        }

        protected override void OnMouseDown(MouseEventArgs e)
        {
            base.OnMouseDown(e);
            Focus();
            lastMouse = press = e.Location;
            shifted = false;
            if (e.Button == MouseButtons.Middle) { panning = true; Capture = true; Cursor = Cursors.SizeAll; return; }
            if (e.Button != MouseButtons.Left) return;
            var hit = HitAt(e.Location);
            picking = true;
            try { Pick(hit.Id); }
            finally { picking = false; }
            if (hit.Socket)
            {
                if (hit.Input && pending != null && pending != hit.Id) { Complete(hit.Id); return; }
                pending = hit.Input ? null : hit.Id;
                socketPressed = pending != null;
                Capture = socketPressed;
            }
            else
            {
                pending = null;
                if (hit.Id != null && byId.ContainsKey(hit.Id))
                {
                    moving = hit.Id;
                    preview = moveStart = positions[moving];
                    Capture = true;
                }
            }
            ResizeView();
            Invalidate();
        }

        protected override void OnMouseMove(MouseEventArgs e)
        {
            base.OnMouseMove(e);
            var old = lastMouse;
            lastMouse = e.Location;
            if (panning)
            {
                if (e.Location != old) fitted = false;
                origin += new SizeF(e.X - old.X, e.Y - old.Y);
            }
            else if (moving != null || socketPressed)
            {
                if (Math.Abs(e.X - press.X) + Math.Abs(e.Y - press.Y) > 3) shifted = true;
                if (moving != null && shifted)
                {
                    preview = new PointF(moveStart.X + (e.X - press.X) / scale, moveStart.Y + (e.Y - press.Y) / scale);
                    RouteWires();
                }
            }
            else
            {
                var hit = HitAt(e.Location);
                Cursor = hit.Socket ? Cursors.Cross : hit.Id != null ? Cursors.Hand : Cursors.Default;
                if (hover != hit.Id)
                {
                    hover = hit.Id;
                    tip.SetToolTip(this, hover != null && descriptions.TryGetValue(hover, out var value) ? value : "");
                }
                if (pending == null) return;
            }
            Invalidate();
        }

        private void Complete(string input)
        {
            string output = pending;
            pending = null;
            socketPressed = false;
            if (output != null && input != null && output != input)
                ConnectRequested?.Invoke(DrivelineViewKey.Raw(output), DrivelineViewKey.Raw(input));
            Capture = false;
            ResizeView();
            Invalidate();
        }

        protected override void OnMouseUp(MouseEventArgs e)
        {
            base.OnMouseUp(e);
            if (e.Button == MouseButtons.Left && socketPressed && shifted)
            {
                var hit = HitAt(e.Location);
                Complete(hit.Socket && hit.Input ? hit.Id : null);
            }
            else if (e.Button == MouseButtons.Left && moving != null && shifted)
            {
                var id = moving;
                var point = preview;
                moving = null;
                PositionChanged?.Invoke(id, point);
            }
            moving = null;
            panning = socketPressed = false;
            Capture = false;
            Cursor = Cursors.Default;
            ResizeView();
            Invalidate();
        }

        protected override void OnMouseCaptureChanged(EventArgs e)
        {
            base.OnMouseCaptureChanged(e);
            if (!Capture)
            {
                moving = null;
                panning = socketPressed = false;
                RouteWires();
                ResizeView();
                Invalidate();
            }
        }

        protected override void OnMouseWheel(MouseEventArgs e)
        {
            base.OnMouseWheel(e);
            ZoomAt(e.Location, (float)Math.Pow(1.2, e.Delta / 120.0));
        }

        protected override bool IsInputKey(Keys keyData)
        {
            var key = keyData & Keys.KeyCode;
            return key == Keys.Left || key == Keys.Right || key == Keys.Up || key == Keys.Down || key == Keys.Enter ||
                key == Keys.Home || key == Keys.Escape || base.IsInputKey(keyData);
        }

        protected override void OnKeyDown(KeyEventArgs e)
        {
            base.OnKeyDown(e);
            switch (e.KeyCode)
            {
                case Keys.Escape:
                    pending = moving = null;
                    panning = socketPressed = false;
                    Capture = false;
                    break;
                case Keys.Home: FitGraph(); break;
                case Keys.Add: case Keys.Oemplus: ZoomAt(PointToClientCenter(), 1.2f); break;
                case Keys.Subtract: case Keys.OemMinus: ZoomAt(PointToClientCenter(), 1 / 1.2f); break;
                case Keys.Delete: if (selected != null) DeleteRequested?.Invoke(selected); break;
                case Keys.Enter: case Keys.Space:
                    if (selected != null && sockets.TryGetValue(selected, out var keySocket))
                    {
                        if (pending != null && keySocket.Input) Complete(selected);
                        else if (!keySocket.Input) pending = selected;
                    }
                    break;
                case Keys.Left: case Keys.Right: case Keys.Up: case Keys.Down:
                    var dx = e.KeyCode == Keys.Left ? -1 : e.KeyCode == Keys.Right ? 1 : 0;
                    var dy = e.KeyCode == Keys.Up ? -1 : e.KeyCode == Keys.Down ? 1 : 0;
                    if (e.Shift)
                    {
                        fitted = false;
                        origin += new SizeF(dx * 30, dy * 30);
                    }
                    else if (e.Control && selected != null && byId.ContainsKey(selected))
                    {
                        var point = positions[selected];
                        point += new SizeF(dx * 12, dy * 12);
                        PositionChanged?.Invoke(selected, point);
                        RouteWires();
                    }
                    else if (keyboardOrder.Count > 0)
                    {
                        int index = keyboardOrder.IndexOf(selected);
                        if (index < 0) index = dx + dy > 0 ? -1 : 0;
                        Pick(keyboardOrder[(index + dx + dy + keyboardOrder.Count) % keyboardOrder.Count], true);
                    }
                    break;
                default: return;
            }
            e.Handled = e.SuppressKeyPress = true;
            ResizeView();
            Invalidate();
        }

        private Point PointToClientCenter() => new Point(ClientSize.Width / 2, ClientSize.Height / 2);

        private static string DropToken(IDataObject data) => data?.GetData(DataFormats.StringFormat) as string ??
            data?.GetData(DataFormats.UnicodeText) as string ?? data?.GetData(DataFormats.Text) as string;
        protected override void OnDragEnter(DragEventArgs e)
        {
            base.OnDragEnter(e);
            SetDropEffect(e);
            dropping = e.Effect != DragDropEffects.None;
        }
        protected override void OnDragOver(DragEventArgs e) { base.OnDragOver(e); SetDropEffect(e); }
        protected override void OnDragLeave(EventArgs e)
        {
            base.OnDragLeave(e);
            dropping = false;
            ResizeView();
        }
        private static void SetDropEffect(DragEventArgs e)
        {
            var token = DropToken(e.Data);
            bool accepted = token != null && (token.StartsWith("type:", StringComparison.Ordinal) || token.StartsWith("cad:", StringComparison.Ordinal));
            e.Effect = accepted ? e.AllowedEffect & DragDropEffects.Copy : DragDropEffects.None;
        }
        protected override void OnDragDrop(DragEventArgs e)
        {
            base.OnDragDrop(e);
            SetDropEffect(e);
            bool empty = boxes.Count + wires.Count == 0;
            dropping = true;
            try
            {
                if (e.Effect == DragDropEffects.None) return;
                var point = PointToClient(new Point(e.X, e.Y));
                ItemDropped?.Invoke(DropToken(e.Data), ToGraph(point), HitAt(point).Id);
            }
            finally
            {
                dropping = false;
                // Opening the inspector for the first box must leave it where it was dropped.
                if (empty && boxes.Count != 0 && ClientSize.Width > 0 && ClientSize.Height > 0) cameraSize = ClientSize;
                ResizeView();
            }
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) tip.Dispose();
            base.Dispose(disposing);
        }
    }
}
