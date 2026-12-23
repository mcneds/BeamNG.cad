"""Opt-in timings for the build process and its workers."""
import json
import os
import time
from contextlib import contextmanager
from pathlib import Path


class BuildTiming:
    def __init__(self):
        destination = os.getenv('BEAMNG_CAD_PERF_DIR')
        self.path = Path(destination) / f'worker-{os.getpid()}.jsonl' if destination else None
        self.active = None

    def phase(self, name):
        if self.path is None:
            return
        self.close()
        self.active = name, time.perf_counter_ns(), time.process_time_ns()

    def close(self):
        if self.active is None:
            return
        name, start, cpu = self.active
        self.active = None
        self.record(name, start, cpu)

    def record(self, name, start, cpu):
        end = time.perf_counter_ns()
        row = dict(phase=name, pid=os.getpid(), start=start, end=end, frequency=1_000_000_000,
                   elapsed_ms=(end-start)/1e6, cpu_ms=(time.process_time_ns()-cpu)/1e6)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open('a', encoding='utf-8') as stream:
                stream.write(json.dumps(row)+'\n')
        except OSError:
            self.path = None

    @contextmanager
    def measure(self, name):
        if self.path is None:
            yield
            return
        start, cpu = time.perf_counter_ns(), time.process_time_ns()
        try:
            yield
        finally:
            if self.path is not None:
                self.record(name, start, cpu)
