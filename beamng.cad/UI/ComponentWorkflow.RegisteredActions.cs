using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private delegate MountPointCapture BeginMountCapture(ISldWorks app, string project, string document,
            string configuration, string componentId);

        private void CaptureMountPoints(BeginMountCapture begin)
        {
            var owner=Required();
            selection.ValidateDocument();
            var capture=begin(app,project.FilePath,project.SourceDocument,selection.Configuration,owner.Id);
            anchorName.Text="Mount";
            string[] ids;
            using(var captureMode=new ComboBox {Name="CadPointCaptureMode",DropDownStyle=ComboBoxStyle.DropDownList})
            {
                var title=capture.Count==1?"Capture CAD point":"Capture CAD points";
                if(capture.CanUseMidpoint)
                {
                    captureMode.Items.AddRange(new object[]{"Midpoint","Separate points"});
                    captureMode.SelectedIndex=0;
                    if(!EditAttachmentFields(title,RegisteredButton.ConfirmCapture(),("Capture as",captureMode),("Name or prefix",anchorName)))return;
                }
                else if(!EditAttachmentFields(title,RegisteredButton.ConfirmCapture(),(capture.Count==1?"Name":"Name prefix",anchorName)))return;
                ids=capture.Commit(anchorName.Text,capture.CanUseMidpoint&&captureMode.SelectedIndex==0).AnchorIds;
            }
            project.Anchors=VehicleProject.Load(project.FilePath).Anchors;
            ProjectChanged?.Invoke();
            RefreshLists();
            anchors.ClearSelected();
            anchors.SelectedItem=project.Anchors.Single(point=>point.Id==ids[0]);
            status.Text=owner.Name+" · captured "+ids.Length+" CAD point"+(ids.Length==1?".":"s.");
        }
    }
}
