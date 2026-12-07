using System;
using System.Drawing;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ProjectWorkspace
    {
        private void EditSeatCamera()
        {
            var pin = FramePipeline.ModPackage.Hash(session.Project.FilePath);
            var project = VehicleProject.Load(session.Project.FilePath);
            var saved = project.SeatCamera;
            using (var dialog = new HandbookForm { Text = "Seat camera", AutoSize = true,
                AutoSizeMode = AutoSizeMode.GrowAndShrink, StartPosition = FormStartPosition.CenterParent,
                FormBorderStyle = FormBorderStyle.FixedDialog, MaximizeBox = false, MinimizeBox = false })
            {
                var fields = new FlowLayoutPanel { AutoSize = true, FlowDirection = FlowDirection.TopDown,
                    WrapContents = false, Padding = new Padding(10), Dock = DockStyle.Fill };
                var seat = new ComboBox { DropDownStyle = ComboBoxStyle.DropDownList, Width = 320,
                    AccessibleName = "Seat component" };
                var groups = project.Components.OrderBy(group => group.Name).ToList();
                seat.Items.Add("Off");
                foreach (var group in groups) seat.Items.Add(group.Name);
                seat.SelectedIndex = groups.FindIndex(group => group.Id == saved?.ComponentId) + 1;
                var height = new NumericUpDown { AccessibleName = "Height above seat center (mm)",
                    Maximum = 3000, Value = (decimal)Math.Max(0, Math.Min(3000, (saved?.HeightM ?? 0.4) * 1000)),
                    Enabled = seat.SelectedIndex > 0 };
                seat.SelectedIndexChanged += (s, e) => height.Enabled = seat.SelectedIndex > 0;
                fields.Controls.Add(new Label { AutoSize = true, Text = "Seat component" });
                fields.Controls.Add(seat);
                fields.Controls.Add(new Label { AutoSize = true, Text = height.AccessibleName });
                fields.Controls.Add(height);
                fields.Controls.Add(new Label { AutoSize = true, MaximumSize = new Size(320, 0),
                    Text = "Height is measured from the center of the group's CAD bounds. Build the complete vehicle to add the Seat view. You can adjust its height in BeamNG under Vehicle Configuration > Tuning." });
                var buttons = new FlowLayoutPanel { AutoSize = true, WrapContents = false };
                var save = new Button { Text = "Save seat camera", AutoSize = true, DialogResult = DialogResult.OK };
                var cancel = new Button { Text = "Cancel", DialogResult = DialogResult.Cancel };
                buttons.Controls.Add(save);
                buttons.Controls.Add(cancel);
                fields.Controls.Add(buttons);
                dialog.Controls.Add(fields);
                dialog.AcceptButton = save;
                dialog.CancelButton = cancel;
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                var componentId = seat.SelectedIndex == 0 ? null : groups[seat.SelectedIndex - 1].Id;
                VehicleConfiguration.SetSeatCamera(project.FilePath, pin, componentId, (double)height.Value / 1000);
                session.Refresh();
            }
        }
    }
}
