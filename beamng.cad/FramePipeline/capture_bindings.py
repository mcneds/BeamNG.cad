"""Resolve out-of-directory sidecars in an immutable vehicle capture."""
from contextlib import contextmanager
from contextvars import ContextVar
import ntpath
import posixpath
from pathlib import Path

from capture_manifest import fail


_bound_files = ContextVar("captured_vehicle_files", default=None)


def source_key(name):
    """Compare a recorded locator without interpreting it on the current host."""
    value = str(name)
    # A Windows generation path can acquire POSIX separators when a Linux worker
    # appends source/cad_source.dae. It still names the same captured sidecar.
    if ntpath.splitdrive(value)[0] or "\\" in value:
        return ntpath.normpath(value).replace("\\", "/").casefold()
    return posixpath.normpath(value)


def normalized_files(files):
    result = {}
    for name, path in files.items():
        key, target = source_key(name), Path(path)
        if key in result and result[key] != target:
            fail("ambiguous_binding", str(name), "Publish one artifact for each recorded source locator")
        result[key] = target
    return result


@contextmanager
def bound_files(files):
    token = _bound_files.set(normalized_files(files))
    try:
        yield
    finally:
        _bound_files.reset(token)


def external_file(name):
    files = _bound_files.get()
    if files is None:
        return Path(name)
    key = source_key(name)
    if key not in files:
        fail("missing_binding", key, "Recapture the component and its referenced files")
    return files[key]
