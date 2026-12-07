import importlib.util,unittest
from pathlib import Path
spec=importlib.util.spec_from_file_location('drive_probe',Path(__file__).resolve().parents[1]/'tools/probe-drive-execution.py')
probe=importlib.util.module_from_spec(spec);spec.loader.exec_module(probe)


class ProbeCompletionTests(unittest.TestCase):
    def test_powered_turn_requires_continuous_matching_motion_telemetry(self):
        job = dict(id='turn', duration=2.)
        motion = dict(job_id='turn', samples=[{'t': t} for t in (.1, .6, 1., 1.5, 2.)])
        self.assertEqual(probe.powered_turn_samples(motion, job), motion['samples'])
        for bad in (dict(motion, job_id='other'), dict(motion, samples=motion['samples'][:2]),
                    dict(motion, samples=motion['samples'][::2])):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                probe.powered_turn_samples(bad, job)

    def test_native_angular_damage_can_be_present_without_a_broken_beam(self):
        for ids, count in (({}, 0), ([], 0), ([0, 3], 2), (None, None),
                           ([0, 0], None), ([False], None), ([-1], None)):
            with self.subTest(ids=ids):
                self.assertEqual(probe.broken_torsion_count({'broken_torsions': ids}), count)
        self.assertIsNone(probe.broken_torsion_count({}))

    def test_incomplete_or_changed_recording_cannot_succeed(self):
        good=dict(completion={'status':'completed'},sources_unchanged=True,qualification_status='not_qualified')
        self.assertTrue(probe.recording_succeeded(good))
        for bad in ({},dict(good,completion={}),dict(good,completion={'status':'failed'}),
                    dict(good,sources_unchanged=False),dict(good,error='KeyboardInterrupt'),
                    dict(good,resource_abort='Low RAM')):
            with self.subTest(bad=bad):self.assertFalse(probe.recording_succeeded(bad))


if __name__=='__main__':unittest.main()
