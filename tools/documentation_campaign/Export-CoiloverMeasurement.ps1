param([Parameter(Mandatory=$true)][string]$AssemblyPath,[Parameter(Mandatory=$true)][string]$Destination)
$ErrorActionPreference='Stop'
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
Add-Type -ReferencedAssemblies System.Core,System.Windows.Forms,System.Drawing -TypeDefinition @'
using System;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Windows.Forms;

public static class MeasurementExample {
    static void Save(Control c, string path) {
        using (var bitmap = new Bitmap(c.Width,c.Height)) {
            c.DrawToBitmap(bitmap,new Rectangle(Point.Empty,bitmap.Size));
            bitmap.Save(path,System.Drawing.Imaging.ImageFormat.Png);
        }
    }
    public static void Capture(string assemblyPath,string destination) {
        var assembly=Assembly.LoadFrom(assemblyPath);
        var flags=BindingFlags.NonPublic|BindingFlags.Instance;
        using(var form=new Form {ShowInTaskbar=false, StartPosition=FormStartPosition.Manual, Location=new Point(-1600,10), ClientSize=new Size(400,480)})
        using(var guide=(Control)Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.CoiloverReferenceGuide"),true))
        using(var editor=(Control)Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.CoiloverProcedurePanel"),true)) {
            guide.Dock=DockStyle.Fill;
            form.Controls.Add(guide);
            guide.GetType().GetMethod("ShowReference",flags).Invoke(guide,new object[]{"main_original","Original main spring body",true,true,false});
            form.Show(); Application.DoEvents();
            Save(guide, Path.Combine(destination,"callout.png"));
            var mean=(NumericUpDown)editor.Controls.Find("MainMeanDiameter",true).Single();
            var wire=(NumericUpDown)editor.Controls.Find("MainWireDiameter",true).Single();
            var turns=(NumericUpDown)editor.Controls.Find("MainTurns",true).Single();
            var winding=(ComboBox)editor.Controls.Find("MainWinding",true).Single();
            mean.Value=64.75m; wire.Value=6m; turns.Value=8.5m; winding.SelectedIndex=1;
            var helix=assembly.GetType("BeamNG.Cad.Preparation.CoiloverHelixSpec");
            var spec=Activator.CreateInstance(helix,true);
            helix.GetField("MeanDiameterM").SetValue(spec,.068);
            helix.GetField("WireDiameterM").SetValue(spec,.0055);
            helix.GetField("Turns").SetValue(spec,7.375);
            helix.GetField("Winding").SetValue(spec,"right");
            var measurement=Activator.CreateInstance(assembly.GetType("BeamNG.Cad.Preparation.CoiloverMeasuredGeometry"),flags,null,new object[]{spec,false,false},null);
            var captured=false;
            using(var timer=new Timer {Interval=100}) {
                timer.Tick+=(sender,args)=>{
                    var review=Application.OpenForms["ReviewCoiloverMeasurement"];
                    if(review==null)return;
                    timer.Stop();
                    var table=review.Controls.OfType<TableLayoutPanel>().Single();
                    var rows=Enumerable.Range(1,4).Select(row=>String.Join(" | ",Enumerable.Range(0,3).Select(col=>table.GetControlFromPosition(col,row).Text)));
                    File.WriteAllLines(Path.Combine(destination,"comparison.txt"),rows);
                    Save(review,Path.Combine(destination,"comparison.png"));
                    captured=true;
                    ((Button)review.Controls.Find("UseMeasuredSpringGeometry",true).Single()).PerformClick();
                };
                timer.Start();
                var feedback=(string)editor.GetType().GetMethod("ReviewMeasurement",flags).Invoke(editor,new object[]{form,"main_original",measurement});
                if(!captured || mean.Value!=68m || wire.Value!=5.5m || turns.Value!=7.375m || winding.SelectedIndex!=0)throw new Exception("Displayed measurement did not reach the main spring fields.");
                File.WriteAllText(Path.Combine(destination,"applied.txt"),feedback);
            }
        }
    }
}
'@
$assemblyFile=(Resolve-Path -LiteralPath $AssemblyPath).Path
$folder=[IO.Directory]::CreateDirectory($Destination).FullName
# Reserve the directory before checking for prior output so concurrent exports
# cannot both start. A failed export leaves any partial evidence intact.
$lockPath=Join-Path $folder '.capture.lock'
$lock=[IO.File]::Open($lockPath,[IO.FileMode]::CreateNew,[IO.FileAccess]::Write,[IO.FileShare]::None)
try {
    if (Get-ChildItem -LiteralPath $folder -Force | Where-Object Name -ne '.capture.lock') {
        throw 'Use an empty coilover capture directory.'
    }
    [MeasurementExample]::Capture($assemblyFile,$folder)
} finally {
    $lock.Dispose()
    [IO.File]::Delete($lockPath)
}
