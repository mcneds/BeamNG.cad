using System;
using System.Linq;
using System.Runtime.InteropServices;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private readonly ComboBox steeringWheelGroup=new ComboBox {
            Name="SteeringWheelGroup",AccessibleName="Steering wheel CAD group",FormattingEnabled=true,
            DropDownStyle=ComboBoxStyle.DropDownList,Width=280};
        private readonly Label steeringWheelStatus=new Label {Name="SteeringWheelStatus",AutoSize=true};
        private readonly Button captureSteeringAxis=new Button {Name="CaptureSteeringAxis",Text="Capture reference axis",AutoSize=true};
        private readonly Button captureSteeringPoints=new Button {Name="CaptureSteeringPoints",Text="Capture two CAD points",AutoSize=true};
        private readonly CheckBox reverseSteeringWheel=new CheckBox {Name="ReverseSteeringWheel",Text="Reverse direction",AutoSize=true,AutoCheck=false};
        private readonly Button toggleSteeringWheel=new Button {Name="ToggleSteeringWheel",AutoSize=true};
        private Control steeringWheelSection;
        private bool updatingSteeringWheelGroups;

        private void CreateSteeringWheelSetup(TableLayoutPanel stack)
        {
            var fields=Section(stack,"Steering Wheel",
                "Select a SolidWorks reference axis or two CAD points. Select the pivot first, then a point in the positive axis direction.");
            steeringWheelSection=fields.Parent;
            steeringWheelSection.Name="SteeringWheelSetup";
            fields.Controls.Add(new Label {Text="Steering wheel CAD group",AutoSize=true});
            fields.Controls.Add(steeringWheelGroup);
            fields.Controls.Add(steeringWheelStatus);
            var actions=Flow();
            actions.Controls.AddRange(new Control[]{captureSteeringAxis,captureSteeringPoints,reverseSteeringWheel,toggleSteeringWheel});
            fields.Controls.Add(actions);
            steeringWheelGroup.Format+=(s,e)=>{
                if(e.ListItem is ComponentDefinition component)e.Value=component.Name;
            };
            steeringWheelGroup.SelectedIndexChanged+=(s,e)=>{
                if(!updatingSteeringWheelGroups)UpdateSteeringWheelControls();
            };
            captureSteeringAxis.Click+=(s,e)=>Run(()=>CaptureSteeringWheel(true));
            captureSteeringPoints.Click+=(s,e)=>Run(()=>CaptureSteeringWheel(false));
            reverseSteeringWheel.Click+=(s,e)=>Run(ReverseSteeringWheel);
            toggleSteeringWheel.Click+=(s,e)=>Run(ToggleSteeringWheel);
        }

        private ComponentDefinition SelectedSteeringWheel=>steeringWheelGroup.SelectedItem as ComponentDefinition;

        private static bool IsSteeringWheelCandidate(VehicleProject input,ComponentDefinition component)=>
            component?.MvpRole=="accessory"&&component.Representation!="visual_only"&&!component.WeldedToFrame&&
            !input.JointWorkspace.Members.Any(m=>m.ComponentId==component.Id);

        private static bool SuitableSteeringWheel(VehicleProject input,ComponentDefinition component)=>
            IsSteeringWheelCandidate(input,component)&&(component.FixedToFrame||component.Method=="rigid");

        private static bool HasSteeringWheelCad(VehicleProject input,ComponentDefinition component,string configuration)=>
            component.Configuration==configuration&&ComponentAssignments.State(input,component,false)=="saved";

        private bool CanSetSteeringWheel(VehicleProject input,ComponentDefinition component,string configuration)=>
            SuitableSteeringWheel(input,component)&&HasSteeringWheelCad(input,component,configuration);

        private void RefreshSteeringWheelSetup(bool show)
        {
            steeringWheelSection.Visible=show;
            if(!show)return;
            var chosenId=SelectedSteeringWheel?.Id;
            var groups=project.Components.Where(c=>IsSteeringWheelCandidate(project,c)||c.SteeringAppearance!=null).ToArray();
            updatingSteeringWheelGroups=true;
            try
            {
                steeringWheelGroup.Items.Clear();
                steeringWheelGroup.Items.AddRange(groups);
                steeringWheelGroup.SelectedItem=groups.FirstOrDefault(c=>c.Id==chosenId)??
                    groups.FirstOrDefault(c=>c.SteeringAppearance?.Enabled==true)??groups.FirstOrDefault();
            }
            finally {updatingSteeringWheelGroups=false;}
            UpdateSteeringWheelControls();
        }

        private void UpdateSteeringWheelControls()
        {
            var wheel=SelectedSteeringWheel;
            var saved=wheel?.SteeringAppearance;
            var active=TryAttachmentConfiguration(out var configuration);
            var canCapture=active&&CanSetSteeringWheel(project,wheel,configuration);
            steeringWheelGroup.Enabled=steeringWheelGroup.Items.Count>0;
            captureSteeringAxis.Enabled=captureSteeringPoints.Enabled=canCapture;
            reverseSteeringWheel.Checked=saved?.AxisBinding?.Reverse==true;
            reverseSteeringWheel.Enabled=false;
            toggleSteeringWheel.Text=saved?.Enabled==true?"Disable animation":"Enable animation";
            toggleSteeringWheel.Visible=saved!=null;
            toggleSteeringWheel.Enabled=active&&saved?.Enabled==true;

            if(wheel==null)
                steeringWheelStatus.Text="Assign the wheel CAD to a physical accessory group in Components.";
            else if(!canCapture)
            {
                if(active&&IsSteeringWheelCandidate(project,wheel)&&HasSteeringWheelCad(project,wheel,configuration))
                    steeringWheelStatus.Text="In Components > Hull preview, set Bulk method to rigid and click Apply component changes. "+
                        "For a wheel that should follow the frame, open Frame attachments in Joints > Fasteners, choose Fixed to frame, and click Save all.";
                else
                    steeringWheelStatus.Text="Use a rigid or fixed-to-frame accessory with CAD assigned in this configuration.";
            }
            else if(saved==null)
                steeringWheelStatus.Text="Capture a rotation axis for this wheel.";
            else if(saved.AxisBinding==null)
            {
                toggleSteeringWheel.Enabled=true;
                steeringWheelStatus.Text=saved.Enabled?"Animation uses a saved rim fit. Capture a CAD axis to replace it.":"Animation is disabled. The saved rim fit is available.";
            }
            else
            {
                try
                {
                    SteeringWheelAxis.Resolve(app,model,wheel,saved,loadComponents:false);
                    reverseSteeringWheel.Enabled=saved.Enabled;
                    toggleSteeringWheel.Enabled=true;
                    steeringWheelStatus.Text=saved.Enabled?"Axis ready: "+saved.AxisBinding.Description+".":"Animation is disabled. The CAD axis is saved.";
                }
                catch(Exception error) when(error is InvalidOperationException||error is COMException)
                {steeringWheelStatus.Text="Axis needs repair. "+error.Message;}
            }
            if(saved!=null&&wheel.AppearancePackageState=="pending")steeringWheelStatus.Text+=" Package saved appearances to apply changes.";
            else if(saved!=null&&wheel.AppearancePackageState=="failed")steeringWheelStatus.Text+=" The package update failed. See Log.";
        }

        private ComponentDefinition RequireSteeringWheel()
        {
            var wheel=SelectedSteeringWheel;
            if(!TryAttachmentConfiguration(out var configuration)||!CanSetSteeringWheel(project,wheel,configuration))
                throw new InvalidOperationException("Assign a rigid or fixed-to-frame wheel accessory in the current assembly configuration.");
            return wheel;
        }

        private Task CaptureSteeringWheel(bool referenceAxis)
        {
            var wheel=RequireSteeringWheel();
            var reverse=wheel.SteeringAppearance?.AxisBinding?.Reverse==true;
            var captured=SteeringWheelAxis.Capture(app,model,wheel,reverse,referenceAxis);
            SaveSteeringWheel(wheel,captured);
            return Task.CompletedTask;
        }

        private Task ReverseSteeringWheel()
        {
            var wheel=RequireSteeringWheel();
            var saved=wheel.SteeringAppearance;
            SaveSteeringWheel(wheel,SteeringWheelAxis.Resolve(app,model,wheel,saved,!saved.AxisBinding.Reverse));
            return Task.CompletedTask;
        }

        private Task ToggleSteeringWheel()
        {
            var wheel=SelectedSteeringWheel;
            var saved=wheel?.SteeringAppearance??throw new InvalidOperationException("Capture a steering wheel axis first.");
            var value=saved.WithEnabled(!saved.Enabled);
            if(value.Enabled)
            {
                RequireSteeringWheel();
                if(value.AxisBinding!=null)value=SteeringWheelAxis.Resolve(app,model,wheel,value);
            }
            SaveSteeringWheel(wheel,value);
            return Task.CompletedTask;
        }

        private void SaveSteeringWheel(ComponentDefinition wheel,SteeringAppearance value)
        {
            var previous=wheel.SteeringAppearance;
            var previousState=wheel.AppearancePackageState;
            var previousError=wheel.AppearancePackageError;
            wheel.SteeringAppearance=value;
            wheel.AppearancePackageState="pending";
            wheel.AppearancePackageError=null;
            try {PersistProject();}
            catch
            {
                wheel.SteeringAppearance=previous;
                wheel.AppearancePackageState=previousState;
                wheel.AppearancePackageError=previousError;
                throw;
            }
            RefreshLists();
            status.Text=value.Enabled?"Steering wheel axis saved.":"Steering wheel animation disabled.";
        }

        private void ValidateSteeringWheelBuildInputs(VehicleProject input,string configuration)
        {
            foreach(var wheel in input.Components.Where(c=>c.SteeringAppearance?.Enabled==true&&c.SteeringAppearance.AxisBinding!=null))
            {
                cancel.Token.ThrowIfCancellationRequested();
                if(!CanSetSteeringWheel(input,wheel,configuration))
                    throw new InvalidOperationException(wheel.Name+": assign a rigid or fixed-to-frame accessory in the active configuration, or disable its animation in Steering Wheel setup.");
                try { SteeringWheelAxis.Resolve(app,model,wheel,wheel.SteeringAppearance); }
                catch(Exception error) when(error is InvalidOperationException||error is COMException)
                {
                    throw new InvalidOperationException(wheel.Name+": "+error.Message+
                        " Open Steering Wheel setup and capture a reference axis or two CAD points.",error);
                }
            }
        }

        private async Task CaptureSteeringAppearance(ComponentDefinition wheel,bool reusePhysicalCapture)
        {
            if(wheel.SteeringAppearance?.AxisBinding!=null&&wheel.SteeringAppearance.Enabled)
                wheel.SteeringAppearance=SteeringWheelAxis.Resolve(app,model,wheel,wheel.SteeringAppearance);

            var custom=wheel.AppearanceSelections?.Count>0;
            if(!custom&&reusePhysicalCapture)
            {
                wheel.AppearanceDirectory=null;
                return;
            }
            AssignmentInspection.CheckDocument(wheel,custom,selection.Document);
            var assignment=AssignmentInspection.Capture(wheel,custom);
            var output=NewFolder("steering-wheel-appearance");
            if(custom)await selection.ExportAsync(assignment,output,cancel.Token);
            else await selection.ExportPhysicalAsync(assignment,output,cancel.Token,Report);
            wheel.AppearanceDirectory=output;
        }

        private static void StorePackagedSteeringAppearance(ComponentDefinition wheel,ComponentDefinition capture)
        {
            wheel.SteeringAppearance=capture.SteeringAppearance;
            wheel.AppearanceDirectory=capture.AppearanceDirectory;
            wheel.AppearancePackageState="current";
            wheel.AppearancePackageError=null;
        }
    }
}
