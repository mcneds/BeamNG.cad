"""Run Windows test processes outside the interactive window station."""
import ctypes
from contextlib import ExitStack
from ctypes import wintypes
import math
import os
import subprocess
import sys
import threading
import uuid


class StartupInfo(ctypes.Structure):
    _fields_ = [
        ('size', wintypes.DWORD), ('reserved', wintypes.LPWSTR),
        ('desktop', wintypes.LPWSTR), ('title', wintypes.LPWSTR),
        ('x', wintypes.DWORD), ('y', wintypes.DWORD),
        ('width', wintypes.DWORD), ('height', wintypes.DWORD),
        ('chars_x', wintypes.DWORD), ('chars_y', wintypes.DWORD),
        ('fill', wintypes.DWORD), ('flags', wintypes.DWORD),
        ('show', wintypes.WORD), ('reserved_size', wintypes.WORD),
        ('reserved_bytes', wintypes.LPVOID), ('stdin', wintypes.HANDLE),
        ('stdout', wintypes.HANDLE), ('stderr', wintypes.HANDLE),
        ('attributes', wintypes.LPVOID),
    ]


class ProcessInfo(ctypes.Structure):
    _fields_ = [('process', wintypes.HANDLE), ('thread', wintypes.HANDLE),
                ('pid', wintypes.DWORD), ('tid', wintypes.DWORD)]


class BackgroundDesktop:
    _station_lock = threading.Lock()

    def __enter__(self):
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        user32.GetProcessWindowStation.argtypes = []
        user32.GetProcessWindowStation.restype = wintypes.HANDLE
        user32.CreateWindowStationW.argtypes = [
            wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        ]
        user32.CreateWindowStationW.restype = wintypes.HANDLE
        user32.SetProcessWindowStation.argtypes = [wintypes.HANDLE]
        user32.CloseWindowStation.argtypes = [wintypes.HANDLE]
        user32.GetUserObjectInformationW.argtypes = [
            wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD,
            ctypes.POINTER(wintypes.DWORD),
        ]
        user32.CreateDesktopW.argtypes = [
            wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.LPVOID,
            wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
        ]
        user32.CreateDesktopW.restype = wintypes.HANDLE
        user32.CloseDesktop.argtypes = [wintypes.HANDLE]

        # A null name selects the noninteractive station for this logon without elevation.
        maximum_allowed = 0x02000000
        object_name = 2
        desktop_create_window = 0x0002
        with ExitStack() as resources:
            station = user32.CreateWindowStationW(None, 0, maximum_allowed, None)
            if not station:
                raise ctypes.WinError(ctypes.get_last_error())
            resources.callback(user32.CloseWindowStation, station)
            station_name = ctypes.create_unicode_buffer(256)
            if not user32.GetUserObjectInformationW(station, object_name, station_name, ctypes.sizeof(station_name), None):
                raise ctypes.WinError(ctypes.get_last_error())

            desktop_name = 'BeamNGCadTest-' + uuid.uuid4().hex
            with self._station_lock:
                original_station = user32.GetProcessWindowStation()
                if not original_station or not user32.SetProcessWindowStation(station):
                    raise ctypes.WinError(ctypes.get_last_error())
                try:
                    desktop = user32.CreateDesktopW(desktop_name, None, None, 0, desktop_create_window, None)
                    if not desktop:
                        raise ctypes.WinError(ctypes.get_last_error())
                    resources.callback(user32.CloseDesktop, desktop)
                finally:
                    if not user32.SetProcessWindowStation(original_station):
                        raise ctypes.WinError(ctypes.get_last_error())

            self.name = station_name.value + '\\' + desktop_name
            self.resources = resources.pop_all()
        return self

    def __exit__(self, *_):
        self.resources.close()

    def launch(self, argv, *, stdout, cwd=None, env=None):
        import msvcrt

        kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        size = ctypes.c_size_t()
        kernel.InitializeProcThreadAttributeList.argtypes = [
            wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, ctypes.POINTER(ctypes.c_size_t),
        ]
        kernel.UpdateProcThreadAttribute.argtypes = [
            wintypes.LPVOID, wintypes.DWORD, ctypes.c_size_t, wintypes.LPVOID,
            ctypes.c_size_t, wintypes.LPVOID, wintypes.LPVOID,
        ]
        kernel.DeleteProcThreadAttributeList.argtypes = [wintypes.LPVOID]
        kernel.CreateProcessW.argtypes = [
            wintypes.LPCWSTR, wintypes.LPWSTR, wintypes.LPVOID, wintypes.LPVOID,
            wintypes.BOOL, wintypes.DWORD, wintypes.LPVOID, wintypes.LPCWSTR,
            ctypes.POINTER(StartupInfo), ctypes.POINTER(ProcessInfo),
        ]

        command = ctypes.create_unicode_buffer(subprocess.list2cmdline(argv))
        environment = None if env is None else ctypes.create_unicode_buffer(
            '\0'.join(f'{key}={env[key]}' for key in sorted(env, key=str.upper)) + '\0\0'
        )
        proc = ProcessInfo()
        with open(os.devnull, 'rb') as stdin, ExitStack() as handles_to_close:
            fds = []
            for stream in (stdin, stdout):
                fd = os.dup(stream.fileno())
                handles_to_close.callback(os.close, fd)
                fds.append(fd)
            handles = (wintypes.HANDLE * len(fds))(*(msvcrt.get_osfhandle(fd) for fd in fds))
            for handle in handles:
                os.set_handle_inheritable(handle, True)
            kernel.InitializeProcThreadAttributeList(None, 1, 0, ctypes.byref(size))
            attributes = ctypes.create_string_buffer(size.value)
            if not kernel.InitializeProcThreadAttributeList(attributes, 1, 0, ctypes.byref(size)):
                raise ctypes.WinError(ctypes.get_last_error())
            try:
                handle_list = 0x00020002
                if not kernel.UpdateProcThreadAttribute(
                    attributes, 0, handle_list, handles, ctypes.sizeof(handles), None, None,
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
                startup = StartupInfo(
                    size=ctypes.sizeof(StartupInfo), desktop=self.name, flags=subprocess.STARTF_USESTDHANDLES,
                    stdin=handles[0], stdout=handles[1], stderr=handles[1],
                    attributes=ctypes.addressof(attributes),
                )
                extended_startup = 0x00080000
                unicode_environment = 0x00000400
                flags = subprocess.CREATE_NO_WINDOW | extended_startup | unicode_environment
                if not kernel.CreateProcessW(
                    None, command, None, None, True, flags, environment,
                    os.fspath(cwd) if cwd is not None else None, ctypes.byref(startup), ctypes.byref(proc),
                ):
                    raise ctypes.WinError(ctypes.get_last_error())
            finally:
                kernel.DeleteProcThreadAttributeList(attributes)
        return DesktopProcess(proc, argv)


class DesktopProcess:
    def __init__(self, proc, argv):
        import _winapi

        self.api = _winapi
        self.pid = proc.pid
        self.handle = proc.process
        self.argv = argv
        self.returncode = None
        self.api.CloseHandle(proc.thread)

    def poll(self):
        try:
            return self.wait(0)
        except subprocess.TimeoutExpired:
            return None

    def wait(self, timeout=None):
        if self.returncode is None:
            ms = self.api.INFINITE if timeout is None else max(0, math.ceil(timeout * 1000))
            if self.api.WaitForSingleObject(self.handle, ms) == self.api.WAIT_TIMEOUT:
                raise subprocess.TimeoutExpired(self.argv, timeout)
            self.returncode = self.api.GetExitCodeProcess(self.handle)
            self.api.CloseHandle(self.handle)
        return self.returncode

    def terminate(self):
        try:
            self.api.TerminateProcess(self.handle, 1)
        except PermissionError:
            if self.poll() is None:
                raise

    kill = terminate


def run(argv):
    read_fd, write_fd = os.pipe()
    with os.fdopen(read_fd, 'rb') as output, os.fdopen(write_fd, 'wb') as child_output, BackgroundDesktop() as desktop:
        process = desktop.launch(argv, stdout=child_output)
        child_output.close()
        try:
            for line in output:
                sys.stdout.buffer.write(line)
                sys.stdout.buffer.flush()
            return process.wait()
        finally:
            if process.poll() is None:
                process.terminate()
                process.wait(5)


if __name__ == '__main__':
    if len(sys.argv) < 2:
        raise SystemExit('Usage: background_desktop.py COMMAND [ARGS ...]')
    raise SystemExit(run(sys.argv[1:]))
