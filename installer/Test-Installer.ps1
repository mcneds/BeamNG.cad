<#
.SYNOPSIS
Extract the MSI and check its offline handbook, or exercise the install lifecycle on a clean Windows runner.
.DESCRIPTION
Lifecycle mode requires the candidate's adjacent build-info.json and a <fixture-basename>.build-info.json
receipt for each optional fixture. Fixtures and their receipts are created by Build-Installer.ps1.
LegacyPackage accepts only the pinned original v0.1.0 release MSI, which predates build-info.json.
Registration failure fixtures exercise rollback after Apply and immediately after legacy removal.
Native MSI Basic UI callbacks exercise consent. FullWizard also drives the actual WiX setup and
maintenance pages on an elevated disposable desktop runner. Alternate-account UAC remains a separate
interactive check. With PreviousPackage, FullWizard also verifies the current-user registration
script on a private copy of the installed build. No COM activation or CAD application is required.
#>
param(
    [Parameter(Mandatory)][string]$Package,
    [Parameter(Mandatory)][string]$WorkDirectory,
    [switch]$InstallOnCleanMachine,
    [switch]$FullWizard,
    [string]$PreviousPackage,
    [string]$SameVersionPackage,
    [string]$OtherChannelPackage,
    [string]$RerunPreviousPackage,
    [string]$RerunPackage,
    [string]$LegacyPackage,
    [string]$RegistrationFailurePackage,
    [string]$RegistrationPrearchiveFailurePackage
)
$ErrorActionPreference = 'Stop'
if ($FullWizard -and !$InstallOnCleanMachine) { throw 'FullWizard requires InstallOnCleanMachine.' }
$Package = (Resolve-Path -LiteralPath $Package).Path
if (Test-Path -LiteralPath $WorkDirectory) { throw 'Use a fresh installer test directory.' }
$work = (New-Item $WorkDirectory -ItemType Directory).FullName
function Invoke-Msi([string]$step, [string]$arguments, [string]$expectedFailure, [string]$expectedDiagnostic) {
    $log = Join-Path $work "$step.log"
    $process = Start-Process msiexec.exe -ArgumentList "$arguments /qn /norestart /l*v `"$log`"" -WindowStyle Hidden -PassThru -Wait
    try { $exitCode = $process.ExitCode } finally { $process.Dispose() }
    if ($expectedFailure) {
        $message = '(?m)^.*Product: [^\r\n]* -- ' + [regex]::Escape($expectedFailure) + '\s*$'
        if ($exitCode -ne 1603 -or [IO.File]::ReadAllText($log) -cnotmatch $message) {
            throw "$step did not reject the package with Windows Installer code 1603 and the expected message '$expectedFailure' (actual code $exitCode). See $log"
        }
    } elseif ($expectedDiagnostic) {
        if ($exitCode -ne 1603 -or ![IO.File]::ReadAllText($log).Contains($expectedDiagnostic)) {
            throw "$step did not fail with Windows Installer code 1603 and diagnostic '$expectedDiagnostic' (actual code $exitCode). See $log"
        }
    } elseif ($exitCode -ne 0) {
        throw "$step failed with Windows Installer code $exitCode. See $log"
    }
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
        $page = Invoke-WebRequest ($address + 'start/install/') -UseBasicParsing -TimeoutSec 30
        if ($page.Content -notmatch 'Offline handbook and local web server') { throw 'Packaged install page missing.' }
        $index = Invoke-RestMethod ($address + 'pagefind/pagefind-entry.json') -TimeoutSec 30
        if (!$index.languages.en.page_count) { throw 'Packaged search index missing.' }
        $search = Invoke-WebRequest ($address + 'pagefind/pagefind.js') -UseBasicParsing -TimeoutSec 30
        if ($search.StatusCode -ne 200) { throw 'Packaged search client missing.' }
        foreach ($notice in 'LICENSE','LICENSE-vscode-ripgrep') {
            $response = Invoke-WebRequest ($address + 'licenses/pagefind/' + $notice) -UseBasicParsing -TimeoutSec 30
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
if (![Environment]::Is64BitProcess) { throw 'Run the lifecycle check in 64-bit PowerShell.' }
. (Join-Path $PSScriptRoot 'Test-InstallerWizard.ps1')
if ($FullWizard) { Assert-FullWizardRunner }
$channels = @{
    release = @{ ProductName = 'BeamNG.cad'; UpgradeCode = '{40A6355E-E55E-4EBD-9421-04DB79F1EE98}' }
    development = @{ ProductName = 'BeamNG.cad Development'; UpgradeCode = '{90A498C5-0BB0-4869-BDD2-63C4949B7DD4}' }
}
$buildInfoFields = @(
    'schema_version', 'channel', 'purpose', 'version', 'product_name', 'upgrade_code', 'build_id',
    'source_commit', 'source_ref', 'source_dirty', 'run_id', 'run_number', 'run_attempt', 'run_url',
    'pull_request', 'pull_request_head', 'artifact_name', 'msi_name'
)
# The distribution receipt may add msi_sha256 after packaging; that self-referential field is not installed.
function Release-ComObject($value) {
    if ($null -ne $value -and [Runtime.InteropServices.Marshal]::IsComObject($value)) {
        [void][Runtime.InteropServices.Marshal]::FinalReleaseComObject($value)
    }
}
function ConvertTo-ProductGuid([string]$value) {
    return ([guid]$value).ToString('B').ToUpperInvariant()
}
function Read-Package([string]$path, [switch]$Fixture, [switch]$Legacy) {
    $path = (Resolve-Path -LiteralPath $path).Path
    $receipt = $null
    if ($Legacy) {
        $legacyHash = '4f61f64d0a9d863f78ccdcfc44ec2a4075aaa935caaa83852915fb3fb8965a56'
        if ((Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $legacyHash) {
            throw 'LegacyPackage must be the original v0.1.0 release MSI with the pinned SHA256.'
        }
    } else {
        $receiptName = if ($Fixture) { [IO.Path]::GetFileNameWithoutExtension($path) + '.build-info.json' } else { 'build-info.json' }
        $receiptPath = Join-Path (Split-Path $path -Parent) $receiptName
        $receipt = Get-Content -LiteralPath $receiptPath -Raw | ConvertFrom-Json
        $missing = @($buildInfoFields | Where-Object { $_ -notin $receipt.PSObject.Properties.Name })
        $extra = @($receipt.PSObject.Properties.Name | Where-Object { $_ -notin ($buildInfoFields + 'msi_sha256') })
        if ($missing.Count -or $extra.Count -or $receipt.schema_version -ne 1 -or $receipt.channel -notin $channels.Keys) {
            throw "Invalid build-info receipt: $receiptPath"
        }
        if ($receipt.PSObject.Properties.Name -contains 'msi_sha256') {
            if ($receipt.msi_sha256 -notmatch '^[0-9a-fA-F]{64}$' -or (Get-FileHash -LiteralPath $path -Algorithm SHA256).Hash -ne $receipt.msi_sha256) {
                throw "MSI hash does not match $receiptPath"
            }
        }
    }
    $installer = $database = $view = $record = $null
    $properties = @{}
    try {
        $installer = New-Object -ComObject WindowsInstaller.Installer
        $database = $installer.GetType().InvokeMember('OpenDatabase', 'InvokeMethod', $null, $installer, @($path, 0))
        $view = $database.GetType().InvokeMember('OpenView', 'InvokeMethod', $null, $database, @('SELECT `Property`, `Value` FROM `Property`'))
        $view.GetType().InvokeMember('Execute', 'InvokeMethod', $null, $view, $null) | Out-Null
        while ($null -ne ($record = $view.GetType().InvokeMember('Fetch', 'InvokeMethod', $null, $view, $null))) {
            try {
                $name = $record.GetType().InvokeMember('StringData', 'GetProperty', $null, $record, @(1))
                $properties[$name] = $record.GetType().InvokeMember('StringData', 'GetProperty', $null, $record, @(2))
            } finally { Release-ComObject $record; $record = $null }
        }
    } finally {
        try {
            if ($null -ne $view) { $view.GetType().InvokeMember('Close', 'InvokeMethod', $null, $view, $null) | Out-Null }
        } finally {
            Release-ComObject $record
            Release-ComObject $view
            Release-ComObject $database
            Release-ComObject $installer
        }
    }
    foreach ($name in 'ProductName', 'ProductVersion', 'ProductCode', 'UpgradeCode') {
        if (!$properties[$name]) { throw "Missing MSI property $name in $path" }
    }
    $channelName = if ($Legacy) { 'release' } else { $receipt.channel }
    $channel = $channels[$channelName]
    if ($Legacy) {
        if ($properties.ProductName -cne $channel.ProductName -or $properties.ProductVersion -cne '0.1.0' -or
            (ConvertTo-ProductGuid $properties.UpgradeCode) -ne $channel.UpgradeCode) {
            throw "Legacy MSI identity does not match the original v0.1.0 release: $path"
        }
    } else {
        if ($properties.ProductName -cne $channel.ProductName -or $receipt.product_name -cne $properties.ProductName -or
            $receipt.version -cne $properties.ProductVersion -or $receipt.msi_name -cne [IO.Path]::GetFileName($path) -or
            (ConvertTo-ProductGuid $properties.UpgradeCode) -ne $channel.UpgradeCode -or
            (ConvertTo-ProductGuid $receipt.upgrade_code) -ne $channel.UpgradeCode) {
            throw "MSI identity does not match its channel and build-info receipt: $path"
        }
    }
    return [pscustomobject]@{
        Path = $path; ProductName = $properties.ProductName; Version = [version]$properties.ProductVersion
        ProductVersion = $properties.ProductVersion; ProductCode = ConvertTo-ProductGuid $properties.ProductCode
        UpgradeCode = $channel.UpgradeCode; Channel = $channelName; BuildInfo = $receipt; Legacy = [bool]$Legacy
    }
}
function Get-RegisteredProducts {
    $installer = $related = $null
    $seen = @{}
    try {
        $installer = New-Object -ComObject WindowsInstaller.Installer
        foreach ($channel in $channels.Keys) {
            try {
                $related = $installer.GetType().InvokeMember('RelatedProducts', 'GetProperty', $null, $installer, @($channels[$channel].UpgradeCode))
                if ($null -eq $related) { continue }
                $count = $related.GetType().InvokeMember('Count', 'GetProperty', $null, $related, $null)
                for ($index = 0; $index -lt $count; $index++) {
                    $code = ConvertTo-ProductGuid ($related.GetType().InvokeMember('Item', 'GetProperty', $null, $related, @($index)))
                    $seen[$code] = $true
                    [pscustomobject]@{ ProductCode = $code; Channel = $channel }
                }
            } finally { Release-ComObject $related; $related = $null }
        }
        # Also query each known ProductCode directly: a broken UpgradeCode association must not hide an orphan.
        foreach ($packageInfo in $packages) {
            if (!$seen.ContainsKey($packageInfo.ProductCode)) {
                $state = $installer.GetType().InvokeMember('ProductState', 'GetProperty', $null, $installer, @($packageInfo.ProductCode))
                if ($state -ne -1) { [pscustomobject]@{ ProductCode = $packageInfo.ProductCode; Channel = 'orphaned' } }
            }
        }
    } finally { Release-ComObject $installer }
}
$install = Join-Path $env:ProgramFiles 'BeamNG.cad'
$guid = '{CC0A1EB8-E2C8-435C-BFFE-A3A0DCBC4A60}'
$addin = "HKLM:\SOFTWARE\SolidWorks\Addins\$guid"
$com = "HKLM:\Software\Classes\CLSID\$guid"
$progId = 'HKLM:\Software\Classes\BeamNG.Cad.MainSwAddIn'
$userCom = "HKCU:\Software\Classes\CLSID\$guid"
$userProgId = 'HKCU:\Software\Classes\BeamNG.Cad.MainSwAddIn'
$registrationStore = 'SOFTWARE\BeamNG.cad\InstallerRegistration'
$registrationStatus = 'SOFTWARE\BeamNG.cad\InstallerRegistrationStatus'
$registrationRoots = @(
    @{ Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; Path = "Software\Classes\CLSID\$guid" },
    @{ Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; Path = 'Software\Classes\BeamNG.Cad.MainSwAddIn' },
    @{ Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; Path = "SOFTWARE\SolidWorks\Addins\$guid" },
    @{ Hive = [Microsoft.Win32.RegistryHive]::CurrentUser; Path = "Software\Classes\CLSID\$guid" },
    @{ Hive = [Microsoft.Win32.RegistryHive]::CurrentUser; Path = 'Software\Classes\BeamNG.Cad.MainSwAddIn' }
)
$registrationFixtureOwned = $false
$registrationLinkActive = $false
$registrationWizardCleanupUnsafe = $false
$shortcut = Join-Path ([Environment]::GetFolderPath('CommonPrograms')) 'BeamNG.cad Handbook.lnk'
$server = Join-Path $install 'BeamNG.cad.Handbook.exe'
$dll = Join-Path $install 'beamng.cad.dll'
$worker = Join-Path $install 'FramePipeline\calibration_worker.py'
$installedInfo = Join-Path $install 'build-info.json'
function Assert-CleanMachine {
    $products = @(Get-RegisteredProducts)
    if ($products.Count) { throw "Expected no registered BeamNG.cad products; found $($products.ProductCode -join ', ')." }
    foreach ($path in @($install, $addin, $com, $progId, $userCom, $userProgId, $shortcut)) {
        if (Test-Path -LiteralPath $path) { throw "Lifecycle check requires a clean runner. Found $path" }
    }
}
function Assert-Installed($expected, [bool]$handbook, [switch]$AllowDeveloperRegistration) {
    # RelatedProducts includes advertised registrations, so an orphan cannot be hidden by an intact payload.
    $products = @(Get-RegisteredProducts)
    if ($products.Count -ne 1 -or $products[0].ProductCode -ne $expected.ProductCode -or $products[0].Channel -ne $expected.Channel) {
        throw "Expected only $($expected.ProductCode) ($($expected.Channel)); registered products: $($products.ProductCode -join ', ')."
    }
    $installer = $null
    try {
        $installer = New-Object -ComObject WindowsInstaller.Installer
        $state = $installer.GetType().InvokeMember('ProductState', 'GetProperty', $null, $installer, @($expected.ProductCode))
        $name = $installer.GetType().InvokeMember('ProductInfo', 'GetProperty', $null, $installer, @($expected.ProductCode, 'ProductName'))
        $version = $installer.GetType().InvokeMember('ProductInfo', 'GetProperty', $null, $installer, @($expected.ProductCode, 'VersionString'))
        if ($state -ne 5 -or $name -cne $expected.ProductName -or $version -cne $expected.ProductVersion) {
            throw "Installed Windows Installer identity does not match $($expected.Path)."
        }
    } finally { Release-ComObject $installer }
    foreach ($path in @($dll, $worker)) {
        if (!(Test-Path -LiteralPath $path)) { throw "Missing installed file or registration: $path" }
    }
    if (!$AllowDeveloperRegistration) {
        foreach ($path in @($addin, $com, $progId)) {
            if (!(Test-Path -LiteralPath $path)) { throw "Missing installed registration: $path" }
        }
        if ((Test-Path -LiteralPath $userCom) -or (Test-Path -LiteralPath $userProgId)) { throw 'Installation left a per-user COM override.' }
        if (([uri](Get-ItemProperty -LiteralPath "$com\InprocServer32").CodeBase).LocalPath -ne $dll) {
            throw 'Incorrect installed COM path.'
        }
    }
    if ((Test-Path -LiteralPath $server) -ne $handbook -or (Test-Path -LiteralPath $shortcut) -ne $handbook) {
        throw "Handbook feature selection does not match the expected state ($handbook)."
    }
    if ($expected.Legacy) {
        if (Test-Path -LiteralPath $installedInfo) { throw 'The original v0.1.0 release must not have installed build-info.json.' }
        return
    }
    if (!(Test-Path -LiteralPath $installedInfo)) { throw "Missing installed build-info receipt: $installedInfo" }
    $actual = Get-Content -LiteralPath $installedInfo -Raw | ConvertFrom-Json
    if (@(Compare-Object -ReferenceObject $buildInfoFields -DifferenceObject @($actual.PSObject.Properties.Name) -CaseSensitive).Count) {
        throw 'Installed build-info.json has unexpected or missing fields.'
    }
    foreach ($field in $buildInfoFields) {
        $expectedValue = ConvertTo-Json -InputObject $expected.BuildInfo.$field -Compress -Depth 10
        $actualValue = ConvertTo-Json -InputObject $actual.$field -Compress -Depth 10
        if ($actualValue -cne $expectedValue) { throw "Installed build-info.json field '$field' differs from $($expected.Path)." }
    }
}
function Get-InstallationSnapshot {
    foreach ($item in Get-ChildItem -LiteralPath $install -Recurse -Force | Sort-Object FullName) {
        $relative = $item.FullName.Substring($install.Length)
        if ($item.PSIsContainer) { "D|$relative" }
        else { "F|$relative|$((Get-FileHash -LiteralPath $item.FullName -Algorithm SHA256).Hash)" }
    }
    if (Test-Path -LiteralPath $shortcut) { "S|$((Get-FileHash -LiteralPath $shortcut -Algorithm SHA256).Hash)" }
    foreach ($root in @($addin, $com, $progId)) {
        foreach ($key in (@(Get-Item -LiteralPath $root) + @(Get-ChildItem -LiteralPath $root -Recurse) | Sort-Object Name)) {
            try {
                "K|$($key.Name)"
                foreach ($name in $key.GetValueNames() | Sort-Object) {
                    $value = ConvertTo-Json -InputObject $key.GetValue($name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames) -Compress
                    "V|$($key.Name)|$name|$($key.GetValueKind($name))|$value"
                }
            } finally { $key.Close() }
        }
    }
}
function Assert-Rejected([string]$step, $rejected, $installed, [bool]$handbook, [string]$message) {
    $before = @(Get-InstallationSnapshot)
    Invoke-Msi $step "/i `"$($rejected.Path)`"" $message
    Assert-Installed $installed $handbook
    $after = @(Get-InstallationSnapshot)
    if (@(Compare-Object -ReferenceObject $before -DifferenceObject $after -CaseSensitive).Count) {
        throw "$step changed installed files or registry values despite rejecting the package."
    }
    Write-Output "PASS $step rejected without changing the installed product"
}

function Get-RegistryKeySnapshot([Microsoft.Win32.RegistryKey]$key, [string]$path, [switch]$IncludeSecurity) {
    # One canonical row per key/value retains empty keys, unnamed values and registry kinds.
    [ordered]@{ key = $path } | ConvertTo-Json -Compress
    $link = [BeamngInstallerTests.NativeRegistrySnapshot]::ReadLink($key, $path)
    if ($IncludeSecurity -or $null -ne $link) {
        [ordered]@{ key = $path; security = [BeamngInstallerTests.NativeRegistrySnapshot]::ReadSecurity($key, $path) } | ConvertTo-Json -Compress
    }
    if ($null -ne $link) {
        # A link is a leaf. Capture the source value, never the target or its children.
        [ordered]@{ key = $path; name = 'SymbolicLinkValue'; kind = 'REG_LINK'; type = $link.Type; value = $link.Data } | ConvertTo-Json -Compress -Depth 10
        return
    }
    foreach ($name in $key.GetValueNames() | Sort-Object) {
        [ordered]@{
            key = $path; name = $name; kind = $key.GetValueKind($name).ToString()
            value = $key.GetValue($name, $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
        } | ConvertTo-Json -Compress -Depth 10
    }
    foreach ($name in $key.GetSubKeyNames() | Sort-Object) {
        $child = [BeamngInstallerTests.NativeRegistrySnapshot]::Open($key, $name, "$path\$name")
        if ($null -eq $child) { throw "Registry key changed while reading fixture: $path\$name" }
        try { Get-RegistryKeySnapshot $child "$path\$name" -IncludeSecurity:$IncludeSecurity }
        finally { $child.Dispose() }
    }
}
function Get-RegistryTreeSnapshot([Microsoft.Win32.RegistryHive]$hive, [string]$path, [switch]$IncludeSecurity) {
    Initialize-NativeInstallerTestHelpers
    $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($hive, [Microsoft.Win32.RegistryView]::Registry64)
    $key = $null
    try {
        $key = [BeamngInstallerTests.NativeRegistrySnapshot]::Open($base, $path, "$hive\$path")
        if ($null -ne $key) { Get-RegistryKeySnapshot $key "$hive\$path" -IncludeSecurity:$IncludeSecurity }
    } finally {
        if ($null -ne $key) { $key.Dispose() }
        $base.Dispose()
    }
}
function Get-RegistrationSnapshot {
    foreach ($root in $registrationRoots) { Get-RegistryTreeSnapshot $root.Hive $root.Path }
}
function Assert-Snapshot([object[]]$expected, [object[]]$actual, [string]$step) {
    $encoding = [Text.UTF8Encoding]::new($false)
    [IO.File]::WriteAllText((Join-Path $work "$step.expected.json"), (ConvertTo-Json -InputObject @($expected) -Depth 12), $encoding)
    [IO.File]::WriteAllText((Join-Path $work "$step.actual.json"), (ConvertTo-Json -InputObject @($actual) -Depth 12), $encoding)
    if (($expected -join "`n") -cne ($actual -join "`n")) {
        throw "$step changed the expected registry keys, raw values or value kinds. See $step.expected.json and $step.actual.json in $work"
    }
}
function Assert-RegistrationSnapshot([object[]]$expected, [string]$step) {
    Assert-Snapshot $expected @(Get-RegistrationSnapshot) $step
}
function Get-RegistrationArchiveSnapshot {
    # Archive Data is the stable immutable interface; mutable ownership/journals are not compared.
    $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry64)
    $archives = $null
    try {
        $archives = $base.OpenSubKey("$registrationStore\Archives")
        if ($null -eq $archives) { return }
        foreach ($name in $archives.GetSubKeyNames() | Sort-Object) {
            $archive = $archives.OpenSubKey($name)
            try {
                $data = $archive.GetValue('Data', $null, [Microsoft.Win32.RegistryValueOptions]::DoNotExpandEnvironmentNames)
                if ($data -isnot [string] -or !$data -or $archive.GetValueKind('Data') -ne [Microsoft.Win32.RegistryValueKind]::String) {
                    throw "Invalid immutable registration archive: $name"
                }
                $sha = [Security.Cryptography.SHA256]::Create()
                try { $hash = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($data))).Replace('-', '').ToLowerInvariant() }
                finally { $sha.Dispose() }
                "$name|$hash"
            } finally { $archive.Dispose() }
        }
    } finally {
        if ($null -ne $archives) { $archives.Dispose() }
        $base.Dispose()
    }
}
function Assert-RegistrationArchives([object[]]$expected, [string]$step) {
    if (!$expected.Count) { throw "$step has no original registration archive to preserve." }
    $actual = @(Get-RegistrationArchiveSnapshot)
    Assert-Snapshot $expected $actual "$step-archives"
}
function Set-RegistrationValue([Microsoft.Win32.RegistryHive]$hive, [string]$path, [string]$name,
        $value, [Microsoft.Win32.RegistryValueKind]$kind) {
    $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($hive, [Microsoft.Win32.RegistryView]::Registry64)
    $key = $null
    try { $key = $base.CreateSubKey($path); $key.SetValue($name, $value, $kind) }
    finally { if ($null -ne $key) { $key.Dispose() }; $base.Dispose() }
}
function New-DeveloperRegistration([string]$name, [switch]$CurrentUserOnly) {
    # Only synthetic paths are registered. No fixture DLL is created or loaded.
    $source = Join-Path $work "developer fixtures\$name\missing beamng.cad.dll"
    if (Test-Path -LiteralPath $source) { throw 'The developer fixture DLL must remain absent.' }
    $codeBase = ([uri]$source).AbsoluteUri
    $class = "Software\Classes\CLSID\$guid"
    $program = 'Software\Classes\BeamNG.Cad.MainSwAddIn'
    $hives = if ($CurrentUserOnly) { @([Microsoft.Win32.RegistryHive]::CurrentUser) } else {
        @([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryHive]::CurrentUser)
    }
    foreach ($hive in $hives) {
        Set-RegistrationValue $hive $class '' 'BeamNG.Cad.MainSwAddIn' String
        Set-RegistrationValue $hive "$class\ProgId" '' 'BeamNG.Cad.MainSwAddIn' String
        Set-RegistrationValue $hive "$class\InprocServer32" '' 'mscoree.dll' String
        Set-RegistrationValue $hive "$class\InprocServer32" 'ThreadingModel' 'Both' String
        foreach ($key in @("$class\InprocServer32", "$class\InprocServer32\9.8.7.6")) {
            Set-RegistrationValue $hive $key 'Class' 'BeamNG.Cad.MainSwAddIn' String
            Set-RegistrationValue $hive $key 'Assembly' 'beamng.cad, Version=9.8.7.6, Culture=neutral, PublicKeyToken=null' String
            Set-RegistrationValue $hive $key 'RuntimeVersion' 'v4.0.30319' String
            Set-RegistrationValue $hive $key 'CodeBase' $codeBase String
        }
        Set-RegistrationValue $hive $program '' 'BeamNG.Cad.MainSwAddIn' String
        Set-RegistrationValue $hive "$program\CLSID" '' $guid String
        $values = "$class\Fixture values"
        Set-RegistrationValue $hive $values '' '' String
        Set-RegistrationValue $hive $values 'Expandable' '%TEMP%\developer path\beamng.cad.dll' ExpandString
        Set-RegistrationValue $hive $values 'Binary' ([byte[]]@(0, 1, 127, 128, 255)) Binary
        Set-RegistrationValue $hive $values 'None' ([byte[]]@(2, 0, 3)) None
        Set-RegistrationValue $hive $values 'Dword' ([int]123456789) DWord
        Set-RegistrationValue $hive $values 'Qword' ([long]4294967297) QWord
        Set-RegistrationValue $hive $values 'Multiple' ([string[]]@('first value', 'second value')) MultiString
        Set-RegistrationValue $hive $values 'Unicode' ('fixture ' + [char]0x03a9) String
        $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($hive, [Microsoft.Win32.RegistryView]::Registry64)
        try { $empty = $base.CreateSubKey("$values\Empty"); $empty.Dispose() }
        finally { $base.Dispose() }
    }
    if (!$CurrentUserOnly) {
        $native = "SOFTWARE\SolidWorks\Addins\$guid"
        Set-RegistrationValue LocalMachine $native '' ([int]0) DWord
        Set-RegistrationValue LocalMachine $native 'Title' 'Synthetic developer registration' String
        Set-RegistrationValue LocalMachine $native 'Description' $name String
    }
}
function Clear-RegistrationFixture {
    if (!$registrationFixtureOwned) { throw 'Refusing fixture cleanup without the initial clean-runner guard.' }
    if ($registrationLinkActive) { throw 'Refusing recursive fixture cleanup while a registry link is still active.' }
    if (@(Get-RegisteredProducts).Count) { throw 'Refusing to remove fixture registry state while a product is still registered.' }
    $roots = @($registrationRoots) + @(
        @{ Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; Path = $registrationStore },
        @{ Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; Path = $registrationStatus }
    )
    foreach ($root in $roots) {
        $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($root.Hive, [Microsoft.Win32.RegistryView]::Registry64)
        try { $base.DeleteSubKeyTree($root.Path, $false) }
        finally { $base.Dispose() }
    }
    Assert-CleanMachine
}
function Assert-NoInstalledPayload {
    if (@(Get-RegisteredProducts).Count -or (Test-Path -LiteralPath $install) -or (Test-Path -LiteralPath $shortcut)) {
        throw 'Expected no installed product, payload or handbook shortcut.'
    }
}
function Test-CurrentUserRegistrationRestore($previous, $candidate) {
    if (!$InstallOnCleanMachine -or !$registrationFixtureOwned -or !$previous) {
        throw 'Registration round trip requires a clean disposable lifecycle runner and an earlier package.'
    }
    Clear-RegistrationFixture
    Invoke-Msi 'checkout-install' "/i `"$($previous.Path)`""
    Assert-Installed $previous $false

    # Register the real add-in under a different path. The checkout must remain usable after MSI removal.
    $checkout = Join-Path $work 'developer checkout'
    Copy-Item -LiteralPath $install -Destination $checkout -Recurse
    $checkoutDll = Join-Path $checkout 'beamng.cad.dll'
    $digest = (Get-FileHash -LiteralPath $checkoutDll).Hash
    $register = Join-Path $PSScriptRoot '..\tools\Register-CurrentUser.ps1'
    $client = Start-Process -FilePath "$env:WINDIR\System32\WindowsPowerShell\v1.0\powershell.exe" -WindowStyle Hidden -Wait -PassThru `
        -ArgumentList "-NoProfile -NonInteractive -File `"$register`" -OutputDirectory `"$checkout`"" `
        -RedirectStandardOutput (Join-Path $work 'checkout-registration.log') -RedirectStandardError (Join-Path $work 'checkout-registration.err')
    try {
        if ($client.ExitCode -ne 0) { throw "Current-user registration failed ($($client.ExitCode)). See checkout-registration.log and .err." }
    } finally { $client.Dispose() }
    $effective = "Registry::HKEY_CLASSES_ROOT\CLSID\$guid\InprocServer32"
    if (([uri](Get-ItemProperty -LiteralPath $effective).CodeBase).LocalPath -ne $checkoutDll -or
        !(Test-Path -LiteralPath $userProgId) -or !(Test-Path -LiteralPath $userCom)) {
        throw 'The developer checkout did not become the effective current-user registration.'
    }
    $original = @(Get-RegistrationSnapshot)
    $userOnly = @(foreach ($root in $registrationRoots) {
        if ($root.Hive -eq [Microsoft.Win32.RegistryHive]::CurrentUser) { Get-RegistryTreeSnapshot $root.Hive $root.Path }
    })
    if (!$userOnly.Count) { throw 'Missing current-user registration snapshot.' }
    Invoke-Msi 'checkout-refuse' "/i `"$($candidate.Path)`"" -expectedDiagnostic $migrationConsentMessage
    Assert-Installed $previous $false -AllowDeveloperRegistration
    Assert-RegistrationSnapshot $original 'checkout-refused-unchanged'
    Invoke-Msi 'checkout-migrate' "/i `"$($candidate.Path)`" MIGRATE_DEV_REGISTRATION=1"
    Assert-Installed $candidate $false
    $archives = @(Get-RegistrationArchiveSnapshot)
    if (!$archives.Count) { throw 'Missing archive after current-user migration.' }
    Invoke-Msi 'checkout-restore' "/x $($candidate.ProductCode) RESTORE_DEV_REGISTRATION=1"
    Assert-NoInstalledPayload
    Assert-RegistrationSnapshot $userOnly 'checkout-restore-exact'
    Assert-RegistrationArchives $archives 'checkout-preserved'
    if (([uri](Get-ItemProperty -LiteralPath $effective).CodeBase).LocalPath -ne $checkoutDll -or
        (Get-FileHash -LiteralPath $checkoutDll).Hash -ne $digest) { throw 'Restored registration lost its checkout DLL.' }
    Write-Output 'PASS Register-CurrentUser.ps1 with real DLL, upgrade consent, exact user-only restore and unchanged developer DLL'
}
function Read-MsiRows([string]$path, [string]$query, [string[]]$columns) {
    $installer = $database = $view = $record = $null
    try {
        $installer = New-Object -ComObject WindowsInstaller.Installer
        $database = $installer.GetType().InvokeMember('OpenDatabase', 'InvokeMethod', $null, $installer, @($path, 0))
        $view = $database.GetType().InvokeMember('OpenView', 'InvokeMethod', $null, $database, @($query))
        $view.GetType().InvokeMember('Execute', 'InvokeMethod', $null, $view, $null) | Out-Null
        while ($null -ne ($record = $view.GetType().InvokeMember('Fetch', 'InvokeMethod', $null, $view, $null))) {
            try {
                $row = [ordered]@{}
                for ($index = 0; $index -lt $columns.Count; $index++) {
                    $row[$columns[$index]] = $record.GetType().InvokeMember('StringData', 'GetProperty', $null, $record, @($index + 1))
                }
                [pscustomobject]$row
            } finally { Release-ComObject $record; $record = $null }
        }
    } finally {
        try { if ($null -ne $view) { $view.GetType().InvokeMember('Close', 'InvokeMethod', $null, $view, $null) | Out-Null } }
        finally {
            Release-ComObject $record; Release-ComObject $view
            Release-ComObject $database; Release-ComObject $installer
        }
    }
}
function Assert-RegistrationAuthoring($packageInfo) {
    $path = $packageInfo.Path
    $actions = @{}
    foreach ($row in Read-MsiRows $path 'SELECT `Action`, `Type`, `Source`, `Target` FROM `CustomAction`' @('Action','Type','Source','Target')) {
        $actions[$row.Action] = $row
    }
    $sequence = @{}
    foreach ($row in Read-MsiRows $path 'SELECT `Action`, `Sequence` FROM `InstallExecuteSequence`' @('Action','Sequence')) {
        $sequence[$row.Action] = [int]$row.Sequence
    }
    $binary = @(Read-MsiRows $path 'SELECT `Name` FROM `Binary`' @('Name'))
    foreach ($name in 'Plan','Apply','Rollback','Commit') {
        $id = "BeamngRegistration$name"
        $action = $actions[$id]
        if ($null -eq $action -or $action.Target -cne ($name + 'Registration') -or
            ([int]$action.Type -band 0x3f) -ne 1 -or $action.Source -notin $binary.Name) {
            throw "Missing embedded registration action: $id"
        }
        if ($name -ne 'Plan' -and ([int]$action.Type -band 0xc00) -ne 0xc00) {
            throw "$id must be deferred and execute without impersonation."
        }
    }
    if (([int]$actions.BeamngRegistrationRollback.Type -band 0x100) -eq 0 -or
        ([int]$actions.BeamngRegistrationCommit.Type -band 0x200) -eq 0 -or
        $sequence.BeamngRegistrationPlan -le $sequence.InstallValidate -or
        $sequence.BeamngRegistrationPlan -ge $sequence.InstallInitialize -or
        $sequence.BeamngRegistrationRollback -le $sequence.RemoveExistingProducts -or
        $sequence.BeamngRegistrationRollback -ge $sequence.BeamngRegistrationApply -or
        $sequence.BeamngRegistrationApply -ge $sequence.InstallFinalize) {
        throw 'Registration custom actions have unsafe install/rollback ordering.'
    }
    foreach ($row in Read-MsiRows $path 'SELECT `Condition`, `Description` FROM `LaunchCondition`' @('Condition','Description')) {
        if ($row.Condition -match 'USER_CODEBASE|MACHINE_CODEBASE') { throw 'COM presence still blocks setup/maintenance before its UI.' }
    }
    $tables = @(Read-MsiRows $path 'SELECT `Name` FROM `_Tables`' @('Name'))
    if ('Registry' -in $tables.Name) {
        foreach ($row in Read-MsiRows $path 'SELECT `Component_` FROM `Registry`' @('Component')) {
            if ($row.Component -ceq 'AddinRegistration') { throw 'Declarative registry removal can clobber a later developer registration.' }
        }
    }
    Write-Output 'PASS embedded registration actions, transactional ordering and no COM-presence launch gate'
}
function Initialize-NativeInstallerTestHelpers {
    if (-not ('BeamngInstallerTests.NativePrompt' -as [type])) {
        Add-Type -TypeDefinition @'
using System;
using System.Collections.Generic;
using System.ComponentModel;
using Microsoft.Win32;
using Microsoft.Win32.SafeHandles;
using System.Runtime.InteropServices;
using System.Security.AccessControl;
using System.Text;
namespace BeamngInstallerTests {
    public sealed class RegistryLinkValue {
        public uint Type;
        public byte[] Data;
    }
    public static class NativeRegistrySnapshot {
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "RegOpenKeyExW")]
        private static extern int OpenKey(SafeRegistryHandle parent, string name, int options,
            int access, out SafeRegistryHandle result);
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "RegQueryValueExW")]
        private static extern int QueryValue(SafeRegistryHandle key, string name, IntPtr reserved,
            out uint type, byte[] data, ref uint length);
        [DllImport("advapi32.dll", EntryPoint = "RegGetKeySecurity")]
        private static extern int QuerySecurity(SafeRegistryHandle key, uint information,
            [Out] byte[] descriptor, ref uint length);
        public static RegistryKey Open(RegistryKey parent, string name, string logicalPath) {
            SafeRegistryHandle handle;
            // OPEN_LINK applies to the leaf. The normal HKCU Software/Classes OS alias
            // remains usable when opening a fixed fixture root; recursive opens use one leaf.
            int error = OpenKey(parent.Handle, name, 8, 0x20019 | 0x100, out handle);
            if (error != 0) {
                if (handle != null) handle.Dispose();
                if (error == 2 || error == 3) return null;
                throw new Win32Exception(error, "Opening registry snapshot source failed: " + logicalPath);
            }
            try { return RegistryKey.FromHandle(handle, RegistryView.Registry64); }
            catch { handle.Dispose(); throw; }
        }
        public static RegistryLinkValue ReadLink(RegistryKey key, string logicalPath) {
            uint type, length = 0;
            int error = QueryValue(key.Handle, "SymbolicLinkValue", IntPtr.Zero, out type, null, ref length);
            if (error == 2) return null;
            if (error != 0) throw new Win32Exception(error, "Reading registry link type failed: " + logicalPath);
            if (type != 6) return null;
            if (length > 65536) throw new InvalidOperationException("Registry fixture link exceeds the snapshot bound: " + logicalPath);
            var data = new byte[(int)length];
            uint expectedLength = length;
            error = QueryValue(key.Handle, "SymbolicLinkValue", IntPtr.Zero, out type, data, ref length);
            if (error != 0) throw new Win32Exception(error, "Reading registry link bytes failed: " + logicalPath);
            if (type != 6 || length != expectedLength)
                throw new InvalidOperationException("Registry link changed during snapshot: " + logicalPath);
            return new RegistryLinkValue {Type = type, Data = data};
        }
        public static string ReadSecurity(RegistryKey key, string logicalPath) {
            // Read the existing source HKEY directly. Generic GetSecurityInfo used by
            // RegistryKey.GetAccessControl can reject the fixture's cross-hive link.
            const uint information = 1 | 2 | 4; // OWNER, GROUP, DACL; no SACL privilege.
            uint length = 0;
            int error = QuerySecurity(key.Handle, information, null, ref length);
            if (error != 122 && error != 0)
                throw new Win32Exception(error, "Sizing registry source security failed: " + logicalPath + " (Win32 " + error + ": " + new Win32Exception(error).Message + ")");
            if (length == 0 || length > 65536)
                throw new InvalidOperationException("Registry source security exceeds the snapshot bound: " + logicalPath + " (bytes " + length + ")");
            var data = new byte[(int)length];
            uint expectedLength = length;
            error = QuerySecurity(key.Handle, information, data, ref length);
            if (error != 0)
                throw new Win32Exception(error, "Reading registry source security failed: " + logicalPath + " (Win32 " + error + ": " + new Win32Exception(error).Message + ")");
            if (length != expectedLength)
                throw new InvalidOperationException("Registry source security changed during snapshot: " + logicalPath);
            return new RawSecurityDescriptor(data, 0).GetSddlForm(
                AccessControlSections.Owner | AccessControlSections.Group | AccessControlSections.Access);
        }
    }
    public sealed class RegistryLinkFixture : IDisposable {
        private SafeRegistryHandle key;
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "RegCreateKeyExW")]
        private static extern int CreateKey(SafeRegistryHandle parent, string name, int reserved, string type,
            int options, int access, IntPtr security, out SafeRegistryHandle result, out int disposition);
        [DllImport("advapi32.dll", CharSet = CharSet.Unicode, EntryPoint = "RegSetValueExW")]
        private static extern int SetValue(SafeRegistryHandle key, string name, int reserved, int type, byte[] data, int length);
        [DllImport("ntdll.dll")]
        private static extern int NtDeleteKey(SafeRegistryHandle key);
        [DllImport("ntdll.dll")]
        private static extern uint RtlNtStatusToDosError(int status);
        private RegistryLinkFixture(SafeRegistryHandle handle) { key = handle; }
        public static RegistryLinkFixture Create(RegistryKey parent, string name, string target) {
            if (string.IsNullOrEmpty(name) || name.IndexOf('\\') >= 0)
                throw new ArgumentException("Fixture links must be one new leaf key.");
            SafeRegistryHandle handle;
            int disposition;
            int error = CreateKey(parent.Handle, name, 0, null, 2, 0xf003f | 0x100,
                IntPtr.Zero, out handle, out disposition); // CREATE_LINK, ALL_ACCESS, 64-bit view
            if (error != 0) {
                if (handle != null) handle.Dispose();
                throw new Win32Exception(error, "Creating fixture registry link failed.");
            }
            if (disposition != 1) {
                handle.Dispose();
                throw new InvalidOperationException("Refusing to replace an existing fixture link key.");
            }
            var fixture = new RegistryLinkFixture(handle);
            try {
                // REG_LINK contains the native path as UTF-16 without a terminating NUL.
                byte[] data = Encoding.Unicode.GetBytes(target);
                error = SetValue(handle, "SymbolicLinkValue", 0, 6, data, data.Length);
                if (error != 0) throw new Win32Exception(error, "Setting fixture registry link failed.");
                return fixture;
            } catch { fixture.Dispose(); throw; }
        }
        public void Dispose() {
            if (key == null) return;
            var handle = key;
            key = null;
            try {
                // Delete the retained source handle only. Never recurse or follow the target.
                int status = NtDeleteKey(handle);
                if (status != 0) throw new Win32Exception((int)RtlNtStatusToDosError(status), "Deleting fixture registry link failed.");
            } finally { handle.Dispose(); }
        }
    }
    public sealed class PromptResult {
        public uint ExitCode;
        public int PromptCount;
        public int UnexpectedPrompts;
        public int PromptStyleErrors;
        public int ErrorMessages;
        public string[] Messages;
    }
    public static class NativePrompt {
        [UnmanagedFunctionPointer(CallingConvention.Winapi, CharSet = CharSet.Unicode)]
        private delegate int UiHandler(IntPtr context, uint type, [MarshalAs(UnmanagedType.LPWStr)] string message);
        [DllImport("msi.dll", CharSet = CharSet.Unicode, EntryPoint = "MsiSetExternalUIW")]
        private static extern IntPtr SetHandler(UiHandler handler, uint filter, IntPtr context);
        [DllImport("msi.dll", CharSet = CharSet.Unicode, EntryPoint = "MsiSetExternalUIW")]
        private static extern IntPtr RestoreHandler(IntPtr handler, uint filter, IntPtr context);
        [DllImport("msi.dll")]
        private static extern uint MsiSetInternalUI(uint level, IntPtr window);
        [DllImport("msi.dll", CharSet = CharSet.Unicode, EntryPoint = "MsiEnableLogW")]
        private static extern uint MsiEnableLog(uint mode, string path, uint attributes);
        [DllImport("msi.dll", CharSet = CharSet.Unicode, EntryPoint = "MsiInstallProductW")]
        private static extern uint MsiInstallProduct(string package, string arguments);
        public static PromptResult Run(string package, string arguments, string log, string prompt, int answer) {
            var result = new PromptResult();
            var messages = new List<string>();
            UiHandler handler = delegate(IntPtr context, uint type, string message) {
                uint category = type & 0xff000000;
                messages.Add(type.ToString("X8") + " " + message);
                if (category == 0x00000000 || category == 0x01000000) {
                    result.ErrorMessages++;
                    return 2; // Cancel unexpected errors instead of leaving a blocking CI dialog.
                }
                if (category == 0x03000000) {
                    if ((message ?? "").IndexOf(prompt, StringComparison.Ordinal) >= 0) {
                        result.PromptCount++;
                        if ((type & 0x0f) != 3 || (type & 0x0300) != 0x0100) result.PromptStyleErrors++;
                        return answer;
                    }
                    result.UnexpectedPrompts++;
                    return 2;
                }
                if (category == 0x02000000) return 1; // Record and acknowledge warnings.
                return 0;
            };
            uint previousUi = MsiSetInternalUI(3, IntPtr.Zero); // INSTALLUILEVEL_BASIC
            IntPtr previousHandler = SetHandler(handler, 0x0f, IntPtr.Zero); // fatal/error/warning/user
            try {
                uint logging = MsiEnableLog(0x1fff, log, 2);
                if (logging != 0) throw new InvalidOperationException("MsiEnableLog failed: " + logging);
                result.ExitCode = MsiInstallProduct(package, arguments);
            } finally {
                MsiEnableLog(0, null, 0);
                RestoreHandler(previousHandler, 0, IntPtr.Zero);
                MsiSetInternalUI(previousUi, IntPtr.Zero);
                GC.KeepAlive(handler);
            }
            result.Messages = messages.ToArray();
            return result;
        }
    }
}
'@
    }
}
function Invoke-RegistrationPrompt([string]$step, $packageInfo, [string]$arguments,
        [string]$prompt, [int]$answer, [int]$expectedExit) {
    Initialize-NativeInstallerTestHelpers
    $result = [BeamngInstallerTests.NativePrompt]::Run($packageInfo.Path, $arguments,
        (Join-Path $work "$step.log"), $prompt, $answer)
    [IO.File]::WriteAllText((Join-Path $work "$step.prompt.json"), (ConvertTo-Json -InputObject $result -Depth 6), [Text.UTF8Encoding]::new($false))
    if ($result.ExitCode -ne $expectedExit -or $result.PromptCount -ne 1 -or $result.UnexpectedPrompts -ne 0 -or
        $result.PromptStyleErrors -ne 0 -or ($expectedExit -eq 0 -and $result.ErrorMessages -ne 0)) {
        throw "$step expected one default-No Yes/No/Cancel MSI USER prompt and exit $expectedExit; observed $($result.PromptCount) matching, $($result.UnexpectedPrompts) unexpected, $($result.PromptStyleErrors) invalid styles, $($result.ErrorMessages) errors and exit $($result.ExitCode). See $step.prompt.json"
    }
}

function Test-RegistrationLinkRefusal($packageInfo) {
    Initialize-NativeInstallerTestHelpers
    $cases = @(
        @{ Name = 'store'; Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; Parent = 'SOFTWARE\BeamNG.cad'; Leaf = 'InstallerRegistration' },
        @{ Name = 'status'; Hive = [Microsoft.Win32.RegistryHive]::LocalMachine; Parent = 'SOFTWARE\BeamNG.cad'; Leaf = 'InstallerRegistrationStatus' },
        @{ Name = 'user-child'; Hive = [Microsoft.Win32.RegistryHive]::CurrentUser; Parent = "Software\Classes\CLSID\$guid"; Leaf = 'Fixture link' }
    )
    foreach ($case in $cases) {
        Clear-RegistrationFixture
        New-DeveloperRegistration "registry link $($case.Name)"
        $original = @(Get-RegistrationSnapshot)
        $sentinel = 'SOFTWARE\BeamNG.cad.InstallerTests-' + [guid]::NewGuid().ToString('N')
        Set-RegistrationValue LocalMachine $sentinel '' 'Unrelated synthetic data must remain unchanged' String
        Set-RegistrationValue LocalMachine "$sentinel\Child" 'Marker' ([byte[]]@(9, 8, 7)) Binary
        $beforeSentinel = @(Get-RegistryTreeSnapshot LocalMachine $sentinel -IncludeSecurity)
        $base = [Microsoft.Win32.RegistryKey]::OpenBaseKey($case.Hive, [Microsoft.Win32.RegistryView]::Registry64)
        $parent = $link = $originalSecurity = $null
        try {
            $parent = $base.CreateSubKey($case.Parent)
            if ($case.Hive -eq [Microsoft.Win32.RegistryHive]::LocalMachine) {
                # Only a fixture-empty parent may have its ACL changed, and that ACL is restored.
                if ($parent.GetSubKeyNames().Count -or $parent.GetValueNames().Count) { throw 'Registry link fixture requires an empty BeamNG.cad parent key.' }
                $originalSecurity = $parent.GetAccessControl([Security.AccessControl.AccessControlSections]::Access)
                $writable = [Security.AccessControl.RegistrySecurity]::new()
                $writable.SetSecurityDescriptorSddlForm($originalSecurity.GetSecurityDescriptorSddlForm([Security.AccessControl.AccessControlSections]::Access))
                $users = [Security.Principal.SecurityIdentifier]::new([Security.Principal.WellKnownSidType]::BuiltinUsersSid, $null)
                $rule = [Security.AccessControl.RegistryAccessRule]::new($users, [Security.AccessControl.RegistryRights]::FullControl,
                    [Security.AccessControl.InheritanceFlags]::ContainerInherit, [Security.AccessControl.PropagationFlags]::None, [Security.AccessControl.AccessControlType]::Allow)
                $writable.AddAccessRule($rule)
                $parent.SetAccessControl($writable)
            }
            $script:registrationLinkActive = $true
            $link = [BeamngInstallerTests.RegistryLinkFixture]::Create($parent, $case.Leaf, ('\Registry\Machine\' + $sentinel))
            $withLink = @(Get-RegistrationSnapshot)
            $beforeStore = @(foreach ($path in @($registrationStore, $registrationStatus)) { Get-RegistryTreeSnapshot LocalMachine $path -IncludeSecurity })
            Invoke-Msi "registration-refuse-$($case.Name)-link" "/i `"$($packageInfo.Path)`" MIGRATE_DEV_REGISTRATION=1" -expectedDiagnostic 'Registration migration could not be completed safely'
            Assert-NoInstalledPayload
            Assert-RegistrationSnapshot $withLink "registration-$($case.Name)-link-unchanged"
            Assert-Snapshot $beforeSentinel @(Get-RegistryTreeSnapshot LocalMachine $sentinel -IncludeSecurity) "registration-$($case.Name)-sentinel-unchanged"
            $afterStore = @(foreach ($path in @($registrationStore, $registrationStatus)) { Get-RegistryTreeSnapshot LocalMachine $path -IncludeSecurity })
            Assert-Snapshot $beforeStore $afterStore "registration-$($case.Name)-store-unchanged"
        } finally {
            try {
                if ($null -ne $link) { $link.Dispose(); $script:registrationLinkActive = $false }
            } finally {
                try { if ($null -ne $originalSecurity) { $parent.SetAccessControl($originalSecurity) } }
                finally {
                    if ($null -ne $parent) { $parent.Dispose() }
                    $base.Dispose()
                    $machine = [Microsoft.Win32.RegistryKey]::OpenBaseKey([Microsoft.Win32.RegistryHive]::LocalMachine, [Microsoft.Win32.RegistryView]::Registry64)
                    try { $machine.DeleteSubKeyTree($sentinel, $false) }
                    finally { $machine.Dispose() }
                }
            }
        }
        Assert-RegistrationSnapshot $original "registration-$($case.Name)-link-removed"
    }
    Clear-RegistrationFixture
    Write-Output 'PASS planted backup/status and user-child registry links refuse migration; unrelated sentinel data, owner and ACL remain unchanged'
}

$candidate = Read-Package $Package
$previous = $sameVersion = $otherChannel = $rerunPrevious = $rerun = $null
$registrationFailure = $registrationPrearchiveFailure = $null
if ($PreviousPackage) {
    $previous = Read-Package $PreviousPackage -Fixture
    if ($previous.Channel -ne $candidate.Channel -or $previous.Version -ge $candidate.Version) { throw 'PreviousPackage must be an older version of the candidate channel.' }
}
if ($SameVersionPackage) {
    $sameVersion = Read-Package $SameVersionPackage -Fixture
    if ($sameVersion.Channel -ne $candidate.Channel -or $sameVersion.Version -ne $candidate.Version) { throw 'SameVersionPackage must match the candidate channel and version.' }
}
if ($OtherChannelPackage) {
    $otherChannel = Read-Package $OtherChannelPackage -Fixture
    if ($otherChannel.Channel -eq $candidate.Channel) { throw 'OtherChannelPackage must use the opposite channel.' }
}
if ([bool]$RerunPreviousPackage -ne [bool]$RerunPackage) { throw 'Supply both rerun fixture packages.' }
if ($RerunPackage) {
    $rerunPrevious = Read-Package $RerunPreviousPackage -Fixture
    $rerun = Read-Package $RerunPackage -Fixture
    if ($rerunPrevious.Channel -ne 'development' -or $rerun.Channel -ne 'development' -or $rerunPrevious.Version -ge $rerun.Version -or
        [int]$rerunPrevious.BuildInfo.run_attempt -ge [int]$rerun.BuildInfo.run_attempt) {
        throw 'Rerun fixtures must advance the development version and run attempt.'
    }
    foreach ($field in 'run_id', 'run_number', 'source_commit', 'source_ref') {
        if ($rerunPrevious.BuildInfo.$field -cne $rerun.BuildInfo.$field) { throw "Rerun fixtures must share $field." }
    }
}
if ($RegistrationFailurePackage) {
    $registrationFailure = Read-Package $RegistrationFailurePackage -Fixture
    if ($registrationFailure.Channel -ne $candidate.Channel -or $registrationFailure.Version -ne $candidate.Version) {
        throw 'RegistrationFailurePackage must match the candidate channel and version.'
    }
}
if ($RegistrationPrearchiveFailurePackage) {
    $registrationPrearchiveFailure = Read-Package $RegistrationPrearchiveFailurePackage -Fixture
    if ($registrationPrearchiveFailure.Channel -ne 'release' -or $registrationPrearchiveFailure.Version -le [version]'0.1.0') {
        throw 'RegistrationPrearchiveFailurePackage must be a release-channel fixture newer than v0.1.0.'
    }
}
$legacy = if ($LegacyPackage) { Read-Package $LegacyPackage -Legacy } else { $null }
$legacyDevelopment = $legacyReleaseUpgrade = $null
if ($legacy) {
    $legacyDevelopment = @($candidate, $otherChannel) | Where-Object { $null -ne $_ -and $_.Channel -eq 'development' } | Select-Object -First 1
    $legacyReleaseUpgrade = @($candidate, $otherChannel) | Where-Object { $null -ne $_ -and $_.Channel -eq 'release' -and $_.Version -gt $legacy.Version } | Select-Object -First 1
}
$packages = @($candidate, $previous, $sameVersion, $otherChannel, $rerunPrevious, $rerun, $legacy,
    $registrationFailure, $registrationPrearchiveFailure) | Where-Object { $null -ne $_ }
if (@($packages | Group-Object ProductCode | Where-Object Count -ne 1).Count) { throw 'Every lifecycle package must have a distinct ProductCode.' }
Assert-CleanMachine
foreach ($path in @($registrationStore, $registrationStatus)) {
    if (@(Get-RegistryTreeSnapshot LocalMachine $path).Count) {
        throw "Lifecycle fixtures require no existing registration backup/status store: HKLM\$path"
    }
}
$registrationFixtureOwned = $true
Assert-RegistrationAuthoring $candidate
Assert-WizardAuthoring $candidate
$current = if ($previous) { $previous } else { $candidate }
$downgradeMessage = 'A newer version of BeamNG.cad is already installed.'
$sameVersionMessage = 'This BeamNG.cad version is already installed. Use its original installer for maintenance or choose a newer build.'
$channelMessage = 'Uninstall the other BeamNG.cad channel before switching between development and release builds.'
$legacyRegistrationMessage = 'An unmanaged BeamNG.cad add-in is already registered. Unregister that build before installing this package.'
$registrationFailureMessage = 'Injected registration transaction failure.'
$migrationConsentMessage = 'Developer registration requires explicit migration consent (MIGRATE_DEV_REGISTRATION=1).'
$failure = $null
$cleanupFailures = @()
try {
    if ($legacy) {
        Invoke-Msi 'legacy-install' "/i `"$($legacy.Path)`""
        Assert-Installed $legacy $false
        Invoke-Msi 'legacy-add-handbook' "/i `"$($legacy.Path)`" ADDLOCAL=Handbook"
        Assert-Installed $legacy $true
        Remove-Item -LiteralPath $worker
        Invoke-Msi 'legacy-repair' "/fp `"$($legacy.Path)`""
        Assert-Installed $legacy $true
        Write-Output 'PASS original v0.1.0 install, handbook maintenance and missing-file repair without build-info.json'
        if ($legacyDevelopment) {
            Assert-Rejected 'legacy-reject-development' $legacyDevelopment $legacy $true $channelMessage
            Invoke-Msi 'legacy-uninstall-for-development' "/x $($legacy.ProductCode)"
            Assert-CleanMachine
            Invoke-Msi 'legacy-switch-to-development' "/i `"$($legacyDevelopment.Path)`""
            Assert-Installed $legacyDevelopment $false
            Assert-Rejected 'legacy-reject-original' $legacy $legacyDevelopment $false $legacyRegistrationMessage
            Invoke-Msi 'legacy-uninstall-development' "/x $($legacyDevelopment.ProductCode)"
            Assert-CleanMachine
            Invoke-Msi 'legacy-switch-back' "/i `"$($legacy.Path)`""
            Assert-Installed $legacy $false
            Invoke-Msi 'legacy-restore-handbook' "/i `"$($legacy.Path)`" ADDLOCAL=Handbook"
            Assert-Installed $legacy $true
            Write-Output 'PASS original v0.1.0 and development reject coexistence and switch in both directions after uninstall'
        } else {
            Write-Output 'SKIP original v0.1.0 development transition: no development package was supplied'
        }
        if ($legacyReleaseUpgrade) {
            Invoke-Msi 'legacy-release-upgrade' "/i `"$($legacyReleaseUpgrade.Path)`""
            Assert-Installed $legacyReleaseUpgrade $true
            Invoke-Msi 'legacy-uninstall-release-upgrade' "/x $($legacyReleaseUpgrade.ProductCode)"
            Assert-CleanMachine
            Write-Output 'PASS original v0.1.0 release upgrade retained the handbook, one ProductCode and current build-info.json; uninstall left a clean machine'
        } else {
            Invoke-Msi 'legacy-uninstall-original' "/x $($legacy.ProductCode)"
            Assert-CleanMachine
            Write-Output 'SKIP original v0.1.0 same-channel upgrade: no newer release package was supplied'
        }
    }
    Invoke-Msi 'install' "/i `"$($current.Path)`""
    Assert-Installed $current $false
    Invoke-Msi 'add-handbook' "/i `"$($current.Path)`" ADDLOCAL=Handbook"
    Assert-Installed $current $true
    if ($previous) {
        Invoke-Msi 'upgrade' "/i `"$($candidate.Path)`""
        $current = $candidate
        Assert-Installed $current $true
        Write-Output 'PASS upgrade left exactly one registered ProductCode and current build-info.json'
    }
    Test-Handbook $server
    Remove-Item -LiteralPath $worker
    Invoke-Msi 'repair' "/fp `"$($current.Path)`""
    Assert-Installed $current $true
    if ($previous) { Assert-Rejected 'reject-downgrade' $previous $current $true $downgradeMessage }
    if ($sameVersion) { Assert-Rejected 'reject-same-version' $sameVersion $current $true $sameVersionMessage }
    if ($otherChannel) { Assert-Rejected 'reject-other-channel' $otherChannel $current $true $channelMessage }
    Invoke-Msi 'remove-handbook' "/i `"$($current.Path)`" REMOVE=Handbook"
    Assert-Installed $current $false
    Invoke-Msi 'uninstall' "/x $($current.ProductCode)"
    Assert-CleanMachine
    if ($otherChannel) {
        Invoke-Msi 'switch-channel' "/i `"$($otherChannel.Path)`""
        Assert-Installed $otherChannel $false
        Assert-Rejected 'reject-original-channel' $candidate $otherChannel $false $channelMessage
        Invoke-Msi 'uninstall-other-channel' "/x $($otherChannel.ProductCode)"
        Assert-CleanMachine
        Invoke-Msi 'switch-channel-back' "/i `"$($candidate.Path)`""
        Assert-Installed $candidate $false
        Invoke-Msi 'uninstall-switched-channel' "/x $($candidate.ProductCode)"
        Assert-CleanMachine
        Write-Output 'PASS channel switching in both directions after uninstall'
    }
    if ($rerun) {
        Invoke-Msi 'install-rerun-previous' "/i `"$($rerunPrevious.Path)`""
        Assert-Installed $rerunPrevious $false
        Invoke-Msi 'upgrade-rerun' "/i `"$($rerun.Path)`""
        Assert-Installed $rerun $false
        Assert-Rejected 'reject-earlier-run-attempt' $rerunPrevious $rerun $false $downgradeMessage
        Invoke-Msi 'uninstall-rerun' "/x $($rerun.ProductCode)"
        Assert-CleanMachine
        Write-Output 'PASS development rerun upgraded to one ProductCode and rejected its earlier attempt'
    }

    if ($FullWizard -and $previous) { Test-CurrentUserRegistrationRestore $previous $candidate }
    # The remaining registration fixtures use synthetic paths.
    Clear-RegistrationFixture
    New-DeveloperRegistration 'original migration'
    $originalRegistration = @(Get-RegistrationSnapshot)
    $registrationCurrent = if ($previous) { $previous } else { $candidate }
    Invoke-Msi 'registration-quiet-needs-consent' "/i `"$($registrationCurrent.Path)`"" -expectedDiagnostic $migrationConsentMessage
    Assert-NoInstalledPayload
    Assert-RegistrationSnapshot $originalRegistration 'registration-quiet-refused'
    if (@(Get-RegistrationArchiveSnapshot).Count) { throw 'Refused migration created a backup transaction.' }
    foreach ($choice in @(@{ Name = 'no'; Answer = 7 }, @{ Name = 'cancel'; Answer = 2 })) {
        Invoke-RegistrationPrompt "registration-migration-$($choice.Name)" $registrationCurrent 'REBOOT=ReallySuppress' 'Migrate developer registration?' $choice.Answer 1602
        Assert-NoInstalledPayload
        Assert-RegistrationSnapshot $originalRegistration "registration-migration-$($choice.Name)-unchanged"
    }
    Invoke-RegistrationPrompt 'registration-migration-yes' $registrationCurrent 'REBOOT=ReallySuppress' 'Migrate developer registration?' 6 0
    Assert-Installed $registrationCurrent $false
    $originalArchives = @(Get-RegistrationArchiveSnapshot)
    Assert-RegistrationArchives $originalArchives 'registration-migration'
    Remove-Item -LiteralPath $worker
    Invoke-Msi 'registration-repair' "/fp `"$($registrationCurrent.Path)`""
    Assert-Installed $registrationCurrent $false
    Assert-RegistrationArchives $originalArchives 'registration-repair'
    if ($previous) {
        Invoke-Msi 'registration-upgrade-no-restore' "/i `"$($candidate.Path)`" RESTORE_DEV_REGISTRATION=1"
        $registrationCurrent = $candidate
        Assert-Installed $registrationCurrent $false
        Assert-RegistrationArchives $originalArchives 'registration-upgrade'
    }
    Invoke-Msi 'registration-uninstall-default' "/x $($registrationCurrent.ProductCode)"
    Assert-CleanMachine
    Assert-RegistrationArchives $originalArchives 'registration-default-uninstall'
    Write-Output 'PASS combined 64-bit developer migration; native MSI No/Cancel/Yes; repair/upgrade retain originals; quiet uninstall keeps backups without restoring'

    Clear-RegistrationFixture
    New-DeveloperRegistration 'declined restoration'
    Invoke-Msi 'registration-restore-no-install' "/i `"$($candidate.Path)`" MIGRATE_DEV_REGISTRATION=1"
    Assert-Installed $candidate $false
    $declinedArchives = @(Get-RegistrationArchiveSnapshot)
    Invoke-RegistrationPrompt 'registration-restore-no' $candidate 'REMOVE=ALL REBOOT=ReallySuppress' 'Restore developer registration?' 7 0
    Assert-CleanMachine
    Assert-RegistrationArchives $declinedArchives 'registration-declined-restore'

    Clear-RegistrationFixture
    New-DeveloperRegistration 'exact restoration'
    $restoreRegistration = @(Get-RegistrationSnapshot)
    Invoke-Msi 'registration-restore-install' "/i `"$($candidate.Path)`" MIGRATE_DEV_REGISTRATION=1"
    Assert-Installed $candidate $false
    $restoreArchives = @(Get-RegistrationArchiveSnapshot)
    $installedBeforeCancel = @(Get-InstallationSnapshot)
    Invoke-RegistrationPrompt 'registration-restore-cancel' $candidate 'REMOVE=ALL REBOOT=ReallySuppress' 'Restore developer registration?' 2 1602
    Assert-Installed $candidate $false
    Assert-Snapshot $installedBeforeCancel @(Get-InstallationSnapshot) 'registration-restore-cancel-unchanged'
    Assert-RegistrationArchives $restoreArchives 'registration-cancelled-restore'
    Remove-Item -LiteralPath $dll
    Invoke-RegistrationPrompt 'registration-restore-yes-missing-dll' $candidate 'REMOVE=ALL REBOOT=ReallySuppress' 'Restore developer registration?' 6 0
    Assert-NoInstalledPayload
    Assert-RegistrationSnapshot $restoreRegistration 'registration-exact-restore'
    Assert-RegistrationArchives $restoreArchives 'registration-restored-archive'
    Write-Output 'PASS direct REMOVE=ALL native MSI restore No/Cancel/Yes; missing-DLL uninstall; exact keys, unnamed values, empty subkeys and registry kinds restored'

    Clear-RegistrationFixture
    New-DeveloperRegistration 'older displaced registration'
    Invoke-Msi 'registration-foreign-install' "/i `"$($candidate.Path)`" MIGRATE_DEV_REGISTRATION=1"
    Assert-Installed $candidate $false
    $foreignArchives = @(Get-RegistrationArchiveSnapshot)
    # Change only the machine CLSID. The identical ProgID/SolidWorks sibling trees must also survive.
    $newerSource = Join-Path $work 'developer fixtures\newer build\missing beamng.cad.dll'
    Set-RegistrationValue LocalMachine "Software\Classes\CLSID\$guid\InprocServer32" 'CodeBase' ([uri]$newerSource).AbsoluteUri String
    New-DeveloperRegistration 'newer user override' -CurrentUserOnly
    $newerRegistration = @(Get-RegistrationSnapshot)
    Invoke-Msi 'registration-preserve-newer' "/x $($candidate.ProductCode) RESTORE_DEV_REGISTRATION=1"
    Assert-NoInstalledPayload
    Assert-RegistrationSnapshot $newerRegistration 'registration-newer-groups-preserved'
    Assert-RegistrationArchives $foreignArchives 'registration-newer-groups-archives'
    Write-Output 'PASS newer machine/user developer registrations and their unchanged sibling trees survive uninstall; old backups do not overwrite them'

    Clear-RegistrationFixture
    if ($registrationFailure) {
        New-DeveloperRegistration 'rollback registration'
        $rollbackRegistration = @(Get-RegistrationSnapshot)
        Invoke-Msi 'registration-install-rollback' "/i `"$($registrationFailure.Path)`" MIGRATE_DEV_REGISTRATION=1 BEAMNG_REGISTRATION_TEST_FAIL=1" $registrationFailureMessage
        Assert-NoInstalledPayload
        Assert-RegistrationSnapshot $rollbackRegistration 'registration-install-rollback-exact'
        Invoke-Msi 'registration-uninstall-rollback-install' "/i `"$($registrationFailure.Path)`" MIGRATE_DEV_REGISTRATION=1"
        Assert-Installed $registrationFailure $false
        $rollbackArchives = @(Get-RegistrationArchiveSnapshot)
        $beforeUninstallFailure = @(Get-InstallationSnapshot)
        Invoke-Msi 'registration-uninstall-rollback' "/x $($registrationFailure.ProductCode) RESTORE_DEV_REGISTRATION=1 BEAMNG_REGISTRATION_TEST_FAIL=1" $registrationFailureMessage
        Assert-Installed $registrationFailure $false
        Assert-Snapshot $beforeUninstallFailure @(Get-InstallationSnapshot) 'registration-uninstall-rollback-exact'
        Assert-RegistrationArchives $rollbackArchives 'registration-uninstall-rollback'
        Invoke-Msi 'registration-uninstall-after-rollback' "/x $($registrationFailure.ProductCode) RESTORE_DEV_REGISTRATION=1"
        Assert-NoInstalledPayload
        Assert-RegistrationSnapshot $rollbackRegistration 'registration-restore-after-rollback'
        Write-Output 'PASS injected post-Apply install/uninstall failures restore the prior transaction state and retain developer originals'
        Clear-RegistrationFixture
    } else { Write-Output 'SKIP registration post-Apply rollback: no failure fixture was supplied' }

    if ($legacy -and $registrationPrearchiveFailure) {
        Invoke-Msi 'registration-legacy-install' "/i `"$($legacy.Path)`""
        Assert-Installed $legacy $false
        New-DeveloperRegistration 'legacy MSI later developer redirect'
        $legacyDeveloperRegistration = @(Get-RegistrationSnapshot)
        $legacyBeforeFailure = @(Get-InstallationSnapshot)
        Invoke-Msi 'registration-legacy-prearchive-rollback' "/i `"$($registrationPrearchiveFailure.Path)`" MIGRATE_DEV_REGISTRATION=1 BEAMNG_REGISTRATION_TEST_FAIL=1" $registrationFailureMessage
        Assert-Installed $legacy $false -AllowDeveloperRegistration
        Assert-RegistrationSnapshot $legacyDeveloperRegistration 'registration-legacy-prearchive-rollback-exact'
        Assert-Snapshot $legacyBeforeFailure @(Get-InstallationSnapshot) 'registration-legacy-product-rollback-exact'
        if (@(Get-RegistrationArchiveSnapshot).Count) { throw 'The prearchive failure unexpectedly executed the archive action.' }
        Invoke-Msi 'registration-legacy-upgrade' "/i `"$($registrationPrearchiveFailure.Path)`" MIGRATE_DEV_REGISTRATION=1"
        Assert-Installed $registrationPrearchiveFailure $false
        $legacyArchives = @(Get-RegistrationArchiveSnapshot)
        Assert-RegistrationArchives $legacyArchives 'registration-legacy-upgrade'
        Invoke-Msi 'registration-legacy-upgrade-restore' "/x $($registrationPrearchiveFailure.ProductCode) RESTORE_DEV_REGISTRATION=1"
        Assert-NoInstalledPayload
        Assert-RegistrationSnapshot $legacyDeveloperRegistration 'registration-legacy-developer-restore-exact'
        Assert-RegistrationArchives $legacyArchives 'registration-legacy-original-archive'
        Write-Output 'PASS original v0.1.0 developer redirect survives post-RemoveExistingProducts rollback and successful upgrade/restoration'
        Clear-RegistrationFixture
    } else { Write-Output 'SKIP legacy prearchive migration rollback: original release and release-channel failure fixture are required' }

    # Keep adversarial link probes after the core consent/restore/rollback evidence.
    Clear-RegistrationFixture
    Test-RegistrationLinkRefusal $candidate
    if ($FullWizard) { Test-InstallerWizard $candidate $previous }
    else { Write-Output 'NOT RUN full-wizard navigation; use -FullWizard on an elevated disposable desktop runner' }
    Write-Output 'NOT RUN alternate-account UAC'
} catch {
    $failure = $_
} finally {
    # Uninstall by every known ProductCode, including an unexpectedly accepted negative fixture.
    try {
        if ($registrationWizardCleanupUnsafe) {
            throw 'The full-wizard client required forced cleanup; its Windows Installer transaction may still be active. Synthetic fixture state was retained on this disposable runner.'
        }
        $cleanupIndex = 0
        foreach ($product in @(Get-RegisteredProducts)) {
            if ($product.ProductCode -notin $packages.ProductCode) {
                $cleanupFailures += "Unexpected product $($product.ProductCode) remains; it was not removed."
                continue
            }
            try { Invoke-Msi "cleanup-$cleanupIndex" "/x $($product.ProductCode) RESTORE_DEV_REGISTRATION=0" }
            catch { $cleanupFailures += $_.Exception.Message }
            $cleanupIndex++
        }
        Clear-RegistrationFixture
    } catch { $cleanupFailures += $_.Exception.Message }
}
if ($failure) {
    if ($cleanupFailures.Count) { Write-Warning ($cleanupFailures -join [Environment]::NewLine) }
    throw $failure
}
if ($cleanupFailures.Count) { throw ($cleanupFailures -join [Environment]::NewLine) }
Write-Output 'PASS Windows Installer lifecycle'
