import hashlib
import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import patch
import zipfile


sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'tools/mochi_campaign'))
import run as mochi_run
import warm_worker


class RecordingSession:
    def __init__(self, project, kind, no_ui):
        self.control = project.userpath
        self.process = None
        self.jobs = 0
        self.retired = 0
        self.closed = False

    def __enter__(self):
        self.control.mkdir(exist_ok=True)
        return self

    def __exit__(self, *error):
        self.closed = True

    def poll(self):
        return None

    def retire(self):
        self.retired += 1

    def execute(self, job, folder, out, capture):
        self.jobs += 1
        self.process = self
        (self.control / 'heartbeat.json').touch()
        (folder / 'session.json').write_text(json.dumps({'id': id(self), 'job': job['id']}))
        if job['case']['id'] == 'failed':
            return {'status': 'failed', 'reason': 'fixture failure'}
        return {'status': 'completed'}

    def archive_logs(self, folder):
        pass

    def archive_recording(self, out, folder, *, archive_root):
        if folder.parent != archive_root:
            raise ValueError('Recording archive root differs')
        out.rmdir()


class MochiWarmWorkerTests(unittest.TestCase):
    def fixture(self, root):
        archive, manifest, protocol = (root / name for name in ('vehicle.zip', 'manifest.json', 'protocol.json'))
        with zipfile.ZipFile(archive, 'w') as package:
            package.writestr('vehicles/cad/cad.jbeam', json.dumps({'cad': {'nodes': [['id', 'x', 'y', 'z'], ['cad__datum', 0, 0, 0]]}}))
        manifest.write_text(json.dumps({'model': 'cad', 'wheels': {}, 'nodes': {'cad__datum': {'position': [0, 0, 0]}}}))
        protocol.write_text(json.dumps({'baseline_sha256': hashlib.sha256(archive.read_bytes()).hexdigest(),
                                        'model': 'cad', 'config': 'test.pc', 'spawn_z': 1, 'stations': ['datum'],
                                        'cases': [{'id': name, 'duration': 1} for name in ('left', 'right', 'failed')]}))
        return list(map(str, (archive, manifest, root / 'profile', root / 'worker'))) + ['--protocol', str(protocol)]

    def test_submissions_share_session_and_recover_after_failure(self):
        sessions = []

        def session_factory(*args, **kwargs):
            session = RecordingSession(*args, **kwargs)
            sessions.append(session)
            return session

        with TemporaryDirectory() as scratch, patch.multiple(
                mochi_run, require_idle_game=lambda: None, check_development_paths=lambda *paths: None,
                install_campaign=lambda *args: None, DriveSession=session_factory):
            root = Path(scratch)
            worker = root / 'worker'
            with ThreadPoolExecutor(max_workers=1) as pool:
                serving = pool.submit(mochi_run.main, self.fixture(root) + ['--keep-open', '--idle-seconds', '5'])
                try:
                    endpoint = worker / warm_worker.ENDPOINT
                    deadline = time.monotonic() + 5
                    while not endpoint.is_file():
                        if serving.done() or time.monotonic() > deadline:
                            self.fail('Warm worker did not publish its endpoint')
                        time.sleep(0.01)

                    self.assertEqual(mochi_run.main(['submit', str(worker), 'unsafe/name', '--cases', 'left']), 1)
                    self.assertEqual(mochi_run.main(['submit', str(worker), 'unknown', '--cases', 'missing']), 1)
                    self.assertEqual(sessions, [])
                    for case in ('left', 'right'):
                        self.assertEqual(mochi_run.main(['submit', str(worker), case, '--cases', case]), 0)
                    self.assertEqual(mochi_run.main(['submit', str(worker), 'left', '--cases', 'left']), 1)
                    self.assertEqual(len(sessions), 1)
                    self.assertEqual(sessions[0].retired, 4)
                    self.assertFalse(sessions[0].closed)
                    self.assertEqual(mochi_run.main(['submit', str(worker), 'failed', '--cases', 'failed']), 1)
                    self.assertTrue(sessions[0].closed)
                    self.assertEqual(mochi_run.main(['submit', str(worker), 'retry', '--cases', 'right', '--repeat', '1']), 0)
                    first, right, retry = [json.loads((worker / f'batch-{name}' / f'{case}-1' / 'session.json').read_text())
                                           for name, case in [('left', 'left'), ('right', 'right'), ('retry', 'right')]]
                    self.assertEqual(first['id'], right['id'])
                    self.assertNotEqual(first['job'], right['job'])
                    self.assertNotEqual(right['id'], retry['id'])
                finally:
                    if endpoint.is_file():
                        self.assertEqual(mochi_run.main(['stop', str(worker)]), 0)
                self.assertEqual(serving.result(timeout=6), 0)
                self.assertFalse(endpoint.exists())
                self.assertTrue(sessions[1].closed)

    def test_idle_worker_with_no_requests_removes_endpoint(self):
        with TemporaryDirectory() as scratch:
            calls = []
            warm_worker.serve(Path(scratch), 0.05, lambda *args: calls.append(args), lambda: None)
            self.assertFalse((Path(scratch) / warm_worker.ENDPOINT).exists())
            self.assertEqual(calls, [])


if __name__ == '__main__':
    unittest.main()
