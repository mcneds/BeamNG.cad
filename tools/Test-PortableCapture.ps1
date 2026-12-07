<#
.SYNOPSIS
Publish, relocate and verify a pinned capture with Python and the built add-in reader.
#>
param([Parameter(Mandatory)][string]$AssemblyPath, [string]$ScratchRoot = $env:BEAMNG_CAD_RUN_ROOT, [string]$PythonExecutable = "python")
$ErrorActionPreference = 'Stop'
if (!$ScratchRoot) { throw 'Enter development storage before running this check.' }
$repo = (Resolve-Path "$PSScriptRoot/..").Path
$scratch = Join-Path $ScratchRoot ('capture-' + [Guid]::NewGuid().ToString('N'))
[void][IO.Directory]::CreateDirectory($scratch)
$source = Join-Path $scratch 'source'
$published = Join-Path $scratch 'published'
$moved = Join-Path $scratch 'relocated'
$manifest = Join-Path $moved 'capture.json'
Copy-Item -Recurse -LiteralPath "$repo/tests/fixtures/capture-v1" -Destination $source
$dll = (Resolve-Path -LiteralPath $AssemblyPath).Path
$pipeline = Join-Path (Split-Path -Parent $dll) 'FramePipeline'
$cli = Join-Path $pipeline 'capture_manifest.py'
$operations = & $PythonExecutable -B -S (Join-Path $pipeline 'vehicle_capture.py') describe | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or @($operations.operations.id) -notcontains 'capture.verify') { throw 'Packaged capture CLI is unavailable.' }
$assembly = [Reflection.Assembly]::LoadFrom($dll)
$open = $assembly.GetType('BeamNG.Cad.Preparation.CaptureManifest', $true).GetMethod('Open')
$receipt = & $PythonExecutable -B $cli publish "$source/capture.json" $published | ConvertFrom-Json
if ($LASTEXITCODE -ne 0) { throw 'Capture publication failed.' }
Rename-Item -LiteralPath $source -NewName 'offline-original'
Move-Item -LiteralPath $published -Destination $moved
function Open-Capture([string]$Pin) {
    $values = [object[]]::new(2)
    $values[0] = $manifest.PSObject.BaseObject
    if ($Pin) { $values[1] = $Pin.PSObject.BaseObject }
    $open.Invoke($null, $values)
}
$result = Open-Capture $receipt.snapshot
$python = & $PythonExecutable -B $cli verify $manifest --snapshot $receipt.snapshot | ConvertFrom-Json
if ($LASTEXITCODE -ne 0 -or $python.snapshot -cne $result.Snapshot -or $python.artifacts -ne 3) { throw 'Reader disagreement.' }
$project = Get-Content -Raw -LiteralPath $result.Artifacts['project'] | ConvertFrom-Json
$loadProject = $assembly.GetType('BeamNG.Cad.Preparation.VehicleProject', $true).GetMethod('Load')
$projectPath = $result.Artifacts['project']
$projectHash = (Get-FileHash -LiteralPath $projectPath).Hash
$legacy = $loadProject.Invoke($null, @($projectPath.PSObject.BaseObject))
if ($legacy.Version -ne 3 -or $legacy.Identity.Id -cne $result.ProjectId -or
    (Get-FileHash -LiteralPath $projectPath).Hash -cne $projectHash) { throw 'Saved project compatibility failed.' }
# Worker-authored fields on historical projects must survive a normal add-in save.
$roundtrip = Join-Path $scratch 'legacy-project.json'
$project | Add-Member NoteProperty Mounts @('mount-fixture')
$project.Components[0] | Add-Member NoteProperty ProvisionalElastic @{ young_pa = 70e9; reason = 'fixture' }
$project | Add-Member NoteProperty JointWorkspace @{ Joints = @(@{ Id = 'hinge'; DegreesOfFreedom = @('rotation') }) }
[IO.File]::WriteAllText($roundtrip, ($project | ConvertTo-Json -Depth 10))
$copy = $loadProject.Invoke($null, @($roundtrip.PSObject.BaseObject))
$copy.Save()
$saved = Get-Content -Raw -LiteralPath $roundtrip | ConvertFrom-Json
if ($saved.Mounts[0] -cne 'mount-fixture' -or $saved.Components[0].ProvisionalElastic.young_pa -ne 70e9 -or
    $saved.JointWorkspace.Joints[0].DegreesOfFreedom[0] -cne 'rotation') { throw 'Saved project lost extension fields.' }
$geometry = Get-Content -Raw -LiteralPath $result.Artifacts['panel'] | ConvertFrom-Json
$mesh = Join-Path (Join-Path $moved $project.Components[0].GeometryDirectory) $geometry.Meshes[0].File
if ((Resolve-Path $mesh).Path -ne $result.Artifacts['panel-body'] -or $result.ProjectId -cne $project.Identity.id) {
    throw 'Relocated worker input references disagree.'
}
function Check-Rejection([string]$Code, [string]$Pin) {
    $argsForReader = @('verify', $manifest)
    if ($Pin) { $argsForReader += @('--snapshot', $Pin) }
    $diagnostic = & $PythonExecutable -B $cli @argsForReader | ConvertFrom-Json
    if ($LASTEXITCODE -ne 1 -or $diagnostic.code -cne $Code -or !$diagnostic.action) { throw "Python expected $Code" }
    try { [void](Open-Capture $Pin) }
    catch {
        if ($_.Exception.GetBaseException().Message.StartsWith($Code + ':')) { return }
        throw
    }
    throw "C# accepted $Code"
}
Check-Rejection 'snapshot_mismatch' ('0' * 64)
$original = [IO.File]::ReadAllBytes($manifest)
$data = Get-Content -Raw $manifest | ConvertFrom-Json
$claimed = $data.projectId
$data.projectId = 'd' * 32
[IO.File]::WriteAllText($manifest, ($data | ConvertTo-Json -Depth 8))
Check-Rejection 'project_mismatch'
$data.projectId = $claimed
$data.version = 2
[IO.File]::WriteAllText($manifest, ($data | ConvertTo-Json -Depth 8))
Check-Rejection 'unsupported_version'
$data.version = 1
$data.files[0].path = '../outside.json'
[IO.File]::WriteAllText($manifest, ($data | ConvertTo-Json -Depth 8))
Check-Rejection 'invalid_path'
[IO.File]::WriteAllBytes($manifest, $original)
[IO.File]::AppendAllText($mesh, 'changed')
Check-Rejection 'changed_artifact'
$failed = Join-Path $scratch 'failed-publication'
$errorResult = & $PythonExecutable -B $cli publish $manifest $failed | ConvertFrom-Json
if ($LASTEXITCODE -ne 1 -or $errorResult.code -ne 'changed_artifact' -or (Test-Path $failed)) { throw 'Partial publication.' }
Rename-Item -LiteralPath $mesh -NewName 'missing.stl'
Check-Rejection 'missing_artifact'
[pscustomobject]@{ fixture='capture-v1'; snapshot=$receipt.snapshot; artifacts=$python.artifacts
    readers=@('add-in DLL','Python CLI'); passed=@('relocation','pinned identity','project mismatch','unsupported version','path escape',
    'changed bytes','failed publication','missing input','existing project load without rewrite','historical authoring fields survive save') } | ConvertTo-Json
# The final negative test intentionally leaves the Python worker exit code at 1.
exit 0
