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
$instanceMethods = @()
function Get-ResultType([Reflection.MethodInfo]$Method) {
    $result = $Method.ReturnType
    if ($result.IsGenericType -and $result.GetGenericTypeDefinition().FullName -eq 'System.Threading.Tasks.Task`1') {
        return $result.GetGenericArguments()[0]
    }
    return $result
}

function Test-ContainsSession([Type]$ValueType, [Type]$Owner) {
    if ($ValueType -eq $Owner) { return $true }
    if ($ValueType.HasElementType) { return Test-ContainsSession $ValueType.GetElementType() $Owner }
    foreach ($argument in $ValueType.GetGenericArguments()) {
        if (Test-ContainsSession $argument $Owner) { return $true }
    }
    return $false
}

function Get-UnregisteredMembers([Type]$Owner) {
    foreach ($nested in $Owner.GetNestedTypes('Public,NonPublic')) {
        if (!$nested.IsNestedPrivate) { $nested.FullName }
    }
    foreach ($field in $Owner.GetFields('Public,NonPublic,Static,Instance,DeclaredOnly')) {
        if (!$field.IsPrivate -and (Test-ContainsSession $field.FieldType $Owner)) { "$($Owner.FullName).$($field.Name)" }
    }
    foreach ($contract in $Owner.GetInterfaces()) {
        foreach ($target in $Owner.GetInterfaceMap($contract).TargetMethods) {
            if ($target.IsPrivate) { "$($Owner.FullName).$($target.Name)" }
        }
    }
    foreach ($method in $Owner.GetMethods('Public,NonPublic,Static,Instance,DeclaredOnly')) {
        if ($method.IsPrivate) { continue }
        $factory = $method.IsPublic -and $method.IsStatic
        $helper = !$method.IsPublic -and !$method.IsSpecialName
        if ($helper -or $method.ReturnType.IsByRef -or (!$factory -and (Test-ContainsSession $method.ReturnType $Owner))) {
            "$($Owner.FullName).$($method.Name)"
        }
    }
}

foreach ($type in $types) {
    $name = $type.FullName
    if ($type.IsDefined([Runtime.Serialization.DataContractAttribute], $false)) {
        $records += $name
    }
    if (!$type.IsVisible) { continue }
    foreach ($method in $type.GetMethods('Public,Instance,DeclaredOnly')) {
        if (!$method.IsSpecialName) { $instanceMethods += "$name.$($method.Name)" }
    }
    foreach ($method in $type.GetMethods('Public,Static,DeclaredOnly')) {
        $entry = "$name.$($method.Name)"
        $issued = Get-ResultType $method
        $methods += $entry
        if ($issued.Assembly -ne $assembly -or !$issued.IsVisible) { continue }
        $actions = $issued.GetMethods('Public,Instance') | Where-Object { $_.Name -in @('Commit','Create') }
        if ($issued -ne $type -and !$actions) { continue }
        $factories += [ordered]@{
            entry = $entry
            issued = $issued.FullName
            unregisteredMembers = @(Get-UnregisteredMembers $issued)
            sealed = $issued.IsClass -and $issued.IsSealed
            openConstructors = @($issued.GetConstructors('Public,NonPublic,Instance') | Where-Object { !$_.IsPrivate }).Count
            writableFields = @($issued.GetFields('Public,NonPublic,Instance') | Where-Object { !$_.IsPrivate -and !$_.IsInitOnly }).Count
            writableProperties = @($issued.GetProperties('Public,NonPublic,Instance') | Where-Object {
                $setter = $_.GetSetMethod($true)
                $setter -and !$setter.IsPrivate
            }).Count
        }
    }
}
ConvertTo-Json -Compress -Depth 4 -InputObject @{
    records=$records; factories=$factories; methods=$methods
    instanceMethods=$instanceMethods
}
