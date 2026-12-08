using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class FastenerEditor : HandbookForm
    {
        private const double MaximumPointGap = 0.001;
        internal const string WholeFastenerChoice = "The complete fastener (experimental)";
        internal new sealed class Owner
        {
            public string Id { get; }
            public string Label { get; }
            public bool IsFrame { get; }
            public bool Dormant { get; }
            public bool IsPanel { get; set; }
            public bool HasSupportedMounts { get; set; }
            public IReadOnlyList<MountAnchor> Points { get; }

            public Owner(string id, string label, bool isFrame, bool dormant, IReadOnlyList<MountAnchor> points)
            {
                Id = id;
                Label = label;
                IsFrame = isFrame;
                Dormant = dormant;
                Points = points;
            }
        }

        private sealed class Endpoint
        {
            public readonly ComboBox Owner;
            public readonly ComboBox Point;
            public readonly Button Pick;
            public readonly Button Capture;
            public readonly Label Unavailable = new Label { AutoSize = true, ForeColor = Color.DarkRed };
            public readonly bool IsParent;
            public IReadOnlyDictionary<string, string> PointLabels;
            public string OwnerId;
            public string PointId;
            public string PointName;
            public MountAnchor Captured;

            public Endpoint(bool parent)
            {
                IsParent = parent;
                var side = parent ? "Parent" : "Child";
                Owner = Choices("Fastener" + side + "Owner", side + " component", nameof(FastenerEditor.Owner.Label));
                Point = Choices("Fastener" + side + "Point", side + " saved point", null);
                Point.FormattingEnabled = true;
                Point.Format += (sender, args) => FormatPoint(args, PointLabels);
                Pick = new Button
                {
                    AutoSize = true, Text = "Pick " + side.ToLowerInvariant(),
                    Name = "FastenerPick" + side
                };
                Capture = new Button { AutoSize = true, Text = "Use CAD selection", Name = "FastenerCapture" + side };
            }

            public void Load(string id, MountAnchor anchor)
            {
                OwnerId = anchor?.ComponentId;
                PointId = id;
                PointName = anchor?.Name;
            }

            public void ClearPoint()
            {
                PointId = null;
                PointName = null;
                Captured = null;
            }
        }

        private readonly Endpoint parent = new Endpoint(true);
        private readonly Endpoint child = new Endpoint(false);
        private readonly TextBox fastenerName = new TextBox { Name = "FastenerName", Dock = DockStyle.Fill };
        private readonly ComboBox type = Choices("FastenerType", "Attachment type", null);
        private readonly ComboBox strengthBasis = Choices("FastenerStrengthBasis", "Failure force applies to", null);
        private readonly NumericUpDown spring = Number("FastenerSpring", 0, 100000000, 0);
        private readonly NumericUpDown damping = Number("FastenerDamping", 0, 100000, 0);
        private readonly NumericUpDown strength = Number("FastenerStrength", 1, 10000000, 4000);
        private readonly NumericUpDown shortLink = Number("FastenerLength", 1, 50, 6);
        private readonly NumericUpDown releaseExtension = Number("FastenerReleaseExtension", 0, 1000000000, 0);
        private readonly TextBox releaseSet = new TextBox { Name = "FastenerReleaseSet", Dock = DockStyle.Fill };
        private readonly Button settings = new Button { Text = "Fastener settings…", Name = "FastenerSettings", AutoSize = true };
        private readonly Button save = new Button { Text = "Save", Name = "FastenerSave", AutoSize = true };
        private readonly Label scopeHelp = new Label { Name = "ConnectionScopeHelp", AutoSize = true };
        private readonly Label feedback = new Label { Name = "FastenerFeedback", AutoSize = true, Visible = false };
        private readonly Label viewportStatus = new Label { Name = "FastenerViewportStatus", AutoSize = true, Visible = false };
        private readonly Label pairStatus = new Label { Name = "FastenerPairStatus", AutoSize = true };
        private readonly ComboBox overlap = Choices("FastenerOverlapPoints", "Overlapping saved points", null);
        private readonly TableLayoutPanel overlapRow = Grid();
        private readonly TableLayoutPanel advanced = Grid();
        private readonly TableLayoutPanel body = new TableLayoutPanel
        {
            ColumnCount = 1, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Dock = DockStyle.Top,
            Padding = new Padding(10)
        };
        private IReadOnlyList<Owner> owners = Array.Empty<Owner>();
        private bool authored, updating, busy;
        private bool reviewedTemplate;
        internal bool ReviewedTemplate
        {
            get => reviewedTemplate;
            set { if (reviewedTemplate != value) { reviewedTemplate = value; RefreshState(); } }
        }
        private readonly MountConnection original;

        public event Action PicksChanged;
        public event Action SaveRequested;
        public string ConnectionId { get; }
        public bool IsEditing => ConnectionId != null;
        public string ParentOwnerId => parent.OwnerId;
        public string ChildOwnerId => child.OwnerId;
        public string ParentPointId => parent.PointId;
        public string ChildPointId => child.PointId;
        public bool? PickParent { get; private set; }
        internal event Action<bool> CaptureRequested;
        public Owner ParentOwner => FindOwner(ParentOwnerId);
        public Owner ChildOwner => FindOwner(ChildOwnerId);

        public FastenerEditor(IReadOnlyList<Owner> owners, MountConnection existing, bool authored,
            MountAnchor existingParent = null, MountAnchor existingChild = null, string nextName = "Fastener")
        {
            original = existing;
            ConnectionId = existing?.Id;
            Text = IsEditing ? "Edit fastener" : "Add fastener";
            Name = "FastenerEditor";
            StartPosition = FormStartPosition.CenterParent;
            ShowInTaskbar = false;
            ClientSize = new Size(420, 490);
            MinimumSize = new Size(340, 330);
            AutoScaleMode = AutoScaleMode.Font;

            var scrolling = new Panel { Dock = DockStyle.Fill, AutoScroll = true };
            scrolling.Controls.Add(body);
            var buttons = new FlowLayoutPanel
            {
                Dock = DockStyle.Bottom, AutoSize = true, FlowDirection = FlowDirection.RightToLeft,
                Padding = new Padding(6), WrapContents = false
            };
            var close = new Button
            {
                Name = "FastenerClose", Text = "Close", AutoSize = true, DialogResult = DialogResult.Cancel
            };
            close.Click += (sender, args) => Close();
            buttons.Controls.Add(close);
            buttons.Controls.Add(save);
            Controls.Add(scrolling);
            Controls.Add(buttons);
            CancelButton = close;
            AcceptButton = save;

            AddSection(CreateEndpoint(parent, "Parent · blue ring"));
            AddSection(CreateEndpoint(child, "Child · amber diamond"));
            AddField(overlapRow, "Overlapping points", overlap);
            overlapRow.Visible = false;
            AddSection(overlapRow);
            AddSection(pairStatus);
            AddSection(viewportStatus);

            var basic = Grid();
            AddField(basic, "Name", fastenerName);
            AddField(basic, "Type", type);
            AddField(basic, "Failure force applies to", strengthBasis);
            AddSection(basic);
            AddSection(settings);
            AddField(advanced, "Spring (N/m, 0 = auto)", spring);
            AddField(advanced, "Damping (N s/m, 0 = auto)", damping);
            AddField(advanced, "Failure force (N)", strength);
            AddField(advanced, "Release set (optional)", releaseSet);
            AddField(advanced, "Short link (mm)", shortLink);
            releaseExtension.DecimalPlaces = 3;
            AddField(advanced, "Release after stretch (mm, 0 = off)", releaseExtension);
            var helpRow = advanced.RowCount++;
            advanced.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            advanced.Controls.Add(scopeHelp, 0, helpRow);
            advanced.SetColumnSpan(scopeHelp, 2);
            advanced.Visible = false;
            AddSection(advanced);
            AddSection(feedback);
            scrolling.ClientSizeChanged += (sender, args) => FitLabels(scrolling.ClientSize.Width);
            FitLabels(scrolling.ClientSize.Width);

            type.Items.AddRange(new object[] { "Breakable attachment", "Non-breaking attachment" });
            strengthBasis.Items.AddRange(new object[] { "Each connector beam", WholeFastenerChoice });
            strengthBasis.SelectedIndex = string.IsNullOrEmpty(existing?.StrengthBasis) || existing.StrengthBasis == "per_beam" ? 0 :
                existing.StrengthBasis == MountConnection.WholeFastener ? 1 : -1;
            type.SelectedIndex = existing == null || existing.Template == "breakable_fastener" ? 0 :
                existing.Template == "fixed" ? 1 : -1;
            fastenerName.Text = existing?.Name ?? nextName;
            if (existing != null)
            {
                spring.Value = Clamp(spring, existing.Spring);
                damping.Value = Clamp(damping, existing.Damping);
                strength.Value = Clamp(strength, existing.Strength);
                shortLink.Value = Clamp(shortLink, (existing.AttachmentLength > 0 ? existing.AttachmentLength : .006) * 1000);
                if (existing.ReleaseExtension.HasValue)
                    releaseExtension.Value = Clamp(releaseExtension, existing.ReleaseExtension.Value * 1000);
                releaseSet.Text = existing.ReleaseSet ?? "";
                parent.Load(existing.AnchorA, existingParent ?? SavedPoint(owners, existing.AnchorA));
                child.Load(existing.AnchorB, existingChild ?? SavedPoint(owners, existing.AnchorB));
            }
            else PickParent = true;

            Bind(parent, child);
            Bind(child, parent);
            type.SelectedIndexChanged += (sender, args) => RefreshState();
            strengthBasis.SelectedIndexChanged += (sender, args) => RefreshState();
            spring.ValueChanged += (sender, args) => RefreshState();
            damping.ValueChanged += (sender, args) => RefreshState();
            releaseExtension.ValueChanged += (sender, args) => RefreshState();
            strength.ValueChanged += (sender, args) => RefreshState();
            overlap.FormattingEnabled = true;
            overlap.Format += (sender, args) => FormatPoint(args, (PickParent == true ? parent : child).PointLabels);
            overlap.SelectedIndexChanged += (sender, args) => AfterSelection(overlap, () =>
            {
                if (overlap.SelectedItem is MountAnchor point) Pick(new[] { point.Id });
            });
            settings.Click += (sender, args) =>
            {
                advanced.Visible = !advanced.Visible;
                settings.Text = advanced.Visible ? "Hide fastener settings" : "Fastener settings…";
            };
            save.Click += (sender, args) => SaveRequested?.Invoke();
            ConfigureOwners(owners, authored);
        }

        private static ComboBox Choices(string name, string accessibleName, string displayMember) => new ComboBox
        {
            Name = name, AccessibleName = accessibleName, DisplayMember = displayMember ?? "",
            Dock = DockStyle.Fill, DropDownStyle = ComboBoxStyle.DropDownList,
            AutoCompleteSource = AutoCompleteSource.ListItems, AutoCompleteMode = AutoCompleteMode.SuggestAppend
        };

        private static NumericUpDown Number(string name, decimal minimum, decimal maximum, decimal value) =>
            new NumericUpDown { Name = name, Minimum = minimum, Maximum = maximum, Value = value, DecimalPlaces = 2, Dock = DockStyle.Fill };

        private static decimal Clamp(NumericUpDown field, double value) =>
            double.IsNaN(value) ? field.Value : (decimal)Math.Max((double)field.Minimum, Math.Min((double)field.Maximum, value));

        private static TableLayoutPanel Grid()
        {
            var table = new TableLayoutPanel
            {
                ColumnCount = 2, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                Dock = DockStyle.Top, Margin = new Padding(0, 2, 0, 2)
            };
            table.ColumnStyles.Add(new ColumnStyle(SizeType.AutoSize));
            table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            return table;
        }

        private static void AddField(TableLayoutPanel table, string label, Control value)
        {
            var row = table.RowCount++;
            table.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            table.Controls.Add(new Label { Text = label, AutoSize = true, Anchor = AnchorStyles.Left }, 0, row);
            table.Controls.Add(value, 1, row);
        }

        private static GroupBox CreateEndpoint(Endpoint endpoint, string caption)
        {
            var group = new GroupBox { Text = caption, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink, Dock = DockStyle.Top };
            var inside = Grid();
            var side = endpoint.IsParent ? "Parent" : "Child";
            AddField(inside, side + " component", endpoint.Owner);
            AddField(inside, "Saved point", endpoint.Point);
            var row = inside.RowCount++;
            inside.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            inside.Controls.Add(endpoint.Pick, 0, row);
            inside.Controls.Add(endpoint.Capture, 1, row);
            var feedbackRow = inside.RowCount++;
            inside.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            inside.Controls.Add(endpoint.Unavailable, 0, feedbackRow);
            inside.SetColumnSpan(endpoint.Unavailable, 2);
            group.Controls.Add(inside);
            return group;
        }

        private void AddSection(Control control)
        {
            var row = body.RowCount++;
            body.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            body.Controls.Add(control, 0, row);
        }

        private void FitLabels(int width)
        {
            pairStatus.MaximumSize = feedback.MaximumSize = viewportStatus.MaximumSize = scopeHelp.MaximumSize =
                new Size(Math.Max(220, width - body.Padding.Horizontal - SystemInformation.VerticalScrollBarWidth - 4), 0);
            parent.Unavailable.MaximumSize = child.Unavailable.MaximumSize = new Size(Math.Max(130, width - 170), 0);
        }

        private void Bind(Endpoint own, Endpoint other)
        {
            own.Owner.SelectedIndexChanged += (sender, args) => AfterSelection(own.Owner, () =>
            {
                var id = (own.Owner.SelectedItem as Owner)?.Id;
                if (id == own.OwnerId) return;
                own.OwnerId = id;
                own.ClearPoint();
                if (PickParent == null || other.OwnerId == null) PickParent = own.IsParent;
                SetFeedback("");
                RefreshEndpoints();
            });
            own.Point.SelectedIndexChanged += (sender, args) => AfterSelection(own.Point, () =>
            {
                if (own.Point.SelectedItem is MountAnchor point) ChoosePoint(own, point);
            });
            own.Pick.Click += (sender, args) =>
            {
                PickParent = own.IsParent;
                ClearOverlap();
                RefreshState();
                PicksChanged?.Invoke();
            };
            own.Capture.Click += (sender, args) => CaptureRequested?.Invoke(own.IsParent);
        }

        private void AfterSelection(ComboBox choices, Action change)
        {
            if (updating || busy) return;
            if (!choices.IsHandleCreated)
            {
                change();
                return;
            }

            // Native ComboBox processing reads the selected item after this event returns.
            var selected = choices.SelectedItem;
            choices.BeginInvoke((MethodInvoker)(() =>
            {
                if (!IsDisposed && !updating && !busy && ReferenceEquals(choices.SelectedItem, selected)) change();
            }));
        }

        private Owner FindOwner(string id) => owners.FirstOrDefault(owner => owner.Id == id);
        private MountAnchor FindPoint(Endpoint side) => side.Captured?.Id == side.PointId ? side.Captured :
            FindOwner(side.OwnerId)?.Points.FirstOrDefault(point => point.Id == side.PointId);
        private static MountAnchor SavedPoint(IEnumerable<Owner> owners, string id) =>
            owners.SelectMany(owner => owner.Points).FirstOrDefault(point => point.Id == id);

        public void ConfigureOwners(IReadOnlyList<Owner> value, bool authored)
        {
            owners = value;
            this.authored = authored;
            RefreshEndpoints();
        }

        private void RefreshEndpoints()
        {
            updating = true;
            try
            {
                SetEndpoint(parent, child);
                SetEndpoint(child, parent);
                ClearOverlap();
            }
            finally { updating = false; }
            RefreshState();
            PicksChanged?.Invoke();
        }

        private void SetEndpoint(Endpoint own, Endpoint other)
        {
            own.Owner.BeginUpdate();
            own.Point.BeginUpdate();
            try
            {
                own.Owner.Items.Clear();
                var oppositeOwner=FindOwner(other.OwnerId);
                foreach (var owner in owners.Where(item => item.Id == own.OwnerId || item.Id != other.OwnerId &&
                    (own.IsParent ? !item.Dormant || oppositeOwner?.Dormant != false : !item.IsFrame &&
                        (oppositeOwner?.Dormant != true || item.Dormant))))
                    own.Owner.Items.Add(owner);
                var selected = FindOwner(own.OwnerId);
                own.Owner.SelectedItem = selected;

                own.Point.Items.Clear();
                var points = CandidatePoints(own.IsParent).ToArray();
                var saved = FindPoint(own);
                if (saved != null && !points.Contains(saved)) points = points.Append(saved).ToArray();
                own.PointLabels = DuplicatePointLabels(points);
                foreach (var point in points) own.Point.Items.Add(point);
                own.Point.SelectedItem = points.FirstOrDefault(point => point.Id == own.PointId);
                FitPointDropDown(own.Point, own.PointLabels);
                own.Point.Enabled = points.Length > 0;
                own.Pick.Enabled = CandidatePoints(own.IsParent).Any();
                own.Capture.Enabled = selected != null && (own.IsParent || !selected.IsFrame);
            }
            finally
            {
                own.Point.EndUpdate();
                own.Owner.EndUpdate();
            }
        }

        private static IReadOnlyDictionary<string, string> DuplicatePointLabels(IEnumerable<MountAnchor> points)
        {
            var labels = new Dictionary<string, string>();
            var sameNames = points.GroupBy(point => point.Name, StringComparer.CurrentCultureIgnoreCase)
                .Where(group => group.Skip(1).Any());
            foreach (var name in sameNames)
            {
                var locations = name.GroupBy(point => $"X {point.Position[0] * 1000:0.###} / " +
                    $"Y {point.Position[1] * 1000:0.###} / Z {point.Position[2] * 1000:0.###} mm");
                foreach (var location in locations)
                {
                    var coincident = location.Skip(1).Any();
                    foreach (var point in location)
                        labels[point.Id] = point.Name + " · " + location.Key + (coincident ? " · " + point.Id : "");
                }
            }
            return labels;
        }

        private static void FormatPoint(ListControlConvertEventArgs args, IReadOnlyDictionary<string, string> labels)
        {
            if (args.ListItem is MountAnchor point)
                args.Value = labels != null && labels.TryGetValue(point.Id, out var label) ? label : point.Name;
        }

        private static void FitPointDropDown(ComboBox combo, IReadOnlyDictionary<string, string> labels)
        {
            var labelWidth = labels.Count == 0 ? 0 : labels.Values.Max(label => TextRenderer.MeasureText(label, combo.Font).Width);
            combo.DropDownWidth = Math.Max(combo.Width, labelWidth + SystemInformation.VerticalScrollBarWidth + 12);
        }

        private void ChoosePoint(Endpoint side, MountAnchor point)
        {
            if (!CandidatePoints(side.IsParent).Any(candidate => candidate.Id == point.Id)) return;
            side.PointId = point.Id;
            side.PointName = point.Name;
            PickParent = side.IsParent
                ? (FindPoint(child) == null ? (bool?)false : null)
                : (FindPoint(parent) == null ? (bool?)true : null);
            SetFeedback("");
            RefreshEndpoints();
        }

        public void Pick(IReadOnlyList<string> ids)
        {
            if (busy || PickParent == null) return;
            var side = PickParent.Value ? parent : child;
            var hits = new HashSet<string>(ids);
            var points = CandidatePoints(side.IsParent).Where(point => hits.Contains(point.Id)).ToArray();
            if (points.Length == 1)
                ChoosePoint(side, points[0]);
            else if (points.Length > 1)
            {
                ClearOverlap();
                overlap.Items.AddRange(points);
                FitPointDropDown(overlap, side.PointLabels);
                overlapRow.Visible = true;
                Activate();
                overlap.Focus();
                overlap.DroppedDown = true;
            }
        }

        private void ClearOverlap()
        {
            if (overlap.IsHandleCreated && overlap.DroppedDown) overlap.DroppedDown = false;
            overlapRow.Visible = false;
            overlap.Items.Clear();
        }

        public void ContinueAfterSave(string nextName)
        {
            fastenerName.Text = nextName;
            parent.ClearPoint();
            child.ClearPoint();
            PickParent = true;
            RefreshEndpoints();
        }

        internal MountAnchor CapturedPoint(bool isParent) => (isParent ? parent : child).Captured;

        internal void SetCapturedPoint(bool isParent, MountAnchor point)
        {
            var side = isParent ? parent : child;
            var opposite = FindPoint(isParent ? child : parent);
            if (opposite != null && PointGap(point, opposite) > MaximumPointGap)
                throw new InvalidOperationException($"CAD selection is {PointGap(point, opposite)*1000:0.###} mm from the other end. Choose a point within 1 mm.");
            side.Captured = point;
            ChoosePoint(side, point);
        }

        public void SetFeedback(string text, bool error = false)
        {
            feedback.Text = text;
            feedback.ForeColor = error ? Color.DarkRed : SystemColors.ControlText;
            feedback.Visible = !string.IsNullOrEmpty(text);
        }

        public void SetViewportStatus(string text)
        {
            viewportStatus.Text = text;
            viewportStatus.Visible = !string.IsNullOrEmpty(text);
        }

        public void SetBusy(bool value)
        {
            if (busy == value) return;
            busy = value;
            body.Enabled = !busy;
            RefreshState();
        }

        private void RefreshState()
        {
            var parentPoint = FindPoint(parent);
            var childPoint = FindPoint(child);
            ShowUnavailable(parent, parentPoint);
            ShowUnavailable(child, childPoint);
            var breakable = type.SelectedIndex == 0;
            var whole = breakable && strengthBasis.SelectedIndex == 1;
            var issue = WholeFastenerIssue();
            if (issue == null && strengthBasis.Items.Count == 1)
                strengthBasis.Items.Add(WholeFastenerChoice);
            else if (issue != null && strengthBasis.SelectedIndex != 1 && strengthBasis.Items.Count == 2)
                strengthBasis.Items.RemoveAt(1);
            strengthBasis.Enabled = breakable && (strengthBasis.SelectedIndex != 0 || issue == null);
            spring.Enabled = damping.Enabled = !whole;
            strength.Enabled = breakable;
            releaseSet.Enabled = breakable;
            shortLink.Enabled = authored && !whole && (breakable || ParentOwner?.IsFrame != true);
            releaseExtension.Enabled = breakable && !whole && (authored || ReviewedTemplate || original?.ReleaseExtension != null);
            var modeIssue = breakable && strengthBasis.SelectedIndex < 0 ? "Choose how the failure force applies." : whole ? issue : null;
            if (breakable && !whole && releaseExtension.Value > 0 && !authored && !ReviewedTemplate)
                modeIssue = "Release after stretch requires a full vehicle. Set it to 0 for a component-only build.";
            save.Enabled = !busy && modeIssue == null && ValidPair(parentPoint, childPoint);
            scopeHelp.Text = (whole
                ? "Failure force is the simulation release target for the complete bolt. Hard panel tear-off is still under test."
                : breakable ? "Failure force applies to one beam in the connector." : "This attachment stays connected.") +
                (breakable && !whole && (authored || ReviewedTemplate) ? " Optional release after stretch measures extra length from rest. Either limit releases the fastener." : "") +
                (breakable ? " A shared release set releases fasteners on the same child together." : "") +
                " Author suspension joints in the Joints workspace.";

            var note = ChildOwner?.Dormant == true ? " The connection stays inactive while the child is attached to the frame." : "";
            if (parentPoint != null && childPoint != null)
            {
                var distance = PointGap(parentPoint, childPoint);
                var pairIssue = PairIssue(ParentOwner, ChildOwner, parentPoint, childPoint) ?? modeIssue;
                pairStatus.Text = $"Point separation {distance * 1000:0.###} mm." + (pairIssue == null ? "" : " " + pairIssue) + note;
                if (whole && pairIssue == null)
                    pairStatus.Text += $" Simulation release target {strength.Value:0.##} N for this fastener.";
                if (breakable && !whole && ChildOwner?.IsPanel == true && issue != null)
                    pairStatus.Text += " " + issue;
            }
            else
            {
                var active = PickParent == true || PickParent == null && parentPoint == null ? parent : child;
                var side = active.IsParent ? "parent" : "child";
                pairStatus.Text = (active.OwnerId == null || FindOwner(active.OwnerId) == null
                    ? "Choose the " + side + " component."
                    : "Pick a " + side + " point in SolidWorks or choose it from the list.") + note;
            }
        }

        private string WholeFastenerIssue()
        {
            if (!authored) return "Whole-fastener force requires native joint authoring.";
            if (ChildOwner?.IsPanel != true || ChildOwner.Dormant) return "Choose an independently mounted physical panel for whole-fastener force.";
            if (ParentOwner?.HasSupportedMounts != true)
                return "Choose the frame or a fixed parent with three non-collinear mounting sites connected to the frame.";
            if (spring.Value != 0 || damping.Value != 0)
                return "To use whole-fastener force, set spring and damping to automatic (0) in Fastener settings.";
            return null;
        }

        private void ShowUnavailable(Endpoint side, MountAnchor point)
        {
            var owner = FindOwner(side.OwnerId);
            side.Unavailable.Text = point == null && side.PointId != null
                ? (side.PointName ?? "Saved point") + " needs repair or replacement."
                : owner != null && owner.Points.Count == 0 ? "No resolved points for this component." : "";
            side.Unavailable.Visible = side.Unavailable.Text.Length > 0;
        }

        public MountConnection Draft()
        {
            if (!ValidPair(FindPoint(parent), FindPoint(child)))
                throw new InvalidOperationException(PairIssue(ParentOwner, ChildOwner, FindPoint(parent), FindPoint(child)) ??
                    "Choose an attachment type.");
            var breakable = type.SelectedIndex == 0;
            var whole = breakable && strengthBasis.SelectedIndex == 1;
            if (breakable && strengthBasis.SelectedIndex < 0) throw new InvalidOperationException("Choose how the failure force applies.");
            if (whole && WholeFastenerIssue() is string issue) throw new InvalidOperationException(issue);
            double? extension = null;
            if (breakable && !whole && releaseExtension.Value > 0)
            {
                if (!authored && !ReviewedTemplate)
                    throw new InvalidOperationException("Release after stretch requires a full vehicle.");
                extension = original?.ReleaseExtension is double saved && saved > 0 && !double.IsInfinity(saved) &&
                    releaseExtension.Value == Clamp(releaseExtension, saved * 1000) ? saved : (double)releaseExtension.Value / 1000;
            }
            return new MountConnection
            {
                Id = ConnectionId ?? Guid.NewGuid().ToString("N"),
                Name = fastenerName.Text.Trim(),
                AnchorA = ParentPointId,
                AnchorB = ChildPointId,
                Template = type.SelectedIndex == 0 ? "breakable_fastener" : "fixed",
                Spring = OriginalOrEdited(spring, original?.Spring),
                Damping = OriginalOrEdited(damping, original?.Damping),
                Strength = OriginalOrEdited(strength, original?.Strength),
                StrengthBasis = whole ? MountConnection.WholeFastener : null,
                ReleaseExtension = extension,
                ReleaseSet = breakable ? releaseSet.Text.Trim() : "",
                AttachmentLength = original != null && shortLink.Value == Clamp(shortLink,
                    (original.AttachmentLength > 0 ? original.AttachmentLength : .006) * 1000)
                    ? original.AttachmentLength : (double)shortLink.Value / 1000
            };
        }

        private static double OriginalOrEdited(NumericUpDown input, double? saved) =>
            saved.HasValue && input.Value == Clamp(input, saved.Value) ? saved.Value : (double)input.Value;

        internal IEnumerable<MountAnchor> CandidatePoints(bool isParent)
        {
            var side = isParent ? parent : child;
            var owner = FindOwner(side.OwnerId);
            var opposite = FindPoint(isParent ? child : parent);
            if (owner == null || (!isParent && owner.IsFrame)) return Array.Empty<MountAnchor>();
            var points = side.Captured == null ? owner.Points : owner.Points.Append(side.Captured);
            return points.Where(point => opposite == null || PointGap(point, opposite) <= MaximumPointGap);
        }

        private static double PointGap(MountAnchor a, MountAnchor b) =>
            Math.Sqrt(a.Position.Zip(b.Position, (x, y) => (x - y) * (x - y)).Sum());

        internal static string PairIssue(Owner parent, Owner child, MountAnchor a, MountAnchor b)
        {
            if (a == null || b == null || parent == null || child == null) return "Choose a saved point on each component.";
            if (parent.Id == child.Id) return "Choose points on two different components.";
            if (child.IsFrame) return "Choose the calibrated frame as the parent.";
            if (parent.Dormant && !child.Dormant) return "Choose a parent with independent mounting points or use the frame.";
            if (PointGap(a, b) > MaximumPointGap) return "Choose mounting points within 1 mm of each other.";
            return null;
        }

        private bool ValidPair(MountAnchor parentPoint, MountAnchor childPoint) =>
            type.SelectedIndex >= 0 && PairIssue(ParentOwner, ChildOwner, parentPoint, childPoint) == null;
    }
}
