using System;
using System.Collections;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

public static class AppearancePackageCheck
{
    private const string Hood="6267b7cfea8d45a4b628e3fb1365b9f0";
    private static readonly JavaScriptSerializer Json=new JavaScriptSerializer {MaxJsonLength=int.MaxValue};

    private sealed class Callback : IProgress<string>
    {
        private readonly Action<string> action;
        internal Callback(Action<string> action) {this.action=action;}
        public void Report(string message) {action(message);}
    }

    private static T Finish<T>(Task<T> task)
    {
        while(!task.IsCompleted) {Application.DoEvents();Thread.Sleep(15);}
        return task.GetAwaiter().GetResult();
    }

    private static IEnumerable<Control> Children(Control parent)
    {
        foreach(Control child in parent.Controls) {
            yield return child;
            foreach(var nested in Children(child)) yield return nested;
        }
    }

    private static void Reject(string code,Action action,List<string> seen)
    {
        try {action();}
        catch(Exception e) {
            if(e.Message.StartsWith(code+":") || (code=="cancelled" && e is OperationCanceledException)) {seen.Add(code);return;}
            throw;
        }
        throw new Exception("Invalid appearance request accepted: "+code);
    }

    public static void Run(ISldWorks app,string root,string config)
    {
        var seed=Path.Combine(root,"native-project.json");
        var doc=File.ReadAllText(Path.Combine(root,"document.txt")).Trim();
        var input=AssignmentFixture.Hash(seed);
        var source=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(seed));
        var baseline=(string)source["LastBuildReceipt"];
        var baselinePin=AssignmentFixture.Hash(baseline);
        var docPin=AssignmentFixture.Hash(doc);
        var settings=Path.Combine(root,"settings.xml");
        int error=0, warning=0;
        var model=(ModelDoc2)app.OpenDoc6(doc,2,3,config,ref error,ref warning);
        if(model==null || error!=0) throw new Exception("Could not open appearance fixture.");
        try {
            foreach(var client in new[]{"api","button","build-button"}) {
                var path=Path.Combine(root,client+"-project.json");
                File.Copy(seed,path);
                string wire;
                if(client=="api") {
                    wire=Json.Serialize(Finish(AppearancePackaging.PackageAsync(app,path,input,baselinePin,doc,config,
                        CancellationToken.None,settings)));
                } else using(var form=AssignmentFixture.OpenGroup(app,model,root,path,Hood,"Appearance")) {
                    if(client=="build-button") {
                        form.GetType().GetMethod("ShowStage",BindingFlags.Instance|BindingFlags.NonPublic)
                            .Invoke(form,new object[]{"Build"});
                        Application.DoEvents();
                    }
                    var button=Children(form).OfType<Button>().Single(b=>b.Text=="Package saved appearances" && b.Visible);
                    var log=form.Controls.Find("ComponentLog",true).Single();
                    var busy=form.GetType().GetField("cancel",BindingFlags.Instance|BindingFlags.NonPublic);
                    if(!button.CanSelect) throw new Exception("Package button unavailable.");
                    int start=log.Text.Length;
                    button.PerformClick();
                    while(busy.GetValue(form)!=null) {Application.DoEvents();Thread.Sleep(15);}
                    var added=log.Text.Substring(start);
                    wire=added.Split(new[]{System.Environment.NewLine},StringSplitOptions.RemoveEmptyEntries)
                        .SingleOrDefault(l=>l.StartsWith("{") && l.Contains("component.packageAppearances"));
                    if(wire==null) throw new Exception("Missing button receipt: "+added);
                }
                File.WriteAllText(Path.Combine(root,client+"-package-receipt.json"),wire);
            }
            var export=Path.Combine(root,"exports");
            var roots=Directory.GetDirectories(export).OrderBy(s=>s).ToArray();
            var guards=new List<string>();
            var current=Path.Combine(root,"guard-project.json");
            File.Copy(seed,current);
            Func<string,CancellationToken,IProgress<string>,AppearancePackageReceipt> submit=(pin,token,progress)=>
                Finish(AppearancePackaging.PackageAsync(app,current,input,pin,doc,config,token,settings,progress));
            Reject("stale_baseline",()=>submit(new string('0',64),CancellationToken.None,null),guards);
            using(var cancel=new CancellationTokenSource())
                Reject("cancelled",()=>submit(baselinePin,cancel.Token,new Callback(s=>cancel.Cancel())),guards);
            if(AssignmentFixture.Hash(current)!=input)throw new Exception("Rejected request modified project.");
            string edited=null;
            Reject("stale_project",()=>submit(baselinePin,CancellationToken.None,new Callback(s=>{
                if(edited==null) {File.AppendAllText(current," ");edited=AssignmentFixture.Hash(current);}
            })),guards);
            if(AssignmentFixture.Hash(current)!=edited)throw new Exception("Concurrent edit was overwritten.");
            var foreign=Path.Combine(root,"foreign-project.json");
            var other=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(seed));
            ((Dictionary<string,object>)other["Identity"])["id"]=Guid.NewGuid().ToString("N");
            File.WriteAllText(foreign,Json.Serialize(other));
            var foreignPin=AssignmentFixture.Hash(foreign);
            Reject("baseline_mismatch",()=>Finish(AppearancePackaging.PackageAsync(app,foreign,foreignPin,baselinePin,
                doc,config,CancellationToken.None,settings)),guards);
            if(AssignmentFixture.Hash(foreign)!=foreignPin)throw new Exception("Wrong-owner request changed the saved project.");
            var invalid=Path.Combine(root,"invalid-transform.json");
            var target=((IList)source["Components"]).Cast<Dictionary<string,object>>().Single(c=>(string)c["Id"]==Hood);
            var validTransform=target["AppearanceTransform"];
            target["AppearanceTransform"]=new double[16];
            File.WriteAllText(invalid,Json.Serialize(source));
            try {
                Finish(AppearancePackaging.PackageAsync(app,invalid,AssignmentFixture.Hash(invalid),baselinePin,doc,config,
                    CancellationToken.None,settings));
                throw new Exception("Worker accepted a singular render transform.");
            } catch(InvalidOperationException failure) {
                if(failure.Message.IndexOf("Invalid render alignment",StringComparison.OrdinalIgnoreCase)<0) throw;
            }
            var failed=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(invalid));
            var saved=((IList)failed["Components"]).Cast<Dictionary<string,object>>().Single(c=>(string)c["Id"]==Hood);
            if((string)failed["LastBuildReceipt"]!=baseline || (string)saved["AppearancePackageState"]!="failed" ||
                Json.Serialize(saved["AppearanceSelections"])!=Json.Serialize(target["AppearanceSelections"]) ||
                !((string)saved["AppearancePackageError"]).Contains("Invalid render alignment"))
                throw new Exception("Failed packaging changed the baseline or lost the retryable selection.");
            guards.Add("invalid_transform");
            if(!roots.SequenceEqual(Directory.GetDirectories(export).OrderBy(s=>s))) throw new Exception("Rejected request leaked output.");
            int rootsAfter=Directory.GetDirectories(export).Length;
            saved["AppearanceTransform"]=validTransform;
            var recovered=Path.Combine(root,"recovery-project.json");
            File.WriteAllText(recovered,Json.Serialize(failed));
            var recoveryPin=AssignmentFixture.Hash(recovered);
            var retry=Finish(AppearancePackaging.PackageAsync(app,recovered,recoveryPin,baselinePin,
                doc,config,CancellationToken.None,settings));
            File.WriteAllText(Path.Combine(root,"recovery-package-receipt.json"),Json.Serialize(retry));
            if(docPin!=AssignmentFixture.Hash(doc) || input!=AssignmentFixture.Hash(seed) || baselinePin!=AssignmentFixture.Hash(baseline))
                throw new Exception("Source fixture changed.");
            File.WriteAllText(Path.Combine(root,"package-appearance-guards.json"),Json.Serialize(new Dictionary<string,object>{
                {"blockers",guards},{"runtime",app.RevisionNumber()},{"rootsBefore",roots.Length},{"rootsAfter",rootsAfter},{"recoveryPin",recoveryPin}
            }));
        } finally {app.CloseDoc(model.GetTitle());}
    }
}
