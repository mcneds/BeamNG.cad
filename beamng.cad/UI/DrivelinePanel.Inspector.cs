using System;
using System.Collections.Generic;
using System.Drawing;
using System.Globalization;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class DrivelinePanel
    {
        private static readonly string[] WheelCorners = { "FL", "FR", "RL", "RR" };

        private sealed class InspectorChoice
        {
            public string Value { get; }
            public string Text { get; }
            internal InspectorChoice(string value, string text) { Value = value; Text = text; }
            public override string ToString() => Text;
        }

        private static TableLayoutPanel InspectorTable()
        {
            var table = new TableLayoutPanel {
                Dock = DockStyle.Top, AutoSize = true, AutoSizeMode = AutoSizeMode.GrowAndShrink,
                ColumnCount = 2, Padding = new Padding(4), Margin = Padding.Empty
            };
            table.ColumnStyles.Add(new ColumnStyle(SizeType.Absolute, 76));
            table.ColumnStyles.Add(new ColumnStyle(SizeType.Percent, 100));
            return table;
        }

        private static Label InspectorLabel(string text) => new Label {
            Text = text, AutoSize = true, UseMnemonic = false, Dock = DockStyle.Fill,
            TextAlign = ContentAlignment.MiddleLeft, Margin = new Padding(3)
        };

        private static void InspectorRow(TableLayoutPanel table, Control control, string caption = null)
        {
            var row = table.RowCount++;
            table.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            if (caption != null) table.Controls.Add(InspectorLabel(caption), 0, row);
            control.Dock = DockStyle.Fill;
            table.Controls.Add(control, caption == null ? 0 : 1, row);
            if (caption == null) table.SetColumnSpan(control, 2);
        }

        private static FlowLayoutPanel InspectorActions(TableLayoutPanel table)
        {
            var actions = new FlowLayoutPanel { AutoSize = true, WrapContents = true, Margin = Padding.Empty };
            InspectorRow(table, actions);
            return actions;
        }

        private Button InspectorButton(Control parent, string name, string caption, Action click)
        {
            var button = new Button { Name = name, Text = caption, AutoSize = true, Margin = new Padding(2) };
            button.Click += (s,e) => RunEditor(click);
            parent.Controls.Add(button);
            return button;
        }

        private static void InspectorPick(TableLayoutPanel table, string name, string caption, string selected,
            IEnumerable<InspectorChoice> items, Action<string> change, string emptyLabel = null)
        {
            var picker = new ComboBox { Name = name, AccessibleName = caption, DropDownStyle = ComboBoxStyle.DropDownList };
            var choices = items.ToList();
            if (emptyLabel != null) choices.Insert(0, new InspectorChoice(null, emptyLabel));
            if (selected != null && choices.All(c => c.Value != selected))
                choices.Add(new InspectorChoice(selected, "Unavailable (" + selected + ")"));
            picker.Items.AddRange(choices.ToArray());
            picker.SelectedIndex = choices.FindIndex(c => c.Value == selected);
            InspectorRow(table, picker, caption);
            picker.SelectedIndexChanged += (s,e) => {
                if (picker.SelectedItem is InspectorChoice choice && choice.Value != selected) change(choice.Value);
            };
        }

        private void RefreshInspector()
        {
            inspectorBody.SuspendLayout();
            try {
                portSelectionProbes.Clear();
                while (inspectorBody.Controls.Count > 0) inspectorBody.Controls[0].Dispose();
                inspectorBody.AutoScroll = true;
                var table = InspectorTable();
                inspectorBody.Controls.Add(table);
                if (draft == null || project == null) return;
                var device = draft.Devices.FirstOrDefault(d => SelectedRecord("device", d.Id));
                var endpoint = draft.Endpoints.FirstOrDefault(e => SelectedRecord("endpoint", e.Id));
                var shaft = draft.Shafts.FirstOrDefault(s => SelectedRecord("shaft", s.Id));
                var connection = draft.Connections.FirstOrDefault(l => SelectedRecord("connection", l.Id));
                if (device != null) InspectDevice(table, device);
                else if (endpoint != null) InspectEndpoint(table, endpoint);
                else if (shaft != null || connection != null) InspectEdge(table, shaft, connection);
                else if (draft.Devices.Count > 0 || draft.Endpoints.Count > 0)
                    InspectorRow(table, InspectorLabel("Select a device, socket, or wire to inspect it."));
            } finally {
                inspectorBody.ResumeLayout(true);
                ShaftSelectionProbeRequested?.Invoke();
            }
        }

        private bool EditableDriveline => draft.Version >= Driveline.FixedAxisVersion;

        private IEnumerable<ComponentDefinition> PhysicalGroups() => project.Components.Where(c =>
            c.Representation != "visual_only" && c.MvpRole != "frame" && c.Template != "calibrated_frame");

        private static InspectorChoice GroupChoice(ComponentDefinition group) => new InspectorChoice(group.Id, group.Name);
        private string GroupLabel(string id) => id == null ? "Unassigned" :
            project.Components.FirstOrDefault(c => c.Id == id)?.Name ?? "Missing CAD group (" + id + ")";

        private void InspectDevice(TableLayoutPanel table, DriveDevice device)
        {
            InspectorRow(table, InspectorLabel(device.Name));
            if (EditableDriveline) {
                var clutchPreview = DrivelineEditing.LaunchClutchPreview(draft, device.Id, project);
                if (clutchPreview != null) {
                    InspectorRow(table, InspectorLabel(clutchPreview));
                    InspectorButton(InspectorActions(table), "DrivelineRepairLaunchClutch", "Add launch clutch…", () => {
                        if (MessageBox.Show(this, clutchPreview, "Add launch clutch", MessageBoxButtons.OKCancel,
                            MessageBoxIcon.Question) != DialogResult.OK) return;
                        EditGraph(g => RecordKey("device", DrivelineEditing.InsertLaunchClutch(g, device.Id, project)));
                    });
                }
                InspectorPick(table, "DrivelineDeviceType", "Type", device.Type,
                    Driveline.DeviceTypes.Select(t => new InspectorChoice(t, DeviceLabel(t))),
                    value => EditGraph(g => {
                        DrivelineEditing.SetType(g, device.Id, value);
                        return DrivelineViewKey.For(g, "device", device.Id);
                    }));
                var groups = PhysicalGroups().Where(c => c.MvpRole != Driveline.ShaftRole &&
                    !Driveline.IsLegacyShaftRole(c.MvpRole) && !draft.Shafts.Any(s => s.Component == c.Id));
                if (device.Type == "wheel") {
                    InspectorPick(table, "DrivelineWheelCorner", "Hub corner", device.Wheel,
                        WheelCorners.Select(c => new InspectorChoice(c, c)),
                        value => EditGraph(g => {
                            var edited = g.Devices.Single(d => d.Id == device.Id);
                            if (edited.Component != null)
                                throw new InvalidOperationException("Clear the wheel CAD group before changing its corner.");
                            if (value != null && g.Devices.Any(d => d.Id != device.Id && d.Type == "wheel" && d.Wheel == value))
                                throw new InvalidOperationException("This corner already has a driven wheel device.");
                            edited.Wheel = value;
                            return DrivelineViewKey.For(g, "device", device.Id);
                        }), "Choose corner");
                    groups = groups.Where(c => WheelCorners.Any(corner => (device.Wheel == null || device.Wheel == corner)
                        && c.MvpRole == corner.ToLowerInvariant() + "_wheel"));
                }
                InspectorPick(table, "DrivelineDeviceOwner", "CAD group", device.Component, groups.Select(GroupChoice),
                    value => EditGraph(g => {
                        DrivelineEditing.SetOwner(g, project, device.Id, value);
                        return DrivelineViewKey.For(g, "device", device.Id);
                    }), "Unassigned");
                InspectorButton(InspectorActions(table), "DrivelineDeviceSettings", "Name and settings…", () => EditInspectorSettings(device));
            } else {
                InspectorRow(table, InspectorLabel(Driveline.DeviceTypes.Contains(device.Type) ? DeviceLabel(device.Type) : device.Type), "Type");
                InspectorRow(table, InspectorLabel(GroupLabel(device.Component)), "CAD group");
                if (device.Wheel != null) InspectorRow(table, InspectorLabel(device.Wheel), "Hub corner");
                foreach (var setting in device.Parameters)
                    InspectorRow(table, InspectorLabel(FormatNumber(setting.Value)), setting.Key);
            }
            foreach (var port in device.Ports.OrderBy(p => p.Direction).ThenBy(p => p.Index))
                InspectorEndpointLink(table, port.Endpoint, port.Direction + " " + port.Index, port.Name);
            if (EditableDriveline) InspectorDelete(table, "Remove device");
        }

        private static string FormatNumber(double number) => number.ToString("R", CultureInfo.InvariantCulture);

        private void EditInspectorSettings(DriveDevice device)
        {
            using (var form = new HandbookForm {
                Text = device.Name + " settings", StartPosition = FormStartPosition.CenterParent,
                Size = new Size(430, 420), MinimizeBox = false, MaximizeBox = false, ShowInTaskbar = false
            }) {
                var body = new Panel { Dock = DockStyle.Fill, AutoScroll = true };
                var table = InspectorTable();
                table.ColumnStyles[0].Width = 142;
                body.Controls.Add(table);
                TextBox Field(string caption, string value) {
                    var field = new TextBox { Text = value, AccessibleName = caption };
                    InspectorRow(table, field, caption);
                    return field;
                }
                var name = Field("Device name", device.Name);
                var portFields = device.Ports.ToDictionary(p => p.Id, p => Field(p.Direction + " " + p.Index + " name", p.Name));
                var parameters = DrivelineEditing.ParameterNames(device.Type).ToDictionary(key => key,
                    key => Field(key, device.Parameters.TryGetValue(key, out var saved) ? FormatNumber(saved) : ""));
                var feedback = InspectorLabel("");
                InspectorRow(table, feedback);
                var buttons = new FlowLayoutPanel { Dock = DockStyle.Bottom, AutoSize = true, FlowDirection = FlowDirection.RightToLeft };
                var cancel = new Button { Text = "Cancel", DialogResult = DialogResult.Cancel, AutoSize = true };
                var save = new Button { Text = "Save settings", AutoSize = true, Name = "DrivelineSaveSettings" };
                save.Click += (s,e) => {
                    if (string.IsNullOrWhiteSpace(name.Text) || portFields.Values.Any(t => string.IsNullOrWhiteSpace(t.Text))) {
                        feedback.Text = "Enter a name for the device and each port."; return;
                    }
                    var settings = new Dictionary<string,double>(device.Parameters);
                    foreach (var item in parameters) {
                        if (string.IsNullOrWhiteSpace(item.Value.Text)) { settings.Remove(item.Key); continue; }
                        if (!double.TryParse(item.Value.Text, NumberStyles.Float, CultureInfo.InvariantCulture, out var value)
                            || double.IsNaN(value) || double.IsInfinity(value)) {
                            feedback.Text = "Enter a finite number for " + item.Key + "."; item.Value.Focus(); return;
                        }
                        settings[item.Key] = value;
                    }
                    EditGraph(g => {
                        var edited = g.Devices.Single(d => d.Id == device.Id);
                        edited.Name = name.Text.Trim(); edited.Parameters = settings;
                        foreach (var port in edited.Ports) port.Name = portFields[port.Id].Text.Trim();
                        return DrivelineViewKey.For(g, "device", edited.Id);
                    });
                    form.DialogResult = DialogResult.OK;
                };
                buttons.Controls.Add(cancel); buttons.Controls.Add(save);
                form.Controls.Add(body); form.Controls.Add(buttons);
                form.CancelButton = cancel; form.AcceptButton = save; form.ShowDialog(this);
            }
        }

        private void InspectorEndpointLink(TableLayoutPanel table, string id, string caption, string name = null)
        {
            var end = draft.Endpoints.FirstOrDefault(e => e.Id == id);
            if (end == null) { InspectorRow(table, InspectorLabel("Missing endpoint"), caption); return; }
            var link = new LinkLabel { Text = name ?? end.Name, AutoSize = true, UseMnemonic = false, AccessibleName = caption + " " + end.Name };
            link.LinkClicked += (s,e) => SelectItem(RecordKey("endpoint", id));
            InspectorRow(table, link, caption);
        }

        private void InspectorDelete(TableLayoutPanel table, string caption) =>
            InspectorButton(InspectorActions(table), "DrivelineRemoveSelected", caption, RemoveSelected);

        private bool HasEndpointCad(DriveEndpoint end) => end != null && project.Components.Any(c =>
            c.Id == end.Component && ComponentAssignments.State(project, c, false) == "saved");

        private void InspectShaftCentres(TableLayoutPanel table, DriveShaft shaft)
        {
            var (input, output) = DrivelineEditing.ShaftEnds(draft, shaft);
            if (input == null) {
                InspectorEndpointLink(table, shaft.A, "End A");
                InspectorEndpointLink(table, shaft.B, "End B");
                InspectorRow(table, InspectorLabel("Repair the shaft route to determine input and output."));
                return;
            }

            InspectorEndpointLink(table, input, "Input");
            InspectorEndpointLink(table, output, "Output");
            var inputEnd = draft.Endpoints.First(e => e.Id == input);
            var outputEnd = draft.Endpoints.First(e => e.Id == output);
            var inputFromSuspension = draft.UsesSuspensionDatum(input);
            var outputFromSuspension = draft.UsesSuspensionDatum(output);
            var halfshaftReaction = shaft.Representation == "ideal" && draft.IsHalfshaftReactionPort(input);
            InspectorRow(table, InspectorLabel(inputFromSuspension ? "From suspension template" : EndpointDatum(inputEnd, false)), "Input port centre");
            InspectorRow(table, InspectorLabel(outputFromSuspension ? "From suspension template" : EndpointDatum(outputEnd, false)), "Output port centre");
            if (halfshaftReaction) InspectorRow(table, InspectorLabel(EndpointDatum(inputEnd, true)), "Reaction axis");
            var canCaptureInput = !inputFromSuspension && HasEndpointCad(inputEnd) && (shaft.Measurement==null || halfshaftReaction || draft.IsEngineOutput(input));
            var canCaptureOutput = !outputFromSuspension && HasEndpointCad(outputEnd) && shaft.Measurement==null;
            if (canCaptureInput || canCaptureOutput) {
                var actions = InspectorActions(table);
                if (canCaptureInput) PortCaptureButton(table,actions,"DrivelineCaptureInput","Capture Input",input,false,1,()=>CaptureShaftCentre(input,true));
                if (canCaptureOutput) PortCaptureButton(table,actions,"DrivelineCaptureOutput","Capture Output",output,false,1,()=>CaptureShaftCentre(output,false));
                if (canCaptureInput && halfshaftReaction)
                    PortCaptureButton(table,actions,"DrivelineCaptureReactionAxis","Capture reaction axis point",input,true,1,()=>CaptureHalfshaftAxis(input));
            }
        }

        internal sealed class PortSelectionProbe
        {
            internal string Endpoint;
            internal bool Axis;
            internal int Count;
            internal Button Button;
            internal Label Feedback;
            internal void Show(string issue)
            {
                Button.Enabled=issue==null;
                Feedback.Text=issue??"Selection ready.";
            }
        }

        private readonly List<PortSelectionProbe> portSelectionProbes=new List<PortSelectionProbe>();
        internal IEnumerable<PortSelectionProbe> PortSelectionProbes=>Visible&&inspectorBody.Visible?portSelectionProbes:Enumerable.Empty<PortSelectionProbe>();
        private void PortCaptureButton(TableLayoutPanel table,Control actions,string name,string caption,string endpoint,bool axis,int count,Action capture)
        {
            var button=InspectorButton(actions,name,caption,capture);
            if(ShaftSelectionProbeRequested==null)return;
            var feedback=InspectorLabel("Select CAD for "+caption.ToLowerInvariant()+".");
            InspectorRow(table,feedback);
            portSelectionProbes.Add(new PortSelectionProbe {Endpoint=endpoint,Axis=axis,Count=count,Button=button,Feedback=feedback});
            button.Enabled=false;
        }

        private string measuringShaft;
        private MountAnchor[] shaftPicks;
        private Button shaftPickButton;
        private Label shaftPickStatus;
        internal event Action ShaftSelectionProbeRequested;
        internal bool ProbingShaftSelection=>Visible&&inspectorBody.Visible&&shaftPickButton!=null&&!shaftPickButton.IsDisposed;
        internal void SetShaftSelectionStatus(string issue)
        {
            if(!ProbingShaftSelection)return;
            shaftPickButton.Enabled=issue==null;
            shaftPickStatus.Text=issue??"Selection ready to capture.";
        }
        internal void ShowShaftMeasurement(string shaftId, MountAnchor[] picks)
        {
            measuringShaft=shaftId;
            shaftPicks=picks;
            RefreshInspector();
        }

        private void InspectShaftMeasurement(TableLayoutPanel table,DriveShaft shaft)
        {
            var owner=project.Components.FirstOrDefault(c=>c.Id==shaft.Component);
            if(owner==null||ComponentAssignments.State(project,owner,false)!="saved")return;
            var ends=DrivelineEditing.ShaftEnds(draft,shaft);
            if(ends.input==null)return;
            InspectorRow(table,InspectorLabel("Measure the cylinder and caps on "+owner.Name+". Input receives torque from "
                +ShaftNeighbourLabel(shaft,ends.input)+". Output sends torque toward "+ShaftNeighbourLabel(shaft,ends.output)+"."));
            var saved=shaft.Measurement?.HasNativeReferences==true
                ? shaft.Measurement.References.Select(id=>project.Anchors.FirstOrDefault(a=>a.Id==id)).ToArray() : null;
            if(saved!=null)
                InspectorRow(table,InspectorLabel(saved.All(a=>a?.Status=="resolved")?"Saved cylinder and ordered caps":"Repair the saved cylinder or caps"));
            else if(shaft.Measurement?.HasReviewedGeometry==true)
                InspectorRow(table,InspectorLabel("Reviewed cylinder and ordered caps"));
            var actions=InspectorActions(table);
            if(measuringShaft!=shaft.Id||shaftPicks==null)
            {
                InspectorButton(actions,"DrivelineMeasureShaft","Measure shaft",()=>{
                    if((!graphDirty||ResolveChanges())&&project.Driveline?.Shafts.Any(s=>s.Id==shaft.Id)==true)
                        ShaftMeasurementRequested?.Invoke(shaft.Id,-1);
                });
                return;
            }
            var labels=new[]{"Shaft axis","Input cap","Output cap"};
            var hints=new[]{"Select one curved cylindrical face.","Select one circular cut-end face or edge on the torque input side.","Select one circular cut-end face or edge on the torque output side."};
            for(var i=0;i<labels.Length;i++)
            {
                var step=i;
                if(shaftPicks[i]!=null)InspectorRow(table,InspectorLabel(FormatVector(shaftPicks[i].Position,1000)+" mm"),labels[i]);
                else {
                    InspectorRow(table,InspectorLabel(hints[i]),labels[i]);
                    shaftPickButton=InspectorButton(actions,"DrivelineMeasureShaftPick"+i,"Capture "+labels[i].ToLowerInvariant(),
                        ()=>ShaftMeasurementRequested?.Invoke(shaft.Id,step));
                    shaftPickStatus=InspectorLabel("Pick the requested shaft geometry.");
                    InspectorRow(table,shaftPickStatus);
                    shaftPickButton.Enabled=false;
                    ShaftSelectionProbeRequested?.Invoke();
                    break;
                }
            }
            if(shaftPicks.All(a=>a!=null))
            {
                var direction=DriveShaftMeasurement.Direction(shaftPicks[0],shaftPicks[1],shaftPicks[2]);
                InspectorRow(table,InspectorLabel(FormatVector(direction,1)),"Input → output");
                ReportJoin(table,shaft,ends.input,shaftPicks[1].Position,direction,true);
                ReportJoin(table,shaft,ends.output,shaftPicks[2].Position,direction,false);
                InspectorButton(actions,"DrivelineSaveShaftMeasurement","Save shaft measurement",()=>ShaftMeasurementRequested?.Invoke(shaft.Id,3));
            }
            InspectorButton(actions,"DrivelineCancelShaftMeasurement","Cancel measurement",()=>ShaftMeasurementRequested?.Invoke(shaft.Id,-2));
        }

        private void ReportJoin(TableLayoutPanel table,DriveShaft shaft,string endpointId,double[] cap,double[] direction,bool input)
        {
            var endpoint=draft.Endpoints.FirstOrDefault(e=>e.Id==endpointId);
            var other=draft.Shafts.FirstOrDefault(s=>s.Id!=shaft.Id&&(s.A==endpointId||s.B==endpointId));
            MountAnchor Anchor(string id)=>project.Anchors.FirstOrDefault(a=>a.Id==id&&id!=null&&a.Status=="resolved");
            var centre=Anchor(endpoint?.Anchor);
            var joint=project.JointWorkspace.Joints.FirstOrDefault(j=>endpoint?.Joint!=null&&j.Id==endpoint.Joint&&j.Status=="approved"&&string.IsNullOrEmpty(j.Issue));
            var position=joint?.Center??centre?.Position??endpoint?.Position;
            var normal=joint?.Axis??centre?.CircleAxis??endpoint?.Axis;
            var axisPoint=Anchor(endpoint?.AxisAnchor)?.Position;
            if(position?.Length==3&&axisPoint?.Length==3)normal=axisPoint.Zip(position,(a,b)=>a-b).ToArray();
            if(other?.Measurement is DriveShaftMeasurement measured)
            {
                var a=Anchor(measured.InputCap)?.Position??measured.Input;
                var b=Anchor(measured.OutputCap)?.Position??measured.Output;
                if(a?.Length==3&&b?.Length==3){position=input?b:a;normal=b.Zip(a,(x,y)=>x-y).ToArray();}
            }
            if(position?.Length!=3)return;
            var gap=Math.Sqrt(cap.Zip(position,(a,b)=>(a-b)*(a-b)).Sum())*1000;
            var report=gap.ToString("0.###",CultureInfo.InvariantCulture)+" mm gap";
            if(normal?.Length==3)
            {
                var length=Math.Sqrt(normal.Sum(v=>v*v));
                if(length>1e-8)
                {
                    var dot=direction.Zip(normal,(a,b)=>a*b).Sum()/length;
                    var angle=Math.Acos(Math.Min(1,Math.Abs(dot)))*180/Math.PI;
                    report+=", "+angle.ToString("0.###",CultureInfo.InvariantCulture)+"° angle";
                }
            }
            InspectorRow(table,InspectorLabel(report),input?"Input join":"Output join");
        }

        private string ShaftNeighbourLabel(DriveShaft shaft,string id)
        {
            var neighbour=draft.Shafts.FirstOrDefault(s=>s.Id!=shaft.Id&&(s.A==id||s.B==id));
            return neighbour?.Name??draft.Endpoints.FirstOrDefault(e=>e.Id==id)?.Name??"its adjoining section";
        }
        private static string FormatVector(double[] point,double scale)=>string.Join(", ",point.Select(v=>(v*scale).ToString("0.###",CultureInfo.InvariantCulture)));

        private string EndpointDatum(DriveEndpoint end, bool axis, string missing = "Needs capture")
        {
            var anchorId = axis ? end.AxisAnchor : end.Joint == null ? end.Anchor : null;
            if (anchorId != null)
                return project.Anchors.FirstOrDefault(a => a.Id == anchorId && a.ComponentId == end.Component)?.Label ?? "Repair captured reference";
            var joint = end.Joint == null ? null : project.JointWorkspace.Joints.FirstOrDefault(j => j.Id == end.Joint);
            var jointValue = axis ? joint?.Axis : joint?.Center;
            if (jointValue?.Length == 3 && joint.Status == "approved" && string.IsNullOrEmpty(joint.Issue)
                && (joint.Parent == end.Component || joint.Child == end.Component)
                && (end.Member == null || joint.ParentMember == end.Member || joint.ChildMember == end.Member))
                return "From reviewed joint";
            if (axis && draft.UsesCircularReactionAxis(project, end)) return "From circular edge";
            var coordinates = axis ? end.Axis : end.Position;
            if (end.Joint == null && end.Anchor == null && end.AxisAnchor == null && coordinates?.Length == 3)
                return "Reviewed (" + string.Join(", ", coordinates.Select(FormatNumber)) + ")";
            return missing;
        }

        private void InspectEdge(TableLayoutPanel table, DriveShaft shaft, DriveConnection connection)
        {
            var wireKey = shaft != null ? RecordKey("shaft", shaft.Id) : RecordKey("connection", connection.Id);
            var a = shaft?.A ?? connection?.A;
            var b = shaft?.B ?? connection?.B;
            InspectorRow(table, InspectorLabel(shaft?.Name ?? connection?.Name));
            var kind = shaft != null ? shaft.Representation ?? "detailed" : connection.Kind;
            if (!EditableDriveline) {
                InspectorRow(table, InspectorLabel(kind == "fixed_axis" ? "Fixed-axis shaft section" : kind), "Type");
                InspectorEndpointLink(table, a, "End A");
                InspectorEndpointLink(table, b, "End B");
                if (shaft != null) {
                    InspectorRow(table, InspectorLabel(GroupLabel(shaft.Component)), "CAD group");
                    InspectorMember(table, shaft.Member);
                    if (shaft.HalfTravel > 0) InspectorRow(table, InspectorLabel(FormatNumber(shaft.HalfTravel) + " m"), "Half travel");
                    if (shaft.LegacyPlunge > 0) InspectorRow(table, InspectorLabel(FormatNumber(shaft.LegacyPlunge) + " m"), "Saved plunge");
                } else if (connection.Kind == "slider")
                    InspectorRow(table, InspectorLabel(FormatNumber(connection.Travel) + " m"), "Half travel");
                return;
            }
            var portDevices = draft.Devices.Where(d => d.Ports.Any(p => p.Endpoint == a || p.Endpoint == b)).ToList();
            bool clutchInput = portDevices.Any(d => d.Type == "clutch" && d.Ports.Any(p => p.Direction == "input" && (p.Endpoint == a || p.Endpoint == b)));
            bool wheel = portDevices.Any(d => d.Type == "wheel");
            bool torqueOnly = kind == "direct" || kind == "internal";
            if (!clutchInput && !wheel && portDevices.Count == 2 && (torqueOnly || kind == "fixed_axis")) {
                InspectorPick(table, "DrivelineConnectionType", "Connection type", torqueOnly ? "direct" : "fixed_axis",
                    new[] { new InspectorChoice("direct", "Direct connection"), new InspectorChoice("fixed_axis", "Driveshaft section") },
                    value => { if (value == "direct") ConvertToDirect(wireKey); else AssignShaft(wireKey, null); });
            } else {
                var description = torqueOnly ? "Direct connection" : kind == "ideal" ? "Wheel halfshaft" :
                    kind == "fixed_axis" ? "Driveshaft section" : kind;
                InspectorRow(table, InspectorLabel(description), "Connection type");
            }
            if (torqueOnly)
                InspectorRow(table, InspectorLabel(kind == "internal" ? "Transfers torque inside the shared CAD housing." :
                    "Transfers torque directly between the devices."));
            if (shaft != null && (kind == "fixed_axis" || kind == "ideal")) {
                InspectShaftMeasurement(table,shaft);
                InspectShaftCentres(table, shaft);
            }
            else {
                InspectorEndpointLink(table, a, "End A");
                InspectorEndpointLink(table, b, "End B");
            }
            if (wheel && torqueOnly)
                InspectorButton(InspectorActions(table), "DrivelineUseHalfshaft", "Use a wheel halfshaft", () => AssignShaft(wireKey, null));
            if (!clutchInput && shaft != null) {
                var groups = PhysicalGroups().Where(c => c.MvpRole == Driveline.ShaftRole && !draft.Devices.Any(d => d.Component == c.Id)
                    && !draft.Shafts.Any(s => s != shaft && s.Component == c.Id));
                InspectorPick(table, "DrivelineShaftOwner", "Driveshaft", shaft?.Component, groups.Select(GroupChoice),
                    value => AssignShaft(wireKey, value), "Unassigned");
                if (kind == "fixed_axis")
                    InspectorButton(InspectorActions(table), "DrivelineSplitSection", "Split section", () => SplitEdge(wireKey));
            }
            InspectorDelete(table, "Remove wire");
        }

        private void InspectorMember(TableLayoutPanel table, string id)
        {
            if (id != null)
                InspectorRow(table, InspectorLabel(project.JointWorkspace.Members.FirstOrDefault(m => m.Id == id)?.Name ?? id), "Member");
        }

        private void InspectEndpoint(TableLayoutPanel table, DriveEndpoint end)
        {
            if (draft.IsEngineOutput(end.Id)) {
                var heading = InspectorLabel("Engine crankshaft datum");
                heading.Name = "DrivelineCrankDatumHeading";
                InspectorRow(table, heading);
                var help = InspectorLabel("The engine uses this axis for torque reaction. Capture the crankshaft centre, then a second point along the positive crankshaft axis.");
                help.Name = "DrivelineCrankAxisHelp";
                InspectorRow(table, help);
            }
            InspectorRow(table, InspectorLabel(end.Name));
            var ownerDevice = draft.Devices.FirstOrDefault(d => d.Ports.Any(p => p.Endpoint == end.Id));
            var adjoining = draft.Shafts.Where(s => s.Representation == "fixed_axis" && (s.A == end.Id || s.B == end.Id)).ToList();
            if (EditableDriveline && ownerDevice == null && adjoining.Count > 0) {
                var groups = PhysicalGroups().Where(c => adjoining.Any(s => s.Component == c.Id)).Select(GroupChoice);
                InspectorPick(table, "DrivelineJunctionOwner", "CAD group", end.Component, groups,
                    value => EditGraph(g => {
                        DrivelineEditing.SetJunctionOwner(g, end.Id, value);
                        return DrivelineViewKey.For(g, "endpoint", end.Id);
                    }),
                    end.Component == null ? "Unassigned" : null);
            } else InspectorRow(table, InspectorLabel(GroupLabel(end.Component)), "CAD group");
            InspectorMember(table, end.Member);
            var actions = InspectorActions(table);
            if (ownerDevice != null)
                InspectorButton(actions, "DrivelineInspectOwner", "Inspect device", () => SelectItem(RecordKey("device", ownerDevice.Id)));
            bool hasCad = HasEndpointCad(end);
            if (hasCad) InspectorButton(actions, "DrivelineShowCad", "Show CAD", () => HighlightEndpoint(end.Id));
            if (EditableDriveline && draft.UsesSuspensionDatum(end.Id)) {
                InspectorRow(table, InspectorLabel("The suspension template supplies the wheel hub datum."));
                InspectorButton(actions,"DrivelineOpenWheelSuspension","Open Suspension Setup",()=>SuspensionDatumRequested?.Invoke());
                return;
            }
            draft.DatumRequirements().TryGetValue(end.Id, out int level);
            if (level == 0 && end.Anchor == null && end.AxisAnchor == null && end.Joint == null && end.Position == null && end.Axis == null) {
                InspectorRow(table, InspectorLabel("This port routes torque without a CAD datum.")); return;
            }
            var joint = end.Joint == null ? null : project.JointWorkspace.Joints.FirstOrDefault(j => j.Id == end.Joint);
            if (end.Joint != null) InspectorRow(table, InspectorLabel(joint?.Label ?? "Missing reviewed joint"), "Joint");
            InspectorRow(table, InspectorLabel(EndpointDatum(end, false)), "Centre");
            bool optionalAlignment = level == 1 && ownerDevice != null && adjoining.Count > 0;
            bool hasAxisPoint = end.AxisAnchor != null || (end.Joint == null && end.Anchor == null && end.Axis != null);
            bool showAxis = level == 2 || optionalAlignment || end.Axis != null || end.AxisAnchor != null;
            if (showAxis) InspectorRow(table, InspectorLabel(EndpointDatum(end, true,
                optionalAlignment ? "Optional for port alignment" : "Needs capture")), "Axis");
            if (hasCad) {
                var tip=draft.IsHalfshaftReactionPort(end.Id)
                    ? "Pick the circular CAD edge at this differential output to capture the centre and inboard reaction axis. A CAD point supplies the centre alone."
                    : "Pick one CAD point or circular edge on the named owner for the port centre.";
                InspectorRow(table,InspectorLabel(tip));
                PortCaptureButton(table,actions,"DrivelineCaptureCentre","Capture port centre",end.Id,false,1,()=>CaptureEndpoint(end.Id,false));
                PortCaptureButton(table,actions,"DrivelineCaptureMidpoint","Capture port centre as midpoint",end.Id,false,2,()=>{
                    if(SavedEndpoint(end.Id,true))PortMidpointRequested?.Invoke(end.Id);
                });
                if (showAxis && (end.Anchor!=null||end.Joint!=null||end.Position!=null))
                    PortCaptureButton(table,actions,"DrivelineCaptureAxis","Capture port axis point",end.Id,true,1,()=>CaptureEndpoint(end.Id,true));
                if(draft.CompatiblePortJoints(project,end).Any())
                    InspectorButton(actions, "DrivelineBindJoint", "Bind reviewed joint", () => BindEndpoint(end.Id));
            } else InspectorRow(table, InspectorLabel("Assign physical CAD to capture or repair this datum."));
            if (optionalAlignment && hasAxisPoint)
                InspectorButton(actions, "DrivelineClearAxis", "Clear axis point", () => ClearEndpointAxis(end.Id));
        }
    }
}
