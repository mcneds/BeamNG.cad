using System;
using System.IO;
using SolidWorks.Interop.sldworks;

public static class NativeCaptureCheck {
    private sealed class CaptureLog : IProgress<string> {
        private readonly Action<string> write;
        public CaptureLog(Action<string> writer) {write=writer;}
        public void Report(string message) {write(DateTime.UtcNow.ToString("o")+" "+message);}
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
            while(!task.IsCompleted) { System.Windows.Forms.Application.DoEvents(); System.Threading.Thread.Sleep(15); }
            return task.GetAwaiter().GetResult();
        } catch(Exception errorDuringCapture) {
            write(errorDuringCapture.ToString());
            throw;
        } finally {
            try {app.CloseDoc(doc.GetTitle());}
            catch(System.Runtime.InteropServices.COMException ex) {write("Closing read-only document: "+ex.Message);}
        }
    }
}
