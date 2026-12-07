"""Exercise pinned reduction and scorer compatibility with synthetic stationary traces."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
CAMPAIGN = ROOT / 'tools/mochi_campaign'
sys.path.insert(0, str(CAMPAIGN))
import recording_batch as batch
import recording_reduction as reduction
from reduce import reduce


class RecordingBatchTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.native = self.root / 'native'
        self.native.mkdir()
        self.output = self.root / 'batch'
        self.plant = self.root / 'plant.npz'
        self.case = dict(id='flat', family='ride', duration=.2, speed=0, inputs=[[0, 0, 0, 0]])
        self.protocol = dict(baseline_sha256='a' * 64, cases=[self.case], tolerances=dict(
            speed_m_s=.1, roll_deg=1, pitch_deg=1, wheel_travel_mm=1, normal_load_N=1))
        rest = dict(s0=[0, 0, 0], s1=[1, 0, 0], s2=[0, 1, 0], s3=[0, 0, 1])
        corners = {}
        for corner, x, y in [('FL', 1, -1), ('FR', -1, -1), ('RL', 1, 1), ('RR', -1, 1)]:
            corners[corner] = {key: corner + '_' + key for key in ('axis_in', 'axis_out', 'tie_inner')}
            rest[corners[corner]['axis_in']] = [x * .9, y, 0]
            rest[corners[corner]['axis_out']] = [x * 1.1, y, 0]
            rest[corners[corner]['tie_inner']] = [x * .5, y, 0]
        self.meta = dict(stations=['s0', 's1', 's2', 's3'], rest=rest, corners=corners,
                         archive_sha256=self.protocol['baseline_sha256'], manifest_sha256='b' * 64)
        self.write(self.native / 'protocol.json', self.protocol)
        self.write(self.native / 'reference.json', self.meta)
        np.savez(self.plant, source=np.array([self.meta['manifest_sha256']]), matched=[1., 0, 0, 0])
        for repeat in (1, 2):
            name = f'flat-{repeat}'
            folder = self.native / name
            folder.mkdir()
            rows = [dict(t=float(t), p=rest, origin=[0, 0, 0], input=[0, 0, 0], applied=[0, 0, 0],
                         wheels={c: dict(normal=100., omega=0.) for c in corners})
                    for t in np.linspace(-.04, .2, 13)]
            self.write(folder / 'drive.json', dict(id=name, session='synthetic', epoch=0, rows=rows))
            self.write(folder / 'completion.json', dict(status='completed', job_id=name, session_id='synthetic', damage={'broken': 0}))
            self.write(folder / 'parameters.json', dict(case=self.case))
            self.write(folder / 'course.json', {})

    @staticmethod
    def write(path, value):
        path.write_text(json.dumps(value), encoding='utf-8')

    def run_batch(self, **selection):
        return batch.reduce_batch(self.native, self.plant, self.output, **(selection or dict(protocol_repeats=2)))

    def test_batch_matches_legacy_channels_quality_and_scorer(self):
        result = self.run_batch()
        self.assertEqual((result['repeats'], result['reused']), (2, 0))
        self.assertEqual(result['indexSha256'], batch.sha(self.output / batch.INDEX))
        quality, channels = batch.scorer_inputs(self.output / batch.INDEX, self.native / 'protocol.json')
        legacy = self.root / 'legacy'
        legacy.mkdir()
        for name in ('flat-1', 'flat-2'):
            expected, flags = reduce(self.native / name, self.meta, self.case, np.zeros(3))
            self.assertEqual(quality[name], flags)
            self.assertEqual(flags['flags'], [])
            self.assertEqual(set(channels[name]), set(expected))
            for key, values in expected.items():
                np.testing.assert_array_equal(channels[name][key], values)
            np.savez(legacy / (name + '.npz'), **expected)
        self.write(legacy / 'quality.json', quality)

        predicted = self.root / 'predicted'
        predicted.mkdir()
        run = dict(id='flat-matched-ideal-0.01', case='flat', mass='matched', tire='ideal', dt=.01, usable=True)
        self.write(predicted / 'index.json', dict(runs=[run]))
        data = channels['flat-1']
        np.savetxt(predicted / (run['id'] + '.csv'), np.column_stack(list(data.values())),
                   delimiter=',', header=','.join(data), comments='')
        scores = []
        for index, source in enumerate((legacy, self.output, self.output / batch.INDEX)):
            score = self.root / f'score-{index}.json'
            process = subprocess.run([sys.executable, str(CAMPAIGN / 'compare.py'),
                                      str(self.native / 'protocol.json'), str(source), str(predicted), str(score)],
                                     capture_output=True, text=True)
            self.assertEqual(process.returncode, 0, process.stderr)
            scores.append(json.loads(score.read_bytes()))
        self.assertEqual(scores[0], scores[1])
        self.assertEqual(scores[0], scores[2])

    def test_completed_batch_is_reused_without_reducing_again(self):
        self.run_batch()
        with patch.object(reduction, 'run', side_effect=AssertionError('repeat recomputed')):
            self.assertEqual(self.run_batch()['reused'], 2)

    def test_documented_cli_reduces_an_explicit_selection(self):
        command = [sys.executable, str(CAMPAIGN / 'recording_batch.py'), 'recording.reduceBatch',
                   '--native', str(self.native), '--plant', str(self.plant), '--output', str(self.output),
                   '--recordings', 'flat-2']
        for reused in (0, 1):
            process = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(process.returncode, 0, process.stderr + process.stdout)
            result = json.loads(process.stdout)
            self.assertEqual((result['repeats'], result['reused']), (1, reused))
        self.assertFalse((self.output / 'flat-1').exists())

    def test_interrupted_batch_reuses_only_completed_repeats(self):
        actual = reduction.run
        def interrupted(pin, *args):
            if pin['recording'] == 'flat-2':
                raise OSError('simulated interruption')
            return actual(pin, *args)
        with patch.object(reduction, 'run', side_effect=interrupted):
            with self.assertRaisesRegex(OSError, 'interruption'):
                self.run_batch()
        self.assertTrue((self.output / 'flat-1/receipt.sha256').is_file())
        self.assertFalse((self.output / batch.INDEX).exists())
        with patch.object(reduction, 'run', wraps=actual) as reduce_again:
            result = self.run_batch()
            self.assertEqual(reduce_again.call_count, 1)
            self.assertEqual(reduce_again.call_args.args[0]['recording'], 'flat-2')
        self.assertEqual(result['reused'], 1)

    def test_changed_source_cannot_reuse_pinned_batch(self):
        self.run_batch()
        source = self.native / 'flat-1/drive.json'
        source.write_bytes(source.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'pinned batch plan'):
            self.run_batch()

    def test_changed_receipt_or_channels_is_rejected_by_reader_and_resume(self):
        self.run_batch()
        for name in ('reduction.json', 'channels.npz'):
            with self.subTest(name=name):
                path = self.output / 'flat-1' / name
                original = path.read_bytes()
                path.write_bytes(original + b' ')
                with self.assertRaisesRegex(ValueError, 'Changed'):
                    self.run_batch()
                with self.assertRaisesRegex(ValueError, 'Changed'):
                    batch.scorer_inputs(self.output / batch.INDEX, self.native / 'protocol.json')
                path.write_bytes(original)

    def test_changed_index_cannot_be_replaced_silently(self):
        self.run_batch()
        path = self.output / batch.INDEX
        index = json.loads(path.read_bytes())
        index['repeats'].reverse()
        self.write(path, index)
        with self.assertRaisesRegex(ValueError, 'Published index'):
            self.run_batch()
        with self.assertRaisesRegex(ValueError, 'reordered'):
            batch.scorer_inputs(path, self.native / 'protocol.json')

    def test_mismatched_scoring_protocol_is_rejected(self):
        self.run_batch()
        protocol = self.native / 'protocol.json'
        protocol.write_bytes(protocol.read_bytes() + b' ')
        with self.assertRaisesRegex(ValueError, 'Scoring protocol'):
            batch.scorer_inputs(self.output / batch.INDEX, protocol)

    def test_flagged_recordings_are_retained_but_excluded_from_scoring(self):
        completion = self.native / 'flat-2/completion.json'
        value = json.loads(completion.read_bytes())
        value['damage']['broken'] = 1
        self.write(completion, value)
        self.run_batch()
        quality, channels = batch.scorer_inputs(self.output / batch.INDEX, self.native / 'protocol.json')
        self.assertEqual(quality['flat-2']['flags'], ['damage'])
        self.assertEqual(set(channels), {'flat-1'})
        self.assertTrue((self.output / 'flat-2/channels.npz').is_file())

    def test_mismatched_plant_datum_refuses_publication(self):
        np.savez(self.plant, source=np.array(['c' * 64]), matched=[1., 0, 0, 0])
        with self.assertRaisesRegex(ValueError, 'Plant datum'):
            self.run_batch()
        self.assertFalse((self.output / batch.INDEX).exists())
        self.assertFalse((self.output / 'flat-1').exists())

    def test_duplicate_or_traversal_selection_is_rejected(self):
        for names in (['flat-1', 'flat-1'], ['flat-1', 'FLAT-1'], ['../flat-1'], ['flat-0']):
            with self.subTest(names=names), self.assertRaises(ValueError):
                self.run_batch(recordings=names)
        self.assertFalse(self.output.exists())

    def test_second_writer_cannot_remove_first_writers_staging(self):
        with batch.writer(self.output):
            staging = self.output / '.batch-staging'
            staging.mkdir()
            sentinel = staging / 'in-progress'
            sentinel.write_bytes(b'owned by first writer')
            with self.assertRaisesRegex(ValueError, 'owns this batch'):
                self.run_batch()
            self.assertEqual(sentinel.read_bytes(), b'owned by first writer')


if __name__ == '__main__':
    unittest.main()
