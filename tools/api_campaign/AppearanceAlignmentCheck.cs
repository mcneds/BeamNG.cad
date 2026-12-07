using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Windows.Forms;
using SolidWorks.Interop.sldworks;

public static class AppearanceAlignmentCheck
{
    private static IEnumerable<Control> Children(Control parent)
    {
        foreach(Control child in parent.Controls) {
            yield return child;
            foreach(var nested in Children(child)) yield return nested;
        }
    }

    public static void Run(ISldWorks app,string root,string configuration)
    {
        Action<string> trace=phase=>File.AppendAllText(Path.Combine(root,"alignment-dialog.log"),
            DateTime.UtcNow.ToString("o")+" "+phase+System.Environment.NewLine);
        trace("opening project copy");
        var path=Path.Combine(root,"alignment-button.json");
        File.Copy(Path.Combine(root,"native-project.json"),path);
        var document=File.ReadAllText(Path.Combine(root,"document.txt")).Trim();
        var cadPin=AssignmentFixture.Hash(document);
        int error=0, warning=0;
        trace("opening the fixture assembly");
        var model=(ModelDoc2)app.OpenDoc6(document,2,3,configuration,ref error,ref warning);
        if(model==null || error!=0) throw new Exception("Could not open the fixture assembly.");
        try {
            trace("opening the hood Appearance tab");
            using(var form=AssignmentFixture.OpenGroup(app,model,root,path,"6267b7cfea8d45a4b628e3fb1365b9f0","Appearance")) {
                trace("Appearance tab ready");
                var open=Children(form).OfType<Button>().Single(b=>b.Text=="Align appearance");
                var log=form.Controls.Find("ComponentLog",true).Single();
                var poses=new[]{new decimal[]{120,-35,7,30,-45,70},new decimal[6]};
                for(int step=0;step<4;step++) {
                    var before=AssignmentFixture.Hash(path);
                    var current=step;
                    var start=log.Text.Length;
                    string concurrentPin=null;
                    Exception dialogFailure=null;
                    using(var timer=new System.Windows.Forms.Timer {Interval=25}) {
                        timer.Tick+=(sender,e)=>{
                            var dialog=Application.OpenForms.Cast<Form>().FirstOrDefault(f=>f.Text=="Appearance alignment in BeamNG coordinates");
                            if(dialog==null) return;
                            timer.Stop();
                            try {
                                trace("dialog opened for case "+current);
                                if(current==2) { dialog.DialogResult=DialogResult.Cancel; return; }
                                if(current==3) { File.AppendAllText(path," "); concurrentPin=AssignmentFixture.Hash(path); }
                                var values=poses[current==0?0:1];
                                for(int i=0;i<6;i++) {
                                    var name=(i<3?"AppearanceOffset":"AppearanceRotation")+"XYZ"[i%3];
                                    ((NumericUpDown)dialog.Controls.Find(name,true).Single()).Value=values[i];
                                }
                                ((Button)dialog.AcceptButton).PerformClick();
                            } catch(Exception failure) { dialogFailure=failure;dialog.DialogResult=DialogResult.Cancel; }
                        };
                        if(!open.CanSelect) throw new Exception("Alignment button unavailable.");
                        trace("clicking Align appearance for case "+current);
                        timer.Start();open.PerformClick();Application.DoEvents();
                        trace("dialog returned for case "+current);
                    }
                    if(dialogFailure!=null) throw dialogFailure;
                    var added=log.Text.Substring(start);
                    if(step>=2) {
                        if(step==2 && before!=AssignmentFixture.Hash(path)) throw new Exception("Dialog cancellation wrote the project.");
                        if(step==3 && (concurrentPin!=AssignmentFixture.Hash(path) || !added.Contains("stale_project:")))
                            throw new Exception("Dialog overwrote a concurrent edit or lost its blocker.");
                        continue;
                    }
                    var receipt=added.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries).SingleOrDefault(l=>l.StartsWith("{"));
                    if(receipt==null) throw new Exception("No alignment receipt: "+added);
                    File.WriteAllText(Path.Combine(root,"button-"+step+"-receipt.json"),receipt);
                    File.Copy(path,Path.Combine(root,"button-"+step+"-project.json"));
                    trace("saved receipt and project for case "+current);
                }
            }
            if(cadPin!=AssignmentFixture.Hash(document)) throw new Exception("Alignment edited the source assembly.");
            File.WriteAllText(Path.Combine(root,"alignment-button.txt"),app.RevisionNumber()+";cancelled;stale_project");
        } finally {app.CloseDoc(model.GetTitle());}
    }
}
