<#
.SYNOPSIS
Install the local scheduled task that publishes Mochi campaign evidence to the private dashboard.
#>
$ErrorActionPreference = 'Stop'
$name = 'Mochi campaign dashboard publisher'
$account = [Security.Principal.WindowsIdentity]::GetCurrent().Name
$exe = & python -c "from pathlib import Path; import sys; print(Path(sys.executable).with_name('pythonw.exe'))"
if ($LASTEXITCODE -ne 0 -or !(Test-Path -LiteralPath $exe -PathType Leaf)) {
    throw 'The dashboard requires the windowless executable from the installed Python interpreter.'
}
$arguments = '-B "' + $PSScriptRoot + '\background.pyw"'
$action = New-ScheduledTaskAction -Execute $exe -Argument $arguments
$login = New-ScheduledTaskTrigger -AtLogOn -User $account
$retry = New-ScheduledTaskTrigger -Once -At (Get-Date).AddMinutes(1) -RepetitionInterval (New-TimeSpan -Minutes 1)
$settings = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$principal = New-ScheduledTaskPrincipal -UserId $account -LogonType Interactive -RunLevel Limited
$existing = Get-ScheduledTask -TaskPath '\' -TaskName $name -ErrorAction SilentlyContinue
if ($existing) {
    $legacyArgs = '-NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File "' + $PSScriptRoot + '\Start-Publisher.ps1"'
    $shell = "$env:SystemRoot\System32\WindowsPowerShell\v1.0\powershell.exe"
    $oldAction = $existing.Actions
    if ($oldAction.Count -eq 1 -and $oldAction.Execute -eq $shell -and $oldAction.Arguments -eq $legacyArgs) {
        # Some Windows hosts leave native children alive when a scheduled shell stops.
        $parents = Get-CimInstance Win32_Process -Filter "Name='powershell.exe'" |
            Where-Object { $_.CommandLine -and $_.CommandLine.EndsWith($legacyArgs) }
        $oldChildren = foreach ($parent in $parents) {
            Get-CimInstance Win32_Process -Filter "ParentProcessId=$($parent.ProcessId)" |
                Where-Object { $_.Name -like 'python*.exe' -and $_.CommandLine.EndsWith('"' + $PSScriptRoot + '\publish.py"') }
        }
        if ($existing.State -eq 'Running') { Stop-ScheduledTask -InputObject $existing }
        foreach ($child in $oldChildren) {
            $current = Get-CimInstance Win32_Process -Filter "ProcessId=$($child.ProcessId)"
            if ($current -and $current.CreationDate -eq $child.CreationDate -and $current.CommandLine -eq $child.CommandLine) {
                Stop-Process -Id $child.ProcessId
            }
        }
    } elseif ($oldAction.Count -ne 1 -or $oldAction.Arguments -ne $arguments -or [IO.Path]::GetFileName($oldAction.Execute) -ne 'pythonw.exe') {
        throw "A different task already uses the name $name."
    }
}
Register-ScheduledTask -TaskName $name -Action $action -Trigger @($login, $retry) -Settings $settings -Principal $principal -Force | Out-Null
Start-ScheduledTask -TaskName $name
Get-ScheduledTask -TaskName $name | Select-Object TaskName,State
