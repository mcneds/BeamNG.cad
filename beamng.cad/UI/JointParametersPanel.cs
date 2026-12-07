using System;
using System.Collections.Generic;
using System.Globalization;
using System.Linq;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

namespace BeamNG.Cad.UI
{
    internal sealed class JointParametersPanel : HandbookForm
    {
        private readonly DataGridView grid=new DataGridView {Dock=DockStyle.Fill,AllowUserToAddRows=true,AutoSizeColumnsMode=DataGridViewAutoSizeColumnsMode.Fill};
        private readonly Dictionary<string,double> rackSettings;
        public Dictionary<string,double> Values {get;private set;}
        public JointParametersPanel(Dictionary<string,double> values)
        {
            Text="Physical template parameters (SI units)";Width=700;Height=520;
            grid.Columns.Add("Key","Parameter");grid.Columns.Add("Value","Value (SI units)");
            rackSettings=values.Where(v=>IsRackSetting(v.Key)).ToDictionary(v=>v.Key,v=>v.Value);
            foreach(var pair in values.Where(v=>!IsRackSetting(v.Key)).OrderBy(v=>v.Key))grid.Rows.Add(pair.Key,pair.Value.ToString("R",CultureInfo.InvariantCulture));
            var help=new Label {Dock=DockStyle.Top,Height=110,Padding=new Padding(8),Text="Edit rack travel and speed in Joints > Suspension Setup. Shaft-section plunge uses shaft.<component ID>.plunge_m (default 0). Other parameters retain their documented defaults. Changes require a fresh generated package and verification."};
            var save=new Button {Text="Save parameters",Dock=DockStyle.Bottom,Height=32};save.Click+=(s,e)=>Save();
            Controls.Add(grid);Controls.Add(help);Controls.Add(save);
        }
        private static bool IsRackSetting(string key)=>key==RackMotionSettings.HalfTravelParameter||key==RackMotionSettings.SpeedParameter;
        private void Save()
        {
            grid.EndEdit();var result=new Dictionary<string,double>(rackSettings);
            foreach(DataGridViewRow row in grid.Rows)
            {
                if(row.IsNewRow)continue;var key=Convert.ToString(row.Cells[0].Value).Trim();var text=Convert.ToString(row.Cells[1].Value).Trim();
                if(key.Length==0&&text.Length==0)continue;
                if(IsRackSetting(key)){MessageBox.Show(this,"Edit rack half travel and speed in Joints > Suspension Setup.");return;}
                if(key.Length==0||result.ContainsKey(key)||!double.TryParse(text,NumberStyles.Float,CultureInfo.InvariantCulture,out var value)||double.IsNaN(value)||double.IsInfinity(value))
                {MessageBox.Show(this,"Each parameter needs a unique name and a finite number using a decimal point.");return;}
                result.Add(key,value);
            }
            Values=result;DialogResult=DialogResult.OK;
        }
    }
}
