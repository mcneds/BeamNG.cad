param(
    [Parameter(Mandatory)][string]$Manifest,
    [Parameter(Mandatory)][string]$Snapshot,
    [Parameter(Mandatory)][string]$WorkDirectory,
    [string]$Python = 'python'
)
$ErrorActionPreference = 'Stop'
. "$PSScriptRoot\SeatCamera.ps1"

function Assert-SeatCamera($Session, $Owner, $Millimetres) {
    if ($Session.Editor.ComponentId -cne $Owner -or $Session.Editor.HeightM -ne ($Millimetres / 1000.0)) {
        throw "Unexpected owner or height. Expected $Owner, $Millimetres mm."
    }
}

$duplicates = [Collections.Generic.Dictionary[string,string]]::new()
$duplicates.Add('a','Seat')
$duplicates.Add('b','Seat')
$editor = [Activator]::CreateInstance($seatEditorType, @($duplicates, 'b', 0.4))
try {
    $picker = $editor.Controls | Where-Object AccessibleName -eq 'Seat component'
    if ($picker.SelectedItem -cne 'Seat [b]' -or $editor.ComponentId -cne 'b') { throw 'Ambiguous selection' }
    $picker.SelectedIndex = 1
    if ($editor.ComponentId -cne 'a') { throw 'Selected the wrong component' }
} finally { $editor.Dispose() }
foreach ($case in @(@('foreign', 0.4), @('a', 3.1))) {
    try {
        $invalid = [Activator]::CreateInstance($seatEditorType, @($duplicates, $case[0], $case[1]))
        $invalid.Dispose()
        throw 'Invalid stored settings were silently accepted'
    } catch {
        if ($_.Exception.GetBaseException().Message -notmatch 'saved seat component is missing|Seat height must be') { throw }
    }
}

$inputFile = $Manifest
$pin = $Snapshot
foreach ($mm in 400, 650, 0) {
    $session = New-SeatCameraDialog $inputFile $pin
    try {
        $fields = $session.Editor.Controls
        $seats = $fields | Where-Object AccessibleName -eq 'Seat component'
        $height = $fields | Where-Object AccessibleName -eq 'Height above seat center (mm)'
        if ($seats -isnot [Windows.Forms.ComboBox] -or $height -isnot [Windows.Forms.NumericUpDown] -or
            $session.Form.AcceptButton.DialogResult -ne 'OK' -or $session.Form.CancelButton.DialogResult -ne 'Cancel') {
            throw 'Missing production fields or dialog actions'
        }
        if ($mm -eq 400) {
            if ($height.Enabled -or $seats.Items.Count -ne 34) { throw 'Expected 33 components and Off' }
            $seats.SelectedItem = 'accessory'
        }
        if (-not $height.Enabled) { throw 'Seat height should be enabled' }
        if ($mm -eq 0) {
            $seats.SelectedIndex = 0
            if ($height.Enabled) { throw 'Off left the height enabled' }
        } else { $height.Value = $mm }
        $destination = Join-Path $WorkDirectory "seat-$mm"
        $saved = Save-SeatCameraCapture $session $destination
        $pin = $saved.snapshot
        $inputFile = Join-Path $destination 'capture.json'
    } finally { $session.Form.Dispose() }
    $opened = New-SeatCameraDialog $inputFile $pin
    try {
        if ($mm -eq 0) { Assert-SeatCamera $opened $null 400 }
        else { Assert-SeatCamera $opened 'accessory' $mm }
    } finally { $opened.Form.Dispose() }
}

# Swap to a different valid revision between open and save. The changed manifest must be refused.
$session = New-SeatCameraDialog $Manifest $Snapshot
try {
    $session.Manifest = $inputFile
    $destination = Join-Path $WorkDirectory 'stale'
    try {
        Save-SeatCameraCapture $session $destination
        throw 'Stale edit was accepted'
    } catch { if ($_.Exception.Message -notmatch 'snapshot_mismatch') { throw } }
    if (Test-Path -LiteralPath $destination) { throw 'Stale edit published output' }
} finally { $session.Form.Dispose() }
if ([AppDomain]::CurrentDomain.GetAssemblies().GetName().Name -match '^(SolidWorks\.|Xarial\.|beamng\.cad$)') {
    throw 'The offline control loaded a native dependency'
}
