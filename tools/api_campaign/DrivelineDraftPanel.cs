using System;
using System.Collections.Generic;
using System.Drawing;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Text;
using System.Threading.Tasks;
using System.Windows.Forms;
using BeamNG.Cad.Preparation;

public static class DrivelineDraftPanel
{
    const BindingFlags Flags=BindingFlags.Instance|BindingFlags.NonPublic|BindingFlags.Public;
    static Type TypeOf(string name){return typeof(DrivelineDraft).Assembly.GetType("BeamNG.Cad."+name,true);}
    static object Call(object o,string method,params object[] args){return o.GetType().GetMethod(method,Flags).Invoke(o,args);}
    static object Get(object o,string key)
    {
        var p=o.GetType().GetProperty(key,Flags);
        return p!=null?p.GetValue(o,null):o.GetType().GetField(key,Flags).GetValue(o);
    }
    static void Check(bool ok,string message){if(!ok)throw new Exception(message);}
    static IEnumerable<Control> Children(Control c)
    {
        foreach(Control child in c.Controls){yield return child;foreach(var other in Children(child))yield return other;}
    }
    static Button Find(Control panel,string name){return (Button)panel.Controls.Find(name,true).Single();}
    delegate bool Visit(IntPtr window,IntPtr unused);
    [DllImport("kernel32.dll")]static extern uint GetCurrentThreadId();
    [DllImport("user32.dll")]static extern bool EnumThreadWindows(uint thread,Visit callback,IntPtr unused);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]static extern int GetClassName(IntPtr window,StringBuilder name,int length);
    [DllImport("user32.dll",CharSet=CharSet.Unicode)]static extern int GetWindowText(IntPtr window,StringBuilder name,int length);
    [DllImport("user32.dll")]static extern bool PostMessage(IntPtr window,uint message,IntPtr id,IntPtr data);

    // Only the common dialog on this test thread can receive a response.
    static void Answer(Action click,string title,int command,string file,string trace)
    {
        var thread=GetCurrentThreadId();
        bool handled=false;
        string failure=null;
        using(var done=new System.Threading.ManualResetEvent(false)){
            var task=Task.Run(()=>{
                var deadline=DateTime.UtcNow.AddSeconds(12);
                while(!done.WaitOne(60)){
                    EnumThreadWindows(thread,(w,p)=>{
                        var text=new StringBuilder(256);
                        GetClassName(w,text,256);
                        if(text.ToString()!="#32770")return true;
                        GetWindowText(w,text,256);
                        if(DateTime.UtcNow>deadline || title!=null && text.ToString()!=title){
                            failure="Unexpected or blocked modal "+text;
                            PostMessage(w,0x111,new IntPtr(2),IntPtr.Zero);return false;
                        }
                        if(handled)return true;
                        handled=true;
                        try{
                            if(file!=null)FreshProjectCheck.EnterFilename(w,file,trace);
                            else PostMessage(w,0x111,new IntPtr(command),IntPtr.Zero);
                        }
                        catch(Exception error){failure=error.Message;PostMessage(w,0x111,new IntPtr(2),IntPtr.Zero);}
                        return false;
                    },IntPtr.Zero);
                }
            });
            try{click();}finally{done.Set();task.GetAwaiter().GetResult();}
        }
        Check(handled&&failure==null,failure??"Missing modal");
    }

    static void EditDialog(Action click,bool settings,bool cancel)
    {
        bool opened=false;
        Exception failure=null;
        using(var timer=new Timer{Interval=65}){
            timer.Tick+=(s,e)=>{
                var form=Application.OpenForms.Cast<Form>().SingleOrDefault(f=>f.Modal);
                if(form==null)return;
                timer.Stop();opened=true;
                try{
                    var submit=(Button)form.AcceptButton;
                    Check(submit.GetType().Name=="RegisteredButton","Missing typed dialog action");
                    if(cancel){((Button)form.CancelButton).PerformClick();return;}
                    if(settings){
                        var fields=Children(form).OfType<TextBox>().ToDictionary(t=>t.AccessibleName);
                        fields["Device name"].Text=" Gear A ";
                        fields["input 1 name"].Text=" Entry ";
                        fields["output 1 name"].Text="Exit";
                        fields["direction"].Text="";
                        fields["gearRatio"].Text="NaN";
                        submit.PerformClick();
                        Check(form.Visible,"Nonfinite ratio accepted");
                        fields["gearRatio"].Text="2.75";
                    }
                    submit.PerformClick();
                }
                catch(Exception error){failure=error;form.DialogResult=DialogResult.Cancel;}
                if(form.DialogResult!=DialogResult.OK && failure==null){
                    failure=new Exception("Valid edit was refused");
                    form.DialogResult=DialogResult.Cancel;
                }
            };
            timer.Start();click();
        }
        if(failure!=null)throw failure;
        Check(opened,"Missing editor dialog");
    }

    public static void Run(string root)
    {
        var input=Path.Combine(root,"inputs");
        var path=Path.Combine(input,"project.json");
        var project=TypeOf("Preparation.VehicleProject").GetMethod("Load").Invoke(null,new object[]{path});
        var rows=new Dictionary<string,DrivelineDraftReceipt>();
        using(var host=new Form{ShowInTaskbar=false,StartPosition=FormStartPosition.Manual,Location=new Point(-3000,-3000),Size=new Size(980,800)})
        using(var panel=(Control)Activator.CreateInstance(TypeOf("UI.DrivelinePanel"),true)){
            host.Controls.Add(panel);host.Show();Application.DoEvents();
            Action<string> start=file=>{
                Call(panel,"Configure",project,true);
                if(file==null)return;
                var data=File.ReadAllText(Path.Combine(input,file+".json"));
                var graph=TypeOf("Preparation.Driveline").GetMethod("FromJson").Invoke(null,new object[]{data});
                Call(panel,"Adopt",graph);
            };
            Func<string> state=()=>((Label)Get(panel,"state")).Text;
            Action<string> record=name=>{
                Application.DoEvents();
                var receipt=(DrivelineDraftReceipt)Get(panel,"LastDraftReceipt");
                Check(receipt!=null&&(bool)Get(panel,"HasChanges"),name+" did not create a draft: "+state());
                var current=typeof(DrivelineEdit).GetMethod("Encode",BindingFlags.NonPublic|BindingFlags.Static)
                    .Invoke(null,new object[]{Get(panel,"Draft")});
                Check(receipt.GraphJson.Equals(current),name+" receipt differs from actual draft");
                if(receipt.SelectionId!=null)
                    Check((bool)Call(panel,"SelectedRecord",receipt.SelectionKind,receipt.SelectionId),
                        name+" selected a different record");
                rows.Add(name,receipt);Console.WriteLine("PASS panel "+name);
            };
            Action<string,string> select=(kind,id)=>Call(panel,"SelectItem",Call(panel,"RecordKey",kind,id));
            var tools=panel.Controls.OfType<ToolStrip>().SelectMany(t=>t.Items.Cast<ToolStripItem>()).ToList();
            var menu=tools.OfType<ToolStripDropDownButton>().Single(t=>t.Text=="Graph");
            var empty=menu.DropDownItems.Cast<ToolStripItem>().Single(i=>i.Text=="New empty graph");
            var import=menu.DropDownItems.Cast<ToolStripItem>().Single(i=>i.Text=="Import reviewed graph");
            var sample=tools.Single(t=>t.Name=="DrivelineSample");
            start(null);empty.PerformClick();record("empty");
            start(null);sample.PerformClick();record("sample");
            var existing=Get(panel,"Draft");
            Answer(empty.PerformClick,"Driveline",2,null,null);
            Check(ReferenceEquals(existing,Get(panel,"Draft"))&&(bool)Get(panel,"HasChanges"),"Cancel lost pending sample");
            Answer(import.PerformClick,null,1,Path.Combine(input,"foreign.json"),Path.Combine(root,"picker.log"));
            Check(ReferenceEquals(existing,Get(panel,"Draft"))&&(bool)Get(panel,"HasChanges")&&
                state().StartsWith("invalid_graph:"),"Invalid import disturbed pending work");
            foreach(var file in new[]{"graph","nested","foreign"}){
                start(null);
                Answer(import.PerformClick,null,1,Path.Combine(input,file+".json"),Path.Combine(root,"picker.log"));
                if(file=="foreign")
                    Check(!(bool)Get(panel,"HasChanges")&&state().StartsWith("invalid_graph"),"Foreign owner: "+state());
                else record(file=="graph"?"standalone":file);
            }
            start(null);Answer(import.PerformClick,null,2,null,null);
            Check(!(bool)Get(panel,"HasChanges"),"Picker cancellation changed draft");
            start("ratios");((ToolStripMenuItem)Get(panel,"sampleRatios")).PerformClick();record("ratios");
            start("ambiguous");Check(!((ToolStripMenuItem)Get(panel,"sampleRatios")).Available,"Custom gear was eligible");
            start("graph");
            var canvas=(Control)Get(panel,"canvas");
            Action drop=()=>{
                var pt=canvas.PointToScreen(new Point(6,6));
                var data=new DataObject(DataFormats.StringFormat,"cad:diff");
                Call(canvas,"OnDragDrop",new DragEventArgs(data,0,pt.X,pt.Y,DragDropEffects.Copy,DragDropEffects.Copy));
            };
            existing=Get(panel,"Draft");
            EditDialog(drop,false,true);
            Check(ReferenceEquals(existing,Get(panel,"Draft")),"Cancelled drop changed draft");
            EditDialog(drop,false,false);record("add");
            start("graph");select("device","gear");existing=Get(panel,"Draft");
            EditDialog(Find(panel,"DrivelineDeviceSettings").PerformClick,true,true);
            Check(ReferenceEquals(existing,Get(panel,"Draft")),"Cancelled settings changed draft");
            EditDialog(Find(panel,"DrivelineDeviceSettings").PerformClick,true,false);record("settings");
            start("scoped");select("device","device:part");
            EditDialog(Find(panel,"DrivelineDeviceSettings").PerformClick,true,false);record("settings-scoped");
            Check(rows["settings-scoped"].SelectionId=="device:part","Settings changed a different device");
            foreach(var file in new[]{"two-input","two-output"}){
                start(file);select("connection","wheelWire");existing=Get(panel,"Draft");
                Find(panel,"DrivelineUseHalfshaft").PerformClick();
                Check(ReferenceEquals(existing,Get(panel,"Draft"))&&state().StartsWith("invalid_draft:")&&
                    (bool)Call(panel,"SelectedRecord","connection","wheelWire"),"Invalid conversion for "+file+": "+state());
            }
            start("graph");select("device","motor");existing=Get(panel,"Draft");
            Answer(Find(panel,"DrivelineRepairLaunchClutch").PerformClick,"Add launch clutch",2,null,null);
            Check(ReferenceEquals(existing,Get(panel,"Draft")),"Cancelled clutch changed draft");
            Answer(Find(panel,"DrivelineRepairLaunchClutch").PerformClick,"Add launch clutch",1,null,null);
            record("clutch");
            start("graph");select("connection","wheelWire");Find(panel,"DrivelineUseHalfshaft").PerformClick();record("halfshaft");
            start("graph");select("shaft","gear");Find(panel,"DrivelineSplitSection").PerformClick();record("split");
            foreach(var kind in new[]{"shaft","device","connection"}){
                start("graph");select(kind,kind=="connection"?"wheelWire":"gear");
                Find(panel,"DrivelineRemoveSelected").PerformClick();record("remove-"+kind);
            }
            start("graph");select("device","gear");existing=Get(panel,"Draft");
            panel.GetType().GetProperty("DraftProjectSha256",Flags).SetValue(panel,new string('0',64),null);
            Find(panel,"DrivelineRemoveSelected").PerformClick();
            Check(ReferenceEquals(existing,Get(panel,"Draft"))&&state().StartsWith("stale_project"),"Stale removal: "+state());
            host.Close();
        }
        File.WriteAllText(Path.Combine(root,"panel.json"),DrivelineDraftClient.Json.Serialize(rows));
    }
}
