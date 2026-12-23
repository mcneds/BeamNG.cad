<#
.SYNOPSIS
Build the x64 MSI and optional embedded offline handbook in a fresh staging directory.
#>
param(
    [Parameter(Mandatory)][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version,
    [string]$OutputDirectory = $env:BEAMNG_CAD_RUN_ROOT,
    [string]$Go = 'go',
    [switch]$IncludeUpgradeFixture
)
$ErrorActionPreference = 'Stop'
$productVersion = [version]$Version
if ($productVersion.Major -gt 255 -or $productVersion.Minor -gt 255 -or $productVersion.Build -gt 65535 -or $productVersion -eq [version]'0.0.0') {
    throw 'Choose an MSI product version above 0.0.0, up to 255.255.65535.'
}
if (-not $OutputDirectory) { throw 'Supply an output directory or start the development storage launcher.' }
$stage = Join-Path ([IO.Path]::GetFullPath($OutputDirectory)) "installer-$Version"
if (Test-Path -LiteralPath $stage) { throw "Use a fresh output directory. Staging already exists at $stage" }
$repo = Split-Path $PSScriptRoot -Parent
$payload = Join-Path $stage 'addin'
$handbook = Join-Path $stage 'handbook'
$site = Join-Path $handbook 'site'
New-Item $payload,$handbook -ItemType Directory | Out-Null
$goExe = (Get-Command $Go -CommandType Application | Select-Object -First 1).Source
if ($env:BEAMNG_CAD_DEV_ROOT) {
    $env:GOCACHE = Join-Path $env:BEAMNG_CAD_DEV_ROOT 'cache\go-build'
    $env:GOPATH = Join-Path $env:BEAMNG_CAD_DEV_ROOT 'cache\gopath'
}
$goRoot = & $goExe env GOROOT
if ($LASTEXITCODE) { throw 'Go toolchain unavailable.' }

& dotnet build "$repo\beamng.cad\beamng.cad.csproj" -c Release -p:XCadRegDll=false -p:BeamNGPushOnBuild=false "-p:OutputPath=$payload" -p:AppendTargetFrameworkToOutputPath=false -p:DebugType=None
if ($LASTEXITCODE) { throw 'Release build failed.' }
foreach ($notice in 'LICENSE','LICENSE-EXCEPTION.txt','THIRD-PARTY-NOTICES.md') {
    Copy-Item -LiteralPath (Join-Path $repo $notice) -Destination $payload
}
Push-Location (Join-Path $repo 'website')
try {
    & npm.cmd run build
    if ($LASTEXITCODE) { throw 'Production handbook build failed.' }
    Copy-Item -LiteralPath dist -Destination $site -Recurse
} finally { Pop-Location }
Copy-Item -LiteralPath "$PSScriptRoot\handbook\main.go" -Destination $handbook
$licenses = New-Item (Join-Path $site 'licenses') -ItemType Directory
Copy-Item -LiteralPath "$goRoot\LICENSE" -Destination "$licenses\Go.txt"
foreach ($module in 'astro','@astrojs/starlight','three') {
    Copy-Item -LiteralPath "$repo\website\node_modules\$module\LICENSE" -Destination (Join-Path $licenses (($module -replace '[/@]','_') + '.txt'))
}
Copy-Item -LiteralPath "$repo\website\node_modules\pagefind\LICENSE" -Destination (Join-Path $licenses 'pagefind') -Recurse
$server = Join-Path $handbook 'BeamNG.cad.Handbook.exe'
Push-Location $handbook
try {
    & $goExe build -trimpath -ldflags '-s -w' -o $server main.go
    if ($LASTEXITCODE) { throw 'Handbook server build failed.' }
} finally { Pop-Location }
$license = Join-Path $stage 'License.rtf'
$licenseText = [IO.File]::ReadAllText("$repo\LICENSE") + [Environment]::NewLine + [IO.File]::ReadAllText("$repo\LICENSE-EXCEPTION.txt")
$rtfText = $licenseText.Replace('\','\\').Replace('{','\{').Replace('}','\}') -replace '\r?\n','\par '
[IO.File]::WriteAllText($license, ('{\rtf1\ansi ' + $rtfText + '}'), [Text.Encoding]::ASCII)
$identity = [Reflection.AssemblyName]::GetAssemblyName("$payload\beamng.cad.dll")
function Write-Package([string]$packageVersion) {
    $msi = Join-Path $stage "BeamNG.cad-$packageVersion-x64.msi"
    & wix build "$PSScriptRoot\Package.wxs" -arch x64 -ext WixToolset.UI.wixext -d "Version=$packageVersion" -d "Payload=$payload" -d "HandbookExe=$server" -d "AssemblyIdentity=$($identity.FullName)" -d "AssemblyVersion=$($identity.Version)" -d "LicenseRtf=$license" -intermediateFolder "$stage\wix-$packageVersion" -o $msi
    if ($LASTEXITCODE) { throw 'MSI build failed.' }
    Write-Output $msi
}
if ($IncludeUpgradeFixture) { Write-Package '0.0.0' }
Write-Package $Version
