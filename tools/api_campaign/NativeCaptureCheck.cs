using System.Linq;
using System;
using System.IO;
using SolidWorks.Interop.sldworks;

public static class NativeCaptureCheck {
    public static void CheckExternalRefreshThread(object application, string project, string path, string config, string settings, string component, bool preview)
    {
        try
        {
            if (!String.IsNullOrEmpty(component))
                InvokeComponent(preview,(ISldWorks)application,project,Hash(project),path,config,component,System.Threading.CancellationToken.None,settings,null);
            else Await(BeamNG.Cad.Preparation.TaggedCadApi.RefreshAsync((ISldWorks)application, project, Hash(project),
                path, config, System.Threading.CancellationToken.None, settings));
        }
        catch (InvalidOperationException e) { if (e.Message.StartsWith("wrong_thread:")) return; throw; }
        throw new Exception("An external STA was accepted as the SolidWorks UI thread.");
    }

    private static object InvokeComponent(bool preview, ISldWorks app,string project,string pin,string path,string config,string target,
        System.Threading.CancellationToken token,string settings,IProgress<string> progress)
    {
        if (preview) return Await(BeamNG.Cad.Preparation.ComponentPreviewApi.GenerateAsync(app,project,pin,path,config,target,token,settings,progress));
        return Await(BeamNG.Cad.Preparation.ComponentEstimateApi.EstimateAsync(app,project,pin,path,config,target,token,settings,progress));
    }

    private static void CheckComponent(ISldWorks app, ModelDoc2 model, string project, string path,
        string config, string settings, string target, bool preview, string other)
    {
        const System.Reflection.BindingFlags members = System.Reflection.BindingFlags.Public |
            System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance;
        var run = Path.GetDirectoryName(project);
        var mode = preview ? "preview" : "estimate";
        var api = Path.Combine(run, mode+"-api.json");
        var ui = Path.Combine(run, mode+"-ui.json");
        File.Copy(project, api);
        File.Copy(project, ui);
        var pin = Hash(project);
        var json = new System.Web.Script.Serialization.JavaScriptSerializer();
        var token = System.Threading.CancellationToken.None;
        var raw = json.Serialize(InvokeComponent(preview,app,api,pin,path,config,target,token,settings,null));
        var receipt = json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(raw);
        var receiptPath=(string)receipt["ReceiptPath"];
        if ((string)receipt["InputProjectSha256"] != pin || (string)receipt["ComponentId"] != target ||
            Hash(api) == pin || File.ReadAllText(receiptPath) != raw) throw new Exception("Wrong "+mode+" receipt");
        File.WriteAllText(Path.Combine(run,mode+"-receipt.json"),raw);
        var assembly = typeof(BeamNG.Cad.Preparation.ComponentEstimateApi).Assembly;
        var vehicle = assembly.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null, new object[]{ui});
        var preferences = Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.ExporterSettings"), new object[]{settings});
        preferences.GetType().GetMethod("SelectProject").Invoke(preferences, new[]{vehicle});
        preferences.GetType().GetMethod("Save").Invoke(preferences,null);
        var type = assembly.GetType("BeamNG.Cad.UI.ComponentWorkflow");
        using (var form = (System.Windows.Forms.Form)Activator.CreateInstance(type,members,null,new object[]{app,model,preferences,true},null))
        {
            form.Show();
            type.GetMethod("ShowStage",members).Invoke(form,new object[]{"Components"});
            var list = (System.Windows.Forms.ListBox)type.GetField("components",members).GetValue(form);
            list.SelectedItem = list.Items.Cast<object>().Single(c => (string)c.GetType().GetField("Id").GetValue(c) == target);
            var details = (System.Windows.Forms.TabControl)form.Controls.Find("ComponentDetails",true)[0];
            details.SelectedTab = details.TabPages.Cast<System.Windows.Forms.TabPage>().Single(p => p.Text=="Hull preview");
            System.Windows.Forms.Application.DoEvents();
            var button = FindButton(form,preview ? "Generate / preview" : "Estimate from CAD");
            if (button == null || !button.CanSelect || Hash(ui) != pin) throw new Exception("Unavailable pinned Estimate button");
            button.PerformClick();
            var running = type.GetField("cancel",members);
            var deadline = DateTime.UtcNow.AddMinutes(5);
            while (running.GetValue(form) != null && DateTime.UtcNow < deadline)
            { System.Windows.Forms.Application.DoEvents(); System.Threading.Thread.Sleep(15); }
            var log = ((System.Windows.Forms.Control)type.GetField("log",members).GetValue(form)).Text;
            var shown = preview ? type.GetField("hullPreviewOwner",members).GetValue(form) : null;
            if (preview && (shown == null || (string)shown.GetType().GetField("Id").GetValue(shown) != target))
                throw new Exception("Viewport failed to show the requested component: " + ((System.Windows.Forms.Control)type.GetField("status",members).GetValue(form)).Text);
            if (!log.Contains((string)receipt["Operation"]) || !log.Contains(preview ? "collision_triangles" : "spacing_m") || Hash(ui)==pin)
                throw new Exception("Estimate button: " + ((System.Windows.Forms.Control)type.GetField("status",members).GetValue(form)).Text);
        }
        var exports = Path.GetDirectoryName(Path.GetDirectoryName(receiptPath));
        var baseline = String.Join("|",Directory.GetFileSystemEntries(exports).OrderBy(x=>x));
        var blockers = new System.Collections.Generic.List<string>();
        var cases = new System.Collections.Generic.List<string>{"missing_component","wrong_configuration","stale_project","cancelled"};
        if (preview && !String.IsNullOrEmpty(other)) cases.Add("wrong_document");
        foreach (var test in cases)
        {
            using (var stop = new System.Threading.CancellationTokenSource())
            {
                ModelDoc2 second = null;
                int error=0, warning=0;
                var progress = new CaptureLog(message => {
                    if (!message.Contains(preview ? "Generate component preview:" : "Estimate component:")) return;
                    if (test=="wrong_document" && second==null)
                    {
                        second=(ModelDoc2)app.OpenDoc6(other,2,3,"",ref error,ref warning);
                        if(second==null || error!=0) throw new Exception("Could not switch to the fixture assembly");
                    }
                    if (test=="cancelled") stop.Cancel();
                    if (test=="stale_project") File.AppendAllText(project," ");
                });
                try
                {
                    InvokeComponent(preview,app,project,pin,path,
                        test=="wrong_configuration"?config+"-missing":config,test=="missing_component"?"absent":target,stop.Token,settings,progress);
                    throw new Exception("Expected estimate blocker " + test);
                }
                catch (InvalidOperationException e) { if (!e.Message.StartsWith(test+":")) throw; }
                catch (OperationCanceledException) { if(test!="cancelled") throw; }
                finally { if(second!=null) { app.CloseDoc(second.GetTitle());app.ActivateDoc3(model.GetTitle(),false,0,ref error); } }
                if (test=="stale_project")
                {
                    var original=File.ReadAllBytes(api+".bak");
                    if (!File.ReadAllBytes(project).SequenceEqual(original.Concat(new byte[]{32}))) throw new Exception("Lost concurrent edit");
                    File.WriteAllBytes(project,original);
                }
                if (Hash(project)!=pin || baseline!=String.Join("|",Directory.GetFileSystemEntries(exports).OrderBy(x=>x)))
                    throw new Exception("Estimate blocker published files");
                blockers.Add(test);
            }
        }
        if (preview)
        {
            var damaged=json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(project));
            var anchors=(System.Collections.IList)damaged["Anchors"];
            var point=anchors.Cast<System.Collections.Generic.Dictionary<string,object>>().First(a =>
                a.ContainsKey("References") && ((System.Collections.IList)a["References"]).Count > 0);
            ((System.Collections.IList)point["References"])[0]="invalid-native-reference";
            var broken=Path.Combine(run,"broken-mount.json");
            File.WriteAllText(broken,json.Serialize(damaged));
            var brokenPin=Hash(broken);
            try
            {
                InvokeComponent(true,app,broken,brokenPin,path,config,target,token,settings,null);
                throw new Exception("Expected a stale mounting reference blocker");
            }
            catch (InvalidOperationException e)
            {
                if (!e.Message.StartsWith("stale_mount:") || !e.Message.Contains((string)point["Name"])) throw;
            }
            if (Hash(broken)!=brokenPin || baseline!=String.Join("|",Directory.GetFileSystemEntries(exports).OrderBy(x=>x)))
                throw new Exception("Broken mount published state");
            blockers.Add("stale_mount");
        }
        File.WriteAllText(Path.Combine(run,mode+"-blockers.json"),json.Serialize(blockers));
    }

    public static void CheckTaggedCad(object application, string project, string path, string config, string settings, string other)
    {
        const System.Reflection.BindingFlags members = System.Reflection.BindingFlags.Public |
            System.Reflection.BindingFlags.NonPublic | System.Reflection.BindingFlags.Instance;
        var app = (ISldWorks)application;
        int error = 0, warning = 0;
        var model = (ModelDoc2)app.OpenDoc6(path, 2, 3, config, ref error, ref warning);
        if (model == null || error != 0) throw new Exception("Could not open pinned assembly");
        try
        {
            var run = Path.GetDirectoryName(project);
            var preview = File.Exists(Path.Combine(run,"preview-component.txt"));
            var estimateTarget = Path.Combine(run,preview ? "preview-component.txt" : "estimate-component.txt");
            if (File.Exists(estimateTarget))
            {
                CheckComponent(app,model,project,path,config,settings,File.ReadAllText(estimateTarget).Trim(),preview,other);
                return;
            }
            var apiProject = Path.Combine(run, "api-project.json");
            var blocked = Path.Combine(run, "blocked-project.json");
            File.Copy(project, apiProject);
            File.Copy(project, blocked);
            var pin = Hash(project);
            var assemblyPin = Hash(path);
            var json = new System.Web.Script.Serialization.JavaScriptSerializer();
            var receipt = Await(BeamNG.Cad.Preparation.TaggedCadApi.RefreshAsync(app, apiProject, pin,
                path, config, System.Threading.CancellationToken.None, settings));
            File.WriteAllText(Path.Combine(run,"api-receipt.json"), json.Serialize(receipt));
            if (receipt.InputProjectSha256 != pin || receipt.ResultProjectSha256 != Hash(apiProject) ||
                receipt.InventorySha256 != Hash(apiProject + ".inventory.json")) throw new Exception("Wrong API receipt");

            var assembly = typeof(BeamNG.Cad.Preparation.TaggedCadApi).Assembly;
            var vehicle = assembly.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null, new object[]{project});
            var preferences = Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.ExporterSettings"), new object[]{settings});
            preferences.GetType().GetMethod("SelectProject").Invoke(preferences, new[]{vehicle});
            preferences.GetType().GetMethod("Save").Invoke(preferences, null);
            var type = assembly.GetType("BeamNG.Cad.UI.ComponentWorkflow");
            using (var form = (System.Windows.Forms.Form)Activator.CreateInstance(type, members, null, new object[]{app,model,preferences,true},null))
            {
                form.Show();
                type.GetMethod("ShowStage",members).Invoke(form,new object[]{"Build"});
                var button = FindButton(form, "Refresh tagged CAD");
                if (button == null || !button.CanSelect || Hash(project) != pin) throw new Exception("Button or pinned UI fixture unavailable");
                button.PerformClick();
                var running = type.GetField("cancel", members);
                var deadline = DateTime.UtcNow.AddMinutes(5);
                while (running.GetValue(form) != null && DateTime.UtcNow < deadline)
                { System.Windows.Forms.Application.DoEvents(); System.Threading.Thread.Sleep(15); }
                var status = ((System.Windows.Forms.Control)type.GetField("status",members).GetValue(form)).Text;
                if (!File.Exists(project + ".inventory.json") || !status.StartsWith("Tagged CAD refreshed"))
                    throw new Exception("Refresh button: " + status);
                Console.WriteLine(status);
            }
            var verdicts = new System.Collections.Generic.Dictionary<string,string>();
            var exports = Path.GetDirectoryName(Path.GetDirectoryName(receipt.Inventory));
            var before = String.Join("|", Directory.GetFileSystemEntries(exports).OrderBy(x => x));
            var otherBytes = Hash(other);
            File.Copy(receipt.Inventory, blocked + ".inventory.json");
            var original = File.ReadAllBytes(blocked);
            foreach (var test in new[]{"wrong_configuration","cancelled","wrong_document","stale_project"})
            {
                using (var stop = new System.Threading.CancellationTokenSource())
                {
                    int groups = 0;
                    ModelDoc2 second = null;
                    var progress = new CaptureLog(message => {
                        if (!message.Contains("Refresh tagged CAD:") || ++groups != 2) return;
                        if (test == "cancelled") stop.Cancel();
                        if (test == "stale_project") File.AppendAllText(blocked, " ");
                        if (test == "wrong_document")
                        {
                            second = (ModelDoc2)app.OpenDoc6(other,2,3,"",ref error,ref warning);
                            if (second == null || error != 0) throw new Exception("Could not switch assemblies");
                        }
                    });
                    try
                    {
                        Await(BeamNG.Cad.Preparation.TaggedCadApi.RefreshAsync(app,blocked,pin,path,
                            test == "wrong_configuration" ? config + "-wrong" : config,stop.Token,settings,progress));
                        throw new Exception("Expected blocker " + test);
                    }
                    catch (OperationCanceledException) { if (test != "cancelled") throw; verdicts[test] = "cancelled"; }
                    catch (InvalidOperationException e)
                    { if (!e.Message.StartsWith(test + ":")) throw; verdicts[test] = e.Message.Split(':')[0]; }
                    finally
                    {
                        if (second != null) { app.CloseDoc(second.GetTitle()); app.ActivateDoc3(model.GetTitle(),false,0,ref error); }
                    }
                    if (test == "stale_project")
                    {
                        if (!File.ReadAllBytes(blocked).SequenceEqual(original.Concat(new byte[]{32}))) throw new Exception("Concurrent edit lost");
                        File.WriteAllBytes(blocked, original);
                    }
                    if (Hash(blocked) != pin || Hash(blocked + ".inventory.json") != receipt.InventorySha256 ||
                        Hash(other) != otherBytes || Hash(path) != assemblyPin || before != String.Join("|",Directory.GetFileSystemEntries(exports).OrderBy(x => x)))
                        throw new Exception("Blocker modified an input or retained scratch: " + test);
                }
            }
            File.WriteAllText(Path.Combine(run,"blockers.json"),json.Serialize(verdicts));
        }
        finally { app.CloseDoc(model.GetTitle()); }
    }

    private static string Hash(string path)
    {
        using (var sha = System.Security.Cryptography.SHA256.Create())
        using (var stream = File.OpenRead(path)) return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
    }
    public static void CheckPackage(object application,string project,string path,string config,string settings,string package,bool attachments,bool expectStale,bool suite=false) {
        const System.Reflection.BindingFlags members=System.Reflection.BindingFlags.NonPublic |
            System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Instance;
        var app=(ISldWorks)application;int error=0, warning=0;
        var model=(ModelDoc2)app.OpenDoc6(path,2,3,config,ref error,ref warning);
        if(model==null || error!=0) throw new Exception("Could not open bound read-only assembly");
        try {
            var assembly=typeof(BeamNG.Cad.Preparation.SolidWorksCaptureApi).Assembly;
            var vehicle=assembly.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{project});
            var buildPath=Path.GetFullPath(Path.Combine(package,"static_frame_build.json"));
            if(attachments) {
                var selected=(string)vehicle.GetType().GetField("LastBuildReceipt").GetValue(vehicle);
                if(!String.Equals(selected,buildPath,StringComparison.OrdinalIgnoreCase))
                    throw new Exception("Supply a project copy pinned to the attachment fixture.");
            } else vehicle.GetType().GetMethod("SelectBuild").Invoke(vehicle,new object[]{buildPath});
            var preferences=Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{settings});
            preferences.GetType().GetMethod("SelectProject").Invoke(preferences,new[]{vehicle});
            preferences.GetType().GetMethod("Save").Invoke(preferences,null);
            var type=assembly.GetType("BeamNG.Cad.UI.ComponentWorkflow");
            using(var form=(System.Windows.Forms.Form)Activator.CreateInstance(type,members,null,new object[]{app,model,preferences,true},null)) {
                form.Show();type.GetMethod("ShowStage",members).Invoke(form,new object[]{attachments ? "Joints" : "Verify"});
                if(attachments) {
                    var inspector=(System.Windows.Forms.TabControl)form.Controls.Find("JointInspector",true)[0];
                    foreach(System.Windows.Forms.TabPage page in inspector.TabPages)
                        if(page.Text=="Fasteners") inspector.SelectedTab=page;
                    System.Windows.Forms.Application.DoEvents();
                }
                var button=FindButton(form,suite ? "Verify scenarios" : attachments ? "Verify package" : "Check archive spawn");
                if(button==null || !button.CanSelect) throw new Exception("Package check button unavailable");
                button.PerformClick();
                var running=type.GetField("cancel",members);
                var deadline=DateTime.UtcNow.AddMinutes(suite || attachments ? 45 : 6);
                while(running.GetValue(form)!=null && DateTime.UtcNow<deadline) {
                    System.Windows.Forms.Application.DoEvents();System.Threading.Thread.Sleep(20);
                }
                var status=(System.Windows.Forms.Label)type.GetField("verificationState",members).GetValue(form);
                if(attachments) {
                    var message=((System.Windows.Forms.Control)type.GetField("status",members).GetValue(form)).Text;
                    Console.WriteLine(message);
                    var store=Path.Combine(Path.GetDirectoryName(settings),"exports","attachment-tests");
                    if(expectStale) {
                        if(running.GetValue(form)!=null || !message.Contains("stale_project") || Directory.Exists(store))
                            throw new Exception("Missing stale-project blocker or unexpected evidence: "+message);
                        return;
                    }
                    if(running.GetValue(form)!=null || !Directory.Exists(store) ||
                       Directory.GetFiles(store,"attachment-check.json",SearchOption.AllDirectories).Length!=1)
                        throw new Exception("Missing terminal attachment receipt: "+message);
                } else if(suite) {
                    var store=Path.Combine(Path.GetDirectoryName(settings),"exports","scenario-tests");
                    var message=((System.Windows.Forms.Control)type.GetField("status",members).GetValue(form)).Text;
                    if(running.GetValue(form)!=null || !Directory.Exists(store)) throw new Exception("No terminal vehicle suite: "+message);
                    var files=Directory.GetFiles(store,"scenario-suite.json",SearchOption.AllDirectories);
                    if(files.Length!=1) throw new Exception("Expected one suite receipt");
                    var json=new System.Web.Script.Serialization.JavaScriptSerializer {MaxJsonLength=int.MaxValue};
                    var record=json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(files[0]));
                    if(!status.Text.Contains("Scenario verification  "+record["suiteVerdict"])) throw new Exception("Verify page did not reflect the pinned result: "+status.Text);
                    Console.WriteLine(message);
                } else if(running.GetValue(form)!=null || !status.Text.Contains("Archive spawn  passed"))
                    throw new Exception("Verify page: "+status.Text+"; "+((System.Windows.Forms.Control)type.GetField("status",members).GetValue(form)).Text);
                Console.WriteLine(status.Text);
            }
        }finally{app.CloseDoc(model.GetTitle());}
    }
    private static System.Windows.Forms.Button FindButton(System.Windows.Forms.Control parent,string caption) {
        foreach(System.Windows.Forms.Control item in parent.Controls) {
            var button=item as System.Windows.Forms.Button;
            if(button!=null && button.Text==caption)return button;
            var child=FindButton(item,caption);if(child!=null)return child;
        }
        return null;
    }
    public static void CheckTestWindow(object application, string assemblyPath, string config, string settings,
            string package, string output) {
        var app=(ISldWorks)application;
        int error=0, warning=0;
        var first=(ModelDoc2)app.OpenDoc6(assemblyPath,2,3,config,ref error,ref warning);
        if(first==null || error!=0) throw new Exception("Could not open the original assembly read-only");
        var api=typeof(BeamNG.Cad.Preparation.SolidWorksCaptureApi).Assembly;
        var preferences=Activator.CreateInstance(api.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{settings});
        var type=api.GetType("BeamNG.Cad.UI.VehicleTestJobsForm");
        const System.Reflection.BindingFlags flags=System.Reflection.BindingFlags.NonPublic |
            System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Instance;
        var json=new System.Web.Script.Serialization.JavaScriptSerializer();
        var receiptFile=Path.Combine(package,"capture-build.json");
        var revision=(string)json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(File.ReadAllText(receiptFile))["revision"];
        using(var form=(System.Windows.Forms.Form)Activator.CreateInstance(type,flags,null,new object[]{preferences},null)) {
            form.Show();
            var scenario=(System.Windows.Forms.ComboBox)type.GetField("scenario",flags).GetValue(form);
            scenario.SelectedItem="settle";
            var result=(System.Windows.Forms.TextBox)type.GetField("result",flags).GetValue(form);
            Action<System.Threading.Tasks.Task> wait=delegate(System.Threading.Tasks.Task task) {
                while(!task.IsCompleted) {System.Windows.Forms.Application.DoEvents();System.Threading.Thread.Sleep(15);}
                task.GetAwaiter().GetResult();
            };
            wait((System.Threading.Tasks.Task)type.GetMethod("SubmitPackage",flags).Invoke(form,new object[]{receiptFile}));
            if(!result.Text.Contains("jobId")) throw new Exception(result.Text);
            string part=null;
            foreach(Component2 c in (object[])((AssemblyDoc)first).GetComponents(false))
                if(c.GetPathName().EndsWith(".sldprt",StringComparison.OrdinalIgnoreCase)) {part=c.GetPathName();break;}
            if(part==null) throw new Exception("Assembly has no second read-only document");
            var second=(ModelDoc2)app.OpenDoc6(part,1,3,"",ref error,ref warning);
            if(second==null) throw new Exception("Cannot open component");
            app.ActivateDoc3(second.GetTitle(),false,0,ref error);
            if(!String.Equals(((ModelDoc2)app.ActiveDoc).GetPathName(),part,StringComparison.OrdinalIgnoreCase))
                throw new Exception("Document switch failed");
            var end=DateTime.UtcNow.AddMinutes(10);
            while(true) {
                wait((System.Threading.Tasks.Task)type.GetMethod("Query",flags).Invoke(form,new object[]{"job.status"}));
                var state=json.Deserialize<System.Collections.Generic.Dictionary<string,object>>(result.Text);
                if(!result.Text.Contains(revision)) throw new Exception("Lost submitted revision across document switch");
                if((string)state["state"]=="completed") break;
                if((string)state["state"]=="failed" || (string)state["state"]=="interrupted") throw new Exception(result.Text);
                if(DateTime.UtcNow>end) {
                    wait((System.Threading.Tasks.Task)type.GetMethod("Query",flags).Invoke(form,new object[]{"job.cancel"}));
                    throw new Exception("Timed out waiting for the owned job");
                }
                System.Windows.Forms.Application.DoEvents();System.Threading.Thread.Sleep(1000);
            }
            wait((System.Threading.Tasks.Task)type.GetMethod("Query",flags).Invoke(form,new object[]{"test.result"}));
            if(!result.Text.Contains(revision) || !result.Text.Contains("telemetry")) throw new Exception(result.Text);
            File.WriteAllText(Path.Combine(output,"sw-test-result.json"),result.Text);
            Console.WriteLine("Retrieved observed revision "+revision+" after switching to a component");
        }
    }
    public static void CheckSelection(object application, string project, string path, string config,
            string output, string component, string body) {
        var app=(ISldWorks)application;
        int error=0, warning=0;
        var doc=(ModelDoc2)app.OpenDoc6(path,2,3,config,ref error,ref warning);
        if(doc==null || error!=0) throw new InvalidOperationException("Read-only assembly open failed: "+error);
        try {
            app.ActivateDoc3(doc.GetTitle(),false,0,ref error);
            foreach(var selection in new[]{body,(string)null}) {
                var name=selection==null?"component":"body";
                var receipt=BeamNG.Cad.Preparation.SolidWorksSelectionApi.ExportStep(app,project,path,config,
                    component,selection,Path.Combine(output,name),System.Threading.CancellationToken.None);
                var step=File.ReadAllText(Path.Combine(output,name,"selection.step"));
                int solids=System.Text.RegularExpressions.Regex.Matches(step,@"=\s*MANIFOLD_SOLID_BREP\s*\(").Count;
                if(selection==null ? solids<2 : solids!=1) throw new Exception("Unexpected STEP solid count: "+solids);
                Console.WriteLine(name+" STEP solids "+solids+" receipt "+receipt);
            }
        } finally {app.CloseDoc(doc.GetTitle());}
    }
    private sealed class CaptureLog : IProgress<string> {
        private readonly Action<string> write;
        public CaptureLog(Action<string> writer) {write=writer;}
        public void Report(string message) {write(DateTime.UtcNow.ToString("o")+" "+message);}
    }
    private static T Await<T>(System.Threading.Tasks.Task<T> task) {
        while (!task.IsCompleted) { System.Windows.Forms.Application.DoEvents(); System.Threading.Thread.Sleep(15); }
        return task.GetAwaiter().GetResult();
    }

    private static void CheckUiAndInvalidation(ISldWorks app, ModelDoc2 doc, string project, string path,
            string config, string output, string settings, Action<string> write) {
        var assembly = typeof(BeamNG.Cad.Preparation.SolidWorksCaptureApi).Assembly;
        var preferences = Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.ExporterSettings"), new object[]{settings});
        var vehicle = assembly.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{project});
        preferences.GetType().GetMethod("SelectProject").Invoke(preferences,new[]{vehicle});
        var type = assembly.GetType("BeamNG.Cad.UI.ComponentWorkflow");
        const System.Reflection.BindingFlags members = System.Reflection.BindingFlags.NonPublic |
            System.Reflection.BindingFlags.Public | System.Reflection.BindingFlags.Instance;
        using (var form = (System.Windows.Forms.Form)Activator.CreateInstance(type,members,null,new object[]{app,doc,preferences,true},null))
        using (var stop = new System.Threading.CancellationTokenSource()) {
            type.GetField("cancel",members).SetValue(form,stop);
            var task = (System.Threading.Tasks.Task<string>)type.GetMethod("PublishVehicleCapture",members)
                .Invoke(form,new object[]{path,config,output+"-ui"});
            write("Build page capture " + Await(task));
            type.GetField("cancel",members).SetValue(form,null);
        }
        using (var stop = new System.Threading.CancellationTokenSource()) {
            var task = BeamNG.Cad.Preparation.SolidWorksCaptureApi.PublishAsync(app,project,path,config,
                output+"-cancel",stop.Token,settings,new CaptureLog(delegate(string line) { if(line.Contains("Exporting "))stop.Cancel(); }));
            try { Await(task); throw new Exception("Cancelled capture succeeded"); }
            catch(OperationCanceledException) { write("Mid-capture cancellation observed"); }
        }
        bool closed = false, rejected = false;
        var invalid = BeamNG.Cad.Preparation.SolidWorksCaptureApi.PublishAsync(app,project,path,config,
            output+"-stale",System.Threading.CancellationToken.None,settings,new CaptureLog(delegate(string line) {
                if (!closed && line.Contains("Exporting ")) { closed = true; app.CloseDoc(doc.GetTitle()); }
            }));
        try { Await(invalid); }
        catch(InvalidOperationException) { rejected=true; }
        if(!closed || !rejected || Directory.Exists(output+"-stale") || Directory.Exists(output+"-cancel"))
            throw new Exception("Stale or cancelled capture publication check failed");
        write("Closing the active document during capture rejected publication");
    }
    public static string Run(object application, string project, string path, string config, string output, string settings) {
        return Run(application,project,path,config,output,settings,Console.WriteLine);
    }
    public static string Run(object application, string project, string path, string config, string output, string settings, Action<string> write) {
        var app=(ISldWorks)application;
        app.CommandInProgress=true;
        int error=0, warning=0;
        var doc=(ModelDoc2)app.OpenDoc6(path,2,3,config,ref error,ref warning);
        if(doc==null || error!=0) throw new InvalidOperationException("Read-only assembly open failed: "+error);
        try {
            app.ActivateDoc3(doc.GetTitle(),false,0,ref error);
            foreach(string code in new[]{"wrong_document", "wrong_configuration"}) {
                var invalid=BeamNG.Cad.Preparation.SolidWorksCaptureApi.PublishAsync(app,project,
                    code=="wrong_document"?path+".wrong":path,code=="wrong_configuration"?config+"-missing":config,
                    output,System.Threading.CancellationToken.None,settings);
                try { invalid.GetAwaiter().GetResult(); }
                catch(InvalidOperationException ex) { if(ex.Message.StartsWith(code+":")) continue; throw; }
                throw new Exception("Capture accepted "+code);
            }
            if(Directory.Exists(output)) throw new Exception("A rejected capture published output.");
            write("Passed wrong document and wrong configuration checks");
            var task=BeamNG.Cad.Preparation.SolidWorksCaptureApi.PublishAsync(app,project,path,config,output,
                System.Threading.CancellationToken.None,settings,new CaptureLog(write));
            string pin = Await(task);
            if (System.Environment.GetEnvironmentVariable("BEAMNG_CAD_CHECK_CAPTURE_UI") == "1")
                CheckUiAndInvalidation(app,doc,project,path,config,output,settings,write);
            return pin;
        } catch(Exception errorDuringCapture) {
            write(errorDuringCapture.ToString());
            throw;
        } finally {
            try {app.CloseDoc(doc.GetTitle());}
            catch(System.Runtime.InteropServices.COMException ex) {write("Closing read-only document: "+ex.Message);}
        }
    }
}
