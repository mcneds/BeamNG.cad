"""Resolve out-of-directory sidecars in an immutable vehicle capture."""
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path

from capture_manifest import fail


_bound_files = ContextVar("captured_vehicle_files", default=None)


@contextmanager
def bound_files(files):
    token = _bound_files.set(files)
    try:
        yield
    finally:
        _bound_files.reset(token)


def external_file(name):
    files = _bound_files.get()
    if files is None:
        return Path(name)
    key = str(Path(name))
    if key not in files:
        fail("missing_binding", key, "Recapture the component and its referenced files")
    return files[key]
