param([Parameter(Mandatory)][string]$RunDirectory)
$ErrorActionPreference = 'Stop'
$root = $RunDirectory
$target = '6267b7cfea8d45a4b628e3fb1365b9f0'
$axle = 'aeec4069f65c46499a9c181ee557d6fe'
$path = Join-Path $root 'alignment-api.json'
$inputPath = Join-Path $root 'native-project.json'
Copy-Item -LiteralPath $inputPath -Destination $path
$serializer = New-Object System.Web.Script.Serialization.JavaScriptSerializer
$token = [Threading.CancellationToken]::None
function Pin([string]$file) { (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant() }
function Align($file,$pin,$component,$offset,$rotation,$cancellation) {
    [BeamNG.Cad.Preparation.AppearanceAlignment]::Apply($file,$pin,$component,$offset,$rotation,$cancellation)
}
function ExpectBlocker($code,[scriptblock]$action) {
    $before = Pin $path
    try { $null = & $action } catch {
        $errorRoot = $_.Exception.GetBaseException()
        if ($code -eq 'cancelled' -and $errorRoot -is [OperationCanceledException] -or $errorRoot.Message.StartsWith($code + ':')) {
            if ((Pin $path) -ne $before) { throw "$code changed saved project bytes" }
            return $code
        }
        throw
    }
    throw "Accepted an invalid request for $code"
}
$zero = [double[]]@(0,0,0)
$moves = @(
    @{offset=[double[]]@(120,-35,7); angles=[double[]]@(30,-45,70)},
    @{offset=$zero; angles=$zero}
)
for ($i=0; $i -lt $moves.Count; $i++) {
    $move = $moves[$i]
    $receipt = Align $path (Pin $path) $target $move.offset $move.angles $token
    [IO.File]::WriteAllText((Join-Path $root "api-$i-receipt.json"),$serializer.Serialize($receipt))
    Copy-Item -LiteralPath $path -Destination (Join-Path $root "api-$i-project.json")
}
$blockers = @(
    ExpectBlocker 'missing_appearance' { Align $path (Pin $path) $axle $zero $zero $token }
    ExpectBlocker 'missing_component' { Align $path (Pin $path) 'absent' $zero $zero $token }
    ExpectBlocker 'stale_project' { Align $path (Pin $inputPath) $target $zero $zero $token }
    ExpectBlocker 'cancelled' { Align $path (Pin $path) $target $zero $zero ([Threading.CancellationToken]::new($true)) }
    ExpectBlocker 'invalid_alignment' { Align $path (Pin $path) $target @(1,2) $zero $token }
    ExpectBlocker 'invalid_alignment' { Align $path (Pin $path) $target $zero @([double]::NaN,0,0) $token }
    ExpectBlocker 'invalid_alignment' { Align $path (Pin $path) $target @(0,-100001,0) $zero $token }
)
$unavailable = Join-Path $root 'unavailable.SLDASM'
if (Test-Path -LiteralPath $unavailable) { throw 'Fixture requires an absent assembly' }
$other = Join-Path $root 'alignment-without-cad.json'
$project = Get-Content -Raw -LiteralPath $inputPath | ConvertFrom-Json
$project.SourceDocument = $unavailable
[IO.File]::WriteAllText($other,($project | ConvertTo-Json -Depth 60 -Compress))
$offline = Align $other (Pin $other) $target $moves[0].offset $moves[0].angles $token
[IO.File]::WriteAllText((Join-Path $root 'alignment-offline.json'),(@{
    blockers=$blockers; absentCadInput=$offline.InputProjectSha256; absentCadSave=$offline.SavedProjectSha256
} | ConvertTo-Json -Depth 3 -Compress))
