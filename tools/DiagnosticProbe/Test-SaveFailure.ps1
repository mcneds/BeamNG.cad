param([Parameter(Mandatory)][string]$AssemblyPath, [Parameter(Mandatory)][string]$WorkDirectory)
$ErrorActionPreference = 'Stop'
# Exercise the compiled owner without opening CAD or touching the default log store.
$assembly = [Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $AssemblyPath).Path)
$folder = (New-Item -ItemType Directory -Path $WorkDirectory).FullName
Add-Type -TypeDefinition @"
using System;
using System.IO;
using System.Reflection;

public static class SaveFailureProbe
{
    public static void Check(Assembly assembly, string folder)
    {
        var path = Path.Combine(folder, "existing.json");
        File.WriteAllText(path, "original");
        var write = assembly.GetType("BeamNG.Cad.Preparation.SavedFile", true).GetMethod("Write");
        var original = new InvalidDataException("synthetic serialization failure");
        string scratch = null;
        Action<Stream> fail = stream => {
            scratch = ((FileStream)stream).Name;
            stream.WriteByte(42);
            stream.Dispose();
            File.SetAttributes(scratch, FileAttributes.ReadOnly);
            throw original;
        };
        try
        {
            try { write.Invoke(null, new object[] { path, fail }); throw new Exception("Save succeeded"); }
            catch (TargetInvocationException error)
            {
                if (!Object.ReferenceEquals(error.InnerException, original)) throw;
            }
            if (File.ReadAllText(path) != "original" || File.Exists(path + ".bak") || !File.Exists(scratch))
                throw new Exception("Unexpected publication or cleanup");
        }
        finally
        {
            if (scratch != null && File.Exists(scratch)) File.SetAttributes(scratch, FileAttributes.Normal);
        }
    }
}
"@
$log = $assembly.GetType('BeamNG.Cad.Diagnostics.DiagnosticLog', $true)
$slot = $log.GetField('session', [Reflection.BindingFlags]'NonPublic, Static')
$logs = Join-Path $folder 'logs'
$session = $assembly.GetType('BeamNG.Cad.Diagnostics.DiagnosticSession', $true).GetMethod('Start').Invoke($null, @([string]$logs, $null))
$slot.SetValue($null, $session)
try { [SaveFailureProbe]::Check($assembly, $folder) }
finally { $slot.SetValue($null, $null); $session.Dispose() }
$records = Get-ChildItem -LiteralPath $logs -Recurse -Filter '*.jsonl' | Get-Content | ForEach-Object { $_ | ConvertFrom-Json }
$events = @($records | Where-Object operation -eq 'SavedFileWrite')
if (($events.kind -join ',') -ne 'operation_start,stage,return_code,operation_end' -or
    $events[1].stage -ne 'SerializeFile' -or $events[2].stage -ne 'CleanupTemporaryFile' -or
    $events[2].error_code -eq 0 -or $events[3].outcome -ne 'failed' -or
    $events[3].hresult -ne [IO.InvalidDataException]::new().HResult) {
    throw 'Missing or incorrect primary/cleanup failure attribution'
}
if (($records | ConvertTo-Json -Depth 8) -match 'existing.json|synthetic serialization failure') {
    throw 'Diagnostic record disclosed the fixture name or error message'
}
Write-Output 'PASS cleanup refusal preserved original exception and existing saved bytes'
