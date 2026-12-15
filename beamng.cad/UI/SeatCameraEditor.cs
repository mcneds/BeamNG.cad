using System;
using System.Collections.Generic;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;

namespace BeamNG.Cad.UI
{
    // Only resolved project values cross this boundary. The host owns save and cancellation.
    internal sealed class SeatCameraEditor : FlowLayoutPanel
    {
        private readonly ComboBox seat;
        private readonly NumericUpDown height;
        private readonly string[] ids;

        public string ComponentId { get { return seat.SelectedIndex <= 0 ? null : ids[seat.SelectedIndex - 1]; } }
        public double HeightM { get { return (double)height.Value / 1000; } }

        public SeatCameraEditor(IDictionary<string, string> names, string owner, double heightM)
        {
            var groups = names.OrderBy(item => item.Value).ThenBy(item => item.Key, StringComparer.Ordinal).ToList();
            ids = groups.Select(item => item.Key).ToArray();
            int index = Array.IndexOf(ids, owner);
            if (owner != null && index < 0)
                throw new InvalidOperationException("The saved seat component is missing. Review project assignments.");
            if (double.IsNaN(heightM) || heightM < 0 || heightM > 3)
                throw new ArgumentOutOfRangeException("heightM", "Seat height must be between 0 and 3 metres.");

            AutoSize = true;
            FlowDirection = FlowDirection.TopDown;
            WrapContents = false;
            Padding = new Padding(10);
            Dock = DockStyle.Fill;
            seat = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 320,
                AccessibleName = "Seat component" };
            seat.Items.Add("Off");
            var repeated = new HashSet<string>(groups.GroupBy(item => item.Value)
                .Where(group => group.Count() > 1).Select(group => group.Key));
            foreach (var group in groups)
                seat.Items.Add(repeated.Contains(group.Value) || group.Value == "Off" ?
                    group.Value + " [" + group.Key + "]" : group.Value);
            seat.SelectedIndex = index + 1;
            height = new NumericUpDown { AccessibleName = "Height above seat center (mm)",
                Maximum = 3000, Value = (decimal)(heightM * 1000), Enabled = seat.SelectedIndex > 0 };
            seat.SelectedIndexChanged += (s, e) => height.Enabled = seat.SelectedIndex > 0;
            Controls.Add(new Label { AutoSize = true, Text = seat.AccessibleName });
            Controls.Add(seat);
            Controls.Add(new Label { AutoSize = true, Text = height.AccessibleName });
            Controls.Add(height);
            Controls.Add(new Label { AutoSize = true, MaximumSize = new Size(320, 0),
                Text = "Height is measured from the center of the group's CAD bounds. Build the complete vehicle to add the Seat view. You can adjust its height in BeamNG under Vehicle Configuration > Tuning." });
        }

        internal void SelectComponent(string id)
        {
            int index = Array.IndexOf(ids, id);
            if (index < 0) throw new InvalidOperationException("The selected component is missing.");
            seat.SelectedIndex = index + 1;
        }

        public void Attach(Form dialog, Button save)
        {
            var buttons = new FlowLayoutPanel { AutoSize = true, WrapContents = false };
            var cancel = new Button { Text = "Cancel", DialogResult = DialogResult.Cancel };
            buttons.Controls.Add(save);
            buttons.Controls.Add(cancel);
            Controls.Add(buttons);
            dialog.Controls.Add(this);
            dialog.AcceptButton = save;
            dialog.CancelButton = cancel;
        }
    }
}
