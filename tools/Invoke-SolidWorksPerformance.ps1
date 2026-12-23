param(
    [Parameter(Mandatory=$true)][int]$SolidWorksProcessId,
    [Parameter(Mandatory=$true)][string]$AddinDirectory,
    [Parameter(Mandatory=$true)][ValidateSet('Load', 'Reload', 'Slice', 'Close', 'SuspendUpdates')][string]$Action,
    [string]$Config
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $AddinDirectory -ExistingProcessId $SolidWorksProcessId
try {
if ([Threading.Thread]::CurrentThread.GetApartmentState() -ne 'STA') { throw 'Run the benchmark bridge in a PowerShell STA.' }
$interop = (Resolve-Path -LiteralPath (Join-Path $AddinDirectory 'SolidWorks.Interop.sldworks.dll')).Path
$addin = (Resolve-Path -LiteralPath (Join-Path $AddinDirectory 'beamng.cad.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
$helper = Get-Content -LiteralPath (Join-Path $PSScriptRoot 'Test-CurrentAssignmentInspection.ps1') -Raw
$code = [regex]::Match($helper, "(?s)-TypeDefinition @'\r?\n(.*?)\r?\n'@").Groups[1].Value
$code += "`r`n" + @'
public static class PerformanceBridge
{
    sealed class Dispatch : SynchronizationContext
    {
        readonly System.Collections.Concurrent.ConcurrentQueue<Action> queue = new System.Collections.Concurrent.ConcurrentQueue<Action>();
        public override void Post(SendOrPostCallback callback, object state) { queue.Enqueue(() => callback(state)); }
        public void Drain() { Action action; while (queue.TryDequeue(out action)) action(); }
    }

    public static void Run(int pid, string path, string action, string config)
    {
        var finder = typeof(CurrentAssignmentInspectionTest).GetMethod("Find", BindingFlags.NonPublic | BindingFlags.Static);
        var app = (ISldWorks)finder.Invoke(null, new object[] { pid });
        if (action == "Load" || action == "Reload")
        {
            if (action == "Reload") Console.WriteLine("UnloadAddIn returned " + app.UnloadAddIn(path));
            Console.WriteLine("LoadAddIn returned " + app.LoadAddIn(path));
            return;
        }
        if (action == "Close")
        {
            app.ExitApp();
            return;
        }
        if (action == "SuspendUpdates")
        {
            Console.WriteLine("Initial CommandInProgress: " + app.CommandInProgress);
            app.CommandInProgress = true;
            Console.WriteLine("CommandInProgress: " + app.CommandInProgress);
            return;
        }
        var method = Assembly.LoadFrom(path).GetType("BeamNG.Cad.PerformanceHarness", true).GetMethod("Run");
        var context = new Dispatch();
        SynchronizationContext.SetSynchronizationContext(context);
        var task = (System.Threading.Tasks.Task)method.Invoke(null, new object[] { app, config });
        while (!task.IsCompleted)
        {
            context.Drain();
            System.Windows.Forms.Application.DoEvents();
            SynchronizationContext.SetSynchronizationContext(context);
            Thread.Sleep(1);
        }
        task.GetAwaiter().GetResult();
    }
}
'@
$const = Join-Path $AddinDirectory 'SolidWorks.Interop.swconst.dll'
[void][Reflection.Assembly]::LoadFrom($const)
$refs = @('System.Core','System.Windows.Forms','System.Drawing','System.Web.Extensions',$interop,$const)
$code = "using System.Threading;`r`n" + $code
Add-Type -ReferencedAssemblies $refs -TypeDefinition $code
[PerformanceBridge]::Run($SolidWorksProcessId, $addin, $Action, $Config)
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
