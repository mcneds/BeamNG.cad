<#
.SYNOPSIS
Full WiX wizard regressions used by Test-Installer.ps1 -InstallOnCleanMachine -FullWizard.
.DESCRIPTION
Uses the lifecycle harness's synthetic registration, package receipts, exact snapshots and cleanup.
Run only on a disposable elevated Windows desktop runner. Alternate-account UAC is not exercised.
Each case saves its owned msiexec PID/session, page controls, selections, actions and MSI log.
#>

function Assert-FullWizardRunner {
    if (![Environment]::UserInteractive -or [Diagnostics.Process]::GetCurrentProcess().SessionId -eq 0) {
        throw 'FullWizard requires an interactive Windows runner session; it must not be silently skipped.'
    }
    $identity = [Security.Principal.WindowsIdentity]::GetCurrent()
    try { $administrator = [Security.Principal.WindowsPrincipal]::new($identity).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator) }
    finally { $identity.Dispose() }
    if (!$administrator) { throw 'FullWizard requires an elevated disposable runner; alternate-account UAC is a separate check.' }
    if (-not ('BeamngInstallerTests.InstallerWizardDriver' -as [type])) {
        Add-Type -Path (Join-Path $PSScriptRoot 'InstallerWizardDriver.cs')
    }
}

function Assert-WizardAuthoring($packageInfo) {
    $resume = @(Read-MsiRows $packageInfo.Path 'SELECT `Action`, `Condition` FROM `InstallUISequence`' @('Action','Condition') |
        Where-Object Action -CEQ 'ResumeDlg')
    if ($resume.Count -ne 1 -or $resume[0].Condition -cne 'Installed AND (RESUME OR (Preselected AND NOT BeamngDirectRegistrationUi))') {
        throw 'ResumeDlg must preserve interrupted installs without asking direct Repair or Remove users to install again.'
    }
    $properties = @{}
    foreach ($row in Read-MsiRows $packageInfo.Path 'SELECT `Property`, `Value` FROM `Property`' @('Property','Value')) {
        $properties[$row.Property] = $row.Value
    }
    foreach ($name in 'MIGRATE_DEV_REGISTRATION', 'RESTORE_DEV_REGISTRATION', 'BEAMNG_REGISTRATION_UI_REVIEWED') {
        if ($properties.ContainsKey($name)) { throw "$name must not have a package-wide default that bypasses quiet/Basic UI consent." }
        if ($name -notin ($properties.SecureCustomProperties -split ';')) { throw "$name must be a secure MSI property." }
    }
    $events = @(Read-MsiRows $packageInfo.Path 'SELECT `Dialog_`, `Control_`, `Event`, `Argument`, `Condition`, `Ordering` FROM `ControlEvent`' @('Dialog','Control','Event','Argument','Condition','Ordering'))
    foreach ($route in @(
        @{ Dialog = 'CustomizeDlg'; Control = 'Next'; Target = 'BeamngRegistrationDlg' },
        @{ Dialog = 'MaintenanceTypeDlg'; Control = 'ChangeButton'; Target = 'CustomizeDlg' },
        @{ Dialog = 'MaintenanceTypeDlg'; Control = 'RepairButton'; Target = 'BeamngRegistrationDlg' },
        @{ Dialog = 'MaintenanceTypeDlg'; Control = 'RemoveButton'; Target = 'BeamngRestoreRegistrationDlg' }
    )) {
        $links = @($events | Where-Object { $_.Dialog -ceq $route.Dialog -and $_.Control -ceq $route.Control -and $_.Event -ceq 'NewDialog' })
        if ($links.Count -ne 1 -or $links[0].Argument -cne $route.Target) {
            throw "$($route.Dialog).$($route.Control) must route only to $($route.Target); the stock FeatureTree links must not bypass registration review."
        }
    }
    $back = @($events | Where-Object { $_.Dialog -ceq 'VerifyReadyDlg' -and $_.Control -ceq 'Back' -and $_.Event -ceq 'NewDialog' })
    if ($back.Count -ne 2 -or
        @($back | Where-Object { $_.Argument -ceq 'BeamngRestoreRegistrationDlg' -and $_.Condition -ceq 'WixUI_InstallMode = "Remove"' }).Count -ne 1 -or
        @($back | Where-Object { $_.Argument -ceq 'BeamngRegistrationDlg' -and $_.Condition -ceq 'WixUI_InstallMode <> "Remove"' }).Count -ne 1) {
        throw 'VerifyReady Back must return to the registration page for the selected operation.'
    }
    $radios = @(Read-MsiRows $packageInfo.Path 'SELECT `Property`, `Value` FROM `RadioButton`' @('Property','Value'))
    $controls = @(Read-MsiRows $packageInfo.Path 'SELECT `Dialog_`, `Control`, `Type`, `Property` FROM `Control`' @('Dialog','Control','Type','Property'))
    foreach ($choice in @(
        @{ Dialog = 'BeamngRegistrationDlg'; Property = 'MIGRATE_DEV_REGISTRATION'; Control = 'MigrationChoice' },
        @{ Dialog = 'BeamngRestoreRegistrationDlg'; Property = 'RESTORE_DEV_REGISTRATION'; Control = 'RestoreChoice' }
    )) {
        $group = @($controls | Where-Object { $_.Dialog -ceq $choice.Dialog -and $_.Control -ceq $choice.Control -and $_.Type -ceq 'RadioButtonGroup' -and $_.Property -ceq $choice.Property })
        $values = @($radios | Where-Object Property -CEQ $choice.Property | Select-Object -ExpandProperty Value | Sort-Object)
        $review = @($events | Where-Object { $_.Dialog -ceq $choice.Dialog -and $_.Control -ceq 'Next' -and $_.Event -ceq '[BEAMNG_REGISTRATION_UI_REVIEWED]' -and $_.Argument -ceq '1' })
        $ready = @($events | Where-Object { $_.Dialog -ceq $choice.Dialog -and $_.Control -ceq 'Next' -and $_.Event -ceq 'NewDialog' -and $_.Argument -ceq 'VerifyReadyDlg' })
        if ($group.Count -ne 1 -or ($values -join ',') -cne '0,1' -or $review.Count -ne 1 -or $ready.Count -ne 1 -or [int]$review[0].Ordering -ge [int]$ready[0].Ordering) {
            throw "$($choice.Dialog) must bind explicit No/Yes choices and mark review before VerifyReady."
        }
    }
    Write-Output 'PASS compiled full-wizard registration routes, secure choices and no package-wide consent defaults'
}

function Invoke-FullWizardCase([string]$step, $packageInfo, [scriptblock]$body, [int]$expectedExit = 0,
        [ValidateSet('/i','/f','/x')][string]$operation = '/i') {
    $driver = $null
    $caseFailure = $null
    try {
        $driver = [BeamngInstallerTests.InstallerWizardDriver]::new($packageInfo.Path, (Join-Path $work "$step.log"), 300, $operation)
        & $body $driver
        $driver.Finish($expectedExit)
    } catch { $caseFailure = $_ }
    finally {
        if ($null -ne $driver) {
            $driver.Dispose()
            if ($driver.ForcedTermination -or $driver.CleanupError) { $script:registrationWizardCleanupUnsafe = $true }
        }
        $receipt = [ordered]@{
            step = $step; operation = $operation; package = $packageInfo.Path; product_code = $packageInfo.ProductCode
            expected_exit = $expectedExit; error = $(if ($caseFailure) { $caseFailure.Exception.Message } else { $null })
            driver = $driver
        }
        [IO.File]::WriteAllText((Join-Path $work "$step.wizard.json"), (ConvertTo-Json -InputObject $receipt -Depth 10), [Text.UTF8Encoding]::new($false))
    }
    if ($caseFailure) { throw $caseFailure }
    if ($driver.CleanupError -or $driver.ForcedTermination) { throw "$step required forced cleanup. See $step.wizard.json" }
}

function Open-WizardRegistration($driver, [string]$operation) {
    $driver.WaitForPage('welcome', 'Welcome to the')
    $driver.ClickButton('welcome next', 'Next')
    if ($operation -eq 'Install') {
        $driver.WaitForPage('license', 'End-User License Agreement')
        $driver.Select('accept license', 'I accept the terms in the License Agreement')
        $driver.ClickButton('license next', 'Next')
    } else {
        $driver.WaitForPage('maintenance type', 'Change, repair, or remove installation')
        $driver.ClickButton('maintenance operation', $operation)
    }
    if ($operation -in @('Install', 'Change')) {
        $driver.WaitForPage('custom setup', 'Custom Setup')
        $driver.ClickButton('custom setup next', 'Next')
    }
    if ($operation -eq 'Remove') {
        $driver.WaitForPage('restore choice', 'Restore developer registration')
        $driver.AssertChecked('restore default No', $restoreNo, $true)
        $driver.AssertChecked('restore default not Yes', $restoreYes, $false)
    } else {
        $driver.WaitForPage('migration choice', 'Developer registration')
        $driver.AssertChecked('migration default No', $migrateNo, $true)
        $driver.AssertChecked('migration default not Yes', $migrateYes, $false)
    }
}

function Open-WizardReady($driver, [string]$operation) {
    $driver.ClickButton('registration next', 'Next')
    $driver.WaitForPage('ready to ' + $operation, 'Ready to ' + $operation)
}

function Get-WizardMachineSnapshot {
    [pscustomobject]@{
        Registration = @(Get-RegistrationSnapshot)
        Store = @(foreach ($path in @($registrationStore, $registrationStatus)) { Get-RegistryTreeSnapshot LocalMachine $path })
        Products = @(Get-RegisteredProducts | Sort-Object ProductCode | ForEach-Object { "$($_.ProductCode)|$($_.Channel)" })
        HasPayload = Test-Path -LiteralPath $install
        Installation = $(if (Test-Path -LiteralPath $install) { @(Get-InstallationSnapshot) } else { @() })
    }
}

function Assert-WizardUnchanged($before, [string]$step) {
    Assert-RegistrationSnapshot $before.Registration "$step-registration"
    Assert-Snapshot $before.Store @(foreach ($path in @($registrationStore, $registrationStatus)) { Get-RegistryTreeSnapshot LocalMachine $path }) "$step-store"
    Assert-Snapshot $before.Products @(Get-RegisteredProducts | Sort-Object ProductCode | ForEach-Object { "$($_.ProductCode)|$($_.Channel)" }) "$step-products"
    if ($before.HasPayload) { Assert-Snapshot $before.Installation @(Get-InstallationSnapshot) "$step-installation" }
    else { Assert-NoInstalledPayload }
}

function Test-InstallerWizard($packageInfo, $previousInfo) {
    if (!$InstallOnCleanMachine -or !$registrationFixtureOwned) { throw 'Full wizard fixtures require Test-Installer.ps1 and its clean-runner guard.' }
    Assert-FullWizardRunner
    Clear-RegistrationFixture
    $migrateNo = 'No, keep the developer registration'
    $migrateYes = 'Yes, back up and replace it'
    $restoreNo = 'No, keep the saved backups without restoring them'
    $restoreYes = 'Yes, restore eligible developer registration backups'

    if ($null -ne $previousInfo) {
        Invoke-Msi 'wizard-ordinary-upgrade-base' "/i `"$($previousInfo.Path)`""
        Assert-Installed $previousInfo $false
        $before = Get-WizardMachineSnapshot
        Invoke-FullWizardCase 'wizard-ordinary-upgrade' $packageInfo {
            param($ui)
            Open-WizardRegistration $ui 'Install'
            Assert-WizardUnchanged $before 'wizard-ordinary-upgrade-before-install'
            Open-WizardReady $ui 'Install'
            $ui.ClickButton('install ordinary upgrade', 'Install')
        }
        Assert-Installed $packageInfo $false
        if (@(Get-RegistrationArchiveSnapshot).Count) { throw 'An ordinary MSI upgrade was misclassified as a developer takeover.' }
        Invoke-Msi 'wizard-ordinary-upgrade-cleanup' "/x $($packageInfo.ProductCode)"
        Clear-RegistrationFixture
        Write-Output 'PASS ordinary previous-MSI full-wizard upgrade accepts default No without creating a developer backup'
        Invoke-Msi 'wizard-developer-upgrade-base' "/i `"$($previousInfo.Path)`""
        Assert-Installed $previousInfo $false
    }

    New-DeveloperRegistration 'full wizard migration'
    $before = Get-WizardMachineSnapshot
    Invoke-FullWizardCase 'wizard-migration-cancel' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Install'
        $ui.Select('migration consent before cancel', $migrateYes)
        Assert-WizardUnchanged $before 'wizard-migration-page-before-cancel'
        $ui.Cancel()
    } 1602
    Assert-WizardUnchanged $before 'wizard-migration-cancel-unchanged'

    Invoke-FullWizardCase 'wizard-migration-no' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Install'
        Open-WizardReady $ui 'Install'
        Assert-WizardUnchanged $before 'wizard-migration-no-before-install'
        $ui.ClickButton('decline developer takeover', 'Install')
    } 1602
    Assert-WizardUnchanged $before 'wizard-migration-no-unchanged'

    Invoke-FullWizardCase 'wizard-migration-yes' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Install'
        $ui.Select('accept developer takeover', $migrateYes)
        Open-WizardReady $ui 'Install'
        $ui.ClickButton('ready back', 'Back')
        $ui.WaitForPage('migration after ready Back', 'Developer registration')
        $ui.AssertChecked('migration consent preserved', $migrateYes, $true)
        $ui.ClickButton('migration back', 'Back')
        $ui.WaitForPage('custom setup after Back', 'Custom Setup')
        $ui.ClickButton('custom setup forward again', 'Next')
        $ui.WaitForPage('migration after custom Next', 'Developer registration')
        $ui.AssertChecked('migration consent preserved again', $migrateYes, $true)
        Assert-WizardUnchanged $before 'wizard-migration-yes-before-install'
        Open-WizardReady $ui 'Install'
        $ui.ClickButton('install with developer takeover', 'Install')
    }
    Assert-Installed $packageInfo $false
    $archives = @(Get-RegistrationArchiveSnapshot)
    Assert-RegistrationArchives $archives 'wizard-migrated'
    Write-Output 'PASS full setup wizard default-No, cancel, explicit migration and Back navigation; registration is unchanged before Install'

    $before = Get-WizardMachineSnapshot
    Invoke-FullWizardCase 'wizard-maintenance-change-cancel' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Change'
        Open-WizardReady $ui 'Change'
        $ui.ClickButton('change ready back', 'Back')
        $ui.WaitForPage('change migration after Back', 'Developer registration')
        $ui.ClickButton('change migration back', 'Back')
        $ui.WaitForPage('change custom setup after Back', 'Custom Setup')
        Assert-WizardUnchanged $before 'wizard-change-before-cancel'
        $ui.Cancel()
    } 1602
    Assert-WizardUnchanged $before 'wizard-change-cancel-unchanged'

    Remove-Item -LiteralPath $worker
    $before = Get-WizardMachineSnapshot
    Invoke-FullWizardCase 'wizard-maintenance-repair' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Repair'
        Open-WizardReady $ui 'Repair'
        $ui.ClickButton('repair ready back', 'Back')
        $ui.WaitForPage('repair migration after Back', 'Developer registration')
        $ui.ClickButton('repair migration back', 'Back')
        $ui.WaitForPage('repair maintenance type after Back', 'Change, repair, or remove installation')
        $ui.ClickButton('choose repair again', 'Repair')
        $ui.WaitForPage('repair migration again', 'Developer registration')
        Assert-WizardUnchanged $before 'wizard-repair-before-commit'
        Open-WizardReady $ui 'Repair'
        $ui.ClickButton('commit repair', 'Repair')
    }
    Assert-Installed $packageInfo $false
    Assert-RegistrationArchives $archives 'wizard-repair'

    Remove-Item -LiteralPath $dll
    $before = Get-WizardMachineSnapshot
    Invoke-FullWizardCase 'wizard-maintenance-remove-cancel-missing-dll' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Remove'
        $ui.Select('restore consent before cancel', $restoreYes)
        Open-WizardReady $ui 'Remove'
        $ui.ClickButton('remove ready back', 'Back')
        $ui.WaitForPage('restore after ready Back', 'Restore developer registration')
        $ui.AssertChecked('restore consent preserved', $restoreYes, $true)
        Assert-WizardUnchanged $before 'wizard-remove-before-cancel'
        $ui.Cancel()
    } 1602
    Assert-WizardUnchanged $before 'wizard-remove-cancel-unchanged'
    Invoke-FullWizardCase 'wizard-maintenance-remove-no-missing-dll' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Remove'
        Open-WizardReady $ui 'Remove'
        Assert-WizardUnchanged $before 'wizard-remove-no-before-commit'
        $ui.ClickButton('remove without restoration', 'Remove')
    }
    Assert-CleanMachine
    Assert-RegistrationArchives $archives 'wizard-remove-no'

    Clear-RegistrationFixture
    New-DeveloperRegistration 'full wizard exact restoration'
    $restoreRegistration = @(Get-RegistrationSnapshot)
    Invoke-FullWizardCase 'wizard-fresh-migration-yes' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Install'
        $ui.Select('fresh migration consent', $migrateYes)
        Open-WizardReady $ui 'Install'
        $ui.ClickButton('install fresh migration', 'Install')
    }
    Assert-Installed $packageInfo $false
    $archives = @(Get-RegistrationArchiveSnapshot)
    Remove-Item -LiteralPath $dll
    $before = Get-WizardMachineSnapshot
    Invoke-FullWizardCase 'wizard-maintenance-remove-yes-missing-dll' $packageInfo {
        param($ui)
        Open-WizardRegistration $ui 'Remove'
        $ui.Select('accept registration restoration', $restoreYes)
        Open-WizardReady $ui 'Remove'
        Assert-WizardUnchanged $before 'wizard-remove-yes-before-commit'
        $ui.ClickButton('remove with restoration', 'Remove')
    }
    Assert-NoInstalledPayload
    Assert-RegistrationSnapshot $restoreRegistration 'wizard-remove-exact-restore'
    Assert-RegistrationArchives $archives 'wizard-remove-yes'
    Clear-RegistrationFixture
    Write-Output 'PASS full maintenance Change/Repair/Remove, missing-file repair, missing-DLL Cancel/No/Yes restoration and exact preserved backups'

    # Preselected operations skip MaintenanceWelcomeDlg. Exercise both
    # entry points against a new fixture, including the direct Repair button.
    New-DeveloperRegistration 'direct wizard restoration'
    $restoreRegistration = @(Get-RegistrationSnapshot)
    Invoke-Msi 'wizard-direct-base' "/i `"$($packageInfo.Path)`" MIGRATE_DEV_REGISTRATION=1"
    Assert-Installed $packageInfo $false
    $archives = @(Get-RegistrationArchiveSnapshot)
    Remove-Item -LiteralPath $worker
    $before = Get-WizardMachineSnapshot
    Invoke-FullWizardCase 'wizard-direct-repair' $packageInfo {
        param($ui)
        $ui.WaitForPage('direct repair choice', 'Developer registration')
        $ui.AssertChecked('direct repair default No', $migrateNo, $true)
        $ui.AssertChecked('direct repair default not Yes', $migrateYes, $false)
        Assert-WizardUnchanged $before 'wizard-direct-repair-before-commit'
        $ui.ClickButton('direct repair', 'Repair')
    } -operation '/f'
    Assert-Installed $packageInfo $false
    Assert-RegistrationArchives $archives 'wizard-direct-repair'

    $before = Get-WizardMachineSnapshot
    Invoke-FullWizardCase 'wizard-direct-remove-cancel' $packageInfo {
        param($ui)
        $ui.WaitForPage('direct restore choice', 'Restore developer registration')
        $ui.AssertChecked('direct restore default No', $restoreNo, $true)
        $ui.AssertChecked('direct restore default not Yes', $restoreYes, $false)
        $ui.Select('direct restore before cancel', $restoreYes)
        Open-WizardReady $ui 'Remove'
        $ui.Cancel()
    } -expectedExit 1602 -operation '/x'
    Assert-WizardUnchanged $before 'wizard-direct-cancel-unchanged'
    Invoke-FullWizardCase 'wizard-direct-remove' $packageInfo {
        param($ui)
        $ui.WaitForPage('direct restore after cancel', 'Restore developer registration')
        $ui.AssertChecked('direct restore reset to No', $restoreNo, $true)
        $ui.Select('accept direct restoration', $restoreYes)
        Open-WizardReady $ui 'Remove'
        Assert-WizardUnchanged $before 'wizard-direct-remove-before-commit'
        $ui.ClickButton('commit direct remove', 'Remove')
    } -operation '/x'
    Assert-NoInstalledPayload
    Assert-RegistrationSnapshot $restoreRegistration 'wizard-direct-exact-restore'
    Assert-RegistrationArchives $archives 'wizard-direct-remove'
    Clear-RegistrationFixture
    Write-Output 'PASS direct /f missing-file repair and /x cancellation, consent reset and exact registration restoration'
}
