param(
    [Parameter(Mandatory)][string]$BuildDirectory,
    [Parameter(Mandatory)][string]$WorkDirectory
)
$ErrorActionPreference = 'Stop'
if ([Threading.Thread]::CurrentThread.ApartmentState -ne 'STA') { throw 'Use Windows PowerShell with -STA.' }
$root = (New-Item -ItemType Directory -Path $WorkDirectory).FullName
$bin = (Resolve-Path $BuildDirectory).Path
$shared = [Reflection.Assembly]::LoadFrom("$bin/BeamNG.Cad.Application.dll")
$controls = [Reflection.Assembly]::LoadFrom("$bin/BeamNG.Cad.Controls.dll")
$rules = $shared.GetType('BeamNG.Cad.Engineering.SeatCameraRules', $true)
$editor = $controls.GetType('BeamNG.Cad.UI.SeatCameraEditor', $true)
$names = [Collections.Generic.Dictionary[string,string]]::new()
$names.Add('pad','Seat')
$names.Add('rear','Seat')
$path = Join-Path $root 'project.json'
$seed = '{"Version":2,"Identity":{"id":"aaaaaaaaaaaaaaaaaaaaaaaaaaaaaaaa","namespace":"car_aaaaaaaa"},"SourceDocument":"car.SLDASM","Anchors":[],"Components":[{"Id":"pad","Name":"Seat"},{"Id":"rear","Name":"Seat"}],"Connections":[],"JointWorkspace":{"Mode":"legacy"}}'
[IO.File]::WriteAllText($path, $seed)

function Get-SeatPin { (Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant() }
function Assert-SeatRefusal([string]$reason, [scriptblock]$action) {
    $before = Get-SeatPin
    try { & $action }
    catch {
        if ($_.Exception.GetBaseException().Message -notlike "*$reason*") { throw }
        if ((Get-SeatPin) -ne $before) { throw "Project changed on $reason" }
        return
    }
    throw "Expected refusal for $reason"
}

# Load the add-in only after exercising the shared control on its own.
$panel = [Activator]::CreateInstance($editor, @($names, 'rear', 0.4))
try {
    Assert-SeatRefusal 'missing_component' { $panel.SelectComponent('PAD') }
    Assert-SeatRefusal 'missing_component' { $rules::RequireOwner([string[]]@('pad','pad'), 'pad') }
    if ($panel.ComponentId -cne 'rear') { throw 'Failed selection changed the owner' }
    $panel.SelectComponent('pad')
    $height = $panel.Controls | Where-Object AccessibleName -eq 'Height above seat center (mm)'
    if ($height.Maximum -ne 3000 -or $height.Minimum -ne 0) { throw 'Wrong editor bounds' }
    if ([AppDomain]::CurrentDomain.GetAssemblies().GetName().Name -match '^(SolidWorks\.|Xarial\.|beamng\.cad$)') {
        throw 'The editor required a native dependency'
    }

    $addin = [Reflection.Assembly]::LoadFrom("$bin/beamng.cad.dll")
    $configuration = $addin.GetType('BeamNG.Cad.Preparation.VehicleConfiguration', $true)
    $initial = Get-SeatPin
    foreach ($mm in 0,650,3000) {
        $height.Value = $mm
        $pin = Get-SeatPin
        $receipt = $configuration::SetSeatCamera($path, $pin, $panel.ComponentId, $panel.HeightM)
        $saved = (Get-Content -Raw -LiteralPath $path | ConvertFrom-Json).SeatCamera
        if ($saved.ComponentId -cne 'pad' -or $saved.HeightM -ne ($mm / 1000.0) -or
            $receipt.InputProjectSha256 -ne $pin -or $receipt.SavedProjectSha256 -ne (Get-SeatPin)) {
            throw "Incorrect saved camera or receipt at $mm mm"
        }
    }
    $pin = Get-SeatPin
    Assert-SeatRefusal 'stale_project' { $configuration::SetSeatCamera($path,$initial,'rear',1) }
    Assert-SeatRefusal 'missing_component' { $configuration::SetSeatCamera($path,$pin,'PAD',1) }
    foreach ($bad in -0.001,3.001,[double]::NaN,[double]::PositiveInfinity,[double]::NegativeInfinity) {
        Assert-SeatRefusal 'Seat height must be' { [Activator]::CreateInstance($editor, @($names, 'pad', $bad)) }
        Assert-SeatRefusal 'Seat height must be' { $configuration::SetSeatCamera($path,$pin,'pad',$bad) }
    }
    $picker = $panel.Controls | Where-Object AccessibleName -eq 'Seat component'
    $picker.SelectedIndex = 0
    if ($null -ne $panel.ComponentId -or $height.Enabled) { throw 'Editor did not turn off' }
    $receipt = $configuration::SetSeatCamera($path,$pin,[NullString]::Value,0)
    if ($null -ne (Get-Content -Raw -LiteralPath $path | ConvertFrom-Json).SeatCamera -or
        $receipt.SavedProjectSha256 -ne (Get-SeatPin)) { throw 'Off did not clear the saved camera' }
} finally { $panel.Dispose() }
Write-Output 'PASS compiled seat editor, owner identity, height limits, pinned receipts, refusals and Off'
