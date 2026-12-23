using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class DrivelinePanel
    {
        private readonly ComboBox paletteCategory = new ComboBox {
            Name="DrivelinePaletteCategory", DropDownStyle=ComboBoxStyle.DropDownList, Dock=DockStyle.Top
        };
        private readonly ListBox paletteItems = new ListBox {
            Name="DrivelinePaletteItems", Dock=DockStyle.Fill, IntegralHeight=false, HorizontalScrollbar=true,
            AccessibleName="Devices or CAD groups to place"
        };
        private Point dragStart;
        private PaletteEntry dragEntry;

        private sealed class PaletteEntry
        {
            internal string Token, Label;
            public override string ToString() => Label;
        }

        private static string DeviceLabel(string type)
        {
            switch (type)
            {
                case "cvt": return "CVT";
                case "shaft": return "Shaft device";
                case "wheel": return "Wheel hub";
                default: return char.ToUpperInvariant(type[0]) + type.Substring(1);
            }
        }

        private void InitializePalette()
        {
            paletteCategory.Items.AddRange(new object[]{"Device types","CAD groups"});
            paletteCategory.SelectedIndex = 0;
            paletteCategory.SelectedIndexChanged += (s,e) => RefreshPalette();
            palette.Controls.Add(paletteItems);
            palette.Controls.Add(paletteCategory);
            paletteItems.MouseDown += (s,e) => {
                int index = paletteItems.IndexFromPoint(e.Location);
                dragStart = e.Location;
                dragEntry = e.Button==MouseButtons.Left && index>=0 ? (PaletteEntry)paletteItems.Items[index] : null;
            };
            paletteItems.MouseUp += (s,e) => dragEntry = null;
            paletteItems.MouseMove += (s,e) => {
                if (dragEntry==null || e.Button!=MouseButtons.Left) return;
                var size = SystemInformation.DragSize;
                var threshold = new Rectangle(dragStart.X-size.Width/2, dragStart.Y-size.Height/2,size.Width,size.Height);
                if (threshold.Contains(e.Location)) return;
                var token = dragEntry.Token;
                dragEntry = null;
                paletteItems.DoDragDrop(new DataObject(DataFormats.StringFormat,token),DragDropEffects.Copy);
            };
            paletteItems.DoubleClick += (s,e) => PlaceSelectedEntry();
            paletteItems.KeyDown += (s,e) => {
                if (e.KeyCode != Keys.Enter) return;
                e.SuppressKeyPress = true;
                PlaceSelectedEntry();
            };
            hints.SetToolTip(paletteItems,"Drag onto the graph, or select an item and press Enter.");
        }

        private void PlaceSelectedEntry()
        {
            if (paletteItems.SelectedItem is PaletteEntry entry)
                RunEditor(() => DropItem(entry.Token,canvas.ViewCenter,selectedId));
        }

        private void RefreshPalette()
        {
            string previous = (paletteItems.SelectedItem as PaletteEntry)?.Token;
            IEnumerable<PaletteEntry> entries;
            if (paletteCategory.SelectedIndex == 1)
                entries = (project?.Components ?? new List<ComponentDefinition>())
                    .Where(c => !string.IsNullOrEmpty(c.MvpRole) && !Driveline.IsLegacyShaftRole(c.MvpRole) &&
                        c.MvpRole!="frame" && c.Template!="calibrated_frame" && c.Representation!="visual_only")
                    .OrderBy(c => c.Name).Select(c => new PaletteEntry {Token="cad:"+c.Id,Label=c.Name});
            else entries = Driveline.DeviceTypes.Select(t => new PaletteEntry {Token="type:"+t,Label=DeviceLabel(t)});
            paletteItems.BeginUpdate();
            try
            {
                paletteItems.Items.Clear();
                paletteItems.Items.AddRange(entries.Cast<object>().ToArray());
                paletteItems.SelectedItem = paletteItems.Items.Cast<PaletteEntry>().FirstOrDefault(i => i.Token==previous);
            }
            finally { paletteItems.EndUpdate(); }
        }

        private void DropItem(string token,PointF place,string targetId)
        {
            if (project == null) throw new InvalidOperationException("Open a vehicle project first.");
            if (draft!=null && draft.Version<Driveline.FixedAxisVersion)
                throw new InvalidOperationException("Use New empty graph or Load 4WD sample to author a current graph.");
            if (token.StartsWith("type:",StringComparison.Ordinal))
            {
                PlaceDevice(token.Substring(5),null,place);
                return;
            }
            if (!token.StartsWith("cad:",StringComparison.Ordinal)) return;
            var group = project.Components.SingleOrDefault(c => c.Id==token.Substring(4));
            if (group == null) throw new InvalidOperationException("The CAD group is no longer in this project.");
            if (group.MvpRole == Driveline.ShaftRole)
            {
                string kind = RecordKind(targetId);
                if (kind!="shaft" && kind!="connection")
                    throw new InvalidOperationException("Drop a Driveshaft group onto a wire.");
                AssignShaft(targetId,group.Id);
                return;
            }
            if (RecordKind(targetId)=="device")
            {
                EditGraph(g => { DrivelineEditing.SetOwner(g,project,DrivelineViewKey.Raw(targetId),group.Id); return targetId; });
                return;
            }
            var type = ChooseDeviceType(group);
            if (type!=null) PlaceDevice(type,group,place);
        }

        private void PlaceDevice(string type,ComponentDefinition owner,PointF place)
        {
            EditGraph(g => {
                var device = DrivelineEditing.AddDevice(g,type,owner);
                var key = DrivelineViewKey.For(g,"device",device.Id);
                positions[key] = place;
                layoutDirty = true;
                return key;
            });
        }

        private string ChooseDeviceType(ComponentDefinition group)
        {
            string role = group.MvpRole ?? "";
            string preferred = role.EndsWith("_wheel",StringComparison.Ordinal) ? "wheel" :
                role=="front_diff" || role=="rear_diff" ? "differential" :
                role=="gearbox" || role=="rear_final_drive" ? "reduction" : role;
            using (var dialog = new Form { Text="Device type for "+group.Name, Width=310,Height=150,
                StartPosition=FormStartPosition.CenterParent, MinimizeBox=false,MaximizeBox=false })
            {
                var type = new ComboBox { Name="DrivelineDropType", Dock=DockStyle.Top, DropDownStyle=ComboBoxStyle.DropDownList };
                foreach (var id in Driveline.DeviceTypes) type.Items.Add(new PaletteEntry {Token=id, Label=DeviceLabel(id)});
                type.SelectedItem=type.Items.Cast<PaletteEntry>().FirstOrDefault(i=>i.Token==preferred);
                var add = new Button { Text="Add device",DialogResult=DialogResult.OK,Enabled=type.SelectedItem!=null,AutoSize=true };
                var cancel = new Button { Text="Cancel",DialogResult=DialogResult.Cancel,AutoSize=true };
                type.SelectedIndexChanged+=(s,e)=>add.Enabled=type.SelectedItem!=null;
                var actions=new FlowLayoutPanel { Dock=DockStyle.Bottom, AutoSize=true };
                actions.Controls.Add(add); actions.Controls.Add(cancel);
                dialog.Controls.Add(type); dialog.Controls.Add(actions); dialog.AcceptButton=add; dialog.CancelButton=cancel;
                return dialog.ShowDialog(this)==DialogResult.OK ? (type.SelectedItem as PaletteEntry)?.Token : null;
            }
        }
    }
}
