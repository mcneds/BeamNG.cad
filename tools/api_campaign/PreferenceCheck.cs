using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Security.Cryptography;
using System.Threading;
using System.Collections.Generic;
using System.Web.Script.Serialization;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

public static class PreferenceCheck
{
    const BindingFlags Flags = BindingFlags.Instance | BindingFlags.Public | BindingFlags.NonPublic;
    static readonly JavaScriptSerializer Json = new JavaScriptSerializer();
    static Type TypeOf(string name) { return typeof(WorkstationPreferences).Assembly.GetType("BeamNG.Cad."+name,true); }
    static object New(string name, params object[] args) { return Activator.CreateInstance(TypeOf(name),Flags,null,args,null); }
    static object Field(object owner,string key) { return owner.GetType().GetField(key,Flags).GetValue(owner); }
    static object Get(object owner,string key) { return owner.GetType().GetProperty(key,Flags).GetValue(owner,null); }
    static object Call(object owner,string key,params object[] args) { return owner.GetType().GetMethod(key,Flags).Invoke(owner,args); }
    static void Require(bool ok,string message) { if (!ok) throw new Exception(message); }
    static string Hash(byte[] bytes)
    {
        using (var sha = SHA256.Create()) return BitConverter.ToString(sha.ComputeHash(bytes)).Replace("-","").ToLowerInvariant();
    }
    static string Digest(string path) { return Hash(File.ReadAllBytes(path)); }
    static System.Collections.Generic.IEnumerable<Control> Children(Control parent)
    {
        foreach (Control child in parent.Controls)
        {
            yield return child;
            foreach (var descendant in Children(child)) yield return descendant;
        }
    }
    static void Reject(Action action,string code)
    {
        try { action(); throw new Exception("Accepted "+code); }
        catch(Exception error) { if (!error.Message.StartsWith(code+":") && error.Message!=code) throw; }
        Console.WriteLine("PASS refused "+code);
    }

    static void Click(Form form,Button button)
    {
        for(Control parent=button.Parent;parent!=null;parent=parent.Parent)
            if(parent is TabPage)((TabControl)parent.Parent).SelectedTab=(TabPage)parent;
        Application.DoEvents();
        Require(button.Visible && button.Enabled,"Unavailable "+button.Text);
        button.PerformClick();
    }

    static void Set(object target,string key,object value) { target.GetType().GetProperty(key,Flags).SetValue(target,value,null); }
    static string Inventory(string folder)
    {
        return string.Join("|",Directory.GetFiles(folder,"*",SearchOption.AllDirectories).OrderBy(x=>x).Select(x=>x+":"+Digest(x)));
    }
    static void Match(string folder,string path,string expected,PreferenceReceipt client,object ui)
    {
        var saved=(PreferenceReceipt)Get(ui,"LastPreferenceReceipt");
        Require(saved!=null, "Application produced no settings receipt");
        Require(saved.Version==1 && saved.Operation=="settings.apply", "Unexpected settings receipt contract");
        Require(saved.SavedSha256==Digest(path), "Saved settings digest does not match receipt");
        Require(saved.PreviousSha256==Digest(path+".bak"), "Backup digest does not match receipt");
        Require(saved.CleanupPending.Length==0, "Settings receipt reported pending cleanup");
        Require(Json.Serialize(saved)==Json.Serialize(client),
            "Different saved receipts. Application "+Json.Serialize(saved)+" Client "+Json.Serialize(client));
        Require(expected==Inventory(folder),"Different settings, choices or backup bytes");
        File.WriteAllText(Path.Combine(folder,(client.BuildDirectoryChecked?"build":"apply")+".receipt.json"),Json.Serialize(saved));
    }
    static void Panel(string folder,string path,string tool)
    {
        var original=File.ReadAllBytes(path);
        string output=Path.Combine(folder,"new-output");
        var edits=new Dictionary<string,string>{{"FrameOutput",output},{"SaveBuildReports","true"},{"PythonExecutable",tool}};
        var review=WorkstationPreferences.Inspect(path);
        Require(review.Version==1 && review.Operation=="settings.inspect" && review.Sha256==Digest(path),"Inspect");
        Action concurrent=()=>{
            var other=New("UI.ExporterSettings",path);
            Set(other,"LastBuildReceipt","another-build");
            Set(other,"BlenderExecutable",tool);
            Call(other,"Save");
        };
        concurrent();
        var client=WorkstationPreferences.Apply(review,edits);
        Require(client.ReviewedSha256==review.Sha256 && client.PreviousSha256!=client.ReviewedSha256 &&
            client.ChangedFields.SequenceEqual(new[]{"FrameOutput","PythonExecutable","SaveBuildReports"}) &&
            client.Values["BlenderExecutable"]==tool && !client.BuildDirectoryChecked &&
            !Directory.Exists(output),"Wrong workstation changes");
        var expected=Inventory(folder);
        File.WriteAllBytes(path,original);
        File.Delete(path+".bak");
        var settings=New("UI.ExporterSettings",path);
        using(var host=new Form())
        using(var panel=(Control)New("UI.SettingsPanel",settings))
        {
            host.Controls.Add(panel);
            host.Show();
            Application.DoEvents();
            concurrent();
            var field=(TextBox)panel.Controls.Find("SettingsFrameOutput",true).Single();
            field.Text=output;
            ((TextBox)panel.Controls.Find("PythonExecutable",true).Single()).Text=tool;
            ((CheckBox)panel.Controls.Find("SettingsSaveBuildReports",true).Single()).Checked=true;
            var save=(Button)panel.Controls.Find("SaveSettings",true).Single();
            Click(host,save);
            Match(folder,path,expected,client,panel);
            Require((string)Get(settings,"LastBuildReceipt")=="another-build" &&
                (string)Get(settings,"BlenderExecutable")==tool && !(bool)Get(panel,"HasPendingChanges"),"Another window was overwritten");
            var stale=WorkstationPreferences.Inspect(path);
            var other=WorkstationPreferences.Apply(stale,new Dictionary<string,string>{{"FrameOutput",folder}});
            var before=Inventory(folder);
            field.Text=output+"2";
            Reject(()=>WorkstationPreferences.Apply(stale,new Dictionary<string,string>{{"FrameOutput",field.Text}}),"stale_settings");
            Click(host,save);
            Require(Get(panel,"LastPreferenceReceipt")==null && (bool)Get(panel,"HasPendingChanges") &&
                panel.Controls.Find("SettingsStatus",true).Single().Text.Contains("stale_settings") &&
                Digest(path)==other.SavedSha256 && Inventory(folder)==before,"Stale edit changed saved state");
            ((Button)panel.Controls.Find("DiscardSettings",true).Single()).PerformClick();
        }
        Console.WriteLine("PASS Apply, merged receipt, unrelated edits and same field conflict");
    }

    static void Build(string folder,string path)
    {
        var original=File.ReadAllBytes(path);
        var backup=File.ReadAllBytes(path+".bak");
        var output=Path.Combine(folder,"checked");
        var choice=Path.Combine(output,".");
        var before=Inventory(folder);
        Func<string,Dictionary<string,string>> edit=value=>new Dictionary<string,string>{{"FrameOutput",value}};
        var client=WorkstationPreferences.Apply(WorkstationPreferences.Inspect(path),edit(choice),true);
        Require(client.BuildDirectoryChecked && client.Values["FrameOutput"]==output && Directory.Exists(output) &&
            Directory.GetFileSystemEntries(output).Length==0,"Build path or probe");
        var expected=Inventory(folder);
        Directory.Delete(output);
        File.WriteAllBytes(path,original);
        File.WriteAllBytes(path+".bak",backup);
        using(var host=new Form())
        {
            var cad=new MaterialAssemblyFixture(folder,host.Handle);
            var settings=New("UI.ExporterSettings",path);
            using(var editor=(Form)New("UI.FrameWorkflow",cad.App,cad.App.ActiveDoc,settings))
            {
                editor.Show();
                Application.DoEvents();
                string result=null;
                Set(editor,"PickBuildDirectory",new Func<string,string>(initial=>result));
                var choose=Children(editor).OfType<Button>().Single(b=>b.Text=="Choose build directory...");
                Click(editor,choose);
                Require(Get(editor,"LastPreferenceReceipt")==null && before==Inventory(folder),"Picker cancel changed files");
                result=choice;
                Click(editor,choose);
                Match(folder,path,expected,client,editor);
                var display=editor.Controls.Find("BuildDirectory",true).Single();
                Require(display.Text==output && Directory.Exists(output) && !Directory.EnumerateFileSystemEntries(output).Any(),"Build selection");
                string blocked=Path.Combine(folder,"blocked-output.txt");
                File.WriteAllText(blocked,"not a directory");
                result=Path.Combine(blocked,"cannot-create");
                before=Inventory(folder);
                foreach(var ui in new[]{false,true})
                {
                    if(ui) Click(editor,choose);
                    else
                    {
                        bool failed=false;
                        try { WorkstationPreferences.Apply(WorkstationPreferences.Inspect(path),edit(result),true); }
                        catch(IOException) { failed=true; }
                        Require(failed,"Client accepted a file as a directory parent");
                    }
                    Require(before==Inventory(folder) && display.Text==output && (string)Get(settings,"FrameOutput")==output &&
                        (!ui || Get(editor,"LastPreferenceReceipt")==null),"Failed build directory changed saved or visible state");
                }

                var reloaded=Path.Combine(folder,"reloaded-output");
                WorkstationPreferences.Apply(WorkstationPreferences.Inspect(path),edit(reloaded));
                Call(editor,"RefreshBuildPreferences");
                var activeSettings=Field(editor,"settings");
                Require(display.Text==reloaded && (string)Get(activeSettings,"FrameOutput")==reloaded,
                    "Frame reloaded preferences without showing the current directory");
                foreach(var next in new[]{"after-reload-1","after-reload-2"})
                {
                    var initial=display.Text;
                    var review=WorkstationPreferences.Inspect(path);
                    result=Path.Combine(folder,next);
                    Set(editor,"PickBuildDirectory",new Func<string,string>(hint=>{
                        Require(hint==initial,"Picker starts at the wrong build directory");
                        return result;
                    }));
                    Click(editor,choose);
                    var receipt=(PreferenceReceipt)Get(editor,"LastPreferenceReceipt");
                    Require(receipt!=null && receipt.ReviewedSha256==review.Sha256 &&
                        receipt.SavedSha256==Digest(path) && Directory.Exists(result) &&
                        display.Text==result && (string)Get(activeSettings,"FrameOutput")==result,
                        "Repeated build directory choice after reload was not saved");
                }
                string displayed=display.Text;
                WorkstationPreferences.Apply(WorkstationPreferences.Inspect(path),edit(Path.Combine(folder,"other-editor")));
                before=Inventory(folder);
                result=Path.Combine(folder,"stale-attempt");
                Set(editor,"PickBuildDirectory",new Func<string,string>(_=>result));
                Click(editor,choose);
                Require(Get(editor,"LastPreferenceReceipt")==null && display.Text==displayed &&
                    ((Control)Field(editor,"status")).Text.Contains("stale_settings") &&
                    before==Inventory(folder) && !Directory.Exists(result),
                    "Frame overwrote a competing output edit after reload");
            }
        }
        Console.WriteLine("PASS Build directory, cancellation, write probe and late failure rollback");
    }

    static void Refusals(string folder,string path)
    {
        string game=Directory.CreateDirectory(Path.Combine(folder,"game")).FullName;
        string mods=Directory.CreateDirectory(Path.Combine(game,"mods")).FullName;
        File.WriteAllText(Path.Combine(game,"BeamNG.drive.exe"),"fixture");
        var review=WorkstationPreferences.Inspect(path);
        var change=new Dictionary<string,string>{{"GameDirectory",game},{"ModsDirectory",mods}};
        var before=Inventory(folder);
        Reject(()=>WorkstationPreferences.Inspect("relative.xml"),"invalid_store");
        Require(typeof(PreferenceReview).GetConstructors().Length==0,"Review can be created without an owner");
        Reject(()=>WorkstationPreferences.Apply(null,change),"missing_review");
        Reject(()=>WorkstationPreferences.Inspect(path+".projects.xml"),"invalid_store");
        Reject(()=>WorkstationPreferences.Inspect(path,true),"invalid_store");
        Reject(()=>WorkstationPreferences.Inspect(path,false,2),"unsupported_version");
        Reject(()=>WorkstationPreferences.Apply(review,change,false,2),"unsupported_version");
        Reject(()=>WorkstationPreferences.Apply(review,change),"The mods folder must be outside the game installation.");
        Reject(()=>WorkstationPreferences.Apply(review,new Dictionary<string,string>{{"LastProjectPath","new"}}),"invalid_field");
        Reject(()=>WorkstationPreferences.Apply(review,new Dictionary<string,string>{{"SaveBuildReports","1"}}),"invalid_flag");
        Reject(()=>WorkstationPreferences.Apply(review,new Dictionary<string,string>{{"FrameOutput","relative"}}),"invalid_path");
        Reject(()=>WorkstationPreferences.Apply(review,new Dictionary<string,string>{{"FrameOutput",path}}),"invalid_path");
        Reject(()=>WorkstationPreferences.Apply(review,new Dictionary<string,string>(),true),"missing_output");
        var failed=false;
        using(var locked=File.OpenRead(path))
        {
            try { WorkstationPreferences.Apply(review,new Dictionary<string,string>{{"SaveBuildReports","false"}}); }
            catch(IOException) { failed=true; }
        }
        Require(failed && before==Inventory(folder),"Settings rejection changed files or backups");
        var changedElsewhere=WorkstationPreferences.Apply(review,new Dictionary<string,string>{{"GameDirectory",game}});
        before=Inventory(folder);
        Reject(()=>WorkstationPreferences.Apply(review,new Dictionary<string,string>{{"ModsDirectory",mods}}),
            "The mods folder must be outside the game installation.");
        Require(before==Inventory(folder) && changedElsewhere.SavedSha256==Digest(path),"Merged unsafe paths");
        using(var host=new Form())
        using(var panel=(Control)New("UI.SettingsPanel",New("UI.ExporterSettings",path)))
        {
            host.Controls.Add(panel);
            host.Show();
            Application.DoEvents();
            ((TextBox)panel.Controls.Find("ModsDirectory",true).Single()).Text=mods;
            Click(host,(Button)panel.Controls.Find("SaveSettings",true).Single());
            Require(Get(panel,"LastPreferenceReceipt")==null && (bool)Get(panel,"HasPendingChanges") &&
                panel.Controls.Find("SettingsStatus",true).Single().Text.Contains("outside") && before==Inventory(folder),
                "Unsafe folder pair changed settings");
            ((Button)panel.Controls.Find("DiscardSettings",true).Single()).PerformClick();
        }
        var damaged=Path.Combine(folder,"damaged.xml");
        File.WriteAllText(damaged,"<wrong/>");
        before=Inventory(folder);
        Reject(()=>WorkstationPreferences.Apply(WorkstationPreferences.Inspect(damaged),change),"invalid_settings");
        Require(before==Inventory(folder),"Replaced unknown preferences");
        var fresh=Path.Combine(folder,"other","settings.xml");
        var directory=Directory.CreateDirectory(Path.Combine(folder,"directory.xml")).FullName;
        Reject(()=>WorkstationPreferences.Inspect(directory),"invalid_store");
        var empty=WorkstationPreferences.Inspect(fresh);
        Reject(()=>WorkstationPreferences.Apply(empty,new Dictionary<string,string>{{"FrameOutput",fresh}}),"invalid_path");
        Require(empty.Sha256==null && !Directory.Exists(Path.GetDirectoryName(fresh)),"Inspect created a store");
        var saved=WorkstationPreferences.Apply(empty,new Dictionary<string,string>{{"SaveBuildReports","true"}});
        Require(saved.PreviousSha256==null && saved.SavedSha256==Digest(fresh) && !File.Exists(fresh+".bak"),
            "New settings revision");
        before=Inventory(folder);
        var noChange=WorkstationPreferences.Apply(WorkstationPreferences.Inspect(fresh),new Dictionary<string,string>());
        Require(noChange.ChangedFields.Length==0 && before==Inventory(folder),"Empty edit wrote settings");
        Console.WriteLine("PASS concurrent path pair, new store and no-op");
        Console.WriteLine("PASS settings and project choices intact");
    }
    static void ReservedOutputs(string folder)
    {
        var aliases=Path.Combine(folder,"aliases");
        var path=Path.Combine(aliases,"stores","reserved.xml");
        foreach(var storeExists in new[]{false,true})
        {
            if(storeExists)
                WorkstationPreferences.Apply(WorkstationPreferences.Inspect(path),
                    new Dictionary<string,string>{{"SaveBuildReports","true"}});
            var review=WorkstationPreferences.Inspect(path);
            var before=Inventory(folder);
            var directories=Directory.GetDirectories(aliases,"*",SearchOption.AllDirectories).OrderBy(x=>x).ToArray();
            foreach(var file in new[]{path,path+".bak",path+".projects.xml",path+".projects.xml.bak"})
            foreach(var candidate in new[]{file,Path.Combine(file,"nested"),
                Path.Combine(aliases,"store-alias",Path.GetFileName(file)),
                Path.Combine(aliases,"store-alias",Path.GetFileName(file),"nested")})
            foreach(var probe in new[]{false,true})
                Reject(()=>WorkstationPreferences.Apply(review,
                    new Dictionary<string,string>{{"FrameOutput",candidate}},probe),"invalid_path");

            Require(before==Inventory(folder) && directories.SequenceEqual(
                Directory.GetDirectories(aliases,"*",SearchOption.AllDirectories).OrderBy(x=>x)),
                "A refused build folder changed the settings, selection, backups or directories");
        }
        Console.WriteLine("PASS reserved settings and project paths through physical directories and aliases");
    }

    static void EffectiveDirectoryAliases(string folder,string path)
    {
        var aliases=Path.Combine(folder,"aliases");
        var game=Path.Combine(aliases,"game-alias");
        var outside=Path.Combine(aliases,"outside","destination");
        var misleading=Path.Combine(aliases,"misleading","mods");
        var inside=Path.Combine(aliases,"inside","mods");
        var original=File.ReadAllBytes(path);
        var backup=File.ReadAllBytes(path+".bak");
        var client=WorkstationPreferences.Apply(WorkstationPreferences.Inspect(path),new Dictionary<string,string>{
            {"GameDirectory",game},{"ModsDirectory",outside}
        });
        var before=Inventory(folder);
        var current=WorkstationPreferences.Inspect(path);
        Require(current.Values["GameDirectory"]==game && current.Values["ModsDirectory"]==outside,
            "Legitimate external aliases must retain the configured path");
        Reject(()=>WorkstationPreferences.Apply(current,new Dictionary<string,string>{{"ModsDirectory",inside}}),
            "The mods folder must be outside the game installation.");
        Reject(()=>WorkstationPreferences.Apply(current,new Dictionary<string,string>{{"ModsDirectory",misleading}}),
            "invalid_path");
        Require(before==Inventory(folder),"Refused client alias changed preferences or backups");

        File.WriteAllBytes(path,original);
        File.WriteAllBytes(path+".bak",backup);
        using(var host=new Form())
        using(var panel=(Control)New("UI.SettingsPanel",New("UI.ExporterSettings",path)))
        {
            host.Controls.Add(panel);
            host.Show();
            Application.DoEvents();
            var apply=(Button)panel.Controls.Find("SaveSettings",true).Single();
            var modsField=(TextBox)panel.Controls.Find("ModsDirectory",true).Single();
            ((TextBox)panel.Controls.Find("GameDirectory",true).Single()).Text=game;
            modsField.Text=outside;
            Click(host,apply);
            var ui=(PreferenceReceipt)Get(panel,"LastPreferenceReceipt");
            Require(ui!=null && Json.Serialize(ui)==Json.Serialize(client) && before==Inventory(folder),
                "Settings panel and automation disagreed on the valid outside alias");
            modsField.Text=inside;
            Click(host,apply);
            Require(Get(panel,"LastPreferenceReceipt")==null && (bool)Get(panel,"HasPendingChanges") &&
                panel.Controls.Find("SettingsStatus",true).Single().Text.Contains("outside") &&
                before==Inventory(folder),"Settings panel accepted a mods alias inside the resolved installation");
            modsField.Text=misleading;
            Click(host,apply);
            Require(Get(panel,"LastPreferenceReceipt")==null && (bool)Get(panel,"HasPendingChanges") &&
                panel.Controls.Find("SettingsStatus",true).Single().Text.Contains("invalid_path") &&
                before==Inventory(folder),"A junction named mods concealed an invalid destination");
            ((Button)panel.Controls.Find("DiscardSettings",true).Single()).PerformClick();
        }
        Console.WriteLine("PASS resolve mods name and installation boundary while preserving the accepted alias");
    }

    public static void Run(string folder)
    {
        var factory=TypeOf("UI.DiagnosticActions").GetField("CreateOverride",BindingFlags.Static|BindingFlags.NonPublic);
        var previous=factory.GetValue(null);
        factory.SetValue(null,new Func<Control>(()=>new System.Windows.Forms.Panel()));
        try
        {
            var path=Path.Combine(folder,"settings.xml");
            var choices=path+".projects.xml";
            File.WriteAllText(choices,"<BeamNGCadProjects version='1'><SelectedProjects><Project document='fixture.SLDASM' path='chosen.json'/></SelectedProjects></BeamNGCadProjects>");
            var projects=Digest(choices);
            File.WriteAllText(Path.Combine(folder,"fixture.SLDASM"),"managed");
            var tool=Path.Combine(folder,"tool.exe");
            File.WriteAllText(tool,"managed");
            var settings=New("UI.ExporterSettings",path);
            foreach(var field in new[]{"PythonExecutable","CalibrationPythonExecutable","BlenderExecutable","CgalPythonExecutable"})
                Set(settings,field,"existing.exe");
            Set(settings,"FrameOutput",Path.Combine(folder,"first"));
            Call(settings,"Save");
            Panel(folder,path,tool);
            Build(folder,path);
            Refusals(folder,path);
            ReservedOutputs(folder);
            EffectiveDirectoryAliases(folder,path);
            Require(projects==Digest(choices),"Changed selected projects");
        }
        finally { factory.SetValue(null,previous); }
    }
}
