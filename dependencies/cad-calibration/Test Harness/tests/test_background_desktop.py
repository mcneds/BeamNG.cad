import os
import subprocess
import sys
import unittest

from frame_harness import background_desktop


@unittest.skipUnless(os.name == 'nt', 'Windows window station isolation')
class BackgroundDesktopTests(unittest.TestCase):
    def test_wrapper_and_child_cannot_open_input_desktop(self):
        probe = """
import ctypes
from ctypes import wintypes
import subprocess
import sys

user32 = ctypes.WinDLL('user32', use_last_error=True)
user32.GetProcessWindowStation.restype = wintypes.HANDLE
user32.GetUserObjectInformationW.argtypes = [
    wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD, wintypes.LPVOID,
]
user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
user32.OpenInputDesktop.restype = wintypes.HANDLE
station_name = ctypes.create_unicode_buffer(256)
assert user32.GetUserObjectInformationW(
    user32.GetProcessWindowStation(), 2, station_name, ctypes.sizeof(station_name), None,
)
assert station_name.value.lower() != 'winsta0', station_name.value
assert not user32.OpenInputDesktop(0, False, 1)
print(station_name.value, flush=True)
if len(sys.argv) > 1:
    subprocess.run([sys.executable, '-B', '-c', sys.argv[1]], check=True)
"""
        result = subprocess.run(
            [sys.executable, '-B', background_desktop.__file__, sys.executable, '-B', '-c', probe, probe],
            capture_output=True, text=True, timeout=15,
        )
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        stations = result.stdout.splitlines()
        self.assertEqual(len(stations), 2, result.stdout)
        self.assertEqual(stations[0], stations[1])
