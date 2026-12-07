import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'beamng.cad/FramePipeline'))
from capture_manifest import CaptureError
from capture_query import query


class ConfigurationCaptureTests(unittest.TestCase):
    def test_pinned_capture_reports_saved_settings_and_accepts_older_projects(self):
        manifest = json.loads((ROOT/'tests/fixtures/capture-v1/capture.json').read_bytes())
        group = {'Id': 'c', 'Name': 'Front left caliper'}
        project = {'Identity': {'id': manifest['projectId']},
                   'SourceDocument': 'fixture.SLDASM', 'Components': [group]}
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)/'capture.json'
            def publish():
                data = json.dumps(project).encode()
                (path.parent/'project.json').write_bytes(data)
                entry = next(row for row in manifest['files'] if row['path']=='project.json')
                entry['sha256'] = hashlib.sha256(data).hexdigest()
                path.write_bytes(json.dumps(manifest).encode())
                return hashlib.sha256(path.read_bytes()).hexdigest()
            old = publish()
            self.assertFalse(query(path, old, 'seat-camera')['value']['enabled'])
            self.assertNotIn('Brake', query(path, old, 'component-types')['value'][0])
            group['Brake'] = {'Type':'caliper', 'Mount':'hub', 'Station':'FL', 'Contact':{'AreaM2':.02}}
            project['SeatCamera'] = {'ComponentId':'seat', 'HeightM':.65}
            project['LimitStraps'] = [{'Id':'strap1'}]
            new = publish()
            with self.assertRaises(CaptureError):
                query(path, old, 'component-types')
            self.assertEqual(query(path, new, 'component-types')['value'][0]['Brake'], group['Brake'])
            self.assertEqual(query(path, new, 'seat-camera')['value']['settings'], project['SeatCamera'])
            self.assertEqual(query(path, new, 'attachments')['value']['limitStraps'], project['LimitStraps'])
            for identity in (None, {'id': 'another-project'}):
                with self.subTest(identity=identity):
                    project['Identity'] = identity
                    mismatched = publish()
                    with self.assertRaises(CaptureError) as raised:
                        query(path, mismatched, 'seat-camera')
                    self.assertEqual(raised.exception.diagnostic['code'], 'project_mismatch')
