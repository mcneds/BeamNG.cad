"""Collect one-second process counters for an isolated build or replay."""
import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import psutil


def sample(process):
    with process.oneshot():
        cpu = process.cpu_times()
        memory = process.memory_info()
        io = process.io_counters()
        return dict(pid=process.pid, name=process.name(), started=process.create_time(),
                    cpu_s=cpu.user+cpu.system, resident_bytes=memory.rss, private_bytes=memory.private,
                    page_faults=memory.num_page_faults, read_bytes=io.read_bytes, write_bytes=io.write_bytes)


def monitor(root, output, done):
    with output.open('w', encoding='utf-8', buffering=1) as stream:
        while True:
            try:
                processes = [root, *root.children(recursive=True)]
            except psutil.NoSuchProcess:
                break
            available = psutil.virtual_memory().available
            for process in processes:
                try:
                    stream.write(json.dumps(dict(monotonic_ns=time.perf_counter_ns(),
                                                available_bytes=available, **sample(process)))+'\n')
                except (psutil.AccessDenied, psutil.NoSuchProcess):
                    continue
            if done():
                break
            time.sleep(1)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('output', type=Path, help='New evidence directory')
    parser.add_argument('--pid', type=int, help='Sample this existing benchmark process and its children')
    parser.add_argument('--until-file', type=Path, help='Stop sampling a PID when this completion file appears')
    parser.add_argument('--without-timing', action='store_true', help='Disable the add-in and worker stage timings')
    args, command = parser.parse_known_args()
    if command[:1] == ['--']:
        command = command[1:]
    if (args.pid is None) == (not command):
        parser.error('Specify --pid or a command after --')
    args.output.mkdir(parents=True, exist_ok=False)
    counters = args.output/'processes.jsonl'
    if args.pid is not None:
        monitor(psutil.Process(args.pid), counters, lambda: args.until_file is not None and args.until_file.exists())
        return 0
    env = os.environ.copy()
    if args.without_timing:
        env.pop('BEAMNG_CAD_PERF_DIR', None)
    else:
        env['BEAMNG_CAD_PERF_DIR'] = str(args.output.resolve())
    with (args.output/'command.log').open('wb') as log:
        start = time.perf_counter()
        child = subprocess.Popen(command, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            monitor(psutil.Process(child.pid), counters, lambda: child.poll() is not None)
        except psutil.NoSuchProcess:
            pass
        code = child.wait()
    (args.output/'exit.json').write_text(json.dumps(dict(exit_code=code, seconds=time.perf_counter()-start)), encoding='utf-8')
    return code


if __name__ == '__main__':
    sys.exit(main())
