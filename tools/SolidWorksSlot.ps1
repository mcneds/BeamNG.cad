# One development lease across agent processes and worktrees. Dot-source from native entry points.
function Get-SolidWorksSlotDirectory {
    $root = [Environment]::GetEnvironmentVariable('BEAMNG_CAD_DEV_ROOT','Machine')
    if (!$root) { $root = [Environment]::GetEnvironmentVariable('BEAMNG_CAD_DEV_ROOT','User') }
    if (!$root) { $root = $env:BEAMNG_CAD_DEV_ROOT }
    if (!$root) {
        # A standalone per-user registration can precede development-storage setup.
        $directory = Join-Path ([Environment]::GetFolderPath('LocalApplicationData')) 'beamng.cad/slots/solidworks'
    } elseif (![IO.Path]::IsPathRooted($root) -or !(Test-Path -LiteralPath $root -PathType Container)) {
        throw "SolidWorks slot unavailable. The configured development root is unavailable at $root."
    } else {
        $directory = Join-Path $root 'slots/solidworks'
    }
    [void][IO.Directory]::CreateDirectory($directory)
    return $directory
}

function Open-SolidWorksSlotLock([string]$Directory) {
    try { return [IO.File]::Open((Join-Path $Directory 'lease.lock'), 'OpenOrCreate', 'ReadWrite', 'None') }
    catch [IO.IOException] {
        if (($_.Exception.GetBaseException().HResult -band 0xffff) -notin @(32,33)) { throw }
        return $null
    }
}

function Write-SolidWorksSlotReceipt($Lease) {
    $path = Join-Path $Lease.Directory 'owner.json'
    $temp = Join-Path $Lease.Directory ($Lease.Record.leaseId + '.tmp')
    [IO.File]::WriteAllText($temp, ($Lease.Record | ConvertTo-Json), [Text.UTF8Encoding]::new($false))
    if ([IO.File]::Exists($path)) { [IO.File]::Replace($temp,$path,[NullString]::Value) }
    else { [IO.File]::Move($temp,$path) }
}

function Get-SolidWorksSlot {
    $directory = Get-SolidWorksSlotDirectory
    $lock = Open-SolidWorksSlotLock $directory
    try {
        $file = Join-Path $directory 'owner.json'
        $record = if ([IO.File]::Exists($file)) {
            $stream = [IO.File]::Open($file, 'Open', 'Read', [IO.FileShare]'ReadWrite,Delete')
            $reader = [IO.StreamReader]::new($stream)
            try { $reader.ReadToEnd() | ConvertFrom-Json } finally { $reader.Dispose() }
        }
        $running = @(Get-Process SLDWORKS -ErrorAction SilentlyContinue | Select-Object -ExpandProperty Id)
        $state = if (!$lock) { 'reserved' } elseif ($running.Count) { 'cad-running' } else { 'available' }
        [pscustomobject]@{ status=$state; lastReceipt=$record; solidWorksPids=$running
            agentBoard='agent-message: list active workstation handoffs' }
    } finally { if ($lock) { $lock.Dispose() } }
}

function Enter-SolidWorksSlot {
    param([Parameter(Mandatory)][string]$Purpose, [string]$BuildDirectory, [int]$ExistingProcessId, [switch]$AttachSingle,
          [ValidatePattern('^[0-9a-fA-F]{64}$')][string]$ExpectedSha256,
          [ValidateRange(0,86400)][int]$WaitSeconds=300)
    $dll = if ($BuildDirectory) { (Resolve-Path -LiteralPath (Join-Path $BuildDirectory 'beamng.cad.dll') -ErrorAction Stop).Path }
    $parentLease = Get-Variable BeamNGSolidWorksLease -ValueOnly -ErrorAction SilentlyContinue
    if ($parentLease -and $parentLease.Lock.CanWrite) {
        if (($dll -and $dll -ne $parentLease.Record.dll) -or ($ExpectedSha256 -and $ExpectedSha256 -ne $parentLease.Record.sha256)) {
            throw "solidworks_build_mismatch: slot is pinned to $($parentLease.Record.dll)"
        }
        if ($AttachSingle) {
            $active = @(Get-Process SLDWORKS -ErrorAction SilentlyContinue)
            if ($active.Count -ne 1 -or $active[0].Id -ne $parentLease.Record.nativePid) { throw 'solidworks_instance_mismatch: ambiguous nested attach.' }
        }
        if ($ExistingProcessId -and $ExistingProcessId -ne $parentLease.Record.nativePid) { throw 'solidworks_instance_mismatch: different process owns the session.' }
        return [pscustomobject]@{ Nested=$true; Lock=$parentLease.Lock; Record=$parentLease.Record; Directory=$parentLease.Directory }
    }
    $requested = if ($dll) { (Get-FileHash -LiteralPath $dll -Algorithm SHA256 -ErrorAction Stop).Hash }
    if ($ExpectedSha256 -and $ExpectedSha256 -ne $requested) { throw "solidworks_build_mismatch: expected $ExpectedSha256 at $dll" }
    $directory = Get-SolidWorksSlotDirectory
    $timer = [Diagnostics.Stopwatch]::StartNew()
    do {
        $lock = Open-SolidWorksSlotLock $directory
        if ($lock) {
            # COM registration is per user. A surviving or interactive instance can still hold the old build.
            $running = @(Get-Process SLDWORKS -ErrorAction SilentlyContinue)
            if ($AttachSingle) {
                if ($running.Count -ne 1) {
                    $lock.Dispose()
                    throw 'solidworks_instance_mismatch: exactly one live SolidWorks instance is required.'
                }
                $ExistingProcessId = $running[0].Id
            }
            if ($ExistingProcessId -and $ExistingProcessId -notin $running.Id) {
                $lock.Dispose()
                throw "solidworks_instance_mismatch: PID $ExistingProcessId is no longer a SolidWorks session."
            }
            if (!$running.Count -or $ExistingProcessId) { break }
            $lock.Dispose()
            $lock = $null
        }
        if ($timer.Elapsed.TotalSeconds -ge $WaitSeconds) {
            $status = Get-SolidWorksSlot
            throw ("solidworks_slot_busy: " + ($status | ConvertTo-Json -Compress -Depth 4))
        }
        Start-Sleep -Milliseconds 250
    } while ($true)
    $pin = $null
    $hash = $null
    try {
        if ($dll) {
            $pin = [IO.File]::Open($dll, 'Open', 'Read', 'Read')
            $hash = (Get-FileHash -InputStream $pin -Algorithm SHA256).Hash.ToLowerInvariant()
            if ($hash -ne $requested) { throw "solidworks_build_changed: $dll changed while waiting for the slot." }
        }
        $self = Get-Process -Id $PID
        $receipt = [ordered]@{leaseId=[Guid]::NewGuid().ToString('N'); purpose=$Purpose; ownerPid=$PID
            ownerAgent=$env:CODEX_THREAD_ID; ownerStarted=$self.StartTime.ToUniversalTime().ToString('o'); started=[datetime]::UtcNow.ToString('o')
            dll=$dll; sha256=$hash; waitSeconds=[Math]::Round($timer.Elapsed.TotalSeconds,3)
            nativePid=$null; nativeStarted=$null; nativeOwned=$false; released=$null}
        if ($ExistingProcessId) {
            $attached = Get-Process -Id $ExistingProcessId -ErrorAction Stop
            $receipt.nativePid = $attached.Id
            $receipt.nativeStarted = $attached.StartTime.ToUniversalTime().ToString('o')
        }
        $lease = [pscustomobject]@{Nested=$false; Directory=$directory; Record=$receipt; Lock=$lock; Pin=$pin}
        Write-SolidWorksSlotReceipt $lease
        return $lease
    } catch { if ($pin) { $pin.Dispose() }; $lock.Dispose(); throw }
}

function Start-OwnedSolidWorks {
    param([switch]$RequireRegisteredBuild, [string]$Executable, [switch]$Visible)
    if (!$BeamNGSolidWorksLease -or !$BeamNGSolidWorksLease.Lock.CanWrite) { throw 'Acquire the SolidWorks slot before launch.' }
    $running = @(Get-Process SLDWORKS -ErrorAction SilentlyContinue)
    if ($running.Count) { throw "solidworks_slot_busy: SolidWorks PID(s) $($running.Id -join ', ') already running." }
    if ($RequireRegisteredBuild) {
        $key = 'Registry::HKEY_CLASSES_ROOT\CLSID\{CC0A1EB8-E2C8-435C-BFFE-A3A0DCBC4A60}\InprocServer32'
        $registration = Get-ItemPropertyValue -LiteralPath $key -Name CodeBase -ErrorAction SilentlyContinue
        if (!$registration -or !$BeamNGSolidWorksLease.Record.dll -or ([Uri]$registration).LocalPath -ne $BeamNGSolidWorksLease.Record.dll) {
            throw "solidworks_registration_mismatch: register the requested build under this slot before launching."
        }
    }
    $exe = Join-Path $env:ProgramFiles 'SOLIDWORKS Corp/SOLIDWORKS/SLDWORKS.exe'
    if ($Executable) { $exe = (Resolve-Path -LiteralPath $Executable -ErrorAction Stop).Path }
    $style = if ($Visible) { 'Normal' } else { 'Hidden' }
    $process = Start-Process -FilePath $exe -ArgumentList '/r' -WindowStyle $style -PassThru
    $BeamNGSolidWorksLease.Record.nativePid = $process.Id
    $BeamNGSolidWorksLease.Record.nativeStarted = $process.StartTime.ToUniversalTime().ToString('o')
    $BeamNGSolidWorksLease.Record.nativeOwned = $true
    try { Write-SolidWorksSlotReceipt $BeamNGSolidWorksLease }
    catch { if (!$process.HasExited) { $process.Kill(); $process.WaitForExit() }; throw }
    return $process
}

function Exit-SolidWorksSlot($Lease, [switch]$ReturnForAttachment) {
    if (!$Lease -or $Lease.Nested) { return }
    try {
        if ($ReturnForAttachment -and $Lease.Record.nativeOwned) {
            $Lease.Record.returnedForAttachment = $true
        } elseif ($Lease.Record.nativeOwned) {
            $child = Get-Process -Id $Lease.Record.nativePid -ErrorAction SilentlyContinue
            if ($child -and $child.ProcessName -ieq 'SLDWORKS' -and
                $child.StartTime.ToUniversalTime().ToString('o') -eq $Lease.Record.nativeStarted) {
                $child.WaitForExit()
            }
        }
        $Lease.Record.released = [datetime]::UtcNow.ToString('o')
        Write-SolidWorksSlotReceipt $Lease
        if ($env:BEAMNG_CAD_RUN_ROOT -and (Test-Path -LiteralPath $env:BEAMNG_CAD_RUN_ROOT -PathType Container)) {
            $path = Join-Path $env:BEAMNG_CAD_RUN_ROOT ("solidworks-slot-" + $Lease.Record.leaseId + ".json")
            [IO.File]::WriteAllText($path, ($Lease.Record | ConvertTo-Json))
        }
    } finally { if ($Lease.Pin) { $Lease.Pin.Dispose() }; $Lease.Lock.Dispose() }
}

function Start-SolidWorksDialogObserver {
    param([ValidateSet('FeatureRecognition','RearDialogs')][string]$Mode='FeatureRecognition')
    $lease = Get-Variable BeamNGSolidWorksLease -ValueOnly -ErrorAction SilentlyContinue
    if (!$lease -or !$lease.Lock.CanWrite -or $lease.Record.ownerPid -ne $PID -or
        !$lease.Record.nativePid -or !$lease.Record.nativeStarted) {
        throw 'solidworks_observer_requires_owner: reserve and bind the native process in this invocation first.'
    }
    if (!('BeamNG.Cad.Development.SolidWorksDialogObserver' -as [type])) {
        Add-Type -Path (Join-Path $PSScriptRoot 'SolidWorksDialogObserver.cs')
    }
    $started = [datetime]::Parse($lease.Record.nativeStarted, [Globalization.CultureInfo]::InvariantCulture,
        [Globalization.DateTimeStyles]::RoundtripKind)
    return [BeamNG.Cad.Development.SolidWorksDialogObserver]::Start(
        $lease.Lock, $lease.Record.nativePid, $started, ($Mode -eq 'RearDialogs'))
}
