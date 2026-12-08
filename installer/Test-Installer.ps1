<#
.SYNOPSIS
Extract the MSI and check its offline handbook, or exercise the install lifecycle on a clean Windows runner.
.DESCRIPTION
Lifecycle mode requires the candidate's adjacent build-info.json and a <fixture-basename>.build-info.json
receipt for each optional fixture. Fixtures and their receipts are created by Build-Installer.ps1.
LegacyPackage accepts only the pinned original v0.1.0 release MSI, which predates build-info.json.
#>
param(
    [Parameter(Mandatory)][string]$Package,
    [Parameter(Mandatory)][string]$WorkDirectory,
    [switch]$InstallOnCleanMachine,
    [string]$PreviousPackage,
    [string]$SameVersionPackage,
    [string]$OtherChannelPackage,
    [string]$RerunPreviousPackage,
    [string]$RerunPackage,
    [string]$LegacyPackage
)
$ErrorActionPreference = 'Stop'
$Package = (Resolve-Path -LiteralPath $Package).Path
if (Test-Path -LiteralPath $WorkDirectory) { throw 'Use a fresh installer test directory.' }
$work = (New-Item $WorkDirectory -ItemType Directory).FullName
function Invoke-Msi([string]$step, [string]$arguments, [string]$expectedFailure) {
    $log = Join-Path $work "$step.log"
    $process = Start-Process msiexec.exe -ArgumentList "$arguments /qn /norestart /l*v `"$log`"" -WindowStyle Hidden -PassThru -Wait
    try { $exitCode = $process.ExitCode } finally { $process.Dispose() }
    if ($expectedFailure) {
        $message = '(?m)^.*Product: [^\r\n]* -- ' + [regex]::Escape($expectedFailure) + '\s*$'
        if ($exitCode -ne 1603 -or [IO.File]::ReadAllText($log) -cnotmatch $message) {
            throw "$step did not reject the package with Windows Installer code 1603 and the expected message '$expectedFailure' (actual code $exitCode). See $log"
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
$shortcut = Join-Path ([Environment]::GetFolderPath('CommonPrograms')) 'BeamNG.cad Handbook.lnk'
$server = Join-Path $install 'BeamNG.cad.Handbook.exe'
$dll = Join-Path $install 'beamng.cad.dll'
$worker = Join-Path $install 'FramePipeline\calibration_worker.py'
$installedInfo = Join-Path $install 'build-info.json'
function Assert-CleanMachine {
    $products = @(Get-RegisteredProducts)
    if ($products.Count) { throw "Expected no registered BeamNG.cad products; found $($products.ProductCode -join ', ')." }
    foreach ($path in @($install, $addin, $com, $progId, $userCom, $shortcut)) {
        if (Test-Path -LiteralPath $path) { throw "Lifecycle check requires a clean runner. Found $path" }
    }
}
function Assert-Installed($expected, [bool]$handbook) {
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
    foreach ($path in @($dll, $worker, $addin, $com, $progId)) {
        if (!(Test-Path -LiteralPath $path)) { throw "Missing installed file or registration: $path" }
    }
    if (Test-Path -LiteralPath $userCom) { throw 'Installation created an unexpected per-user COM override.' }
    if (([uri](Get-ItemProperty -LiteralPath "$com\InprocServer32").CodeBase).LocalPath -ne $dll) {
        throw 'Incorrect installed COM path.'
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

$candidate = Read-Package $Package
$previous = $sameVersion = $otherChannel = $rerunPrevious = $rerun = $null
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
$legacy = if ($LegacyPackage) { Read-Package $LegacyPackage -Legacy } else { $null }
$legacyDevelopment = $legacyReleaseUpgrade = $null
if ($legacy) {
    $legacyDevelopment = @($candidate, $otherChannel) | Where-Object { $null -ne $_ -and $_.Channel -eq 'development' } | Select-Object -First 1
    $legacyReleaseUpgrade = @($candidate, $otherChannel) | Where-Object { $null -ne $_ -and $_.Channel -eq 'release' -and $_.Version -gt $legacy.Version } | Select-Object -First 1
}
$packages = @($candidate, $previous, $sameVersion, $otherChannel, $rerunPrevious, $rerun, $legacy) | Where-Object { $null -ne $_ }
if (@($packages | Group-Object ProductCode | Where-Object Count -ne 1).Count) { throw 'Every lifecycle package must have a distinct ProductCode.' }
Assert-CleanMachine
$current = if ($previous) { $previous } else { $candidate }
$downgradeMessage = 'A newer version of BeamNG.cad is already installed.'
$sameVersionMessage = 'This BeamNG.cad version is already installed. Use its original installer for maintenance or choose a newer build.'
$channelMessage = 'Uninstall the other BeamNG.cad channel before switching between development and release builds.'
$legacyRegistrationMessage = 'An unmanaged BeamNG.cad add-in is already registered. Unregister that build before installing this package.'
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
} catch {
    $failure = $_
} finally {
    # Uninstall by every known ProductCode, including an unexpectedly accepted negative fixture.
    try {
        $cleanupIndex = 0
        foreach ($product in @(Get-RegisteredProducts)) {
            if ($product.ProductCode -notin $packages.ProductCode) {
                $cleanupFailures += "Unexpected product $($product.ProductCode) remains; it was not removed."
                continue
            }
            try { Invoke-Msi "cleanup-$cleanupIndex" "/x $($product.ProductCode)" }
            catch { $cleanupFailures += $_.Exception.Message }
            $cleanupIndex++
        }
        Assert-CleanMachine
    } catch { $cleanupFailures += $_.Exception.Message }
}
if ($failure) {
    if ($cleanupFailures.Count) { Write-Warning ($cleanupFailures -join [Environment]::NewLine) }
    throw $failure
}
if ($cleanupFailures.Count) { throw ($cleanupFailures -join [Environment]::NewLine) }
Write-Output 'PASS Windows Installer lifecycle'
