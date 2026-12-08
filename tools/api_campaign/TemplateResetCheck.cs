using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Windows.Forms;
using SolidWorks.Interop.sldworks;

public static class TemplateResetCheck
{
    public static void Run(ISldWorks app,string root,string configuration)
    {
        var path=Path.Combine(root,"reset-button-project.json");
        File.Copy(Path.Combine(root,"native-project.json"),path);
        var document=File.ReadAllText(Path.Combine(root,"document.txt")).Trim();
        int error=0, warning=0;
        var model=(ModelDoc2)app.OpenDoc6(document,2,3,configuration,ref error,ref warning);
        if(model==null || error!=0) throw new Exception("Could not open reset fixture.");
        try
        {
            using(var form=AssignmentFixture.OpenGroup(app,model,root,path,"ca3952f3dead4c1a80d9277f1efc4259","Appearance"))
            {
                const BindingFlags flags=BindingFlags.Instance|BindingFlags.NonPublic;
                form.GetType().GetMethod("ShowStage",flags).Invoke(form,new object[]{"Project"});
                Application.DoEvents();
                var button=(Button)form.Controls.Find("ResetPhysicsTemplate",true).Single();
                var log=form.Controls.Find("ComponentLog",true).Single();
                var busy=form.GetType().GetField("cancel",flags);
                if(!button.CanSelect || !button.Visible) throw new Exception("Template reset control unavailable.");
                button.PerformClick();
                while(busy.GetValue(form)!=null) {Application.DoEvents();Thread.Sleep(15);}
                var receipt=log.Text.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries)
                    .SingleOrDefault(s=>s.StartsWith("{") && s.Contains("project.resetImportedTemplate"));
                if(receipt==null) throw new Exception("Missing reset receipt: "+form.Controls.Find("ComponentStatus",true).Single().Text);
                File.WriteAllText(Path.Combine(root,"reset-button-receipt.json"),receipt);
                File.WriteAllText(Path.Combine(root,"reset-native-runtime.txt"),app.RevisionNumber());
            }
        }
        finally {app.CloseDoc(model.GetTitle());}
    }
}
