"""Batch-scoped artifacts for isolated development profiles. Caller owns the profile lock."""
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import zipfile

from .build import sha256
from .storage import development_root


def direct(path):
    return path.absolute() == path.resolve()


def allocated_bytes(path, stat):
    if os.name != 'nt':
        return stat.st_blocks * 512 if hasattr(stat, 'st_blocks') else None
    import ctypes
    from ctypes import wintypes
    import msvcrt

    class FileStandardInfo(ctypes.Structure):
        _fields_ = [('allocation', ctypes.c_longlong), ('size', ctypes.c_longlong),
                    ('links', wintypes.DWORD), ('pending', ctypes.c_ubyte), ('directory', ctypes.c_ubyte)]

    info = FileStandardInfo()
    with path.open('rb') as stream:
        handle = wintypes.HANDLE(msvcrt.get_osfhandle(stream.fileno()))
        if ctypes.windll.kernel32.GetFileInformationByHandleEx(handle, 1, ctypes.byref(info), ctypes.sizeof(info)):
            return info.allocation
    return None


def write_receipt(path, data):
    stream = tempfile.NamedTemporaryFile(dir=path.parent, mode='w', encoding='utf-8', delete=False)
    temp = Path(stream.name)
    try:
        with stream:
            json.dump(data, stream, indent=2)
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def checked_copy(source, destination, digest, *, scratch, publish=False):
    if not direct(destination):
        raise ValueError(f'Redirected package destination: {destination}')
    destination.parent.mkdir(parents=True, exist_ok=True)
    if not direct(scratch):
        raise ValueError(f'Redirected package staging file: {scratch}')
    stream = scratch.open('xb')
    try:
        with stream, source.open('rb') as src:
            shutil.copyfileobj(src, stream, length=1024 * 1024)
        if sha256(scratch) != digest:
            raise ValueError(f'Package checksum mismatch: {source}')
        if publish and os.name == 'nt':
            try:
                os.rename(scratch, destination)
            except FileExistsError:
                if sha256(destination) != digest:
                    raise ValueError(f'Concurrent package publication differs: {destination}')
        else:
            os.replace(scratch, destination)
    finally:
        scratch.unlink(missing_ok=True)


def package_name(name):
    if not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9._-]*\.zip', name, re.I) or Path(name).is_reserved():
        raise ValueError(f'Invalid staged package name: {name}')
    return name


def staging_file(profile, session_id):
    if not re.fullmatch('[0-9a-f]{32}', session_id):
        raise ValueError('Invalid package staging session')
    return profile / f'.frozen-package-{session_id}.part'


def check_previous_process(profile):
    """A runner crash releases its lock even if its native child is still using the profile."""
    if os.name == 'nt':
        script = ("$ErrorActionPreference='Stop'; [Console]::OutputEncoding=[Text.Encoding]::UTF8; "
                  "Get-CimInstance Win32_Process -Filter \"Name LIKE 'BeamNG%.exe'\" | "
                  "Select-Object CommandLine | ConvertTo-Json -Compress")
        raw = subprocess.check_output(['powershell.exe', '-NoProfile', '-NonInteractive',
                                       '-Command', script], encoding='utf-8-sig', timeout=30).strip()
        commands = json.loads(raw) if raw else []
        if isinstance(commands, dict):
            commands = [commands]
        for process in commands:
            command = process['CommandLine']
            if not command:
                raise RuntimeError('Cannot identify the profile of a running BeamNG process')
            for match in re.finditer(r'(?:^|\s)"?-userpath"?\s+(?:"([^"]+)"|(\S+))', command, re.I):
                if Path(match.group(1) or match.group(2)).resolve() == profile:
                    raise RuntimeError(f'BeamNG still owns interrupted profile: {profile}')
    else:
        proc = Path('/proc')
        if not proc.is_dir():
            raise RuntimeError('Cannot confirm that the previous profile process exited')
        for entry in proc.glob('[0-9]*/cmdline'):
            try:
                args = os.fsdecode(entry.read_bytes()).split('\0')
            except FileNotFoundError:
                continue
            for i, arg in enumerate(args[:-1]):
                if arg.casefold() == '-userpath' and Path(args[i+1]).resolve() == profile:
                    raise RuntimeError(f'Native process still owns interrupted profile: {profile}')


class ProfileArtifacts:
    def __init__(self, profile, session_id):
        self.profile = profile.absolute()
        self.session_id = session_id
        self.dev = development_root()
        self.disposable = bool(self.dev and direct(self.profile)
                               and self.profile.is_relative_to(self.dev / 'runs')
                               and len(self.profile.relative_to(self.dev / 'runs').parts) >= 2)
        self.pending = self.profile / '.artifact-pending.json'
        self.mods = self.profile / 'current' / 'mods'
        self.staged = {}
        self.packages = {}

    def object_path(self, digest):
        if not re.fullmatch('[0-9a-f]{64}', digest):
            raise ValueError('Invalid frozen package SHA-256')
        path = self.dev / 'packages' / 'sha256' / (digest + '.zip')
        if not direct(path):
            raise ValueError(f'Redirected package store: {path}')
        return path

    def save(self):
        write_receipt(self.pending, dict(session_id=self.session_id, staged=self.staged))

    def begin(self):
        if not self.disposable:
            return
        if not direct(self.pending):
            raise ValueError('Redirected artifact journal')
        if self.pending.exists():
            check_previous_process(self.profile)
            previous = json.loads(self.pending.read_bytes())
            self.staged = previous['staged']
            self.finish(previous['session_id'])
        self.save()

    def stage(self, source, name, digest):
        target = self.mods / package_name(name)
        source = Path(source)
        stored = source
        scratch = staging_file(self.profile, self.session_id)
        if self.dev:
            stored = self.object_path(digest)
            if not stored.exists():
                checked_copy(source, stored, digest, scratch=scratch, publish=True)
            elif sha256(stored) != digest or sha256(source) != digest:
                raise ValueError(f'Frozen package store checksum mismatch: {stored}')
        if not direct(target):
            raise ValueError(f'Redirected profile package: {target}')
        if self.disposable and (not target.exists() or name in self.staged):
            self.staged[name] = digest
            self.save()  # Publish intent before installing an independent writable copy.
        checked_copy(stored, target, digest, scratch=scratch)
        self.packages[name] = dict(sha256=digest, source=str(stored.resolve()))
        return target

    def finish(self, session_id):
        if not self.disposable:
            return
        if not direct(self.profile) or not (self.profile / '.frame-harness-owned').is_file():
            raise ValueError('Lost ownership of disposable profile')
        report = dict(session_id=session_id, removed_files=0, logical_bytes_removed=0,
                      allocated_bytes_removed=0, files_with_unknown_allocation=0, skipped={})
        skipped = report['skipped']

        def discard(path):
            stat = path.stat()
            allocation = allocated_bytes(path, stat)
            path.unlink()
            report['removed_files'] += 1
            report['logical_bytes_removed'] += stat.st_size
            if allocation is None:
                report['files_with_unknown_allocation'] += 1
            else:
                report['allocated_bytes_removed'] += allocation

        scratch = staging_file(self.profile, session_id)
        if scratch.exists():
            if direct(scratch) and scratch.is_file() and scratch.stat().st_nlink == 1:
                discard(scratch)
            else:
                skipped[str(scratch)] = 'redirected or shared staging file'

        cache = self.profile / 'current/temp/vehicles'
        if not direct(cache) or not direct(self.mods):
            skipped[str(cache)] = 'redirected cache or mod directory'
        elif cache.is_dir():
            members = set()
            for folder in (self.mods, self.mods / 'repo'):
                if not direct(folder):
                    continue
                for archive in folder.glob('*.zip'):
                    if not direct(archive):
                        continue
                    try:
                        with zipfile.ZipFile(archive) as mod:
                            members.update(e.filename.casefold() for e in mod.infolist()
                                           if e.file_size and e.filename.lower().endswith('.dae'))
                    except (OSError, zipfile.BadZipFile) as error:
                        skipped[str(archive)] = str(error)
            unpacked = self.mods / 'unpacked'
            loose = list(unpacked.iterdir()) if direct(unpacked) and unpacked.is_dir() else []
            for here, folders, files in os.walk(cache):
                for folder in folders.copy():
                    if not direct(Path(here) / folder):
                        skipped[str(Path(here) / folder)] = 'redirected cache directory'
                        folders.remove(folder)
                for name in files:
                    if not name.lower().endswith('.cdae'):
                        continue
                    path = Path(here) / name
                    key = path.relative_to(cache.parent).with_suffix('.dae')
                    try:
                        if not direct(path) or not path.is_file() or path.stat().st_nlink != 1:
                            skipped[str(path)] = 'linked or nonregular cache file'
                        elif key.as_posix().casefold() in members or any(
                                direct(mod / key) and (mod / key).is_file() and (mod / key).stat().st_size
                                for mod in loose):
                            discard(path)
                        else:
                            skipped[str(path)] = 'matching installed DAE missing'
                    except OSError as error:
                        skipped[str(path)] = str(error)
        for name, digest in list(self.staged.items()):
            target = self.mods / package_name(name)
            try:
                if not direct(target):
                    skipped[str(target)] = 'redirected package'
                elif not target.exists():
                    del self.staged[name]
                elif not target.is_file() or target.stat().st_nlink != 1:
                    skipped[str(target)] = 'linked or nonregular package'
                elif sha256(target) != digest:
                    skipped[str(target)] = 'local package changed'
                    del self.staged[name]  # The changed file now belongs to its editor.
                elif sha256(self.object_path(digest)) == digest:
                    discard(target)
                    del self.staged[name]
                else:
                    skipped[str(target)] = 'stored package changed'
            except OSError as error:
                skipped[str(target)] = str(error)
        write_receipt(self.profile / ('artifact-cleanup.json' if session_id == self.session_id
                                      else 'artifact-recovery.json'), report)
        if self.staged:
            self.save()
        else:
            self.pending.unlink(missing_ok=True)
