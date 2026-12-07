using System;
using System.Linq;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed partial class ComponentWorkflow
    {
        private readonly CoiloverPanel coiloverPanel=new CoiloverPanel();
        private readonly Button openSuspensionSetup=new Button {Name="OpenSpringSetup",Text="Open Suspension Setup",AutoSize=true};
        private readonly ComboBox suspensionSelector=new ComboBox {Name="SuspensionSetupGroup",AccessibleName="Suspension group",FormattingEnabled=true,DropDownStyle=ComboBoxStyle.DropDownList,Dock=DockStyle.Top};
        private readonly Label suspensionHint=new Label {Name="SuspensionSetupStatus",AutoSize=true,Dock=DockStyle.Top};
        private readonly Button applySpring=new Button {Name="ApplySpringSettings",Text="Apply spring settings",AutoSize=true};
        private readonly Button applyAllSprings=new Button {Name="ApplyAllSpringSettings",Text="Apply to all springs",AutoSize=true};
        private readonly Button discardSpring=new Button {Name="DiscardSpringSettings",Text="Discard",AutoSize=true};
        private readonly Label springDraftStatus=new Label {Name="SpringDraftStatus",AutoSize=true};
        private readonly Button updateGeneratedSprings=new Button {Name="UpdateGeneratedSprings",Text="Update generated springs in SolidWorks",AutoSize=true};
        private readonly Button restoreOriginalSprings=new Button {Name="RestoreOriginalSprings",Text="Restore original springs",AutoSize=true};
        private Control springSetupContent,rackSetupContent;
        private ComponentDefinition suspensionOwner;
        private bool updatingSuspensionSelector;
        private (string Mode,double Main,double Tender,double Crossover) springDraftBaseline;
        internal event Action<string> SuspensionSetupRequested;

        private static bool IsSuspensionSetupOwner(ComponentDefinition c)=>CoiloverAppearance.Supported(c)||c?.MvpRole=="steering_rack";
        private bool HasSpringDraft=>CoiloverAppearance.Supported(suspensionOwner)&&SpringDraftKey()!=springDraftBaseline;
        internal bool ShowingSuspensionSetup=>jointsPanel.ShowingSuspensionSetup&&jointsPanel.Parent is TabPage page&&
            page.Parent is TabControl tabs&&tabs.SelectedTab==page;
        internal string SelectedSuspensionSetupOwnerId=>ShowingSuspensionSetup?suspensionOwner?.Id:null;

        private TabPage CreateSuspensionSetup()
        {
            var page=new TabPage("Suspension Setup") {Name="SuspensionSetup",AutoScroll=true};
            var stack=Sections();page.Controls.Add(stack);
            stack.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            stack.Controls.Add(suspensionSelector,0,stack.RowCount++);
            stack.RowStyles.Add(new RowStyle(SizeType.AutoSize));
            stack.Controls.Add(suspensionHint,0,stack.RowCount++);

            var springLayout=Sections();springLayout.Padding=Padding.Empty;
            springLayout.Controls.Add(coiloverPanel,0,springLayout.RowCount++);
            var springActions=Flow();springActions.Controls.AddRange(new Control[]{applySpring,applyAllSprings,discardSpring,springDraftStatus});
            springLayout.Controls.Add(springActions,0,springLayout.RowCount++);
            var nativeSpringActions=Flow();nativeSpringActions.Controls.AddRange(new Control[]{updateGeneratedSprings,restoreOriginalSprings});
            springLayout.Controls.Add(nativeSpringActions,0,springLayout.RowCount++);
            springSetupContent=springLayout;
            rackSetupContent=CreateRackSetup();
            stack.Controls.Add(springSetupContent,0,stack.RowCount++);
            stack.Controls.Add(rackSetupContent,0,stack.RowCount++);
            CreateSteeringWheelSetup(stack);
            AddLimitStrapControls(stack);

            page.ClientSizeChanged+=(s,e)=>{
                var width=page.ClientSize.Width-SystemInformation.VerticalScrollBarWidth-stack.Padding.Horizontal;
                coiloverPanel.FitWidth(width);
                if(rackSetupContent is RackSetupPanel rack)rack.FitWidth(width);
                suspensionHint.MaximumSize=springDraftStatus.MaximumSize=new System.Drawing.Size(Math.Max(100,width),0);
            };
            suspensionSelector.Format+=(s,e)=>{
                if(e.ListItem is ComponentDefinition component)e.Value=component.Name;
            };
            suspensionSelector.SelectedIndexChanged+=(s,e)=>{
                if(updatingSuspensionSelector)return;
                var requested=(ComponentDefinition)suspensionSelector.SelectedItem;
                if(!ResolveSuspensionDraft())requested=suspensionOwner;
                RefreshSuspensionSetup(requested?.Id);
            };
            coiloverPanel.SpringChanged+=UpdateSpringDraftState;
            applySpring.Click+=(s,e)=>SaveSpringDraft();
            applyAllSprings.Click+=(s,e)=>ApplySpringSettingsToAll();
            discardSpring.Click+=(s,e)=>LoadSpringDraft();
            updateGeneratedSprings.Click+=(s,e)=>Run(()=>UpdateGeneratedSprings(RequiredSpringOwner(),false));
            restoreOriginalSprings.Click+=(s,e)=>Run(()=>UpdateGeneratedSprings(RequiredSpringOwner(),true));
            coiloverPanel.SplitRequested+=()=>Run(()=>EditMovingMembers(RequiredSpringOwner()));
            return page;
        }

        internal void SelectSuspensionSetup(string componentId)
        {
            if(!ResolveSuspensionDraft())return;
            RefreshSuspensionSetup(componentId);
            jointsPanel.ShowSuspensionSetup();
        }

        private void OpenSelectedSuspensionSetup()
        {
            if(!ResolveDraft())return;
            var componentId=Selected?.Id;
            if(SuspensionSetupRequested!=null)
            {
                SuspensionSetupRequested(componentId);
                return;
            }
            ShowStage("Joints");
            SelectSuspensionSetup(componentId);
        }

        private void RefreshSuspensionSetup(string requestedId=null)
        {
            var owners=project.Components.Where(IsSuspensionSetupOwner).ToArray();
            var next=owners.FirstOrDefault(c=>c.Id==(requestedId??suspensionOwner?.Id))??owners.FirstOrDefault();
            var keepSpringDraft=next?.Id==suspensionOwner?.Id&&HasSpringDraft;
            if(suspensionOwner?.MvpRole=="steering_rack"&&next?.MvpRole!="steering_rack")ResetRackSketchTools();
            suspensionOwner=next;
            updatingSuspensionSelector=true;
            try
            {
                suspensionSelector.Items.Clear();
                suspensionSelector.Items.AddRange(owners);
                suspensionSelector.SelectedItem=next;
                suspensionSelector.Enabled=owners.Length>0;
            }
            finally{updatingSuspensionSelector=false;}

            var spring=CoiloverAppearance.Supported(next);
            var springAssigned=spring&&TryAttachmentConfiguration(out var configuration)&&next.Configuration==configuration&&
                next.Representation!="visual_only"&&ComponentAssignments.State(project,next,false)=="saved";
            suspensionHint.Text=next==null?"Assign spring and damper or steering rack groups in Components.":
                !spring?"":springAssigned?"Spring assembly CAD saved for this configuration.":
                "Save the full spring and damper CAD group in Components for the active configuration.";
            suspensionHint.Visible=suspensionHint.Text.Length>0;
            springSetupContent.Visible=spring;
            rackSetupContent.Visible=next?.MvpRole=="steering_rack";
            var springGroups=spring?ActiveSpringGroups():Array.Empty<ComponentDefinition>();
            applyAllSprings.Enabled=springGroups.Length>1&&springGroups.Contains(next);
            updateGeneratedSprings.Visible=CoiloverAppearance.IsProcedural(next);
            updateGeneratedSprings.Enabled=springAssigned;
            restoreOriginalSprings.Visible=next?.AppearanceCoilover?.Procedure?.NativeState!=null;
            if(!keepSpringDraft)LoadSpringDraft();
            RefreshRackSetup();
            RefreshSteeringWheelSetup(next?.MvpRole=="steering_rack");
        }

        private ComponentDefinition[] ActiveSpringGroups()
        {
            var activeRoles=mvpCatalog.ActiveRoles(project);
            return project.Components.Where(c=>CoiloverAppearance.Supported(c)&&activeRoles.Any(r=>r.Id==c.MvpRole)).ToArray();
        }

        private ComponentDefinition RequiredSpringOwner()=>CoiloverAppearance.Supported(suspensionOwner)?suspensionOwner:
            throw new InvalidOperationException("Select a spring and damper group in Suspension Setup.");

        private (string Mode,double Main,double Tender,double Crossover) SpringDraftKey()
        {
            var spring=coiloverPanel.SpringSettings;
            return (spring.Mode,spring.MainRateNPerM,spring.TenderRateNPerM,spring.CrossoverCompressionM);
        }

        private void LoadSpringDraft()
        {
            coiloverPanel.SetComponent(CoiloverAppearance.Supported(suspensionOwner)?suspensionOwner:null);
            springDraftBaseline=SpringDraftKey();
            UpdateSpringDraftState();
        }

        private void UpdateSpringDraftState()
        {
            applySpring.Enabled=discardSpring.Enabled=HasSpringDraft;
            springDraftStatus.Text=HasSpringDraft?"Spring settings pending":"";
        }

        private bool SaveSpringDraft()=>SaveSpringSettings(new[]{RequiredSpringOwner()},"Spring settings saved.");

        private void ApplySpringSettingsToAll()
        {
            var groups=ActiveSpringGroups();
            if(groups.Length<2||!groups.Contains(suspensionOwner))return;
            SaveSpringSettings(groups,"Spring settings applied to "+groups.Length+" groups.");
        }

        private bool SaveSpringSettings(ComponentDefinition[] groups,string success)
        {
            var previous=groups.Select(group=>(Group:group,Settings:group.CoiloverSpring,
                AppearanceState:group.AppearancePackageState,AppearanceError:group.AppearancePackageError)).ToArray();
            try
            {
                foreach(var item in previous)
                {
                    var settings=coiloverPanel.SpringSettings;
                    item.Group.CoiloverSpring=settings;
                    var before=item.Settings??new CoiloverSpring();
                    if(CoiloverAppearance.IsProcedural(item.Group)&&(before.Mode!=settings.Mode||
                        (CoiloverAppearance.IsDual(item.Group)&&item.Group.AppearanceCoilover.Procedure.SeparatorDatumDistanceM==null&&
                            before.CrossoverCompressionM!=settings.CrossoverCompressionM)))
                        CoiloverAppearance.Pending(item.Group);
                }
                PersistProject();
            }
            catch(Exception error)
            {
                foreach(var item in previous)
                {
                    item.Group.CoiloverSpring=item.Settings;
                    item.Group.AppearancePackageState=item.AppearanceState;
                    item.Group.AppearancePackageError=item.AppearanceError;
                }
                springDraftStatus.Text=error.Message;
                return false;
            }
            LoadSpringDraft();springDraftStatus.Text=success;
            ProjectChanged?.Invoke();
            return true;
        }

        private bool ResolveSpringDraft()
        {
            if(!HasSpringDraft)return true;
            var answer=MessageBox.Show(this,"Apply spring settings for '"+suspensionOwner.Name+"' before continuing? No discards the changes.",
                "Pending spring settings",MessageBoxButtons.YesNoCancel,MessageBoxIcon.Question);
            if(answer==DialogResult.Cancel)return false;
            if(answer==DialogResult.Yes)return SaveSpringDraft();
            LoadSpringDraft();return true;
        }

        private bool ResolveSuspensionDraft()=>ResolveSpringDraft()&&ResolveRackDraft();
    }
}
