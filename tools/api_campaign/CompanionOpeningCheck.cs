using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

internal static class CompanionOpeningCheck
{
    const BindingFlags Members=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Public;
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer();
    static string Hash(string path){
        using(var file=File.OpenRead(path))using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(file)).Replace("-","").ToLowerInvariant();
    }
    static void Check(bool value,string label){if(!value)throw new InvalidDataException(label);}
    static IEnumerable<Control> Children(Control parent){
        foreach(Control item in parent.Controls){yield return item;foreach(var child in Children(item))yield return child;}
    }
    static ModelDoc2 Open(ISldWorks app,string path){
        int error=0,warning=0;
        var model=(ModelDoc2)app.OpenDoc6(path,2,3,"",ref error,ref warning);
        if(model==null)throw new IOException("Open failed: "+error+" "+path);
        app.ActivateDoc3(model.GetTitle(),false,0,ref error);
        return model;
    }
    internal static string Button(ISldWorks app,string path,ModelDoc2 model,string run,
        Action<object,object> onChange=null,string refusal=null){
        var lib=typeof(CompanionOpening).Assembly;
        var prefs=Activator.CreateInstance(lib.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{Path.Combine(run,"settings.xml")});
        var vehicle=lib.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
        prefs.GetType().GetMethod("SelectProject").Invoke(prefs,new[]{vehicle});prefs.GetType().GetMethod("Save").Invoke(prefs,null);
        var type=lib.GetType("BeamNG.Cad.UI.ComponentWorkflow");
        using(var form=(Form)Activator.CreateInstance(type,Members,null,new object[]{app,model,prefs,true},null)){
            if(onChange!=null){
                var changed=type.GetEvent("ContextChanged",Members);
                var handler=Delegate.CreateDelegate(changed.EventHandlerType,onChange.Target,onChange.Method);
                changed.GetAddMethod(true).Invoke(form,new object[]{handler});
            }
            form.Show();
            type.GetMethod("ShowStage",Members).Invoke(form,new object[]{"Project"});
            type.GetMethod("ShowSetupAction",Members).Invoke(form,new object[]{true});
            Application.DoEvents();
            var button=Children(form).OfType<Button>().Single(b=>b.Name=="OpenCompanion"&&b.Visible);
            Check(button.Enabled&&button.Text=="Open companion","Companion action is unavailable");
            var log=(TextBoxBase)type.GetField("log",Members).GetValue(form);string result=null;
            log.TextChanged+=(s,e)=>{var line=log.Lines.LastOrDefault(value=>value.Contains("\"Operation\":\"companion.openLinked\""));if(line!=null)result=line;};
            var settings=refusal==null?null:Directory.GetFiles(run,"settings.xml*").ToDictionary(file=>file,Hash);
            button.PerformClick();
            var until=DateTime.UtcNow.AddSeconds(60);
            while(!form.IsDisposed&&type.GetField("cancel",Members).GetValue(form)!=null&&DateTime.UtcNow<until){Application.DoEvents();Thread.Sleep(10);}
            if(refusal!=null){
                var status=((Control)type.GetField("status",Members).GetValue(form)).Text;
                Check(result==null&&status.Contains(refusal),"Expected "+refusal+" from Open companion: "+status);
                Check(settings.Count>=2&&settings.Count==Directory.GetFiles(run,"settings.xml*").Length&&
                    settings.All(item=>Hash(item.Key)==item.Value),"Refusal changed the remembered project");
                return null;
            }
            Check(result!=null,"Open companion button did not return its receipt: "+log.Text);
            var returned=Json.Deserialize<Dictionary<string,object>>(result);
            var working=(Dictionary<string,object>)returned["WorkingProject"];
            var remembered=prefs.GetType().GetMethod("Reload").Invoke(prefs,null);
            Check((string)prefs.GetType().GetProperty("LastProjectPath").GetValue(remembered,null)==(string)working["ProjectPath"],
                "Open companion did not remember the working project in its receipt");
            return result;
        }
    }
    public static void Run(ISldWorks app,string run){
        File.WriteAllText(Path.Combine(run,"estimate-host-pid.txt"),Process.GetCurrentProcess().Id.ToString());
        var fixture=Json.Deserialize<Dictionary<string,string>>(File.ReadAllText(Path.Combine(run,"fixture.json")));
        var mode=File.ReadAllText(Path.Combine(run,"open-companion.txt")).Trim();
        var results=new Dictionary<string,object>();var guards=new List<string>();
        var paths=new[]{fixture["source"],fixture["earlier"],fixture["target"],fixture["receipt"]};
        var latest=SavedProjectOpening.Open(fixture["target"]);
        var before=paths.Concat(paths.Take(3).Select(pathName=>pathName+".companion.json"))
            .Concat(new[]{latest.ProfilePath,latest.SourceDocument,Path.Combine(Path.GetDirectoryName(latest.SourceDocument),"previous-working-assembly.json")})
            .ToDictionary(pathName=>pathName,Hash);
        var native=new Dictionary<string,string>();
        var configurations=new Dictionary<string,string>();
        foreach(var role in new[]{"source","previous"}){
            if(mode!="api"&&mode!=role+"-button")continue;
            var path=role=="source"?fixture["source"]:fixture["earlier"];
            var input=SavedProjectOpening.Open(path);
            var model=Open(app,input.SourceDocument);
            if(mode=="api"&&role=="source"){
                var instance=((object[])((AssemblyDoc)model).GetComponents(false)).Cast<Component2>().First();
                model.ClearSelection2(true);Check(instance.Select4(false,null,false),"Select guard fixture");
                var reference=(byte[])model.Extension.GetPersistReference3(instance);
                var other=Path.Combine(run,"wrong-project.json");File.Copy(path,other);
                File.Copy(path+".companion.json",other+".companion.json");
                foreach(var kind in new[]{"stale_receipt","unrelated_link"}){
                    var target=kind=="stale_receipt"?path:other;
                    try{
                        CompanionOpening.Open(app,target,Hash(target),kind=="stale_receipt"?new string('0',64):Hash(fixture["receipt"]));
                        throw new Exception("Invalid link accepted: "+kind);
                    }catch(InvalidDataException ex){if(!ex.Message.Contains(kind))throw;}
                    var selected=((SelectionMgr)model.SelectionManager).GetSelectedObject6(1,-1);
                    Check(((ModelDoc2)app.ActiveDoc).GetPathName()==input.SourceDocument &&
                        ((SelectionMgr)model.SelectionManager).GetSelectedObjectCount2(-1)==1 &&
                        reference.SequenceEqual((byte[])model.Extension.GetPersistReference3(selected)),"Active selection changed after "+kind);
                    Check(before.All(p=>Hash(p.Key)==p.Value)&&Hash(other)==Hash(path)&&Hash(other+".companion.json")==Hash(path+".companion.json"),"Files changed after "+kind);
                    guards.Add(kind);
                }
            }
            string row=mode=="api"?Json.Serialize(CompanionOpening.Open(app,path,Hash(path),Hash(fixture["receipt"]))):Button(app,path,model,run);
            var returned=Json.Deserialize<Dictionary<string,object>>(row);
            var working=(Dictionary<string,object>)returned["WorkingProject"];
            var active=(ModelDoc2)app.ActiveDoc;
            var actual=active.GetPathName();
            var configuration=active.ConfigurationManager.ActiveConfiguration.Name;
            Check(!String.IsNullOrWhiteSpace(configuration)&&(string)returned["ActiveConfiguration"]==configuration,"Active configuration differs from receipt");
            Check((string)returned["Association"]==role && (string)returned["ActiveAssembly"]==actual && actual==latest.SourceDocument &&
                (string)working["ProjectId"]==latest.ProjectId && (string)working["ProjectSha256"]==latest.ProjectSha256,"Activated project or lineage mismatch");
            results.Add(role,returned);native.Add(role,actual);configurations.Add(role,configuration);
        }
        Check(before.All(p=>Hash(p.Key)==p.Value),"Saved fixture changed during open");
        File.WriteAllText(Path.Combine(run,"opened-companion.json"),Json.Serialize(new {mode,runtime=app.RevisionNumber(),
            addInSha256=Hash(typeof(CompanionOpening).Assembly.Location), archiveSha256=fixture["archiveSha256"],
            inputs=before,results,native,configurations,guards,preserved=before.Count}));
    }
}
