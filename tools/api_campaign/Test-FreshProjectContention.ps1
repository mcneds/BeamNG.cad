param([Parameter(Mandatory)][string]$BuildDirectory,[Parameter(Mandatory)][string]$Destination)
$ErrorActionPreference='Stop'
if(Test-Path -LiteralPath $Destination){throw 'Use a fresh destination for the contention fixture.'}
[void][IO.Directory]::CreateDirectory($Destination)
Add-Type -ReferencedAssemblies System.Core,System.Web.Extensions -TypeDefinition @'
using System;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Threading;
using System.Threading.Tasks;
using System.Web.Script.Serialization;

public static class FreshProjectContention {
    public static void Check(string dll,string root) {
        var assembly=Assembly.LoadFrom(dll);
        var project=assembly.GetType("BeamNG.Cad.Preparation.VehicleProject");
        var catalog=assembly.GetType("BeamNG.Cad.Preparation.MvpCatalog").GetMethod("Load").Invoke(null,null);
        var create=project.GetMethod("CreateFresh");
        var document=Path.Combine(root,"fixture.SLDASM");
        File.WriteAllText(document,"Saved-path fixture; never opened as CAD.");
        var occupied=Path.Combine(root,"occupied.json");
        var profile=occupied+".profile.json";
        Directory.CreateDirectory(profile);
        string error=null;
        try {create.Invoke(null,new object[]{document,occupied,catalog,"authored"});}
        catch(TargetInvocationException ex){error=ex.InnerException.Message;}
        var target=Path.Combine(root,"race.json");
        bool[] accepted;
        using(var start=new Barrier(2)) {
            var clients=Enumerable.Range(0,2).Select(i=>Task.Factory.StartNew(()=>{
                start.SignalAndWait();
                try {create.Invoke(null,new object[]{document,target,catalog,i==0?"authored":"legacy"});return true;}
                catch(TargetInvocationException){return false;}
            },CancellationToken.None,TaskCreationOptions.LongRunning,TaskScheduler.Default)).ToArray();
            Task.WaitAll(clients);
            accepted=clients.Select(c=>c.Result).ToArray();
        }
        var result=new {occupiedRejected=error!=null,partialProject=File.Exists(occupied),
            occupiedProfilePreserved=Directory.Exists(profile),accepted=accepted.Count(v=>v),
            publishedPair=File.Exists(target) && File.Exists(target+".profile.json")};
        var json=new JavaScriptSerializer().Serialize(result);
        File.WriteAllText(Path.Combine(root,"result.json"),json);
        Console.WriteLine(json);
        if(!result.occupiedRejected || result.partialProject || !result.occupiedProfilePreserved ||
            result.accepted!=1 || !result.publishedPair) throw new Exception("Fresh project publication is inconsistent.");
    }
}
'@
[FreshProjectContention]::Check((Join-Path $BuildDirectory 'beamng.cad.dll'),$Destination)
