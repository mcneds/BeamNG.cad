param([Parameter(Mandatory)][string]$BuildDirectory,
      [Parameter(Mandatory)][string]$ProjectA, [Parameter(Mandatory)][string]$ProjectB,
      [string]$Configuration='Default')
$ErrorActionPreference='Stop'
$root=$env:BEAMNG_CAD_RUN_ROOT
if(!$root){throw 'Initialize development storage for a fresh run.'}
$inputs=@($ProjectA,$ProjectB)
$utf8=New-Object System.Text.UTF8Encoding($false)
foreach($index in 0,1){
    $label=@('A','B')[$index]
    $path=Join-Path $root ($label+'.json')
    if(Test-Path -LiteralPath $path){throw 'Use a fresh run.'}
    $fixture=Get-Content -Encoding UTF8 -Raw -LiteralPath $inputs[$index] | ConvertFrom-Json
    $document=Join-Path $root ("assembly-"+$label+".SLDASM")
    Copy-Item -LiteralPath $fixture.SourceDocument -Destination $document
    $fixture.SourceDocument=$document
    [IO.File]::WriteAllText($path,($fixture | ConvertTo-Json -Depth 100),$utf8)
    $profile=Get-Content -Encoding UTF8 -Raw -LiteralPath ($inputs[$index]+'.profile.json') | ConvertFrom-Json
    $profile.Name="Saved project "+$label
    [IO.File]::WriteAllText(($path+'.profile.json'),($profile | ConvertTo-Json),$utf8)
}
& "$PSScriptRoot/Test-NativeCapture.ps1" -BuildDirectory $BuildDirectory -ProjectPath "$root/A.json" -Configuration $Configuration -OpenSavedProject
