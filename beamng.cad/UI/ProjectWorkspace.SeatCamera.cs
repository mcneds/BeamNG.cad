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
                var editor = new SeatCameraEditor(project.Components.ToDictionary(c => c.Id, c => c.Name),
                    saved?.ComponentId, saved?.HeightM ?? 0.4);
                editor.Attach(dialog, RegisteredButton.SaveSeatCamera());
                if (dialog.ShowDialog(this) != DialogResult.OK) return;
                VehicleConfiguration.SetSeatCamera(project.FilePath, pin, editor.ComponentId, editor.HeightM);
                session.Refresh();
            }
        }
    }
}
