<#
.SYNOPSIS
Extract the MSI and check its offline handbook, or exercise the install lifecycle on a clean Windows runner.
#>
param(
    [Parameter(Mandatory)][string]$Package,
    [Parameter(Mandatory)][string]$WorkDirectory,
    [switch]$InstallOnCleanMachine,
    [string]$PreviousPackage
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot/../tools/SolidWorksSlot.ps1"
$BeamNGSolidWorksLease = if ($InstallOnCleanMachine) { Enter-SolidWorksSlot -Purpose $MyInvocation.MyCommand.Name }
try {
$Package = (Resolve-Path -LiteralPath $Package).Path
if (Test-Path -LiteralPath $WorkDirectory) { throw 'Use a fresh installer test directory.' }
$work = (New-Item $WorkDirectory -ItemType Directory).FullName
function Invoke-Msi([string]$step, [string]$arguments) {
    $log = Join-Path $work "$step.log"
    $process = Start-Process msiexec.exe -ArgumentList "$arguments /qn /norestart /l*v `"$log`"" -WindowStyle Hidden -PassThru -Wait
    if ($process.ExitCode -ne 0) { throw "$step failed with Windows Installer code $($process.ExitCode). See $log" }
}
function Test-Handbook([string]$executable) {
    $start = [Diagnostics.ProcessStartInfo]::new($executable, '--no-browser')
    $start.UseShellExecute = $false
    $start.CreateNoWindow = $true
    $start.RedirectStandardOutput = $true
    $process = [Diagnostics.Process]::Start($start)
    try {
        $line = $process.StandardOutput.ReadLineAsync()
        if (!$line.Wait(15000) -or !$line.Result) { throw 'Handbook failed to start.' }
        $address = [regex]::Match($line.Result, 'http://127\.0\.0\.1:\d+/').Value
        if (!$address) { throw "Unexpected handbook address in $($line.Result)" }
        $page = Invoke-WebRequest ($address + 'start/install/') -UseBasicParsing
        if ($page.Content -notmatch 'Offline handbook and local web server') { throw 'Packaged install page missing.' }
        $index = Invoke-RestMethod ($address + 'pagefind/pagefind-entry.json')
        if (!$index.languages.en.page_count) { throw 'Packaged search index missing.' }
        $search = Invoke-WebRequest ($address + 'pagefind/pagefind.js') -UseBasicParsing
        if ($search.StatusCode -ne 200) { throw 'Packaged search client missing.' }
        foreach ($notice in 'LICENSE','LICENSE-vscode-ripgrep') {
            $response = Invoke-WebRequest ($address + 'licenses/pagefind/' + $notice) -UseBasicParsing
            if ($response.RawContentLength -le 0) { throw "Empty packaged Pagefind notice: $notice" }
        }
        Write-Output "PASS local handbook and search index ($($index.languages.en.page_count) pages)"
    } finally {
        if (!$process.HasExited) { $process.Kill(); $process.WaitForExit() }
        $process.Dispose()
    }
}
if (!$InstallOnCleanMachine) {
    $image = Join-Path $work 'image'
    Invoke-Msi 'extract' "/a `"$Package`" TARGETDIR=`"$image`""
    $server = @(Get-ChildItem -LiteralPath $image -Filter 'BeamNG.cad.Handbook.exe' -Recurse)
    if ($server.Count -ne 1) { throw 'Missing handbook feature in MSI.' }
    Test-Handbook $server[0].FullName
    return
}
$install = Join-Path $env:ProgramFiles 'BeamNG.cad'
$guid = '{CC0A1EB8-E2C8-435C-BFFE-A3A0DCBC4A60}'
$addin = "HKLM:\SOFTWARE\SolidWorks\Addins\$guid"
$com = "HKLM:\Software\Classes\CLSID\$guid"
$shortcut = Join-Path ([Environment]::GetFolderPath('CommonPrograms')) 'BeamNG.cad Handbook.lnk'
foreach ($path in @($install, $addin, $com, "HKCU:\Software\Classes\CLSID\$guid", $shortcut)) {
    if (Test-Path -LiteralPath $path) { throw "Lifecycle check requires a clean runner. Found $path" }
}
$current = if ($PreviousPackage) { (Resolve-Path -LiteralPath $PreviousPackage).Path } else { $Package }
$installed = $false
try {
    Invoke-Msi 'install' "/i `"$current`""
    $installed = $true
    $server = Join-Path $install 'BeamNG.cad.Handbook.exe'
    $dll = Join-Path $install 'beamng.cad.dll'
    if (!(Test-Path $dll) -or !(Test-Path $addin) -or (Test-Path $server)) { throw 'Default feature selection failed.' }
    if (([uri](Get-ItemProperty "$com\InprocServer32").CodeBase).LocalPath -ne $dll) { throw 'Incorrect installed COM path.' }
    $worker = Join-Path $install 'FramePipeline\calibration_worker.py'
    if (!(Test-Path -LiteralPath $worker)) { throw 'Missing installed calibration worker.' }
    Invoke-Msi 'add-handbook' "/i `"$current`" ADDLOCAL=Handbook"
    if (!(Test-Path -LiteralPath $shortcut)) { throw 'Missing handbook shortcut.' }
    if ($PreviousPackage) {
        Invoke-Msi 'upgrade' "/i `"$Package`""
        $current = $Package
    }
    Test-Handbook $server
    Remove-Item -LiteralPath $worker
    Invoke-Msi 'repair' "/fp `"$current`""
    if (!(Test-Path -LiteralPath $worker)) { throw 'Repair did not restore the worker.' }
    Invoke-Msi 'remove-handbook' "/i `"$current`" REMOVE=Handbook"
    if ((Test-Path $server) -or (Test-Path $shortcut) -or !(Test-Path $dll)) { throw 'Handbook feature removal failed.' }
} finally {
    if ($installed) { Invoke-Msi 'uninstall' "/x `"$current`"" }
}
foreach ($path in @($dll, $addin, $com, $server, $shortcut)) {
    if (Test-Path -LiteralPath $path) { throw "Uninstall left $path" }
}
Write-Output 'PASS Windows Installer lifecycle'
} finally { Exit-SolidWorksSlot $BeamNGSolidWorksLease }
