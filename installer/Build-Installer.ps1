<#
.SYNOPSIS
Build the x64 MSI and optional embedded offline handbook in a fresh staging directory.
#>
[CmdletBinding()]
param(
    [Parameter(Mandatory, ParameterSetName = 'Local')][ValidatePattern('^\d+\.\d+\.\d+$')][string]$Version,
    [Parameter(Mandatory, ParameterSetName = 'Resolved')][string]$BuildInfoPath,
    [string]$OutputDirectory = $env:BEAMNG_CAD_RUN_ROOT,
    [string]$Python = 'python',
    [string]$Go = 'go',
    [switch]$IncludeUpgradeFixture
)
$ErrorActionPreference = 'Stop'
if (-not $OutputDirectory) { throw 'Supply an output directory or start the development storage launcher.' }
$repo = Split-Path $PSScriptRoot -Parent
if ($PSCmdlet.ParameterSetName -eq 'Local') {
    $BuildInfoPath = Join-Path ([IO.Path]::GetFullPath($OutputDirectory)) ('local-build-' + [Guid]::NewGuid().ToString('N') + '.json')
    & $Python "$PSScriptRoot/build_identity.py" --local-version $Version --output $BuildInfoPath
    if ($LASTEXITCODE) { throw 'Local development identity failed.' }
}
$buildInfo = Get-Content -LiteralPath $BuildInfoPath -Raw | ConvertFrom-Json
$Version = $buildInfo.version
if ($buildInfo.schema_version -ne 1 -or $buildInfo.channel -notin @('development', 'release') -or
    $Version -cnotmatch '^(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$' -or
    $buildInfo.build_id -cnotmatch '^[A-Za-z0-9.-]+$' -or $buildInfo.msi_name -cnotmatch '^BeamNG\.cad-[A-Za-z0-9.-]+\.msi$') {
    throw 'Invalid installer build identity. Resolve it with build_identity.py.'
}
$productVersion = [version]$Version
if ($productVersion.Major -gt 255 -or $productVersion.Minor -gt 255 -or $productVersion.Build -gt 65535 -or $productVersion -eq [version]'0.0.0') {
    throw 'Choose an MSI product version above 0.0.0, up to 255.255.65535.'
}
$builtCommit = & git -C $repo rev-parse HEAD
if ($LASTEXITCODE -or $builtCommit -cne $buildInfo.source_commit) { throw 'Build identity does not match the checked-out commit.' }
$stage = Join-Path ([IO.Path]::GetFullPath($OutputDirectory)) "installer-$($buildInfo.build_id)"
if (Test-Path -LiteralPath $stage) { throw "Use a fresh output directory. Staging already exists at $stage" }
$payload = Join-Path $stage 'addin'
$handbook = Join-Path $stage 'handbook'
$site = Join-Path $handbook 'site'
$distribution = Join-Path $stage 'distribution'
$registration = Join-Path $stage 'registration'
New-Item $payload,$handbook,$distribution,$registration -ItemType Directory | Out-Null
if ($buildInfo.channel -eq 'release') {
    Copy-Item -LiteralPath "$PSScriptRoot/release-notes/v$Version.md" -Destination "$distribution/release-notes.md"
}
$goExe = (Get-Command $Go -CommandType Application | Select-Object -First 1).Source
if ($env:BEAMNG_CAD_DEV_ROOT) {
    $env:GOCACHE = Join-Path $env:BEAMNG_CAD_DEV_ROOT 'cache\go-build'
    $env:GOPATH = Join-Path $env:BEAMNG_CAD_DEV_ROOT 'cache\gopath'
}
$goRoot = & $goExe env GOROOT
if ($LASTEXITCODE) { throw 'Go toolchain unavailable.' }

& dotnet build "$PSScriptRoot\RegistrationActions\RegistrationActions.csproj" -c Release -p:Platform=x64 -p:PlatformTarget=x64 "-p:OutputPath=$registration" -p:AppendTargetFrameworkToOutputPath=false
if ($LASTEXITCODE) { throw 'Installer registration helper build failed.' }
$registrationActions = Join-Path $registration 'BeamNG.Cad.RegistrationActions.CA.dll'
if (-not (Test-Path -LiteralPath $registrationActions)) { throw 'Packaged x64 registration custom action is missing.' }
if ($IncludeUpgradeFixture) {
    $registrationTests = Join-Path $stage 'registration-tests'
    & dotnet build "$PSScriptRoot\RegistrationActions.Tests\RegistrationActions.Tests.csproj" -c Release -p:Platform=x64 -p:PlatformTarget=x64 "-p:OutputPath=$registrationTests" -p:AppendTargetFrameworkToOutputPath=false
    if ($LASTEXITCODE) { throw 'Registration transaction tests did not build.' }
    & (Join-Path $registrationTests 'BeamNG.Cad.RegistrationActions.Tests.exe')
    if ($LASTEXITCODE) { throw 'Registration transaction tests failed.' }
    $registryTests = Join-Path $stage 'registration-registry-tests'
    & dotnet build "$PSScriptRoot\RegistrationActions.RegistryTests\RegistrationActions.RegistryTests.csproj" -c Release -p:Platform=x64 -p:PlatformTarget=x64 "-p:OutputPath=$registryTests" -p:AppendTargetFrameworkToOutputPath=false
    if ($LASTEXITCODE) { throw 'Restricted-token registration tests did not build.' }
    & (Join-Path $registryTests 'BeamNG.Cad.RegistrationActions.RegistryTests.exe')
    if ($LASTEXITCODE) { throw 'Read-only registration planning requires excessive registry permissions.' }
}

& dotnet build "$repo\beamng.cad\beamng.cad.csproj" -c Release -p:XCadRegDll=false -p:BeamNGPushOnBuild=false "-p:OutputPath=$payload" -p:AppendTargetFrameworkToOutputPath=false -p:DebugType=None
if ($LASTEXITCODE) { throw 'Release build failed.' }
foreach ($notice in 'LICENSE','LICENSE-EXCEPTION.txt','THIRD-PARTY-NOTICES.md') {
    Copy-Item -LiteralPath (Join-Path $repo $notice) -Destination $payload
}
$installerNotices = New-Item (Join-Path $payload 'installer') -ItemType Directory
Copy-Item -LiteralPath "$PSScriptRoot\licenses" -Destination $installerNotices.FullName -Recurse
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
function Write-Package($info, [string]$msi, [string]$receipt) {
    $development = $info.channel -eq 'development'
    $upgradeCode = if ($development) { '90A498C5-0BB0-4869-BDD2-63C4949B7DD4' } else { '40A6355E-E55E-4EBD-9421-04DB79F1EE98' }
    $otherUpgradeCode = if ($development) { '40A6355E-E55E-4EBD-9421-04DB79F1EE98' } else { '90A498C5-0BB0-4869-BDD2-63C4949B7DD4' }
    $productName = if ($development) { 'BeamNG.cad Development' } else { 'BeamNG.cad' }
    if ($info.upgrade_code -cne $upgradeCode -or $info.product_name -cne $productName) { throw 'Channel identity mismatch.' }
    $json = $info | ConvertTo-Json -Depth 10
    [IO.File]::WriteAllText((Join-Path $payload 'build-info.json'), $json + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    $registrationFailureStage = switch ($info.build_id) {
        'fixture-registration-failure' { 'applied' }
        'fixture-registration-prearchive-failure' { 'prearchive' }
        default { 'none' }
    }
    & wix build "$PSScriptRoot\Package.wxs" -arch x64 -pdbtype none -ext WixToolset.UI.wixext -d "Version=$($info.version)" -d "ProductName=$productName" -d "UpgradeCode=$upgradeCode" -d "OtherUpgradeCode=$otherUpgradeCode" -d "Payload=$payload" -d "HandbookExe=$server" -d "AssemblyIdentity=$($identity.FullName)" -d "AssemblyVersion=$($identity.Version)" -d "LicenseRtf=$license" -d "RegistrationActions=$registrationActions" -d "RegistrationFailureStage=$registrationFailureStage" -intermediateFolder (Join-Path $stage ('wix-' + [IO.Path]::GetFileNameWithoutExtension($msi))) -o $msi
    if ($LASTEXITCODE) { throw 'MSI build failed.' }
    $distributionInfo = $json | ConvertFrom-Json
    $distributionInfo | Add-Member -NotePropertyName msi_sha256 -NotePropertyValue (Get-FileHash -LiteralPath $msi -Algorithm SHA256).Hash.ToLowerInvariant()
    [IO.File]::WriteAllText($receipt, ($distributionInfo | ConvertTo-Json -Depth 10) + [Environment]::NewLine, [Text.UTF8Encoding]::new($false))
    Write-Output $msi
}
if ($IncludeUpgradeFixture) {
    $fixtures = (New-Item (Join-Path $stage 'fixtures') -ItemType Directory).FullName
    foreach ($name in 'previous','same-version','other-channel','rerun-previous','rerun','registration-failure','registration-prearchive-failure') {
        $fixture = $buildInfo | ConvertTo-Json -Depth 10 | ConvertFrom-Json
        $fixture.build_id = "fixture-$name"
        $fixture.msi_name = "$name.msi"
        if ($name -eq 'previous') { $fixture.version = '0.0.0' }
        if ($name -eq 'other-channel') {
            $fixture.channel = if ($buildInfo.channel -eq 'development') { 'release' } else { 'development' }
            $fixture.version = '1.0.0'
        }
        if ($name -eq 'registration-prearchive-failure') {
            $fixture.channel = 'release'
            $fixture.version = '1.0.0'
        }
        if ($name -in @('rerun-previous', 'rerun')) {
            $fixture.channel = 'development'
            $fixture.run_id = 1
            $fixture.run_number = 1
            $fixture.run_attempt = if ($name -eq 'rerun') { 2 } else { 1 }
            $fixture.version = "0.1.$($fixture.run_attempt)"
            $fixture.run_url = "https://github.com/mcneds/BeamNG.cad/actions/runs/1/attempts/$($fixture.run_attempt)"
        }
        $fixture.product_name = if ($fixture.channel -eq 'development') { 'BeamNG.cad Development' } else { 'BeamNG.cad' }
        $fixture.upgrade_code = if ($fixture.channel -eq 'development') { '90A498C5-0BB0-4869-BDD2-63C4949B7DD4' } else { '40A6355E-E55E-4EBD-9421-04DB79F1EE98' }
        $fixture.purpose = 'fixture'
        Write-Package $fixture (Join-Path $fixtures "$name.msi") (Join-Path $fixtures "$name.build-info.json")
    }
}
Write-Package $buildInfo (Join-Path $distribution $buildInfo.msi_name) (Join-Path $distribution 'build-info.json')
$expectedDistribution = @($buildInfo.msi_name, 'build-info.json')
if ($buildInfo.channel -eq 'release') { $expectedDistribution += 'release-notes.md' }
$actualDistribution = @(Get-ChildItem -LiteralPath $distribution -Force | Select-Object -ExpandProperty Name)
if (@(Compare-Object -ReferenceObject $expectedDistribution -DifferenceObject $actualDistribution -CaseSensitive).Count) {
    throw 'Distribution contains unexpected or missing entries; only the MSI, build receipt and release notes may be distributed.'
}
