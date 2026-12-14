param(
    [Parameter(Mandatory)][string]$BuildDirectory,
    [string]$NativeCaptureDirectory,
    [string]$Destination,
    [switch]$Write
)
$ErrorActionPreference = 'Stop'
if (!$Destination) { $Destination = Join-Path $PSScriptRoot '../website/src/handbook/workspace-menus.json' }
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use Windows PowerShell -STA.' }
Add-Type -AssemblyName System.Windows.Forms,System.Drawing
$assembly = [Reflection.Assembly]::LoadFrom((Resolve-Path (Join-Path $BuildDirectory 'beamng.cad.dll')))
$type = $assembly.GetType('BeamNG.Cad.UI.ProjectWorkspace',$true)
$navigate = $type.GetMethod('Navigate',[Reflection.BindingFlags]'Instance,NonPublic')

$forControl = $assembly.GetType('BeamNG.Cad.UI.ButtonHandbook',$true).GetMethod(
    'ForControl',[Reflection.BindingFlags]'Static,NonPublic')
function Get-ButtonId([Windows.Forms.Button]$button) {
    # Use the same identity as F1, including named nonpublic controls whose captions collide.
    $entry = $forControl.Invoke($null,@($button.PSObject.BaseObject))
    if ($entry) { return $entry.id }
    return ($button.Text.ToLowerInvariant() -replace '[^a-z0-9]+','-').Trim('-')
}

function Get-ExampleText([string]$text) {
    if ($fixture -and $text.StartsWith($fixture + '\', [StringComparison]::OrdinalIgnoreCase)) {
        return 'Example vehicle\' + $text.Substring($fixture.Length + 1)
    }
    return $text
}

function Read-Control([Windows.Forms.Control]$control, [switch]$Measure) {
    $node = Read-ControlNode $control -Measure:$Measure
    if ($node -and $Measure) {
        $node.measure = [ordered]@{
            left = $control.Left
            top = $control.Top
            margin = @($control.Margin.Top, $control.Margin.Right, $control.Margin.Bottom, $control.Margin.Left)
            width = $control.Width
            height = $control.Height
            font = $control.Font.Name
            points = $control.Font.SizeInPoints
        }
    }
    return $node
}
function Read-ControlNode([Windows.Forms.Control]$control, [switch]$Measure) {
    if (!$control.Visible) { return }
    if ($control -is [Windows.Forms.Button]) {
        $id = Get-ButtonId $control
        if ($control.Image -or $control.BackgroundImage -or $control.ImageList) {
            throw "Add an image renderer for '$($control.Text)' before publishing this view."
        }
        return [ordered]@{
            kind = 'button'
            id = $id
            text = $control.Text.Replace('&', '')
            enabled = $control.Enabled
            padding = @($control.Padding.Top, $control.Padding.Right, $control.Padding.Bottom, $control.Padding.Left)
            style = $control.FlatStyle.ToString()
        }
    }
    if ($control -is [Windows.Forms.CheckBox]) {
        $check = [ordered]@{ kind = 'check'; text = $control.Text; checked = $control.Checked }
        if (!$control.Enabled) { $check.enabled = $false }
        return $check
    }
    if ($control -is [Windows.Forms.TextBox]) {
        $value = Get-ExampleText $control.Text
        $field = [ordered]@{ kind = 'field'; text = $value }
        if ($control.Multiline) { $field.multiline = $true }
        return $field
    }
    if ($control -is [Windows.Forms.ComboBox] -and $control.DropDownStyle -eq 'DropDownList') {
        return [ordered]@{ kind = 'choice'; text = $control.GetItemText($control.SelectedItem) }
    }
    if ($control -is [Windows.Forms.Label]) {
        if ($control.Image -or $control.BackgroundImage -or $control.ImageList) { throw "Unsupported graphic label '$($control.Name)'." }
        return [ordered]@{ kind = 'label'; text = $control.Text; bold = $control.Font.Bold }
    }
    if ($control -isnot [Windows.Forms.Panel] -and $control -isnot [Windows.Forms.UserControl] -and
        $control -isnot [Windows.Forms.GroupBox]) { throw "Unsupported visible control $($control.GetType().Name) '$($control.Name)'." }

    if ($control -is [Windows.Forms.TableLayoutPanel] -and $control.ColumnCount -gt 1) {
        throw "Add a grid renderer for '$($control.Name)' before exporting its columns."
    }
    $layout = 'column'
    $children = @($control.Controls)
    if ($control -is [Windows.Forms.FlowLayoutPanel]) {
        switch ($control.FlowDirection) {
            LeftToRight { $layout = 'row' }
            TopDown {}
            default { throw "Unsupported flow direction $($control.FlowDirection)." }
        }
    } else {
        # The docked control collection is in z-order. Read it in displayed order.
        $children = @($children | Sort-Object Top, Left)
    }
    $items = @(foreach ($child in $children) { Read-Control $child -Measure:$Measure })
    if ($items.Count) {
        $group = [ordered]@{ kind = 'group'; layout = $layout; children = $items }
        if ($control -is [Windows.Forms.GroupBox]) { $group.title = $control.Text }
        return $group
    }
}

$interop = (Resolve-Path (Join-Path $BuildDirectory 'SolidWorks.Interop.sldworks.dll')).Path
[void][Reflection.Assembly]::LoadFrom($interop)
Add-Type -Path (Join-Path $PSScriptRoot 'HandbookAssemblyFixture.cs') -ReferencedAssemblies $interop

$flags = [Reflection.BindingFlags]'Public,NonPublic,Instance'
$fixture = Join-Path ([IO.Path]::GetTempPath()) ('handbook-menu-' + [Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($fixture)
$hostForm = New-Object Windows.Forms.Form
try {
    $hostForm.StartPosition = 'Manual'
    $hostForm.Location = New-Object Drawing.Point(-20000, -20000)
    $hostForm.ClientSize = New-Object Drawing.Size(720, 880)
    $hostForm.ShowInTaskbar = $false
    $document = Join-Path $fixture 'Example.sldasm'
    [IO.File]::WriteAllText($document, '')
    $app = [HandbookAssemblyFixture]::CreateWithFrame($document, $hostForm.Handle)
    $settings = $assembly.GetType('BeamNG.Cad.UI.ExporterSettings').GetConstructor(@([string])).Invoke(@([string](Join-Path $fixture 'settings.xml')))
    $pane = [Activator]::CreateInstance($type, $flags, $null, @($app, $settings), $null)
    $catalog = $assembly.GetType('BeamNG.Cad.Preparation.MvpCatalog').GetMethod('Load').Invoke($null, @())
    $project = $assembly.GetType('BeamNG.Cad.Preparation.VehicleProject').GetMethod('CreateFresh').Invoke($null, @([string]$document, [string](Join-Path $fixture 'project.json'), $catalog, 'authored'))
    $hostForm.Controls.Add($pane)
    [void]$type.GetMethod('SelectProject', $flags).Invoke($pane, @($project, $app.ActiveDoc))
    $hostForm.Show()

    function Open-Stage([string]$stage) {
        if (!$navigate.Invoke($pane, @($stage))) { throw "Could not open fixture stage $stage." }
        [Windows.Forms.Application]::DoEvents()
    }
    function Find-Button($root, [string]$id) {
        foreach ($child in $root.Controls) {
            if (!$child.Visible) { continue }
            if ($child -is [Windows.Forms.Button]) {
                if ((Get-ButtonId $child) -eq $id) { return $child }
            }
            $match = Find-Button $child $id
            if ($match) { return $match }
        }
    }
    function Set-CaptureText($root, $original) {
        foreach ($child in $root.Controls) {
            if ($child -is [Windows.Forms.TextBox]) {
                $example = Get-ExampleText $child.Text
                if ($example -cne $child.Text) {
                    $original[$child] = $child.Text
                    $child.Text = $example
                }
            }
            if ($child.HasChildren) { Set-CaptureText $child $original }
        }
    }
    function Save-Menu([string]$stage, [string]$id, [switch]$ImmediateParent) {
        $button = Find-Button $pane $id
        if (!$button) {
            function Visible-Actions($root) {
                foreach ($child in $root.Controls) {
                    if ($child.Visible) {
                        if ($child -is [Windows.Forms.Button]) { $child.Text }
                        Visible-Actions $child
                    }
                }
            }
            throw "Missing $id in $stage. Visible actions: $((Visible-Actions $pane) -join ', ')."
        }
        $panel = $button.Parent
        if (!$ImmediateParent) {
            while ($panel -and $panel -isnot [Windows.Forms.GroupBox]) { $panel = $panel.Parent }
            if (!$panel) { throw "Missing enclosing group for $id." }
        }
        if ($NativeCaptureDirectory) {
            [void][IO.Directory]::CreateDirectory($NativeCaptureDirectory)
            $bitmap = New-Object Drawing.Bitmap($panel.Width, $panel.Height)
            $original = @{}
            try {
                Set-CaptureText $panel $original
                $panel.DrawToBitmap($bitmap, $panel.ClientRectangle)
                $bitmap.Save((Join-Path $NativeCaptureDirectory ($id + '.png')), [Drawing.Imaging.ImageFormat]::Png)
            } finally {
                $bitmap.Dispose()
                foreach ($field in $original.Keys) { $field.Text = $original[$field] }
            }
        }
        $menu = Read-Control $panel -Measure
        # The captured panel is the origin. Its location in the uncaptured host varies with installed CAD resources.
        $menu.measure.left = 0
        $menu.measure.top = 0
        $result.Add($id, [ordered]@{stage=$stage; panel=$menu})
    }
    $result = [ordered]@{}
    Open-Stage 'Project'
    Save-Menu 'Project' 'vehicle-layout-and-project-tools' -ImmediateParent
    # Exercise both sides of a linked project. The ordinary empty-project fixture
    # cannot display either of the navigation buttons for switching file pairs.
    $workingDocument = Join-Path $fixture 'Working.sldasm'
    [IO.File]::WriteAllText($workingDocument, '')
    $working = $project.GetType().GetMethod('Open').Invoke($null, @([string]$workingDocument))
    $receiptType = $assembly.GetType('BeamNG.Cad.Preparation.AssociationAssembly+Receipt', $true)
    $receipt = [Activator]::CreateInstance($receiptType, $true)
    $receipt.Status = 'completed'
    $receipt.SourceProject = $project.FilePath
    $receipt.SourceDocument = $document
    $receipt.Project = $working.FilePath
    $receipt.Assembly = $workingDocument
    $receiptPath = Join-Path $fixture 'working-assembly.json'
    [void]$assembly.GetType('BeamNG.Cad.Preparation.JsonFile').GetMethod('Write').MakeGenericMethod($receiptType).Invoke($null, @([string]$receiptPath,$receipt.PSObject.BaseObject))
    [void]$assembly.GetType('BeamNG.Cad.Preparation.CompanionAssemblyLink').GetMethod('Register').Invoke($null, @([string]$receiptPath))
    Open-Stage 'Project'
    Save-Menu 'Project · Companion selected by source' 'open-current-companion'
    (Find-Button $pane 'open-current-companion').PerformClick()
    [Windows.Forms.Application]::DoEvents()
    if ($app.ActiveDoc.GetPathName() -ne $workingDocument -or $settings.Reload().ProjectForDocument($workingDocument).FilePath -ne $working.FilePath) {
        $reason = $type.GetField('linkRefusal', $flags).GetValue($pane)
        throw "Open current companion failed to select the working assembly and project. $reason"
    }
    Save-Menu 'Project · Source' 'open-source-project'
    (Find-Button $pane 'open-source-project').PerformClick()
    [Windows.Forms.Application]::DoEvents()
    if ($app.ActiveDoc.GetPathName() -ne $document -or $settings.Reload().ProjectForDocument($document).FilePath -ne $project.FilePath) {
        $reason = $type.GetField('linkRefusal', $flags).GetValue($pane)
        throw "Open source project failed to return to the source assembly and project. $reason"
    }
    foreach ($sidecar in ($project.FilePath + '.companion.json'), ($working.FilePath + '.companion.json'), $receiptPath) {
        Remove-Item -LiteralPath $sidecar
    }
    [void]$type.GetMethod('SelectProject', $flags).Invoke($pane, @($project,$app.ActiveDoc))
    Open-Stage 'Project'
    [void]$type.GetMethod('OpenProjectTools', $flags).Invoke($pane, @())
    [Windows.Forms.Application]::DoEvents()
    Save-Menu 'Project · Vehicle setup · Layout' 'apply-vehicle-setup'
    $setup = $pane.Controls.Find('VehicleSetupPages', $true)[0]
    foreach ($case in @(@('Companion','create-companion-copy'),@('Physics import','import-physics-template'))) {
        $setup.SelectedTab = @($setup.TabPages | Where-Object Text -eq $case[0])[0]
        [Windows.Forms.Application]::DoEvents()
        Save-Menu ('Project · ' + $case[0]) $case[1] -ImmediateParent
    }
    Open-Stage 'Components'
    Save-Menu 'Components · CAD assignment' 'set-to-selected'
    $tabs = $pane.Controls.Find('ComponentDetails', $true)[0]
    $tabs.SelectedTab = @($tabs.TabPages | Where-Object Text -eq 'Appearance')[0]
    [Windows.Forms.Application]::DoEvents()
    Save-Menu 'Components · Appearance' 'save-visual-assignment'
    Open-Stage 'Verify'
    Save-Menu 'Verify' 'check-archive-spawn'
    Open-Stage 'Build'
    Save-Menu 'Build' 'refresh-tagged-cad'
    Save-Menu 'Build' 'regenerate-physics-package'
    Open-Stage 'Frame'
    Save-Menu 'Frame' 'prepare-actual-hull' -ImmediateParent
    Open-Stage 'Joints'
    Save-Menu 'Joints' 'scan-native-mates' -ImmediateParent
    Save-Menu 'Joints' 'capture-selected-cad-point' -ImmediateParent
    Open-Stage 'Materials'
    Save-Menu 'Materials' 'set-sheet-thickness' -ImmediateParent
    Save-Menu 'Materials' 'refresh-materials' -ImmediateParent
    Open-Stage 'Delivery'
    Save-Menu 'Delivery' 'choose-build' -ImmediateParent
    Save-Menu 'Delivery' 'install-selected-build' -ImmediateParent
    if ($Write) {
        $json = (ConvertTo-Json -InputObject $result -Depth 50).Replace([string][char]13,'') + [char]10
        [IO.File]::WriteAllText($Destination, $json, [Text.UTF8Encoding]::new($false))
    } else {
        $saved = Get-Content -Raw -Encoding UTF8 -LiteralPath $Destination | ConvertFrom-Json
        $changed = [Collections.Generic.List[string]]::new()
        foreach ($id in @($result.Keys) + @($saved.PSObject.Properties.Name) | Select-Object -Unique) {
            if ((ConvertTo-Json $saved.$id -Depth 50 -Compress) -cne (ConvertTo-Json $result[$id] -Depth 50 -Compress)) {
                if ($NativeCaptureDirectory) {
                    $actual = Join-Path $NativeCaptureDirectory ($id + '.actual.json')
                    [IO.File]::WriteAllText($actual, (ConvertTo-Json $result[$id] -Depth 50), [Text.UTF8Encoding]::new($false))
                }
                $changed.Add($id)
            }
        }
        if ($changed.Count) {
            if ($NativeCaptureDirectory) {
                $all = Join-Path $NativeCaptureDirectory 'workspace-menus.actual.json'
                [IO.File]::WriteAllText($all, (ConvertTo-Json $result -Depth 50), [Text.UTF8Encoding]::new($false))
            }
            throw "Handbook panels changed: $($changed -join ', '). Inspect the compiled panels and regenerate the reviewed snapshots."
        }
        Write-Output "Verified $($result.Count) compiled handbook panels."
    }
} finally {
    $hostForm.Dispose()
    $full = (Resolve-Path -LiteralPath $fixture).Path
    if ([IO.Path]::GetDirectoryName($full) -eq [IO.Path]::GetTempPath().TrimEnd('\') -and [IO.Path]::GetFileName($full) -match '^handbook-menu-[a-f0-9]{32}$') {
        Remove-Item -LiteralPath $full -Recurse -Force
    }
}
