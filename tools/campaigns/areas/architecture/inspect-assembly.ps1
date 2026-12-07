param([Parameter(Mandatory)][string]$AssemblyPath)
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.Serialization
$assembly = [Reflection.Assembly]::LoadFrom((Resolve-Path -LiteralPath $AssemblyPath).Path)
try {
    $types = $assembly.GetTypes()
} catch [Reflection.ReflectionTypeLoadException] {
    throw ($_.Exception.LoaderExceptions.Message -join [Environment]::NewLine)
}
$records = @()
$factories = @()
$methods = @()
foreach ($type in $types) {
    $name = $type.FullName
    if ($type.IsDefined([Runtime.Serialization.DataContractAttribute], $false)) {
        $records += $name
    }
    if (!$type.IsVisible) { continue }
    foreach ($method in $type.GetMethods('Public,Static,DeclaredOnly')) {
        $methods += "$name.$($method.Name)"
        $issued = $method.ReturnType
        if ($issued.IsGenericType -and $issued.GetGenericTypeDefinition().FullName -eq 'System.Threading.Tasks.Task`1') {
            $issued = $issued.GetGenericArguments()[0]
        }
        if ($issued.Assembly -ne $assembly -or !$issued.IsVisible) { continue }
        $actions = $issued.GetMethods('Public,Instance') | Where-Object { $_.Name -in @('Commit','Create') }
        if ($issued -ne $type -and !$actions) { continue }
        $factories += [ordered]@{
            entry = "$name.$($method.Name)"
            sealed = $issued.IsSealed
            openConstructors = @($issued.GetConstructors('Public,NonPublic,Instance') | Where-Object { !$_.IsPrivate }).Count
            writableFields = @($issued.GetFields('Public,NonPublic,Instance') | Where-Object { !$_.IsPrivate -and !$_.IsInitOnly }).Count
            writableProperties = @($issued.GetProperties('Public,NonPublic,Instance') | Where-Object {
                $setter = $_.GetSetMethod($true)
                $setter -and !$setter.IsPrivate
            }).Count
        }
    }
}
ConvertTo-Json -Compress -Depth 4 -InputObject @{ records=$records; factories=$factories; methods=$methods }
