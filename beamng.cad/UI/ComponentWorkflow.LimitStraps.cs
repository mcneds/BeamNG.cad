using System;
using System.Globalization;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using BeamNG.Cad.FramePipeline;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private void AddLimitStrapControls(TableLayoutPanel stack)
        {
            var actions = Flow();
            actions.Controls.Add(RegisteredButton.AddLimitStrap(this));
            actions.Controls.Add(RegisteredButton.EditLimitStrap(this));
            actions.Controls.Add(RegisteredButton.RemoveLimitStrap(this));
            stack.Controls.Add(actions,0,stack.RowCount++);
        }

        private Task EditLimitStrap(string action)
        {
            var pin=ModPackage.Hash(project.FilePath);
            var configuration=selection.Configuration;
            project=VehicleProject.Load(project.FilePath);
            RefreshLists();
            string Label(MountAnchor a) => project.Components.FirstOrDefault(c=>c.Id==a.ComponentId)?.Name+" / "+a.Name+" ["+a.Id+"]";
            ComboBox Selector() => new ComboBox { DropDownStyle=ComboBoxStyle.DropDownList, FormattingEnabled=true };
            LimitStrap previous = null;
            if (action != "Add")
            {
                if (project.LimitStraps?.Count > 0)
                {
                    using var straps = Selector();
                    straps.Format += (s,e) => {
                        var strap=(LimitStrap)e.ListItem;
                        string End(string id) => project.Anchors.FirstOrDefault(a=>a.Id==id)?.Name ?? "(missing)";
                        e.Value=End(strap.AnchorA)+" to "+End(strap.AnchorB)+" ["+strap.Id+"]";
                    };
                    straps.Items.AddRange(project.LimitStraps.ToArray());
                    straps.SelectedIndex=0;
                    if (!EditAttachmentFields(action+" limit strap",
                        action=="Edit" ? RegisteredButton.ConfirmEditStrap() : RegisteredButton.ConfirmRemoveStrap(),("Saved strap",straps)))return Task.CompletedTask;
                    previous=(LimitStrap)straps.SelectedItem;
                }
                else throw new InvalidOperationException("There are no saved limit straps.");
            }
            LimitStrap next = null;
            if (action != "Remove")
            {
                ComboBox Mount(string id)
                {
                    var box=Selector();
                    box.Format+=(s,e)=>e.Value=Label((MountAnchor)e.ListItem);
                    box.Items.AddRange(project.Anchors.Where(a=>a.CoordinateSpace=="component" &&
                        string.IsNullOrEmpty(a.GeneratedSource) && project.Components.Any(c=>c.Id==a.ComponentId && c.Representation!="visual_only")).ToArray());
                    box.SelectedItem=project.Anchors.FirstOrDefault(a=>a.Id==id);
                    return box;
                }
                using var a=Mount(previous?.AnchorA);
                using var b=Mount(previous?.AnchorB);
                using var length=new TextBox {Text=previous?.TautLengthM.ToString("R")};
                using var stiffness=new TextBox {Text=previous?.StiffnessNPerM.ToString("R")};
                using var damping=new TextBox {Text=(previous?.ExtensionDampingNsPerM ?? 0).ToString("R")};
                if (!EditAttachmentFields(action+" limit strap",RegisteredButton.SaveLimitStrap(),("Saved CAD mount A",a),("Saved CAD mount B",b),
                    ("Just-taut pin length (m)",length),("Tensile stiffness (N/m)",stiffness),("Extension damping (N s/m)",damping)))return Task.CompletedTask;
                if (!(a.SelectedItem is MountAnchor first) || !(b.SelectedItem is MountAnchor second))
                    throw new InvalidOperationException("Capture two owned CAD points in Components and mounts, then select both here.");
                double Read(TextBox field) => double.Parse(field.Text,NumberStyles.Float,CultureInfo.CurrentCulture);
                next=new LimitStrap {AnchorA=first.Id,OwnerA=first.ComponentId,AnchorB=second.Id,OwnerB=second.ComponentId,
                    TautLengthM=Read(length),StiffnessNPerM=Read(stiffness),ExtensionDampingNsPerM=Read(damping)};
                if(previous!=null)next.Id=previous.Id;
            }
            selection.ValidateDocument();
            VehicleConfiguration.SetLimitStrap(app,project.FilePath,pin,project.SourceDocument,configuration,
                action.ToLowerInvariant(),previous?.Id,next?.AnchorA,next?.AnchorB,next?.TautLengthM ?? 0,
                next?.StiffnessNPerM ?? 0,next?.ExtensionDampingNsPerM ?? 0);
            project=VehicleProject.Load(project.FilePath); RefreshLists(); ProjectChanged?.Invoke();
            status.Text="Limit straps saved.";
            return Task.CompletedTask;
        }
    }
}
