import copy,json,sys,tempfile,unittest
from contextlib import redirect_stdout
from io import StringIO
from itertools import combinations
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import numpy as np
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'dependencies/cad-calibration/Test Harness'))
from frame_harness.calibration import make_candidate,run_calibration
from frame_harness.build import SOURCES,write_json,spring_fixture
from frame_harness.cad import Body
from frame_harness.elastic_fit import objective
from frame_harness.models import HarnessProject,ParameterSet
from frame_harness.progress import StageProgress


def progress_events(output):
    return [json.loads(line.removeprefix('CAD_PROGRESS ')) for line in output.getvalue().splitlines()
            if line.startswith('CAD_PROGRESS ')]


class CalibrationSeedTests(unittest.TestCase):
    def test_fit_progress_throttles_checkpoints_and_preserves_iteration_count(self):
        with patch('frame_harness.progress.time.monotonic', side_effect=[0., 1., 3., 4.]), \
             patch('frame_harness.progress.emit') as emit:
            stage = StageProgress('Stiffness fit', 80, indeterminate=True)
            stage.update(0, 'Preparing the case', boundary=True)
            stage.update(1, 'Solving suppressed intermediate step')
            stage.update(2, 'Checking modes')
            stage.update(2, 'Finished', boundary=True)
        events = [call.kwargs for call in emit.call_args_list]
        self.assertEqual([0, 2, 2], [v['completed'] for v in events])
        self.assertTrue(all(v['indeterminate'] and v['total'] == 80 for v in events))
        self.assertEqual([False, True, False], [v.get('checkpoint', False) for v in events])

    def test_response_progress_preserves_objective_result(self):
        columns = np.array([[1., .5, -.5], [0., 1., .5]])
        values = np.array([.1, -.1, .05])
        springs = np.array([1., 2., .5])
        cases = [(columns, np.array([1., 0.]), .8), (columns, np.array([0., 1.]), .6)]
        baseline = objective(values, springs, columns, cases, 1.)
        updates = []
        monitored = objective(values, springs, columns, cases, 1., progress=updates.append)
        self.assertEqual(baseline[0], monitored[0])
        np.testing.assert_array_equal(baseline[1], monitored[1])
        self.assertEqual(baseline[2], monitored[2])
        self.assertIn('Solving a batch of 2 load cases', updates[0])
        self.assertIn('Checking the modal limit after solving 2 load cases', updates[1])

    def test_candidate_reports_preparation_through_stiffness_and_response_checks(self):
        xyz = np.array([[0.,0.,0.], [1.,0.,0.], [0.,1.,0.], [0.,0.,1.]])
        names = [f'sh{i}' for i in range(4)]
        part = dict(nodes=[['id','posX','posY','posZ']]+[[name,*point] for name,point in zip(names,xyz)],
                    beams=[['id1:','id2:']]+[list(edge) for edge in combinations(names,2)])
        body = Body('test', xyz, np.array([[0,2,1],[0,1,3],[0,3,2],[1,2,3]]))
        center = xyz.mean(axis=0)
        inertia = sum((delta @ delta)*np.eye(3)-np.outer(delta,delta) for delta in xyz-center)/4
        audit = dict(name='test', valid=True, volume_m3=1., center_m=center, inertia_per_density=inertia)
        fixtures = {name:dict(fixed_nodes=names[:3],load_nodes=names[3:],load_vectors={names[3]: direction})
                    for name,direction in [('flex',[0,0,-1]),('torsion',[1,0,0])]}
        targets = {name:dict(compliance_m_n=.08,first_yield_force_n=30.) for name in fixtures}
        material = dict(yield_pa=360.,ultimate_pa=540.)
        config = dict(fixtures=fixtures,frequency_limit_hz=12.,young_pa=205.,density_kg_m3=1.,damping_ratio=.04,
                      welded_panel_input='fixture')
        output = StringIO()
        with redirect_stdout(output), patch('frame_harness.calibration.ELASTIC_FIT_MAX_ITERATIONS', 4):
            _, report = make_candidate(part, [body], [audit], targets, material, config)
        events = progress_events(output)
        phases = [event['phase'] for event in events]
        expected = ['Match CAD to nodes','Fit node mass','Assign material to elements','Check modal limit',
                    'Prepare load cases','Initial stiffness fit','Stiffness fit','Check damping','Bind CAD meshes',
                    'Check fitted responses']
        self.assertEqual(sorted(phases.index(name) for name in expected), [phases.index(name) for name in expected])
        for phase, total in [('Match CAD to nodes',1),('Assign material to elements',1),('Prepare load cases',2),
                             ('Bind CAD meshes',1),('Check fitted responses',2)]:
            relevant = [event for event in events if event['phase']==phase]
            self.assertEqual((0,total), (relevant[0]['completed'],relevant[-1]['completed']))
        for phase, budget in [('Initial stiffness fit',80),('Stiffness fit',4)]:
            relevant = [event for event in events if event['phase']==phase]
            self.assertEqual(0,relevant[0]['completed'])
            self.assertEqual(budget,relevant[-1]['total'])
            self.assertTrue(relevant[-1]['indeterminate'] and relevant[-1]['checkpoint'])
        self.assertEqual(set(fixtures), set(report['responses']))

    def test_stop_target_cannot_relax_acceptance(self):
        for target in (0,.1,float('nan'),float('inf')):
            with self.subTest(target=target),self.assertRaisesRegex(ValueError,'at most 8%'):
                make_candidate(None,None,None,None,None,dict(elastic_fit_target_error=target))

    def test_seed_is_sealed_input_and_remains_subject_to_normal_result(self):
        for name in ('mochi_raw.jbeam','not-sealed.jbeam','../outside.jbeam'):
            with self.subTest(name=name),tempfile.TemporaryDirectory() as tmp:
                root=Path(tmp);source=root/'source';source.mkdir()
                for file in SOURCES:(source/file).write_text('asset')
                part=spring_fixture(ParameterSet())['mochi'];write_json(source/'mochi_raw.jbeam',dict(mochi=part))
                config=json.loads((ROOT/'dependencies/cad-calibration/Test Harness/examples/4130-reference.json').read_text())
                config['elastic_seed_file']=name;write_json(root/'reference.json',config)
                report=dict(mass=dict(actual_mass_kg=1,center_error_m=0,inertia_relative_error=0),offline_accepted=False)
                body=SimpleNamespace(name='a');audit=dict(name='a',valid=True,volume_m3=1,center_m=[0,0,0],inertia_per_density=np.eye(3).tolist())
                with patch('frame_harness.calibration.read_bodies',return_value=[body]), \
                     patch('frame_harness.calibration.audit_body',return_value=(body,audit)), \
                     patch('frame_harness.calibration.extract_member',side_effect=ValueError('test non-tube')), \
                     patch('frame_harness.calibration.make_candidate',return_value=(part,copy.deepcopy(report))) as make:
                    if name!='mochi_raw.jbeam':
                        with self.assertRaisesRegex(ValueError,'sealed generation source'):
                            run_calibration(HarnessProject(source=source),root/'reference.json',root/'study',live=False,case='4130-annealed')
                        make.assert_not_called()
                    else:
                        output = StringIO()
                        with redirect_stdout(output):
                            result=run_calibration(HarnessProject(source=source),root/'reference.json',root/'study',live=False,case='4130-annealed')
                        completed = [e['completed'] for e in progress_events(output) if e['phase']=='CAD body audit']
                        self.assertEqual([0,1], completed)
                        self.assertEqual(make.call_args.kwargs['elastic_seed'],part)
                        self.assertFalse(result['candidates']['4130-annealed']['offline_accepted'])
                        from frame_harness.build import sha256
                        from frame_harness.generation import load_calibration_report
                        artifact=root/'study/4130-annealed/calibration.json'
                        evidence=load_calibration_report(artifact)
                        self.assertEqual(evidence.spec['report_sha256'],sha256(artifact.with_name('report.json')))
                        evidence.check_state(result,'4130-annealed')
                        study=root/'study/calibration-study.json'
                        changed=json.loads(study.read_bytes())
                        changed['candidates']['4130-annealed']['mass']['actual_mass_kg']=2
                        write_json(study,changed);before=study.read_bytes()
                        with self.assertRaisesRegex(ValueError,'candidate differs'):
                            run_calibration(HarnessProject(source=source),root/'reference.json',root/'study',
                                            resume=True,live=False,case='4130-annealed')
                        self.assertEqual(study.read_bytes(),before)

if __name__=='__main__':unittest.main()
