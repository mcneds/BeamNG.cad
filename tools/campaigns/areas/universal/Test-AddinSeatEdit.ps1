param([Parameter(Mandatory)][string]$AssemblyPath,
      [Parameter(Mandatory)][string]$Project,
      [Parameter(Mandatory)][string]$WorkDirectory)
$ErrorActionPreference = 'Stop'
$assembly = [Reflection.Assembly]::LoadFrom((Resolve-Path $AssemblyPath).Path)
$projectType = $assembly.GetType('BeamNG.Cad.Preparation.VehicleProject', $true)
$configuration = $assembly.GetType('BeamNG.Cad.Preparation.VehicleConfiguration', $true)
$controls = [Reflection.Assembly]::LoadFrom((Join-Path (Split-Path $AssemblyPath) 'BeamNG.Cad.Controls.dll'))
$editorType = $controls.GetType('BeamNG.Cad.UI.SeatCameraEditor', $true)
foreach ($mm in 400, 650) {
    $path = Join-Path $WorkDirectory "addin-$mm.json"
    if (Test-Path $path) { throw "Expected fresh output $path" }
    Copy-Item -LiteralPath $Project -Destination $path
    $pin = (Get-FileHash -LiteralPath $path).Hash.ToLowerInvariant()
    $vehicle = $projectType::Load($path)
    $names = [Collections.Generic.Dictionary[string,string]]::new()
    foreach ($component in $vehicle.Components) { $names.Add($component.Id, $component.Name) }
    $height = if ($vehicle.SeatCamera) { $vehicle.SeatCamera.HeightM } else { 0.4 }
    $editor = [Activator]::CreateInstance($editorType, @($names, $vehicle.SeatCamera.ComponentId, $height))
    try {
        $owner = $editor.Controls | Where-Object AccessibleName -eq 'Seat component'
        $inputField = $editor.Controls | Where-Object AccessibleName -eq 'Height above seat center (mm)'
        if ($mm -eq 400) { $owner.SelectedItem = 'accessory' }
        if ($editor.ComponentId -cne 'accessory' -or $editor.HeightM -ne 0.4) { throw 'Seat state mismatch' }
        $inputField.Value = $mm
        $null = $configuration::SetSeatCamera($path, $pin, $editor.ComponentId, $editor.HeightM)
    } finally { $editor.Dispose() }
    $saved = $projectType::Load($path)
    if ($saved.SeatCamera.HeightM -ne ($mm / 1000.0) -or $saved.SeatCamera.ComponentId -cne 'accessory') {
        throw 'Saved add-in camera mismatch'
    }
    $Project = $path
}
