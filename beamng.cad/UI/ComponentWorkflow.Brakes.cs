using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.FramePipeline;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private Task EditBrakeComponent()
        {
            var id=Selected?.Id ?? throw new InvalidOperationException("Select the brake component group first.");
            var pin=ModPackage.Hash(project.FilePath);
            var group=VehicleProject.Load(project.FilePath).Components.Single(c=>c.Id==id);
            var saved=group.Brake;
            ComboBox Choice(params string[] values) {
                var box=new ComboBox { DropDownStyle=ComboBoxStyle.DropDownList };
                box.Items.AddRange(values); box.SelectedIndex=0;
                return box;
            }
            using var type=Choice("None","rotor","caliper");
            using var mount=Choice("hub","axle");
            using var station=Choice("FL","FR","RL","RR");
            string ContactText() {
                try {
                    var measurement=SavedBrakeContact.From(saved?.Contact);
                    return measurement==null ? "No measurement" :
                        $"{measurement.AreaM2*1e6:G8} mm² across {measurement.FaceCount} saved faces ({saved.Contact.Configuration})";
                } catch (InvalidOperationException error) { return error.Message; }
            }
            using var area=new Label { AutoSize=true, Text=ContactText() };
            void Locations() {
                var previous=station.SelectedItem as string;
                station.Items.Clear(); station.Items.AddRange(new[]{"FL","FR","RL","RR"});
                if ((string)mount.SelectedItem=="axle") station.Items.AddRange(new[]{"front","rear"});
                station.SelectedIndex=Math.Max(0,station.Items.IndexOf(previous ?? "FL"));
            }
            type.SelectedIndexChanged+=(a,b)=>mount.Enabled=station.Enabled=type.SelectedIndex>0;
            mount.SelectedIndexChanged+=(a,b)=>Locations();
            type.SelectedItem=saved?.Type ?? "None";
            mount.SelectedItem=saved?.Mount ?? "hub";
            station.SelectedItem=saved?.Station ?? "FL";
            mount.Enabled=station.Enabled=type.SelectedIndex>0;
            if (EditAttachmentFields(group.Name+" brake settings",RegisteredButton.SaveBrakeSettings(),("Component type",type),
                ("Mounting location",mount),("Corner or axle",station),("Last captured contact area",area))) {
                VehicleConfiguration.SetBrakeComponent(project.FilePath,pin,id,type.SelectedIndex==0 ? null : (string)type.SelectedItem,
                    (string)mount.SelectedItem,(string)station.SelectedItem);
                project=VehicleProject.Load(project.FilePath); RefreshLists(); ProjectChanged?.Invoke();
            }
            return Task.CompletedTask;
        }

        private Task MeasureCaliper(bool useSaved)
        {
            var component=Selected ?? throw new InvalidOperationException("Select the assigned caliper group first.");
            var receipt=VehicleConfiguration.MeasureCaliperFaces(app,project.FilePath,ModPackage.Hash(project.FilePath),
                project.SourceDocument,component.Configuration,component.Id,useSaved);
            project=VehicleProject.Load(project.FilePath); RefreshLists(); ProjectChanged?.Invoke();
            status.Text=$"Caliper contact area: {receipt.ContactAreaM2*1e6:G8} mm² across {receipt.FaceCount} faces.";
            return Task.CompletedTask;
        }
    }
}
