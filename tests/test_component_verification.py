import csv
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch,MagicMock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'dependencies/cad-calibration/Test Harness'))
from frame_harness import component_tests as module


class ComponentVerificationTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name)
    def tearDown(self):self.temp.cleanup()

    def test_attachment_evidence_requires_the_spawned_fixture(self):
        variant = dict(revision="A", deviceId="axle", runtimeDevice="rearDiff", effectiveRatio=-7)
        manifest = dict(model="fixture", api_variant=variant)
        spawn = dict(vehicleId=42, job_id="job", session_id="session", model="fixture")
        completion = dict(spawn, api_observed=dict(variant, vehicleId=42))
        def matches(report, spawned):
            return module.matches_spawn(manifest, report, spawned, "job", "session")
        self.assertTrue(matches(completion, spawn))
        for key, wrong in (("job_id", "other"), ("session_id", "old"), ("vehicleId", 43), ("model", "other")):
            self.assertFalse(matches(completion, dict(spawn, **{key: wrong})))
        for key, wrong in (("revision", "B"), ("effectiveRatio", 7), ("runtimeDevice", "front"), ("vehicleId", 43)):
            self.assertFalse(matches(dict(completion, api_observed=dict(completion["api_observed"], **{key: wrong})), spawn))

    def test_compact_api_evidence_retains_replay_trace(self):
        trace = self.root / "component.csv"
        trace.write_bytes(b"t,relative_speed\n0,0\n")
        diagnostic = self.root / "beamng.log"
        diagnostic.write_text("finished")
        module.compact_success(self.root, retain_trace=True)
        inventory = json.loads((self.root / "compact-evidence.json").read_bytes())
        self.assertEqual(inventory["retained_sha256"][trace.name], module.hashlib.sha256(trace.read_bytes()).hexdigest())
        self.assertFalse(diagnostic.exists())

    def test_rejected_sample_survives_failed_recording(self):
        failure=dict(time=11.9,rejected_nodes=[dict(node='panel_n2',component='panel',displacement_m=100.1)],
                     applied_force_n=0,natural_release_complete=True)
        result=module.analyze(self.root,{},'mount_load_release',dict(status='failed',
            reason='Component telemetry travel limit: panel / panel_n2',telemetry_failure=failure))
        self.assertEqual(result['status'],'failed')
        self.assertEqual(result['recording_status'],'failed')
        self.assertEqual(result['telemetry_failure'],failure)
        self.assertIn('travel limit',result['reason'])

    def test_mount_site_diagnostic_cannot_silently_change_other_scenarios(self):
        with self.assertRaisesRegex(ValueError,'requires force release'):
            module.run_components(self.root/'manifest.json','component_load',None,mount_load_application='mount_sites')
        with self.assertRaisesRegex(ValueError,'Unknown mount load'):
            module.run_components(self.root/'manifest.json','mount_load_release',None,mount_load_application='typo')

    def test_optional_native_travel_evidence_matches_all_three_compiled_links_in_this_job(self):
        bolt=dict(id='bolt',group='g',edges=[['a','p'],['b','p'],['c','p']],release_extension_m=.006)
        manifest=dict(expected_dry_mass_kg=6,nodes={'p':{}},mounts=[bolt])
        completion=dict(status='completed',job_id='j',session_id='s',samples=16)
        with (self.root/'component.csv').open('w',newline='') as stream:
            writer=csv.writer(stream)
            writer.writerow(['t','relative_speed','internal_broken','broken','maximum_component_displacement'])
            writer.writerows([i,0,0,0,0] for i in range(16))
        def checks(travel,job='j'):
            module.write_json(self.root/'compiled.json',dict(job_id=job,node_count=1,mass_kg=6,short_link_release_travel_m=travel))
            with patch.object(module,'usable_capture',return_value=True):
                return module.analyze(self.root,manifest,'component_settle',completion)['checks']
        observed={'bolt':[.006]*3};key='compiled_short_link_release_travel'
        self.assertTrue(checks(observed)[key])
        self.assertFalse(checks(observed,'other')[key])
        for wrong in (None,{}, {'bolt':[.006]*2}, {'bolt':[.006,.006,.06]}, {'bolt':[True,.006,.006]}):
            self.assertFalse(checks(wrong)[key])
        del bolt['release_extension_m']
        self.assertNotIn(key,checks(None))

    def test_native_travel_guard_uses_actual_compiled_length_and_beam_properties(self):
        try:
            from lupa.luajit21 import LuaRuntime
        except ImportError:
            self.skipTest('LuaJIT runtime needed to replay compiled short connectors')
        vm=LuaRuntime(unpack_returned_tuples=True)
        vm.globals().recorder=vm.execute((Path(module.__file__).parent/'lua/component_recorder.lua').read_text())
        vm.execute("""
            local function up(fn,wanted)
              for i=1,100 do
                local name,value=debug.getupvalue(fn,i)
                if name==wanted then return value end
                if not name then break end
              end
              error('Missing '..wanted)
            end
            local check=up(up(recorder.start,'fn'),'compiledReleaseTravel')
            local length=.012
            obj={getBeamRefLength=function(_,cid) assert(cid==8);return length end}
            local beam={cid=8,beamType=1,beamLongBound=.5,beamSpring=11,beamDamp=.2,beamStrength=4000}
            local spec={name='Panel bolt',release_extension_m=.006,per_beam_strength_n=4000}
            assert(check(beam,spec)==.006)
            for field,value in pairs({beamType=0,beamLongExtent=.012,beamLongBound=1,
                                      springExpansion=12,dampExpansion=.1,beamStrength=8000}) do
                local old=beam[field];beam[field]=value
                assert(not pcall(check,beam,spec),field);beam[field]=old
            end
            length=.009
            assert(not pcall(check,beam,spec))
        """)

    def test_failed_force_ramp_names_first_damage_and_preserves_native_guard(self):
        run=self.root/'tests'/'job';run.mkdir(parents=True)
        module.write_json(run/'job.json',dict(id='job',session_id='session',scenario='mount_load_release'))
        module.write_json(self.root/'project.snapshot.json',dict(Identity={'namespace':'car'},Components=[
            dict(Id='f',Name='Frame'),dict(Id='h',Name='Hood'),dict(Id='g',Name='Right Gusset')]))
        manifest=dict(model='car',mounts=[dict(id='b',name='Fastener 7',child='h',group='g7',
            representation='point_coupler',coupler_nodes=['parent','child'],coupler_tag='tag',edges=[])])
        reason='Component telemetry speed limit: g / g_mount'
        rejected=dict(component='g',node='g_mount',speed_limit_exceeded=True,relative_speed_m_s=830.96)
        completion=dict(job_id='job',session_id='session',status='failed',reason=reason,telemetry_failure={'rejected_nodes':[rejected]})
        first=dict(previous_scan_time=3.62,time=3.64,broken_fastener_connectors=0,
            beams=[dict(cid=2,a=dict(cid=10,name='parent',component='f'),b=dict(cid=11,name='other',component='f'))])
        record=dict(job_id='job',session_id='session',events={'non_mount_beam_failures':[first]})
        module.write_json(run/'mount_events.json',record)
        def analyze(scenario='mount_load_release'):
            return module.analyze(run,manifest,scenario,completion)
        result=analyze()
        for text in ('Right Gusset','831.0 m/s','on Frame at Hood / Fastener 7','3.6200 and 3.6400 s','No fastener release'):
            self.assertIn(text,result['reason'])
        self.assertEqual(result['first_non_mount_damage']['mounts'],['Hood / Fastener 7'])
        self.assertEqual((result['original_reason'],result['telemetry_failure']['rejected_nodes'][0]),(reason,rejected))
        self.assertEqual(analyze('component_load')['reason'],reason)
        (self.root/'project.snapshot.json').unlink()
        self.assertIn('Fastener 7',analyze()['reason'])
        # A generated endpoint without an authored bolt must not be named as one.
        first['beams'][0]['a']={'cid':12,'wheel_id':3};first['previous_scan_time']=None
        module.write_json(run/'mount_events.json',record)
        fallback=analyze()
        self.assertIn('on f by 3.6400 s',fallback['reason'])
        self.assertEqual(fallback['first_non_mount_damage']['mounts'],[])
        for corrupt in (dict(record,session_id='stale'),dict(record,job_id='other'),dict(record,events={}),
                        dict(record,events={'non_mount_beam_failures':[{'beams':[{'a':{},'b':{}}]}]})):
            module.write_json(run/'mount_events.json',corrupt)
            self.assertEqual(analyze()['reason'],reason)
        module.write_json(run/'mount_events.json',record)
        module.write_json(run/'job.json',dict(id='job',session_id='stale',scenario='mount_load_release'))
        self.assertEqual(analyze()['reason'],reason)
        (run/'mount_events.json').write_text('{')
        self.assertEqual(analyze()['reason'],reason)

    def test_mount_damage_reason_reaches_verification_summary_and_addin_worker(self):
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'beamng.cad/FramePipeline'))
        import component_worker as worker
        manifest=self.root/'manifest.json';module.write_json(manifest,dict(capabilities=['vehicle','mounts']))
        failure=dict(status='failed',scenario='mount_load_release',recording_status='failed',
                     reason='Two frame support beams failed at Hood / Fastener 7.',original_reason='Native speed limit')
        with patch.object(module,'intake',return_value=({},self.root)), \
             patch.object(module,'attachment_scenarios',return_value=['mount_load_release']), \
             patch.object(module,'DriveSession',return_value=MagicMock()),patch.object(module,'run_components',return_value=failure):
            summary=module.verify(manifest,self.root,self.root,1)
        self.assertEqual(summary['reason'],failure['reason'])
        with patch.object(sys,'argv',['worker','verify','--mounts-only','--manifest',str(manifest),'--game',str(self.root),'--profile',str(self.root)]), \
             patch.object(worker,'completed_build',return_value=({},None)),patch.object(module,'verify',return_value=summary):
            with self.assertRaisesRegex(ValueError,'Hood / Fastener 7'):worker.main()

    def test_completion_does_not_accept_short_or_nonfinite_measurements(self):
        for value in (2,float('nan')):
            with (self.root/'component.csv').open('w',newline='') as stream:
                writer=csv.writer(stream);writer.writerow(['t','relative_speed','internal_broken'])
                for i in range(20):writer.writerow([i*value/19,0,0])
            result=module.analyze(self.root,{},'component_settle',{'status':'completed','samples':20})
            self.assertEqual(result['status'],'failed')
            self.assertIn('Invalid telemetry',result['reason'])

    def test_release_requires_current_guard_evidence_but_not_bounded_rigid_translation(self):
        manifest=dict(expected_dry_mass_kg=6,nodes={'n':{}},mounts=[dict(id='bolt',group='bolt',edges=[['a','n']])])
        module.write_json(self.root/'compiled.json',dict(node_count=1,mass_kg=6))
        module.write_json(self.root/'mount_events.json',dict(job_id='j',session_id='s',events=dict(natural=[dict(time=6,applied_force_n=100,mounts={'bolt':dict(total=1,broken=1)})])))
        completion=dict(status='completed',job_id='j',session_id='s',samples=701,travel_guard='detached_translation_removed_v1')
        def evaluate(guarded):
            with (self.root/'component.csv').open('w',newline='') as stream:
                writer=csv.writer(stream);writer.writerow(['t','relative_speed','internal_broken','maximum_component_displacement','maximum_guarded_displacement'])
                for i in range(701):writer.writerow([i*.02,20,0,i*.2,guarded])
            with patch.object(module,'usable_capture',return_value=True):return module.analyze(self.root,manifest,'mount_load_release',completion)
        result=evaluate(2)
        self.assertEqual(result['status'],'passed')
        self.assertEqual(result['metrics']['final_displacement_m'],140)
        self.assertFalse(evaluate(101)['checks']['release_travel_guard'])
        completion.pop('travel_guard')
        self.assertFalse(evaluate(2)['checks']['release_travel_guard'])

    def test_single_point_eligibility_and_responsive_fixture_endpoints(self):
        point=dict(id='bolt',group='group',representation='point_coupler',coupler_nodes=['parent','child'],
                   coupler_tag='bolt_tag',bolt_strength_n=4000,native_coupler_strength_n=8000,edges=[])
        manifest=dict(mounts=[point],chassis_nodes=['parent','frame','support'])
        self.assertEqual(module.mount_connections(point),[['parent','child']])
        self.assertIn('mount_load_release',module.attachment_scenarios(manifest))
        self.assertEqual(module.fixture_supports(manifest,'mount_release'),['frame','support'])
        self.assertEqual(module.fixture_supports(manifest,'component_settle'),[])
        with self.assertRaisesRegex(ValueError,'outside its coupler endpoints'):
            module.fixture_supports(dict(manifest,chassis_nodes=['parent']),'component_load')
        point.pop('bolt_strength_n')
        point['per_beam_strength_n']=4000
        self.assertNotIn('mount_load_release',module.attachment_scenarios(manifest))
        legacy=dict(id='bolt',group='group',edges=[['a','b'],['a','c'],['a','d']],per_beam_strength_n=4000)
        self.assertIn('mount_load_release',module.attachment_scenarios(dict(mounts=[legacy])))
        with self.assertRaisesRegex(ValueError,'Invalid point coupler'):
            module.mount_connections(dict(point,edges=[['child','parent']]))

    def test_load_release_requires_native_attach_and_finite_initiator_per_linked_group(self):
        points=[dict(id=i,group='linked',representation='point_coupler',coupler_nodes=[i+'p',i+'c'],
                     coupler_tag=i,edges=[]) for i in ('a','b')]
        manifest=dict(expected_dry_mass_kg=6,nodes={'n':{}},mounts=points)
        module.write_json(self.root/'compiled.json',dict(node_count=1,mass_kg=6))
        completion=dict(status='completed',job_id='j',session_id='s',samples=15,travel_guard='detached_translation_removed_v1')
        with (self.root/'component.csv').open('w',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(['t','relative_speed','internal_broken','maximum_component_displacement','maximum_guarded_displacement'])
            for i in range(15):writer.writerow([i,0,0,0,0])
        rows={m['id']:dict(total=1,broken=1,attached_once=True,attached=False,detached=True,
                           coupler_nodes=m['coupler_nodes'],coupler_tag=m['coupler_tag'],parent_cid=i*2,child_cid=i*2+1,
                           break_force_state='infinite') for i,m in enumerate(points)}
        rows['a'].update(break_force_n=8001,break_force_state='finite')
        def result(session='s'):
            module.write_json(self.root/'mount_events.json',dict(job_id='j',session_id=session,
                events=dict(natural=[dict(time=6,applied_force_n=4002,mounts=rows)])))
            with patch.object(module,'usable_capture',return_value=True):
                return module.analyze(self.root,manifest,'mount_load_release',completion)
        self.assertEqual(result()['status'],'passed')
        self.assertFalse(result('stale')['checks']['natural_recording_identity'])
        points[1]['group']='independent'
        self.assertFalse(result()['checks']['point_coupler_load_release_observed'])
        points[1]['group']='linked'
        for key,invalid in [('attached_once',False),('total',0),('total',True),('detached',False),
                            ('parent_cid',rows['b']['child_cid']),('coupler_tag','other'),('coupler_nodes',['other','child'])]:
            old=rows['b'][key];rows['b'][key]=invalid
            self.assertFalse(result()['checks']['all_breakable_mounts_release'],key)
            rows['b'][key]=old

    def test_native_nonmount_damage_transitions_keep_exact_endpoints_and_scan_windows(self):
        try:
            from lupa.luajit21 import LuaRuntime
        except ImportError:
            self.skipTest('LuaJIT runtime needed to replay native beam observations')
        vm=LuaRuntime(unpack_returned_tuples=True)
        vm.globals().recorder=vm.execute((Path(module.__file__).parent/'lua/component_recorder.lua').read_text())
        vm.execute("""
            -- Set only the native inputs and time of the real loaded recorder.
            local function up(fn,name,write,value)
              for i=1,80 do
                local k,v=debug.getupvalue(fn,i)
                if not k then break end
                if k==name then
                  if write then debug.setupvalue(fn,i,value) end
                  return v
                end
              end
              error('Missing recorder variable '..name)
            end
            local state=up(up(recorder.onPhysicsStep,'fn'),'state')
            local flags={}
            obj={beamIsBroken=function(_,cid) return flags[cid] end}
            v={data={nodes={
                [0]={name='panel0'},[1]={name='panel1'},[2]={wheelID=3,partName='wheel'},
                [3]={name='frame0'}},
                beams={{cid=16,id1=0,id2=1},{cid=7,id1=1,id2=2},{cid=5,id1=3,id2=0},{cid=9,id1=0,id2=3}}}}
            local job={manifest={nodes={panel0={component='panel'},panel1={component='panel'},frame0={component='frame'}}}}
            local events={non_mount_beam_failures={}}
            up(up(state,'beamEndpoint'),'job',true,job)
            up(state,'mounts',true,{{id='bolt',cids={5}}})
            up(state,'events',true,events)
            up(state,'observedBrokenBeams',true,{})
            up(state,'naturalBroken',true,0)
            local function sample(t,step)
              up(state,'t',true,t);up(state,'steps',true,step)
              return state()
            end
            sample(.02,40)
            flags[16]=true
            local _,broken,internal=sample(.04,80)
            assert(broken==1 and internal==1 and #events.non_mount_beam_failures==1)
            local first=events.non_mount_beam_failures[1]
            assert(first.previous_scan_time==.02 and first.time==.04 and first.physics_step==80)
            assert(first.broken_fastener_connectors==0 and not first.first_fastener_loss_time)
            assert(#first.beams==1 and first.beams[1].cid==16 and first.beams[1].a.cid==0)
            assert(first.beams[1].a.component=='panel' and first.beams[1].b.name=='panel1')
            flags[5],flags[7],flags[9]=true,true,true
            events.natural={{time=.05}}
            up(state,'naturalBroken',true,1)
            _,broken,internal=sample(.06,120)
            local second=events.non_mount_beam_failures[2]
            assert(broken==4 and internal==3 and #second.beams==2)
            assert(second.time==.06 and second.previous_scan_time==.04 and second.first_fastener_loss_time==.05)
            assert(second.broken_fastener_connectors==1 and second.beams[1].cid==7 and second.beams[2].cid==9)
            local anonymous=second.beams[1].b
            assert(anonymous.cid==2 and anonymous.wheel_id==3 and anonymous.part=='wheel' and not anonymous.component and not anonymous.name)
            assert(second.beams[2].a.component=='panel' and second.beams[2].b.component=='frame')
            sample(.08,160)
            assert(#events.non_mount_beam_failures==2)
            up(state,'observedBrokenBeams',true,nil);up(state,'events',true,{})
            _,broken,internal=sample(.1,200)
            assert(broken==4 and internal==3)
        """)

    def test_compact_success_keeps_images_and_hashed_measurements(self):
        for name in ('component.csv','beamng.log','job.json','build_manifest.json','motion_diagnostics.json',
                     'startup_powertrain.json','release_diagnostics.json','recorder_completion.json','motion_comparison.json','result.json','final.png'):
            (self.root/name).write_bytes(b'evidence')
        module.compact_success(self.root)
        self.assertFalse((self.root/'component.csv').exists())
        self.assertFalse((self.root/'motion_diagnostics.json').exists())
        self.assertFalse((self.root/'startup_powertrain.json').exists())
        self.assertFalse((self.root/'release_diagnostics.json').exists())
        self.assertTrue((self.root/'motion_comparison.json').exists())
        self.assertTrue((self.root/'final.png').exists())
        record=json.loads((self.root/'compact-evidence.json').read_text())
        self.assertIn('result.json',record['retained_sha256'])
        self.assertIn('component.csv',record['discarded_sha256'])
        module.compact_success(self.root)
        again=json.loads((self.root/'compact-evidence.json').read_text())
        self.assertEqual(record['discarded_sha256'],again['discarded_sha256'])

    def test_optional_compaction_keeps_locked_log_without_losing_evidence(self):
        log=self.root/'session.log';log.write_bytes(b'locked log')
        raw=self.root/'component.csv';raw.write_bytes(b'raw')
        original=Path.unlink
        def unlink(path,*args,**kwargs):
            if path==log:raise PermissionError('Windows sharing violation')
            return original(path,*args,**kwargs)
        with patch.object(Path,'unlink',unlink):module.compact_success(self.root)
        record=json.loads((self.root/'compact-evidence.json').read_text())
        self.assertTrue(log.exists());self.assertFalse(raw.exists())
        self.assertEqual(record['retained_locked'],['session.log'])
        self.assertIn('session.log',record['retained_sha256'])
        self.assertNotIn('session.log',record['discarded_sha256'])

    def test_fixed_only_mounts_skip_release_and_require_three_repeats(self):
        manifest=self.root/'manifest.json';manifest.write_text('{}')
        with patch.object(module,'intake',return_value=({'mounts':[{'group':''}]},self.root)), \
             patch.object(module,'DriveSession',return_value=MagicMock()), \
             patch.object(module,'compact_success') as compact, \
             patch.object(module,'run_components',side_effect=lambda p,s,se:{'status':'passed','recording_status':'completed','scenario':s,'directory':str(self.root)}) as run:
            result=module.verify(manifest,self.root,self.root,3)
            self.assertEqual(run.call_count,6)
            self.assertEqual(result['qualification_status'],'mounting_verified')
            self.assertEqual(compact.call_count,6)
            self.assertTrue(all(r['scenario']!='mount_release' for r in result['results']))

    def test_compact_vehicle_report_keeps_plot_without_dead_diagnostic_links(self):
        import hashlib
        from frame_harness.vehicle_report import write_report
        result=dict(scenario='settle',status='passed',metrics={},checks={})
        (self.root/'result.json').write_text(json.dumps(result))
        (self.root/'vehicle.csv').write_text('t,speed\n')
        (self.root/'beamng.log').write_text('diagnostics')
        (self.root/'telemetry.png').write_bytes(b'recorded plot')
        write_report(self.root,result)
        module.compact_success(self.root)
        report=(self.root/'report.html').read_text(encoding='utf-8')
        self.assertNotIn('href="vehicle.csv"',report)
        self.assertNotIn('href="beamng.log"',report)
        self.assertIn('src="telemetry.png"',report)
        record=json.loads((self.root/'compact-evidence.json').read_text())
        self.assertEqual(record['retained_sha256']['report.html'],hashlib.sha256((self.root/'report.html').read_bytes()).hexdigest())

    def test_failed_measurement_retains_diagnostics_and_stops_batch(self):
        manifest=self.root/'manifest.json';manifest.write_text('{}')
        with patch.object(module,'intake',return_value=({'mounts':[{'group':'bolt'}]},self.root)), \
             patch.object(module,'DriveSession',return_value=MagicMock()), \
             patch.object(module,'compact_success') as compact, \
             patch.object(module,'run_components',return_value={'status':'failed','recording_status':'completed','directory':str(self.root)}) as run:
            result=module.verify(manifest,self.root,self.root,3)
            self.assertEqual(run.call_count,1)
            self.assertEqual(result['qualification_status'],'not_qualified')
            self.assertTrue(result['full_report_saved'])
            compact.assert_not_called()
    def test_staging_changes_only_final_fixture_and_keeps_visual_assets_untouched(self):
        source=self.root/'source';source.mkdir();vehicle=self.root/'vehicle'
        part={'nodes':[['id','posX','posY','posZ'],['n',0,0,0,{'nodeWeight':1}]],'beams':[['id1:','id2:']]}
        module.write_json(source/'frame.jbeam',{'frame':part});(source/'mesh.dae').write_bytes(b'mesh');(source/'main.materials.json').write_text('{}')
        _,changed,_=module.stage_components(source,vehicle,'fixture',[],self.root)
        self.assertEqual(len(changed),3);times={p.name:p.stat().st_mtime_ns for p in vehicle.iterdir()}
        _,changed,_=module.stage_components(source,vehicle,'fixture',['n'],self.root)
        self.assertEqual(changed,['/vehicles/fixture/frame.jbeam'])
        self.assertTrue(json.loads((vehicle/'frame.jbeam').read_text())['frame']['nodes'][1][-1]['fixed'])
        self.assertEqual((vehicle/'mesh.dae').stat().st_mtime_ns,times['mesh.dae'])
        self.assertEqual((vehicle/'main.materials.json').stat().st_mtime_ns,times['main.materials.json'])
        _,changed,written=module.stage_components(source,vehicle,'fixture',['n'],self.root)
        self.assertEqual((changed,written),([],0))
        module.stage_components(source,vehicle,'fixture',[],self.root)
        self.assertNotIn('fixed',json.loads((vehicle/'frame.jbeam').read_text())['frame']['nodes'][1][-1])
        self.assertNotIn('fixed',json.loads((source/'frame.jbeam').read_text())['frame']['nodes'][1][-1])

    def test_rack_sweep_rejects_missing_measurements_and_axis_drift(self):
        import math
        count=801;travel=.01
        manifest=dict(nodes={'n':{}},expected_dry_mass_kg=6.,steering_contract=dict(half_travel_m=travel))
        with (self.root/'component.csv').open('w',newline='') as stream:
            writer=csv.writer(stream);writer.writerow(['t','relative_speed','broken','internal_broken','maximum_component_displacement'])
            for i in range(count):writer.writerow([i*.02,.001,0,0,0])
        module.write_json(self.root/'compiled.json',dict(node_count=1,mass_kg=6.))
        module.write_json(self.root/'rack_compiled.json',dict(job_id='j',rails=3,slidenodes=3))
        from PIL import Image
        image=Image.new('RGB',(64,64))
        image.putdata([(220,120,40) if (x//8+y//8)%2 else (25,40,80)
                       for y in range(64) for x in range(64)])
        for label in ('first_mount','release','final'):
            image.save(self.root/(label+'.png'),compress_level=0)
        completion=dict(status='completed',job_id='j',samples=count)
        self.assertEqual(module.analyze(self.root,manifest,'rack_sweep',completion)['status'],'failed')
        samples=[dict(t=i*.02,target_m=travel*math.sin(i*.02),shift_m=travel*math.sin(i*.02),error_m=.0001,housing_error_m=0) for i in range(count)]
        module.write_json(self.root/'rack_motion.json',dict(job_id='j',samples=samples))
        self.assertEqual(module.analyze(self.root,manifest,'rack_sweep',completion)['status'],'passed')
        rails={'tie':['a','b'],'roll':['c','d']}
        sliders={'left':'tie','right':'tie','offset':'roll'}
        manifest['steering_contract'].update(rail_nodes=rails,rail_sliders=sliders)
        compiled=dict(job_id='j',rails=2,slidenodes=3,rail_nodes=rails,rail_sliders=sliders)
        module.write_json(self.root/'rack_compiled.json',compiled)
        self.assertTrue(module.analyze(self.root,manifest,'rack_sweep',completion)['checks']['native_rails_loaded'])
        module.write_json(self.root/'rack_compiled.json',compiled|{'rail_sliders':sliders|{'right':'roll'}})
        self.assertFalse(module.analyze(self.root,manifest,'rack_sweep',completion)['checks']['native_rails_loaded'])
        module.write_json(self.root/'rack_compiled.json',compiled)
        valid_capture=(self.root/'final.png').read_bytes()
        (self.root/'final.png').write_bytes(b'capture'*200)
        result=module.analyze(self.root,manifest,'rack_sweep',completion)
        self.assertFalse(result['checks']['capture_final']);self.assertEqual(result['status'],'failed')
        (self.root/'final.png').write_bytes(valid_capture)
        samples[400]['error_m']=.005
        module.write_json(self.root/'rack_motion.json',dict(job_id='j',samples=samples))
        result=module.analyze(self.root,manifest,'rack_sweep',completion)
        self.assertFalse(result['checks']['rack_tracks_actuator']);self.assertEqual(result['status'],'failed')

    def test_mounts_only_does_not_overwrite_full_vehicle_driving_qualification(self):
        import sys
        sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'beamng.cad/FramePipeline'))
        import component_worker as worker
        manifest=self.root/'manifest.json';module.write_json(manifest,dict(capabilities=['vehicle','mounts']))
        receipt=dict(qualification_status='vehicle_verified',recording_status='completed')
        result=dict(status='passed',recording_status='completed',qualification_status='mounting_verified')
        module.write_json(self.root/'component-verification.json',result)
        with patch.object(sys,'argv',['worker','verify','--mounts-only','--manifest',str(manifest),'--game',str(self.root),'--profile',str(self.root)]), \
             patch.object(worker,'completed_build',return_value=(receipt,None)),patch.object(module,'verify',return_value=result):
            worker.main()
        saved=json.loads((self.root/'static_frame_build.json').read_text())
        self.assertEqual(saved['qualification_status'],'vehicle_verified')
        self.assertEqual(saved['mounting_qualification_status'],'mounting_verified')


if __name__=='__main__':unittest.main()
