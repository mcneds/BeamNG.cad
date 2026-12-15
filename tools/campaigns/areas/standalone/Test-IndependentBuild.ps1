param([Parameter(Mandatory)][string]$WorkDirectory)
$ErrorActionPreference = 'Stop'

# Exercise the production build guard with an unused, resolvable assembly. No CAD SDK required.
$root = (New-Item -ItemType Directory -Path $WorkDirectory).FullName
$fake = Join-Path $root 'SolidWorks.Interop.Fixture.dll'
Add-Type -TypeDefinition 'public sealed class DependencyFixture {}' -OutputAssembly $fake
$inject = Join-Path $root 'Inject.targets'
@'
<Project>
  <ItemGroup Condition="'$(MSBuildProjectName)' == '$(FixtureProject)'">
    <Reference Include="SolidWorks.Interop.Fixture">
      <HintPath>$(MSBuildThisFileDirectory)SolidWorks.Interop.Fixture.dll</HintPath>
    </Reference>
  </ItemGroup>
</Project>
'@ | Set-Content -Encoding Ascii -LiteralPath $inject

foreach ($project in 'Shared/Application/BeamNG.Cad.Application', 'Shared/Controls/BeamNG.Cad.Controls', 'Standalone/Workspace') {
    $name = Split-Path $project -Leaf
    $log = Join-Path $root "$name.log"
    # Use the same checkout and restored assets as the successful workspace build.
    & dotnet build "beamng.cad/$project.csproj" --no-restore -p:XCadRegDll=false "-p:FixtureProject=$name" `
        "-p:CustomAfterMicrosoftCommonTargets=$inject" -o "$root/$name" > $log
    if ($LASTEXITCODE -eq 0 -or !(Select-String -LiteralPath $log -SimpleMatch "BCAD001: $name cannot reference SolidWorks.Interop.Fixture")) {
        Get-Content -LiteralPath $log
        throw "Expected the CAD dependency guard to reject the fixture in $name"
    }
    Write-Output "PASS $name refused the injected dependency"
}
# The expected negative builds set the native exit code.
exit 0
