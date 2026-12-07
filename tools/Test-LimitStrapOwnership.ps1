param([Parameter(Mandatory)][string]$WorkDirectory)
$ErrorActionPreference='Stop'
$root=(New-Item -ItemType Directory -Path $WorkDirectory).FullName

# Exercise the production ownership try/finally with inert app/process doubles.
# No SolidWorks assembly, COM object or native process is used by this fixture.
$tokens=$null; $parseErrors=$null
$ast=[Management.Automation.Language.Parser]::ParseFile(
    (Join-Path $PSScriptRoot 'Test-LimitStrap.ps1'),[ref]$tokens,[ref]$parseErrors)
if ($parseErrors.Count) { throw ($parseErrors | Out-String) }
$ownedTry=$ast.Find({
    param($node)
    $node -is [Management.Automation.Language.TryStatementAst] -and $null -ne $node.Body.Find({
        param($child)
        $child -is [Management.Automation.Language.CommandAst] -and $child.GetCommandName() -eq 'Start-Process'
    },$false)
},$true)
if ($null -eq $ownedTry) { throw 'Cannot find the production owned-process scope.' }
$operation=[scriptblock]::Create($ownedTry.Extent.Text)

Add-Type -TypeDefinition @'
using System;
public sealed class StrapOwnershipApp {
    public int ProcessId;
    public int ExitCalls;
    public int IdentityReads;
    public bool Unreadable;
    public int GetProcessID() {
        IdentityReads++;
        if (Unreadable) throw new InvalidOperationException("Application identity unavailable");
        return ProcessId;
    }
    public void ExitApp() { ExitCalls++; }
}
public sealed class StrapOwnershipProcess {
    public int Id;
    public DateTime StartTime = DateTime.UtcNow;
    public bool HasExited;
    public int KillCalls;
    public StrapOwnershipApp App;
    public bool WaitForExit(int timeout) {
        if (App.ExitCalls > 0) HasExited = true;
        return HasExited;
    }
    public void Kill() { KillCalls++; HasExited = true; }
}
public static class LimitStrapFixture {
    public static StrapOwnershipApp NextApp;
    public static int FindCalls;
    public static object Find(int pid) { FindCalls++; return NextApp; }
    public static void Run(object app, int pid, string dll, string folder) {
        throw new InvalidOperationException("Offline fixture stop");
    }
    public static void Finish(object app) { ((StrapOwnershipApp)app).ExitApp(); }
}
'@

function CheckCase($case) {
    $folder=(New-Item -ItemType Directory -Path (Join-Path $root $case)).FullName
    $Bundle=$root
    $foreign=[StrapOwnershipApp]::new(); $foreign.ProcessId=202
    $owned=[StrapOwnershipApp]::new(); $owned.ProcessId=101
    $ownedProcess=[StrapOwnershipProcess]::new()
    $ownedProcess.Id=101; $ownedProcess.App=$owned
    $ownedProcess.HasExited=$case -eq 'early-exit'
    $foreign.Unreadable=$case -eq 'unreadable-process'
    [LimitStrapFixture]::NextApp=if ($case -eq 'owned-process') { $owned } else { $foreign }
    [LimitStrapFixture]::FindCalls=0

    # A caller's app must never become the cleanup target if startup exits before Find.
    $app=$foreign
    $locked=$false
    $mutex=[Threading.Mutex]::new($false)
    $watch=[Diagnostics.Stopwatch]::StartNew()
    function Start-Process {
        param($FilePath,$ArgumentList,$WindowStyle,[switch]$PassThru)
        $ownedProcess
    }
    function Start-Transcript { param($Path) }
    function Stop-Transcript {}
    function Start-Sleep { throw 'Unexpected startup wait in offline fixture.' }
    $expected=if ($case -eq 'early-exit') { 'Owned SolidWorks exited during startup' } else { 'Offline fixture stop' }
    try { & $operation; throw 'Expected the isolated startup/test failure.' }
    catch { if ($_.Exception.GetBaseException().Message -ne $expected) { throw } }

    if ($foreign.ExitCalls -ne 0) { throw "$case closed the caller's unrelated application." }
    if ($case -eq 'early-exit' -and ([LimitStrapFixture]::FindCalls -ne 0 -or $foreign.IdentityReads -ne 0)) {
        throw 'Early exit unexpectedly reached application lookup or an inherited app.'
    }
    $expectedExits=if ($case -eq 'owned-process') { 1 } else { 0 }
    $expectedKills=if ($case -in 'wrong-process','unreadable-process') { 1 } else { 0 }
    if ($owned.ExitCalls -ne $expectedExits -or $ownedProcess.KillCalls -ne $expectedKills -or !$ownedProcess.HasExited) {
        throw "$case did not preserve owned-process cleanup."
    }
    Write-Output "PASS $case closes only the verified owned application/process"
}

foreach ($case in 'early-exit','wrong-process','unreadable-process','owned-process') { CheckCase $case }
