$ErrorActionPreference = 'Stop'

$exporter = Join-Path $PSScriptRoot 'Export-CoiloverMeasurement.ps1'
$fixtureRoot = Join-Path ([IO.Path]::GetTempPath()) (
    'coilover-capture-guard-' + [Guid]::NewGuid().ToString('N')
)
$destination = Join-Path $fixtureRoot 'existing-capture'
$assemblyStub = Join-Path $fixtureRoot 'not-an-assembly.dll'

function Get-CaptureSnapshot([string]$Path) {
    Get-ChildItem -LiteralPath $Path -Force |
        Sort-Object Name |
        ForEach-Object {
            if ($_.PSIsContainer) {
                'directory:' + $_.Name
            } else {
                $_.Name + ':' +
                    (Get-FileHash -LiteralPath $_.FullName -Algorithm SHA256).Hash
            }
        }
}

try {
    [void][IO.Directory]::CreateDirectory($destination)
    [IO.File]::WriteAllText(
        $assemblyStub,
        'The destination guard must reject before loading this file.'
    )

    foreach ($name in @(
        'callout.png',
        'comparison.png',
        'comparison.txt',
        'applied.txt'
    )) {
        [IO.File]::WriteAllText(
            (Join-Path $destination $name),
            'Existing capture evidence: ' + $name
        )
    }

    $before = @(Get-CaptureSnapshot $destination)
    $rejected = $false

    try {
        & $exporter -AssemblyPath $assemblyStub -Destination $destination
    } catch {
        if ($_.Exception.Message -ne 'Use an empty coilover capture directory.') {
            throw
        }
        $rejected = $true
    }

    if (-not $rejected) {
        throw 'The exporter accepted a nonempty destination.'
    }

    $after = @(Get-CaptureSnapshot $destination)
    if (Compare-Object -ReferenceObject $before -DifferenceObject $after) {
        throw 'The rejected export changed existing evidence or left extra files.'
    }

    Write-Output 'PASS nonempty capture destination rejected without changing evidence.'
} finally {
    if (Test-Path -LiteralPath $fixtureRoot) {
        Remove-Item -LiteralPath $fixtureRoot -Recurse -Force
    }
}
