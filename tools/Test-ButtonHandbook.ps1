param([Parameter(Mandatory)][string]$BuildDirectory)
$ErrorActionPreference = 'Stop'
Add-Type -AssemblyName System.Windows.Forms
$assembly = [Reflection.Assembly]::LoadFrom((Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')))
$type = $assembly.GetType('BeamNG.Cad.UI.ButtonHandbook', $true)
$static = [Reflection.BindingFlags]'Static,NonPublic'
$instance = [Reflection.BindingFlags]'Instance,NonPublic'
$root = New-Object System.Windows.Forms.Panel
try {
    $binding = $type.GetMethod('Attach',$static).Invoke($null,@($root.PSObject.BaseObject))
    $tooltip = $type.GetField('hover',$instance).GetValue($binding)
    $registeredType = $assembly.GetType('BeamNG.Cad.UI.ComponentWorkflow+RegisteredButton',$true)
    $constructors = @($registeredType.GetConstructors([Reflection.BindingFlags]'Instance,Public,NonPublic'))
    if ($constructors.Count -ne 1 -or !$constructors[0].IsPrivate) {
        throw 'Registered actions must be created by their catalog factory.'
    }
    $script:registeredClicks = 0
    $registered = $constructors[0].Invoke(@('capture',[Action]{$script:registeredClicks++}))
    $root.Controls.Add($registered)
    $registered.Text = 'Renamed fixture action'
    $entry = $type.GetMethod('ForControl',$static).Invoke($null,@($registered))
    if (!$tooltip.GetToolTip($registered).Contains('mounting points') -or
        !$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#capture') -or
        $entry.GetType().GetProperty('id').CanWrite) {
        throw 'Registered action lost its immutable handbook identity after its caption changed.'
    }
    $registeredType.GetMethod('OnClick',$instance).Invoke($registered,@([EventArgs]::Empty))
    if ($script:registeredClicks -ne 1) { throw 'Registered action did not dispatch its owner callback once.' }
    $button = New-Object System.Windows.Forms.Button
    $button.Text = 'Status'
    $root.Controls.Add($button)
    $hint = $tooltip.GetToolTip($button)
    if (!$hint.Contains('pinned identity') -or !$hint.Contains('Right-click')) { throw 'First hover lacks job help.' }
    foreach ($case in @(
        @{Name='WorkflowNextAction';Text='Assign required bodies';Anchor='next-workflow-action'},
        @{Name='';Text='Project setup / start fresh';Anchor='project-setup-start-fresh'},
        @{Name='';Text='Open source project';Anchor='open-source-project'},
        @{Name='';Text='Open current companion';Anchor='open-current-companion'},
        @{Name='';Text='Follow latest package';Anchor='follow-latest-package'},
        @{Name='';Text='Refresh status';Anchor='refresh-status'},
        @{Name='OpenLogsFolder';Text='Open Logs Folder';Anchor='open-logs-folder'},
        @{Name='ExportDiagnostics';Text='Export Diagnostics...';Anchor='export-diagnostics'},
        @{Name='RefreshDiagnostics';Text='Refresh status';Anchor='refresh-diagnostics'},
        @{Name='';Text=('Open saved project'+[char]0x2026);Anchor='open-saved-project'},
        @{Name='OpenSavedProject';Text='Open saved project';Anchor='open-saved-project-from-template'},
        @{Name='';Text='Resume current assembly';Anchor='resume-current-assembly'},
        @{Name='OpenCompanion';Text='Open companion';Anchor='open-companion'},
        @{Name='CopyDetailedAppearances';Text='Copy detailed appearances';Anchor='copy-detailed-appearances'}
    )) {
        $control = New-Object System.Windows.Forms.Button
        $control.Name = $case.Name
        $control.Text = $case.Text
        $root.Controls.Add($control)
        $menu = $control.ContextMenuStrip
        if (!$menu -or $menu.Items[0].Text -ne 'Open handbook entry' -or
            $menu.Items[1].Text -ne 'Copy handbook link') { throw "Missing handbook menu on $($case.Text)" }
        $menu.Show($control,0,0)
        try {
            $source = $menu.SourceControl
            $entry = $type.GetMethod('Find',$static).Invoke($null,@($source.Name,$source.Text))
            if (!$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#'+$case.Anchor)) {
                throw "Incorrect menu target for $($case.Text)"
            }
        } finally { $menu.Close() }
    }
    $button.Text = 'Results'
    if (!$tooltip.GetToolTip($button).Contains('telemetry')) { throw 'Changed button retained stale help.' }
    $button.Text = 'Capture' + [char]0x2026
    if (!$tooltip.GetToolTip($button).Contains('mounting points')) { throw 'Mount capture lacks its engineering help.' }
    $mountEntry = $type.GetMethod('Find',$static).Invoke($null,@($button.Name,$button.Text))
    if (!$mountEntry.GetType().GetProperty('Link',$instance).GetValue($mountEntry).EndsWith('/#capture')) {
        throw 'Mount capture resolves to the wrong handbook anchor.'
    }
    foreach ($case in @(
        @{Name='OverviewVerifyPackage'; Anchor='overview-verify-package'; Hint='Open Verify'},
        @{Name=''; Anchor='verify-package'; Hint='fastener and attachment checks'}
    )) {
        $control = New-Object System.Windows.Forms.Button
        $control.Name = $case.Name
        $control.Text = 'Verify package'
        $root.Controls.Add($control)
        $boundEntry = $type.GetMethod('Find',$static).Invoke($null,@($control.Name,$control.Text))
        if (!$tooltip.GetToolTip($control).Contains($case.Hint) -or
            !$boundEntry.GetType().GetProperty('Link',$instance).GetValue($boundEntry).EndsWith('/#'+$case.Anchor)) {
            throw "Verify package resolves to the wrong help for $($case.Name)."
        }
    }
    foreach ($case in @(
        @(('New from CAD'+[char]0x2026),'new-from-cad','native mates'),
        @(('Choose project location'+[char]0x2026),'choose-project-location','new CAD project'),
        @('Start fresh from CAD','start-fresh-from-cad','unassigned groups'),
        @('Import physics template','import-physics-template','empty project'),
        @('Reset to imported template','reset-to-imported-template','saves a backup'),
        @('Package saved appearances','package-saved-appearances','selected physical package'),
        @('Align appearance','align-appearance','absolute offset'),
        @('Apply alignment','apply-alignment','assembly origin'),
        @('Save visual assignment','save-visual-assignment','visible mesh'),
        @('New component','new-component','empty component group'),
        @('Create new group','create-new-group','numbered suffix'),
        @('Set to selected','set-to-selected','current CAD selection'),
        @('Assign whole components','assign-whole-components','whole occurrence'),
        @('Add to component','add-to-component','existing bodies'),
        @('Clear bodies','clear-bodies','remain in the CAD assembly'),
        @('Remove selected','remove-selected','copied bodies')
    )) {
        $button.Text = $case[0]
        $entry = $type.GetMethod('Find',$static).Invoke($null,@($button.Name,$button.Text))
        if (!$tooltip.GetToolTip($button).Contains($case[2]) -or
            !$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#'+$case[1])) {
            throw "Physical assignment help does not resolve for $($case[0])."
        }
    }
    $button.Text = 'Generate / preview'
    $entry = $type.GetMethod('Find',$static).Invoke($null,@($button.Name,$button.Text))
    if (!$tooltip.GetToolTip($button).Contains('current mounts') -or
        !$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#generate-component-preview')) {
        throw 'Component preview resolves to the wrong help.'
    }
    $button.Text = 'Estimate from CAD'
    $entry = $type.GetMethod('Find',$static).Invoke($null,@($button.Name,$button.Text))
    if (!$tooltip.GetToolTip($button).Contains('spacing, alpha and offset') -or
        !$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#estimate-from-cad')) {
        throw 'Component estimate resolves to the wrong help.'
    }
    $button.Text = 'Refresh tagged CAD'
    $entry = $type.GetMethod('Find',$static).Invoke($null,@($button.Name,$button.Text))
    if (!$tooltip.GetToolTip($button).Contains('resolve mount points') -or
        !$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#refresh-tagged-cad')) {
        throw 'Tagged CAD refresh resolves to the wrong help.'
    }
    $button.Text = 'Verify scenarios'
    $entry = $type.GetMethod('Find',$static).Invoke($null,@($button.Name,$button.Text))
    if (!$tooltip.GetToolTip($button).Contains('first failed scenario') -or
        !$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#verify-scenarios')) {
        throw 'Vehicle suite resolves to the wrong help.'
    }
    $button.Text = 'Check archive spawn'
    if (!$tooltip.GetToolTip($button).Contains('pinned ZIP')) { throw 'Archive spawn lacks its engineering help.' }
    $entry = $type.GetMethod('Find',$static).Invoke($null,@($button.Name,$button.Text))
    if (!$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#check-archive-spawn')) {
        throw 'Archive spawn resolves to the wrong handbook anchor.'
    }
    foreach ($case in @(
        @{Text=('Choose vehicle calibration'+[char]0x2026); Anchor='choose-vehicle-calibration'; Hint='pin a calibration'},
        @{Text='Clear calibration'; Anchor='clear-calibration'; Hint='default vehicle build settings'}
    )) {
        $button.Text = $case.Text
        $entry = $type.GetMethod('Find',$static).Invoke($null,@($button.Name,$button.Text))
        if (!$tooltip.GetToolTip($button).Contains($case.Hint) -or
            !$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#'+$case.Anchor)) {
            throw "Incorrect calibration help for $($case.Text)."
        }
    }
    foreach ($case in @(
        @{Name='ShowAssignedGeometry'; Anchor='show-in-solidworks'; Hint='Appearance CAD'},
        @{Name='ShowMaterialBodyInSolidWorks'; Anchor='show-material-body-in-solidworks'; Hint='material audit row'}
    )) {
        $control = New-Object System.Windows.Forms.Button
        $control.Name = $case.Name
        $control.Text = 'Show in SolidWorks'
        $root.Controls.Add($control)
        $entry = $type.GetMethod('Find',$static).Invoke($null,@($control.Name,$control.Text))
        if (!$tooltip.GetToolTip($control).Contains($case.Hint) -or
            !$entry.GetType().GetProperty('Link',$instance).GetValue($entry).EndsWith('/#'+$case.Anchor)) {
            throw "Incorrect help for $($case.Name)."
        }
    }
    $bar = New-Object System.Windows.Forms.ToolStrip
    $root.Controls.Add($bar)
    $item = $bar.Items.Add('Check graph')
    if (!$item.ToolTipText.Contains('invalid connections')) { throw 'Missing toolstrip help.' }
    $entry = $type.GetMethod('Find',$static).Invoke($null,@('BuildCapturedVariant','Build'))
    $link = $entry.GetType().GetProperty('Link',$instance).GetValue($entry)
    if ($link -cne 'https://beamng-cad.mcneds.dev/reference/add-in-buttons/#build-captured-variant') {
        throw 'Build resolves to the wrong handbook entry.'
    }
    Write-Output 'Verified first hover, changed captions, toolbar descriptions and the variant Build deep link.'
} finally {
    $root.Dispose()
}
