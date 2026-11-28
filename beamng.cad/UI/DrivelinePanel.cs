using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class DrivelinePanel : UserControl
    {
        private VehicleProject project;
        private Driveline draft;
        private string selectedId;
        private bool graphDirty, layoutDirty, fitOnShow;
        private Dictionary<string, PointF> positions = new Dictionary<string, PointF>();
        private readonly DrivelineCanvas canvas = new DrivelineCanvas { Dock = DockStyle.Fill };
        private readonly Panel inspectorBody = new Panel { Name = "DrivelineInspector", Dock = DockStyle.Bottom, AutoScroll = true };
        private readonly Panel palette = new Panel { Name = "DrivelinePalette", Dock = DockStyle.Top };
        private readonly Label state = new Label { Name = "DrivelineStatus", AutoEllipsis = true, Dock = DockStyle.Bottom, Height = 21, Padding = new Padding(4, 2, 0, 0) };
        private readonly ToolStripButton paletteToggle = new ToolStripButton("Palette") { CheckOnClick = true, Checked = true };
        private readonly ToolStripButton inspectorToggle = new ToolStripButton("Inspector") { CheckOnClick = true };
        private readonly ToolStripButton applyButton = new ToolStripButton("Apply driveline changes") { Name = "DrivelineApply" };
        private readonly ToolStripButton discardButton = new ToolStripButton("Discard");
        private readonly ToolStripMenuItem sampleRatios = new ToolStripMenuItem("Fill missing 4WD sample ratios");
        private readonly ToolTip hints = new ToolTip();

        internal event Action<Driveline> ApplyRequested;
        internal event Action PresetRequested, CheckRequested;
        internal event Action<string,bool> CaptureRequested;
        internal event Action<string> ShaftCentreRequested, ClearAxisRequested, BindRequested, HighlightRequested;
        internal event Action<string> PortMidpointRequested;
        internal event Action SuspensionDatumRequested;
        internal event Action<string,int> ShaftMeasurementRequested;
        internal Driveline Draft => draft;
        internal bool HasChanges => graphDirty || layoutDirty;

        internal DrivelinePanel()
        {
            Name = "DrivelineWorkspace";
            Dock = DockStyle.Fill;
            var toolbar = Strip(DockStyle.Top);
            toolbar.Items.Add(paletteToggle);
            var sample = toolbar.Items.Add("Load 4WD sample", null, (s,e) => RunEditor(LoadSample));
            sample.Name = "DrivelineSample";
            toolbar.Items.Add("Fit", null, (s,e) => canvas.FitGraph());
            toolbar.Items.Add(inspectorToggle);
            var menu = new ToolStripDropDownButton("Graph");
            menu.DropDownItems.Add("New empty graph", null, (s,e) => RunEditor(() => {
                if (ResolveChanges()) Adopt(new Driveline { Version = Driveline.FixedAxisVersion });
            }));
            menu.DropDownItems.Add("Convert current layout", null, (s,e) => RunEditor(() => {
                if (ResolveChanges()) PresetRequested?.Invoke();
            }));
            menu.DropDownItems.Add("Import reviewed graph", null, (s,e) => RunEditor(ImportReviewed));
            menu.DropDownItems.Add(sampleRatios);
            sampleRatios.Click += (s,e) => EditGraph(g => {
                foreach (var gear in DrivelineTemplates.MissingSampleRatios(g, project.JointWorkspace.Parameters))
                    gear.Device.Parameters["gearRatio"] = gear.Ratio;
                return selectedId;
            });
            toolbar.Items.Add(menu);
            menu.DropDown.Renderer = toolbar.Renderer;
            var footer = Strip(DockStyle.Bottom);
            footer.Items.Add(applyButton);
            footer.Items.Add(discardButton);
            footer.Items.Add("Check graph", null, (s,e) => RunEditor(() => {
                if (ResolveChanges() && !OfferLaunchClutchRepair()) CheckRequested?.Invoke();
            }));
            applyButton.Click += (s,e) => RunEditor(Apply);
            discardButton.Click += (s,e) => Configure(project, true);
            InitializePalette();
            paletteToggle.CheckedChanged += (s,e) => palette.Visible = paletteToggle.Checked;
            inspectorToggle.CheckedChanged += (s,e) => {
                inspectorBody.Visible = inspectorToggle.Checked;
                if(inspectorBody.Visible)ShaftSelectionProbeRequested?.Invoke();
            };
            canvas.Selected += SelectItem;
            canvas.ConnectRequested += (output,input) => EditGraph(g => {
                var id = DrivelineEditing.Connect(g,output,input);
                return DrivelineViewKey.For(g,g.Shafts.Any(s => s.Id == id) ? "shaft" : "connection",id);
            });
            canvas.ItemDropped += (token,place,target) => RunEditor(() => DropItem(token,place,target));
            canvas.PositionChanged += (id,place) => {
                positions[id] = place;
                layoutDirty = true;
                UpdateState();
            };
            canvas.DeleteRequested += id => { selectedId = id; RemoveSelected(); };
            Controls.Add(canvas);
            Controls.Add(inspectorBody);
            Controls.Add(palette);
            Controls.Add(state);
            Controls.Add(footer);
            Controls.Add(toolbar);
            inspectorBody.Visible = false;
            SizeChanged += (s,e) => SizePanels();
            VisibleChanged += (s,e) => {
                if(Visible)ShaftSelectionProbeRequested?.Invoke();
                if (Visible && fitOnShow && IsHandleCreated)
                    BeginInvoke((Action)(() => { if (!IsDisposed && fitOnShow && Visible) FitInitialView(); }));
            };
            SizePanels();
            Configure(null,true);
        }

        private static ToolStrip Strip(DockStyle dock)
        {
            var strip = new ToolStrip {
                Dock = dock, GripStyle = ToolStripGripStyle.Hidden, CanOverflow = true,
                Renderer = new DrivelineMenuRenderer()
            };
            strip.OverflowButton.DropDown.Renderer = strip.Renderer;
            return strip;
        }

        private void SizePanels()
        {
            palette.Height = Math.Min(110, Math.Max(62, ClientSize.Height / 5));
            inspectorBody.Height = Math.Min(225, Math.Max(75, ClientSize.Height / 3));
        }

        protected override void Dispose(bool disposing)
        {
            if (disposing) hints.Dispose();
            base.Dispose(disposing);
        }

        internal void Configure(VehicleProject value, bool force = false)
        {
            bool switched = !ReferenceEquals(project,value) && (value==null || project==null ||
                !string.Equals(project.FilePath,value.FilePath,StringComparison.OrdinalIgnoreCase));
            project = value;
            if (HasChanges && !force && !switched) return;
            draft = value?.Driveline?.Copy();
            graphDirty = layoutDirty = false;
            string warning = null;
            if (switched || force)
            {
                positions = DrivelineCanvasLayout.Load(project?.FilePath, out warning);
                if (switched) selectedId = null;
            }
            RefreshPalette();
            RefreshView();
            if (switched) FitInitialView();
            if (warning != null) Report(warning);
        }

        private void FitInitialView()
        {
            fitOnShow = !Visible || canvas.ClientSize.Width < 1 || canvas.ClientSize.Height < 1;
            if (!fitOnShow) canvas.FitGraph();
        }

        internal void Adopt(Driveline value)
        {
            if (project == null) throw new InvalidOperationException("Open a vehicle project first.");
            value.Normalize();
            draft = value.Copy();
            selectedId = null;
            positions.Clear();
            graphDirty = layoutDirty = true;
            RefreshView();
            FitInitialView();
        }

        private void ImportReviewed()
        {
            if (project == null) throw new InvalidOperationException("Open a vehicle project first.");
            using (var dialog = new OpenFileDialog { Filter = "Graph or reviewed definition (*.json)|*.json" })
            {
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                var json = new System.Web.Script.Serialization.JavaScriptSerializer { MaxJsonLength = int.MaxValue };
                var root = json.DeserializeObject(File.ReadAllText(dialog.FileName)) as Dictionary<string, object>;
                if (root == null) throw new InvalidDataException("Expected a driveline graph or reviewed definition.");
                var value = Driveline.FromJson(json.Serialize(root.TryGetValue("driveline",out var graph) ? graph : root));
                if (ResolveChanges()) Adopt(value);
            }
        }

        private void LoadSample()
        {
            if (project == null) throw new InvalidOperationException("Open a vehicle project first.");
            if (!ResolveChanges()) return;
            var owners = new Dictionary<string,string>();
            foreach (var slot in DrivelineTemplates.PreAuditOwners())
            {
                var groups = project.Components.Where(c => c.MvpRole == slot.Role && c.Representation != "visual_only").Take(2).ToList();
                owners[slot.Key] = slot.Role != Driveline.ShaftRole && groups.Count == 1 ? groups[0].Id : null;
            }
            Adopt(DrivelineTemplates.CreatePreAuditFourWheelDrive(owners,project.JointWorkspace.Parameters));
        }

        private void RefreshView()
        {
            if (selectedId != null && !RecordKeys().Contains(selectedId)) selectedId = null;
            canvas.Bind(draft,positions,selectedId);
            RefreshInspector();
            var missing = DrivelineTemplates.MissingSampleRatios(draft, project?.JointWorkspace.Parameters);
            sampleRatios.Available = missing.Count > 0;
            sampleRatios.ToolTipText = string.Join(", ", missing.Select(g => g.Device.Name + " " + FormatNumber(g.Ratio) + ":1"));
            UpdateState();
        }

        private string RecordKey(string kind,string id) => DrivelineViewKey.For(draft,kind,id);
        private bool SelectedRecord(string kind,string id) => selectedId == RecordKey(kind,id);

        private IEnumerable<string> RecordKeys()
        {
            if (draft == null) return Enumerable.Empty<string>();
            return draft.Endpoints.Select(e => RecordKey("endpoint",e.Id))
                .Concat(draft.Devices.Select(d => RecordKey("device",d.Id)))
                .Concat(draft.Shafts.Select(s => RecordKey("shaft",s.Id)))
                .Concat(draft.Connections.Select(c => RecordKey("connection",c.Id)));
        }

        private string RecordKind(string key)
        {
            string kind = DrivelineViewKey.Kind(key);
            if (kind != null || draft == null || key == null) return kind;
            if (draft.Devices.Any(d => d.Id == key)) return "device";
            if (draft.Endpoints.Any(e => e.Id == key)) return "endpoint";
            if (draft.Shafts.Any(s => s.Id == key)) return "shaft";
            return draft.Connections.Any(c => c.Id == key) ? "connection" : null;
        }

        private void SelectItem(string id)
        {
            selectedId = id;
            canvas.SelectItem(id);
            inspectorToggle.Checked = id != null;
            RefreshInspector();
        }

        private void UpdateState()
        {
            applyButton.Enabled = discardButton.Enabled = HasChanges;
            Report(HasChanges ? "Driveline changes pending" : draft == null || draft.Devices.Count == 0 ?
                "Drag in a device or load the 4WD sample." : sampleRatios.Available ?
                "Unset sample gears run at 1:1. Choose Graph → Fill missing 4WD sample ratios." :
                "Select a box, socket, or wire to inspect it.");
        }

        private void Report(string message)
        {
            state.Text = message;
            hints.SetToolTip(state,message);
            state.AccessibleDescription = message;
        }

        private void RunEditor(Action action)
        {
            try { action(); }
            catch (Exception error) { RefreshInspector(); Report(error.Message); }
        }

        private void EditGraph(Func<Driveline,string> edit)
        {
            RunEditor(() => {
                if (project == null) throw new InvalidOperationException("Open a vehicle project first.");
                var next = draft?.Copy() ?? new Driveline { Version = Driveline.FixedAxisVersion };
                var id = edit(next);
                draft = next;
                graphDirty = true;
                selectedId = id;
                if (id != null) inspectorToggle.Checked = true;
                RefreshView();
            });
        }

        private void AssignShaft(string key,string ownerId) =>
            EditGraph(g => DrivelineViewKey.For(g,"shaft",
                DrivelineEditing.AssignShaft(g,project,DrivelineViewKey.Raw(key),RecordKind(key) == "shaft",ownerId)));

        private void ConvertToDirect(string key) =>
            EditGraph(g => DrivelineViewKey.For(g,"connection",DrivelineEditing.MakeDirect(g,DrivelineViewKey.Raw(key))));

        private void SplitEdge(string key)
        {
            EditGraph(g => {
                string edgeId = DrivelineViewKey.Raw(key);
                var edge = g.Shafts.Single(s => s.Id == edgeId);
                var a = canvas.PositionOf(edge.A);
                var b = canvas.PositionOf(edge.B);
                var joint = DrivelineEditing.Split(g,edgeId);
                var jointKey = DrivelineViewKey.For(g,"endpoint",joint);
                positions[jointKey] = new PointF((a.X+b.X)/2,(a.Y+b.Y)/2);
                layoutDirty = true;
                return jointKey;
            });
        }

        private void RemoveSelected()
        {
            if (selectedId == null) return;
            EditGraph(g => { DrivelineEditing.Remove(g,RecordKind(selectedId),DrivelineViewKey.Raw(selectedId)); return null; });
        }

        private void Apply()
        {
            if (!HasChanges || draft == null) return;
            if (graphDirty)
            {
                if (ApplyRequested == null) throw new InvalidOperationException("Open the graph in a vehicle project to save it.");
                draft.Normalize();
                ApplyRequested(draft.Copy());
                graphDirty = false;
            }
            // The physical graph is committed first. A failed sidecar write can be retried independently.
            layoutDirty = true;
            DrivelineCanvasLayout.Save(project.FilePath,positions,RecordKeys());
            layoutDirty = false;
            Configure(project,true);
        }

        internal bool ResolveChanges()
        {
            if (!HasChanges) return true;
            var answer = MessageBox.Show(this,"Apply the pending driveline changes? Choose No to discard them.",
                "Driveline",MessageBoxButtons.YesNoCancel,MessageBoxIcon.Question);
            if (answer == DialogResult.Cancel) return false;
            if (answer == DialogResult.No) Configure(project,true);
            else RunEditor(Apply);
            return !HasChanges;
        }

        private bool SavedEndpoint(string id, bool capture)
        {
            if (graphDirty && !ResolveChanges()) return false;
            var end = project?.Driveline?.Endpoints.FirstOrDefault(e => e.Id == id);
            if (end == null) { Report("This endpoint has no saved graph record."); return false; }
            if (string.IsNullOrEmpty(end.Component)) { Report("Assign a CAD owner for this endpoint first."); return false; }
            if (capture && project.Driveline.Version >= Driveline.FixedAxisVersion && project.Driveline.UsesSuspensionDatum(id))
            { Report("The suspension template supplies this wheel hub datum."); return false; }
            return true;
        }

        private void CaptureEndpoint(string id, bool axis) { if (SavedEndpoint(id,true)) CaptureRequested?.Invoke(id,axis); }
        private void CaptureHalfshaftAxis(string id)
        {
            if (!SavedEndpoint(id,true)) return;
            var graph = project.Driveline;
            if (!graph.IsHalfshaftReactionPort(id)) {
                Report("Apply the halfshaft changes before capturing its reaction axis.");
                return;
            }
            if (!HasEndpointCad(graph.Endpoints.First(e => e.Id == id))) {
                Report("Assign physical CAD for this endpoint before capturing its reaction axis.");
                return;
            }
            CaptureRequested?.Invoke(id,true);
        }
        private void CaptureShaftCentre(string id, bool input)
        {
            var key = selectedId;
            if (!SavedEndpoint(id,true)) return;
            var graph = project.Driveline;
            var shaft = RecordKind(key) == "shaft" ? graph.Shafts.FirstOrDefault(s => s.Id == DrivelineViewKey.Raw(key)) : null;
            var ends = DrivelineEditing.ShaftEnds(graph, shaft);
            if ((input ? ends.input : ends.output) != id) {
                Report("Apply the shaft changes before capturing its centres.");
                return;
            }
            if (!HasEndpointCad(graph.Endpoints.First(e => e.Id == id))) {
                Report("Assign physical CAD for this endpoint before capturing its centre.");
                return;
            }
            ShaftCentreRequested?.Invoke(id);
        }
        private void ClearEndpointAxis(string id) { if (SavedEndpoint(id,true)) ClearAxisRequested?.Invoke(id); }
        private void BindEndpoint(string id) { if (SavedEndpoint(id,true)) BindRequested?.Invoke(id); }
        private void HighlightEndpoint(string id) { if (SavedEndpoint(id,false)) HighlightRequested?.Invoke(id); }

        internal void FocusGraphItem(string kind, string id)
        {
            if (string.IsNullOrEmpty(kind) || string.IsNullOrEmpty(id)) return;
            var key = RecordKey(kind,id);
            if (RecordKeys().Contains(key)) RevealGraphItem(key);
        }

        private void RevealGraphItem(string key)
        {
            SelectItem(key);
            if (fitOnShow && Visible) FitInitialView();
            canvas.SelectItem(key,true);
        }

        private bool OfferLaunchClutchRepair()
        {
            if (draft == null || project == null) return false;
            foreach (var engine in draft.Devices.Where(d => d.Type == "engine"))
            {
                var preview = DrivelineEditing.LaunchClutchPreview(draft, engine.Id, project);
                if (preview == null) continue;
                RevealGraphItem(RecordKey("device", engine.Id));
                Report(preview);
                return true;
            }
            return false;
        }

        internal void SelectGraphIssue(string message)
        {
            if (draft == null || string.IsNullOrEmpty(message)) { Report(message); return; }
            var id = RecordKeys().OrderByDescending(key => DrivelineViewKey.Raw(key)?.Length).FirstOrDefault(key => {
                var raw = DrivelineViewKey.Raw(key);
                return !string.IsNullOrEmpty(raw) && (message.Contains(raw + ":") || message.Contains(raw + ".axis:") || message.Contains(raw + ".position:"));
            });
            if (id == null && message.Contains("exactly one "))
            {
                var device = draft.Devices.LastOrDefault(d => message.Contains("exactly one " + d.Type + " "));
                if (device != null) id = RecordKey("device",device.Id);
            }
            if (id != null) RevealGraphItem(id);
            Report(message.Split(new[]{'\r','\n'},StringSplitOptions.RemoveEmptyEntries).LastOrDefault() ?? message);
        }
    }
}
