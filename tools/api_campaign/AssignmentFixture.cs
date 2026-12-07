using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Collections;
using System.Collections.Generic;
using System.Security.Cryptography;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

internal static class AssignmentFixture
{
    private static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    private const BindingFlags Members=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Public;
    internal static string Hash(string path)
    {
        using(var sha=SHA256.Create()) using(var file=File.OpenRead(path))
            return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","").ToLowerInvariant();
    }

    internal static Dictionary<string,object> Group(string project,string id)
    {
        var data=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(project));
        return ((IList)data["Components"]).Cast<Dictionary<string,object>>().Single(g=>(string)g["Id"]==id);
    }

    internal static void Pick(ModelDoc2 doc,string reference)
    {
        doc.ClearSelection2(true);
        if(reference==null) return;
        int status;
        var body=(Body2)doc.Extension.GetObjectByPersistReference3(Convert.FromBase64String(reference),out status);
        if(status!=0 || body==null || !body.Select2(false,((SelectionMgr)doc.SelectionManager).CreateSelectData()))
            throw new Exception("Could not select the fixture body.");
    }

    internal static Form OpenGroup(ISldWorks app,ModelDoc2 doc,string root,string project,string target,string tab)
    {
        var assembly=typeof(PhysicalAssignmentEdit).Assembly;
        var vehicle=assembly.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{project});
        var prefs=Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{Path.Combine(root,"settings.xml")});
        prefs.GetType().GetMethod("SelectProject").Invoke(prefs,new[]{vehicle});
        prefs.GetType().GetMethod("Save").Invoke(prefs,null);
        var type=assembly.GetType("BeamNG.Cad.UI.ComponentWorkflow");
        var form=(Form)Activator.CreateInstance(type,Members,null,new object[]{app,doc,prefs,true},null);
        form.Show();type.GetMethod("ShowStage",Members).Invoke(form,new object[]{"Components"});
        var list=(ListBox)type.GetField("components",Members).GetValue(form);
        list.SelectedItem=list.Items.Cast<object>().Single(c=>(string)c.GetType().GetField("Id").GetValue(c)==target);
        var details=(TabControl)form.Controls.Find("ComponentDetails",true).Single();
        details.SelectedTab=details.TabPages.Cast<TabPage>().Single(p=>p.Text==tab);
        Application.DoEvents();
        return form;
    }
}
