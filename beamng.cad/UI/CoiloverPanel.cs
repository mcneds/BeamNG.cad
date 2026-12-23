using System;
using System.Linq;
using System.Drawing;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class CoiloverPanel : FlowLayoutPanel
    {
        private readonly Label selectedAssembly=new Label {Name="SpringSetupAssembly",AutoSize=true};
        private const string SetupButtonText="Set up coilover parts and springs";
        private readonly Button movingPieces=new Button {Name="OpenCoiloverMovingMembers",Text=SetupButtonText,AutoSize=true};
        private readonly FlowLayoutPanel springControls=new FlowLayoutPanel {AutoSize=true,FlowDirection=FlowDirection.TopDown,WrapContents=false};
        private readonly ComboBox springMode=new ComboBox {Name="CoiloverSpringMode",DropDownStyle=ComboBoxStyle.DropDownList,Width=360};
        private readonly NumericUpDown mainRate=Number("MainSpringRate",30),tenderRate=Number("TenderSpringRate",15),crossover=Number("CrossoverCompression",10);
        private bool loading;
        public event Action SplitRequested;
        public event Action SpringChanged;
        public CoiloverSpring SpringSettings=>new CoiloverSpring {Mode=springMode.SelectedIndex==1?"dual_rate":"auto",MainRateNPerM=(double)mainRate.Value*1000,TenderRateNPerM=(double)tenderRate.Value*1000,CrossoverCompressionM=(double)crossover.Value/1000};
        public CoiloverPanel()
        {
            Name="CoiloverAssignments";AutoSize=true;FlowDirection=FlowDirection.TopDown;WrapContents=false;Dock=DockStyle.Top;Padding=new Padding(8);
            Controls.Add(selectedAssembly);
            Controls.Add(movingPieces);
            movingPieces.Click+=(s,e)=>SplitRequested?.Invoke();
            Controls.Add(springControls);
            springControls.Controls.Add(Heading("Spring physics"));
            springControls.Controls.Add(Help("Apply spring settings, then regenerate physics to use them in the vehicle."));
            springMode.Items.AddRange(new object[]{"Automatic single-rate spring","Two-stage springs with crossover"});springMode.SelectedIndex=0;springControls.Controls.Add(springMode);
            Field("Main spring rate (N/mm)",mainRate);Field("Tender spring rate (N/mm)",tenderRate);Field("Crossover bump from CAD ride position (mm)",crossover);
            springControls.Controls.Add(Help("Enter your hardware values. The starting values are examples. Use "+SetupButtonText+" to configure generated spring geometry."));
            foreach(var number in new[]{mainRate,tenderRate,crossover})number.ValueChanged+=(s,e)=>{if(!loading)SpringChanged?.Invoke();};
            springMode.SelectedIndexChanged+=(s,e)=>{mainRate.Enabled=tenderRate.Enabled=crossover.Enabled=springMode.SelectedIndex==1;if(!loading)SpringChanged?.Invoke();};
        }
        private static NumericUpDown Number(string name,decimal value)=>new NumericUpDown {Name=name,Minimum=.001m,Maximum=100000,DecimalPlaces=3,Value=value,Width=100};
        private static Label Help(string text)=>new Label {Text=text,AutoSize=true,MaximumSize=new Size(480,0)};
        private static Label Heading(string text)=>new Label {Text=text,AutoSize=true,Font=SystemFonts.CaptionFont,Margin=new Padding(3,8,3,3)};
        private void Field(string text,Control value){springControls.Controls.Add(Help(text));springControls.Controls.Add(value);}
        internal void FitWidth(int availableWidth)
        {
            var width=Math.Max(160,availableWidth-Padding.Horizontal-Margin.Horizontal-8);
            springControls.MaximumSize=new Size(width,0);
            foreach(var label in Controls.OfType<Label>().Concat(springControls.Controls.OfType<Label>()))
                label.MaximumSize=new Size(width-6,0);
            springMode.Width=Math.Min(360,width-6);
        }
        public void SetComponent(ComponentDefinition c)
        {
            loading=true;
            try
            {
                var supported=CoiloverAppearance.Supported(c);
                movingPieces.Enabled=springControls.Enabled=supported;
                selectedAssembly.Text=supported?c.Name:"Select a spring and damper group above.";
                var settings=c?.CoiloverSpring??new CoiloverSpring();springMode.SelectedIndex=settings.Mode=="dual_rate"?1:0;
                mainRate.Value=Math.Max(mainRate.Minimum,Math.Min(mainRate.Maximum,(decimal)(settings.MainRateNPerM/1000)));
                tenderRate.Value=Math.Max(tenderRate.Minimum,Math.Min(tenderRate.Maximum,(decimal)(settings.TenderRateNPerM/1000)));
                crossover.Value=Math.Max(crossover.Minimum,Math.Min(crossover.Maximum,(decimal)(settings.CrossoverCompressionM*1000)));
                mainRate.Enabled=tenderRate.Enabled=crossover.Enabled=springMode.SelectedIndex==1;
            }
            finally{loading=false;}
        }
    }
}
