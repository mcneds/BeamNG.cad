# Load only the production WinForms control. No add-in assembly or CAD runtime is needed.
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use Windows PowerShell with -STA.' }
Add-Type -AssemblyName System.Windows.Forms
$application = Join-Path $PSScriptRoot '..\..\..\..\beamng.cad'
$sources = @(
    (Join-Path $application 'Shared\Application\SeatCameraRules.cs')
    (Join-Path $application 'Shared\Controls\SeatCameraEditor.cs')
)
$seatEditorType = Add-Type -Path $sources -PassThru -WarningAction SilentlyContinue -ReferencedAssemblies System.Windows.Forms,System.Drawing,System.Core |
    Where-Object FullName -eq 'BeamNG.Cad.UI.SeatCameraEditor'
$captureCli = Join-Path $application 'FramePipeline\vehicle_capture.py'

function Invoke-SeatCaptureCommand([string[]]$Arguments) {
    $result = & $Python -B $captureCli @Arguments
    if ($LASTEXITCODE -ne 0) { throw "Seat camera operation refused. $result" }
    # The worker may emit CAD_PROGRESS lines before its JSON receipt.
    @($result)[-1] | ConvertFrom-Json
}

function New-SeatCameraDialog([string]$Manifest, [string]$Snapshot) {
    $manifestPath = (Resolve-Path -LiteralPath $Manifest).Path
    $inspect = @('inspect', $manifestPath, '--snapshot', $Snapshot, '--attribute')
    $groups = Invoke-SeatCaptureCommand ($inspect + 'component-types')
    $camera = Invoke-SeatCaptureCommand ($inspect + 'seat-camera')
    $names = [Collections.Generic.Dictionary[string,string]]::new()
    foreach ($item in $groups.value) { $names.Add($item.Id, $item.Name) }
    $saved = $camera.value.settings
    $height = if ($null -eq $saved) { 0.4 } else { [double]$saved.HeightM }
    $editor = [Activator]::CreateInstance($seatEditorType, @($names, $saved.ComponentId, $height))
    $dialog = [Windows.Forms.Form]::new()
    $dialog.Text = 'Seat camera'
    $dialog.AutoSize = $true
    $dialog.AutoSizeMode = 'GrowAndShrink'
    $dialog.FormBorderStyle = 'FixedDialog'
    $dialog.MaximizeBox = $false
    $dialog.MinimizeBox = $false
    $save = [Windows.Forms.Button]::new()
    $save.Text = 'Save'
    $save.DialogResult = 'OK'
    $editor.Attach($dialog, $save)
    [pscustomobject]@{
        Form = $dialog
        Editor = $editor
        Manifest = $manifestPath
        Snapshot = $camera.snapshot
        Configuration = $camera.configuration
        ProjectId = $camera.projectId
    }
}

function Save-SeatCameraCapture($Session, [string]$Destination) {
    $change = [ordered]@{parameter='seatCamera'; componentId=$Session.Editor.ComponentId}
    if ($null -ne $change.componentId) { $change.heightM = $Session.Editor.HeightM }
    $request = [ordered]@{
        format='beamng.cad.capture-edits'
        version=1
        parentSnapshot=$Session.Snapshot
        projectId=$Session.ProjectId
        configuration=$Session.Configuration
        changes=@($change)
    }
    $file = [IO.Path]::GetTempFileName()
    try {
        $bytes = [Text.Encoding]::UTF8.GetBytes(($request | ConvertTo-Json -Depth 4 -Compress))
        $sha = [Security.Cryptography.SHA256]::Create()
        try { $pin = [BitConverter]::ToString($sha.ComputeHash($bytes)).Replace('-', '').ToLowerInvariant() }
        finally { $sha.Dispose() }
        [IO.File]::WriteAllBytes($file, $bytes)
        Invoke-SeatCaptureCommand @('derive', $Session.Manifest, '--snapshot', $Session.Snapshot,
            '--edits', $file, '--edits-sha256', $pin, '--output', $Destination)
    } finally { Remove-Item -LiteralPath $file }
}
