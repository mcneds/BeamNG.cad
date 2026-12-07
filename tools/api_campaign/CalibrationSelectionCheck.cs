using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Security.Cryptography;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;
using System.Windows.Automation;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;
using SolidWorks.Interop.sldworks;

public static class CalibrationSelectionCheck {
    const BindingFlags Members=BindingFlags.NonPublic|BindingFlags.Public|BindingFlags.Instance;
    static readonly JavaScriptSerializer Json=new JavaScriptSerializer {MaxJsonLength=int.MaxValue};

    static string Hash(string file) {
        using(var stream=File.OpenRead(file)) using(var sha=SHA256.Create())
            return BitConverter.ToString(sha.ComputeHash(stream)).Replace("-","").ToLowerInvariant();
    }

    static Button FindButton(Control parent,string caption) {
        foreach(Control item in parent.Controls) {
            var button=item as Button;
            if(button!=null && button.Text==caption)return button;
            var nested=FindButton(item,caption);if(nested!=null)return nested;
        }
        return null;
    }

    static void FillPicker(string filename,int process) {
        var match=new AndCondition(new PropertyCondition(AutomationElement.ProcessIdProperty,process),
            new PropertyCondition(AutomationElement.NameProperty,"Choose reviewed vehicle calibration"));
        var deadline=DateTime.UtcNow.AddSeconds(35);
        AutomationElement dialog=null;
        while(dialog==null && DateTime.UtcNow<deadline) {
            dialog=AutomationElement.RootElement.FindFirst(TreeScope.Children,match);
            if(dialog==null) {
                var appWindow=AutomationElement.RootElement.FindFirst(TreeScope.Children,
                    new PropertyCondition(AutomationElement.ProcessIdProperty,process));
                if(appWindow!=null)dialog=appWindow.FindFirst(TreeScope.Descendants,match);
            }
            if(dialog==null)Thread.Sleep(100);
        }
        if(dialog==null)throw new Exception("The Build page did not open its calibration file picker");
        try {
            var nameField=dialog.FindFirst(TreeScope.Descendants,new PropertyCondition(AutomationElement.AutomationIdProperty,"1148"));
            var edit=nameField==null?null:nameField.FindFirst(TreeScope.Subtree,new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Edit));
            if(edit==null)throw new Exception("No file-name edit in the calibration picker");
            ((ValuePattern)edit.GetCurrentPattern(ValuePattern.Pattern)).SetValue(filename);
            var open=dialog.FindFirst(TreeScope.Descendants,new AndCondition(
                new PropertyCondition(AutomationElement.AutomationIdProperty,"1"),
                new PropertyCondition(AutomationElement.ControlTypeProperty,ControlType.Button)));
            ((InvokePattern)open.GetCurrentPattern(InvokePattern.Pattern)).Invoke();
        }catch{
            ((WindowPattern)dialog.GetCurrentPattern(WindowPattern.Pattern)).Close();throw;
        }
    }

    static void WaitForAction(Form form,Type type) {
        var deadline=DateTime.UtcNow.AddSeconds(60);
        while(type.GetField("cancel",Members).GetValue(form)!=null && DateTime.UtcNow<deadline) {
            Application.DoEvents();Thread.Sleep(15);
        }
        if(type.GetField("cancel",Members).GetValue(form)!=null)throw new Exception("Build page action timed out");
    }

    static Dictionary<string,object> Selected(string path) {
        var project=Json.Deserialize<Dictionary<string,object>>(File.ReadAllText(path));
        object selected;
        return project.TryGetValue("VehicleCalibration",out selected)?(Dictionary<string,object>)selected:null;
    }

    static void Reject(Action action,string expected) {
        try {action();}
        catch(InvalidDataException e){if(e.Message.StartsWith(expected))return;throw;}
        throw new Exception("Expected rejection: "+expected);
    }

    public static void Run(object application,string project,string document,string configuration,string settings,string record,string output) {
        var app=(ISldWorks)application;int error=0,warning=0;
        var model=(ModelDoc2)app.OpenDoc6(document,2,3,configuration,ref error,ref warning);
        if(model==null || error!=0)throw new Exception("Could not open bound read-only assembly");
        try {
            var assembly=typeof(VehicleCalibrationApi).Assembly;
            var vehicle=assembly.GetType("BeamNG.Cad.Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{project});
            var prefs=Activator.CreateInstance(assembly.GetType("BeamNG.Cad.UI.ExporterSettings"),new object[]{settings});
            prefs.GetType().GetMethod("SelectProject").Invoke(prefs,new[]{vehicle});prefs.GetType().GetMethod("Save").Invoke(prefs,null);
            var type=assembly.GetType("BeamNG.Cad.UI.ComponentWorkflow");
            var directory=Path.Combine(output,"automation");Directory.CreateDirectory(directory);
            var clone=Path.Combine(directory,Path.GetFileName(project));
            using(var form=(Form)Activator.CreateInstance(type,Members,null,new object[]{app,model,prefs,true},null)) {
                form.Show();type.GetMethod("ShowStage",Members).Invoke(form,new object[]{"Build"});
                File.Copy(project,clone);
                var input=Hash(clone);var pin=Hash(record);
                var button=FindButton(form,"Choose vehicle calibration"+(char)0x2026);
                if(button==null || !button.CanSelect)throw new Exception("Choose calibration button unavailable");
                var process=Process.GetCurrentProcess().Id;
                var picker=Task.Run(()=>FillPicker(record,process));
                button.PerformClick();picker.GetAwaiter().GetResult();WaitForAction(form,type);
                var selected=Selected(project);
                if(selected==null || !Equals(selected["Sha256"],pin))
                    throw new Exception("Build page did not save the selected calibration: "+((Control)type.GetField("status",Members).GetValue(form)).Text);
                var api=VehicleCalibrationApi.SelectAsync(clone,input,record,pin,CancellationToken.None,settings).GetAwaiter().GetResult();
                if(api.Sha256!=pin || api.InputProjectSha256!=input || api.File!=(string)selected["File"] ||
                    api.Name!=(string)selected["Name"] || Hash(clone)!=Hash(project))throw new Exception("Native and API project selections differ");
                var selectedHash=Hash(clone);
                Reject(()=>VehicleCalibrationApi.Clear(clone,input),"stale_project");
                Reject(()=>VehicleCalibrationApi.SelectAsync(clone,selectedHash,record,new string('0',64),CancellationToken.None,settings)
                    .GetAwaiter().GetResult(),"wrong_calibration");
                var invalid=Path.Combine(output,"invalid-calibration.json");File.WriteAllText(invalid,"{}");
                bool invalidRejected=false,cancelled=false;
                try { VehicleCalibrationApi.SelectAsync(clone,selectedHash,invalid,Hash(invalid),CancellationToken.None,settings)
                    .GetAwaiter().GetResult(); }
                catch(InvalidOperationException) { invalidRejected=true; }
                try { VehicleCalibrationApi.SelectAsync(clone,selectedHash,record,pin,new CancellationToken(true),settings)
                    .GetAwaiter().GetResult(); }
                catch(OperationCanceledException) { cancelled=true; }
                if(!invalidRejected || !cancelled)throw new Exception("Invalid or cancelled input received calibration credit");
                if(Hash(clone)!=selectedHash)throw new Exception("A rejected calibration changed the project");
                var clear=FindButton(form,"Clear calibration");clear.PerformClick();WaitForAction(form,type);
                var cleared=VehicleCalibrationApi.Clear(clone,selectedHash);
                if(Selected(project)!=null || Selected(clone)!=null || Hash(project)!=Hash(clone) || cleared.Sha256!=null)
                    throw new Exception("Clearing the calibration produced different project defaults");
                var sidecar=Path.Combine(Path.GetDirectoryName(project),api.File);
                if(Hash(sidecar)!=pin || Hash(Path.Combine(directory,api.File))!=pin)throw new Exception("Historical sidecar changed on clear");
                var scratch=(string)prefs.GetType().GetProperty("FrameOutput").GetValue(prefs,null);
                if(Directory.GetFiles(scratch,"vehicle-calibration-review-*.json").Length!=0 ||
                    Directory.GetFiles(output,"*.tmp",SearchOption.AllDirectories).Any(f=>f.Contains(".calibration-")))
                    throw new Exception("Temporary calibration input or review survived");
                File.WriteAllText(Path.Combine(output,"calibration-receipt.json"),Json.Serialize(new {
                    selected=api,cleared=cleared,uiSelectedHash=selectedHash,uiClearedHash=Hash(project),sidecarSha256=Hash(sidecar),
                    rejectedStaleProject=true,rejectedChangedRecord=true,invalidRejected=invalidRejected,cancelled=cancelled,reviewDisposed=true}));
            }
        }finally{app.CloseDoc(model.GetTitle());}
    }
}
