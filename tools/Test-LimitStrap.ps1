param([Parameter(Mandatory)][string]$Bundle)
$ErrorActionPreference='Stop'
. "$PSScriptRoot\Enter-DevelopmentStorage.ps1" -RunName strap-solo-native
$folder=$env:BEAMNG_CAD_RUN_ROOT
$Bundle=(Resolve-Path -LiteralPath $Bundle).Path
. "$PSScriptRoot/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name -BuildDirectory $Bundle
try {
$refs=@('System.Core','System.Windows.Forms','System.Drawing')
foreach($name in 'SolidWorks.Interop.sldworks','SolidWorks.Interop.swconst'){
    $ref=Join-Path $Bundle "$name.dll"
    [void][Reflection.Assembly]::LoadFrom($ref)
    $refs+=$ref
}
Add-Type -ReferencedAssemblies $refs -Path "$PSScriptRoot\LimitStrapFixture.cs"
$mutex=[Threading.Mutex]::new($false,'Local\MochiLimitStrapBenchmarkNative')
$watch=[Diagnostics.Stopwatch]::StartNew()
$locked=$false
try {
    try {$locked=$mutex.WaitOne()} catch [Threading.AbandonedMutexException] {$locked=$true}
    $watch.Stop()
    $watch.Elapsed.TotalSeconds | Set-Content "$folder\mutex-wait-seconds.txt"
    $app=$null
    $process=Start-OwnedSolidWorks
    try {
        $started=$process.StartTime
        "PID=$($process.Id) start=$($started.ToString('o'))" | Set-Content "$folder\owned-process.txt"
        $until=(Get-Date).AddSeconds(120)
        do {
            if($process.HasExited){throw 'Owned SolidWorks exited during startup'}
            $app=[LimitStrapFixture]::Find($process.Id)
            if(!$app){Start-Sleep -Milliseconds 500}
        } while(!$app -and (Get-Date) -lt $until)
        if(!$app){throw 'Owned SolidWorks failed to register its PID'}
        Start-Transcript -Path "$folder/native.log" | Out-Null
        [LimitStrapFixture]::Run($app,$process.Id,"$Bundle\beamng.cad.dll",$folder)
        $env:PYTHONPATH="$Bundle\FramePipeline"
        python "$PSScriptRoot\..\tests\test_limit_straps.py" --native $folder
        if($LASTEXITCODE){throw 'Bundled generation failed'}
        Set-Content -LiteralPath (Join-Path $folder 'vehicle-configuration-check.txt') -Value 'fixture'
        $fixture = Get-Content -Raw -LiteralPath (Join-Path $folder 'fixture.SLDASM.beamng-project.json') | ConvertFrom-Json
        & "$PSScriptRoot/api_campaign/Invoke-NativeCaptureMacro.ps1" -Application $app -BuildDirectory $Bundle -Document $fixture.SourceDocument -Configuration $fixture.Components[0].Configuration -RunDirectory $folder
    } catch {
        $_.Exception.ToString() | Set-Content "$folder/native-error.txt"
        throw
    } finally {
        try { Stop-Transcript | Out-Null } catch {}
        if($app){
            try {
                if($app.GetProcessID() -eq $process.Id){[LimitStrapFixture]::Finish($app)}
                else {Write-Warning 'Refusing to close a SolidWorks session owned by another process.'}
            } catch {Write-Warning $_}
        }
        if(!$process.WaitForExit(30000) -and !$process.HasExited){
            if($process.StartTime -ne $started){throw 'Owned process identity changed'}
            try {$process.Kill()} catch {if(!$process.HasExited){throw}}
            if(!$process.WaitForExit(10000)){throw 'Owned SolidWorks process failed to exit'}
        }
        "exited=$($process.HasExited)" | Add-Content "$folder\owned-process.txt"
    }
} finally {
    if($locked){$mutex.ReleaseMutex()}
    $mutex.Dispose()
}
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
