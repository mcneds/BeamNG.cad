import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]/'dependencies/cad-calibration/Test Harness'))
from frame_harness.build import sha256, write_json
from frame_harness.models import HarnessProject
from frame_harness.session import DriveSession


class ProfileArtifactTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.dev = Path(temp.name).resolve()
        env = patch.dict(os.environ, BEAMNG_CAD_DEV_ROOT=str(self.dev))
        env.start()
        self.addCleanup(env.stop)
        # Native processes are mocked; these tiny fixtures should not require
        # the free-space reservation used by an actual BeamNG run.
        space = patch('frame_harness.storage.shutil.disk_usage', return_value=Mock(free=16 * 1024**3))
        space.start()
        self.addCleanup(space.stop)
        run = self.dev / 'runs/test'
        self.project = HarnessProject(userpath=run/'profile', runs=run/'recordings')
        self.package = self.dev / 'input.zip'
        with zipfile.ZipFile(self.package, 'w') as archive:
            archive.writestr('vehicles/car/body.dae', 'source mesh')
        self.digest = sha256(self.package)
        self.blob = self.dev / 'packages/sha256' / (self.digest + '.zip')

    def test_two_jobs_reuse_mesh_and_package_until_process_exits(self):
        process = Mock(pid=123)
        process.poll.return_value = None
        evidence = {}
        with patch('frame_harness.session.subprocess.Popen', return_value=process) as launch:
            with DriveSession(self.project, 'vehicle') as session:
                staged = session.artifacts.stage(self.package, 'campaign.zip', self.digest)
                self.assertFalse(os.path.samefile(staged, self.blob))
                mesh = session.root / 'temp/vehicles/car/body.cdae'
                mesh.parent.mkdir(parents=True)
                mesh.write_bytes(b'compiled')
                unknown = mesh.with_name('unknown.cdae')
                unknown.write_bytes(b'unmatched')
                for jid in ('first', 'second'):
                    folder = self.project.runs / jid
                    folder.mkdir(parents=True)
                    output = session.control / 'results' / jid
                    write_json(output/'completion.json', dict(job_id=jid, session_id=session.id, status='completed'))
                    (output/'raw.csv').write_text(jid)
                    if jid == 'second':
                        write_json(session.control/'status.json', dict(session_id=session.id, state='ready'))
                        session.retire()
                        self.assertEqual(mesh.read_bytes(), b'compiled')
                        self.assertEqual(sha256(staged), self.digest)
                    session.execute(dict(id=jid, duration=1), folder, output, capture=False)
                    session.archive_recording(output, folder)
                    evidence[folder/'raw.csv'] = sha256(folder/'raw.csv')
                    receipt = json.loads((folder/'session.json').read_bytes())['frozen_packages']['campaign.zip']
                    self.assertEqual(receipt, dict(sha256=self.digest, source=str(self.blob)))
                process.wait.side_effect = lambda _: self.assertTrue(mesh.exists() and staged.exists())
            launch.assert_called_once()
        self.assertFalse(mesh.exists())
        self.assertFalse(staged.exists())
        self.assertTrue(unknown.exists())
        self.assertEqual(sha256(self.blob), self.digest)
        self.assertEqual(evidence, {p: sha256(p) for p in evidence})
        report = json.loads((self.project.userpath/'artifact-cleanup.json').read_bytes())
        self.assertEqual(report['removed_files'], 2)
        self.assertEqual(report['logical_bytes_removed'], len(b'compiled') + self.blob.stat().st_size)
        self.assertEqual(report['files_with_unknown_allocation'], 0)
        self.assertGreaterEqual(report['allocated_bytes_removed'], 0)
        self.assertIn(str(unknown), report['skipped'])

    def test_interrupted_owner_retries_only_after_child_exits(self):
        with patch('frame_harness.profile_artifacts.ProfileArtifacts.finish'), DriveSession(self.project) as session:
            staged = session.artifacts.stage(self.package, 'campaign.zip', self.digest)
            partial = self.project.userpath / f'.frozen-package-{session.id}.part'
            partial.write_bytes(b'interrupted copy')
        with patch('frame_harness.profile_artifacts.check_previous_process', side_effect=RuntimeError('alive')):
            with self.assertRaisesRegex(RuntimeError, 'alive'), DriveSession(self.project):
                pass
        self.assertTrue(staged.exists())
        self.assertTrue(partial.exists())
        with patch('frame_harness.profile_artifacts.check_previous_process'), DriveSession(self.project):
            self.assertFalse(staged.exists())
            self.assertFalse(partial.exists())

    def test_corrupt_store_preserves_local_copy_and_failed_recording(self):
        with self.assertRaisesRegex(RuntimeError, 'failed'), DriveSession(self.project) as session:
            staged = session.artifacts.stage(self.package, 'campaign.zip', self.digest)
            self.blob.write_bytes(b'corrupt')
            raw = session.control / 'failed.csv'
            raw.write_text('diagnostic')
            raise RuntimeError('failed')
        self.assertEqual(sha256(staged), self.digest)
        self.assertTrue(raw.exists())
        report = json.loads((self.project.userpath/'artifact-cleanup.json').read_bytes())
        self.assertIn('stored package changed', report['skipped'][str(staged)])

    def test_existing_mod_and_persistent_profile_are_preserved(self):
        for profile in (self.project.userpath, self.dev/'persistent'):
            project = HarnessProject(userpath=profile, runs=self.project.runs)
            with DriveSession(project) as session:
                staged = session.root / 'mods/existing.zip'
                staged.write_bytes(self.package.read_bytes())
                session.artifacts.stage(self.package, staged.name, self.digest)
                cache = session.root/'temp/vehicles/car/body.cdae'
                cache.parent.mkdir(parents=True)
                cache.write_bytes(b'compiled')
            self.assertTrue(staged.exists())
            self.assertEqual(cache.exists(), profile == self.dev/'persistent')

    def test_loose_mesh_sources_and_shared_cache_files(self):
        with DriveSession(self.project) as session:
            loose = session.root/'mods/unpacked/test/vehicles/car/meshes'
            loose.mkdir(parents=True)
            cache = session.root/'temp/vehicles/car/meshes'
            cache.mkdir(parents=True)
            for name in ('compiled', 'shared', 'empty'):
                (loose/(name+'.dae')).write_bytes(b'' if name == 'empty' else b'source')
                (cache/(name+'.cdae')).write_bytes(b'compiled')
            os.link(cache/'shared.cdae', self.dev/'other-copy')
        self.assertFalse((cache/'compiled.cdae').exists())
        self.assertTrue((cache/'shared.cdae').exists())
        self.assertTrue((cache/'empty.cdae').exists())

    def test_two_profiles_share_one_frozen_object_and_keep_local_edits(self):
        other = HarnessProject(userpath=self.dev/'runs/other/profile', runs=self.dev/'runs/other/results')
        with DriveSession(self.project) as first, DriveSession(other) as second:
            one = first.artifacts.stage(self.package, 'a.zip', self.digest)
            two = second.artifacts.stage(self.package, 'b.zip', self.digest)
            one.write_bytes(b'local edit')
            self.assertEqual(sha256(two), self.digest)
        self.assertEqual(one.read_bytes(), b'local edit')
        self.assertFalse(two.exists())
        self.assertEqual(list(self.blob.parent.iterdir()), [self.blob])

    def test_second_owner_cannot_sweep_a_running_batch(self):
        with DriveSession(self.project) as session:
            staged = session.artifacts.stage(self.package, 'campaign.zip', self.digest)
            with self.assertRaisesRegex(RuntimeError, 'owns'), DriveSession(self.project):
                pass
            self.assertTrue(staged.exists())

    def test_redirected_cache_and_package_are_preserved(self):
        outside = self.dev / 'outside'
        outside.mkdir()
        protected = outside / 'body.cdae'
        protected.write_bytes(b'other profile')
        with DriveSession(self.project) as session:
            target = session.artifacts.stage(self.package, 'campaign.zip', self.digest)
            target.unlink()
            target.symlink_to(self.package)
            cache = session.root / 'temp/vehicles/car'
            cache.parent.mkdir(parents=True)
            cache.symlink_to(outside, target_is_directory=True)
        self.assertEqual(protected.read_bytes(), b'other profile')
        self.assertTrue(target.is_symlink())
        self.assertEqual(sha256(self.package), self.digest)
        report = json.loads((self.project.userpath / 'artifact-cleanup.json').read_bytes())
        self.assertEqual(report['removed_files'], 0)
        self.assertEqual(report['skipped'][str(target)], 'redirected package')

    def test_changed_source_is_rejected_before_profile_publication(self):
        with DriveSession(self.project) as session:
            self.package.write_bytes(b'changed after pinning')
            with self.assertRaisesRegex(ValueError, 'checksum mismatch'):
                session.artifacts.stage(self.package, 'campaign.zip', self.digest)
            self.assertFalse((session.root / 'mods/campaign.zip').exists())
            self.assertFalse(self.blob.exists())
