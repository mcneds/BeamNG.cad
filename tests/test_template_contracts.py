"""Independent saved inputs exercise template admission before output writes."""
import copy
from dataclasses import FrozenInstanceError
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT=Path(__file__).resolve().parents[1]
PIPE=ROOT/'beamng.cad/FramePipeline'
override=os.environ.get('BEAMNG_TEST_FRAME_PIPELINE')
if override is not None:
    PIPE=Path(override)
    required=('component_worker.py','full_vehicle_worker.py','mvp_inventory.py','template_catalog.json')
    if not PIPE.is_absolute() or not PIPE.is_dir() or any(not (PIPE/name).is_file() for name in required):
        raise ValueError('BEAMNG_TEST_FRAME_PIPELINE must be an absolute FramePipeline directory containing '+', '.join(required))
    PIPE=PIPE.resolve()
sys.path.insert(0,str(PIPE))
from full_vehicle_worker import ValidatedTemplateInput,template_input
from mvp_inventory import ValidatedConfiguration,configuration


def reviewed_fixture(root):
    templates=dict(front_suspension='double_wishbone',rear_suspension='trailing_arm',drivetrain='cvt_rear_front_output')
    front=dict(shock_top=[.3,1,.6],upper_inner_front=[.2,.9,.5],upper_inner_rear=[.2,1.1,.5],
               lower_inner_front=[.2,.9,.2],lower_inner_rear=[.2,1.1,.2],tie_inner=[.25,1.1,.3],hub=[.7,1,.3],hub_axis=[.8,1,.3])
    rear=dict(shock_top=[.3,-1,.6],hinge_inner=[.2,-.8,.3],hinge_outer=[.4,-.8,.3],hub=[.7,-1,.3],hub_axis=[.8,-1,.3])
    points=dict(FL=front,FR={k:[-v[0],*v[1:]] for k,v in front.items()},
                RL=rear,RR={k:[-v[0],*v[1:]] for k,v in rear.items()})
    definition=dict(kind='vehicle_template',version=1,templates=templates,hardpoints=points,fixed_mounts={},
                    future_template_notes={'review':'retain unknown fields'})
    path=root/'template.json'
    path.write_text(json.dumps(definition,indent=2))
    project=dict(Components=[dict(Id='frame',Name='Frame',MvpRole='frame',Template='calibrated_frame')],
                 Anchors=[],Connections=[],TemplateDefinitionPath=str(path),JointWorkspace={'Mode':'legacy'},
                 MvpTemplates=[dict(Category=k,Template=v,future_choice='retained') for k,v in templates.items()],
                 future_project_notes={'owner':'retained'})
    return project,definition


def independent_drive():
    # A complete, independently specified engine -> clutch -> CVT -> hub graph.
    devices=[];endpoints=[]
    for owner,kind,inputs,outputs in [('engine','engine',0,1),('clutch','clutch',1,1),('cvt','cvt',1,1),('rl_wheel','wheel',1,0)]:
        ports=[]
        for direction,count in [('input',inputs),('output',outputs)]:
            for number in range(1,count+1):
                key=owner+'_'+direction
                ports.append(dict(id=key,direction=direction,index=number,endpoint=key))
                endpoints.append(dict(id=key,component='engine' if owner=='clutch' else owner,position=[.7,-1,.3],axis=[1,0,0]))
        device=dict(id=owner,type=kind,component='engine' if owner=='clutch' else owner,ports=ports)
        if kind=='wheel':device['wheel']='RL'
        devices.append(device)
    return dict(version=1,devices=devices,endpoints=endpoints,shafts=[],connections=[
        dict(id=a+'_to_'+b,a=a+'_output',b=b+'_input',kind='direct') for a,b in [('engine','clutch'),('clutch','cvt'),('cvt','rl_wheel')]])


class TemplateContracts(unittest.TestCase):
    def setUp(self):
        temporary=tempfile.TemporaryDirectory(prefix='template-contract-')
        self.addCleanup(temporary.cleanup)
        self.root=Path(temporary.name)
        self.catalog=json.loads((PIPE/'template_catalog.json').read_bytes())
        self.project,self.definition=reviewed_fixture(self.root)

    def worker(self,action='mount-plan',output=None):
        project_path=self.root/'project.json'
        project_path.write_text(json.dumps(self.project))
        return subprocess.run([sys.executable,'-B',str(PIPE/'component_worker.py'),action,'--project',str(project_path),
                               '--output',str(output or self.root/'mounts.json')],capture_output=True,text=True)

    def test_owner_issues_detached_configuration_and_input(self):
        selection=ValidatedConfiguration(self.catalog,self.project)
        accepted=template_input(self.project)
        self.assertIsInstance(accepted,ValidatedTemplateInput)
        before=accepted.as_tuple()
        self.assertEqual(before[0],self.definition)
        self.assertEqual(before[1],(self.root/'template.json').read_bytes())
        self.assertEqual(before[2]['future_project_notes'],{'owner':'retained'})
        plan=accepted.mount_plan()
        self.project['MvpTemplates'][0]['Template']='invalid_after_acceptance'
        self.catalog['mvp_template_sets'][0]['options'][0]['roles'].append('invalid_after_acceptance')
        exported=accepted.as_tuple();exported[0]['templates'].clear();exported[2]['Components'].clear()
        choices,roles,links=selection.as_tuple();choices.clear();roles.clear();links.clear()
        self.assertEqual(accepted.as_tuple(),before)
        self.assertEqual(accepted.mount_plan(),plan)
        self.assertIn('frame',selection.as_tuple()[1])
        with self.assertRaises(FrozenInstanceError):accepted.template_bytes=b'changed'
        with self.assertRaises(FrozenInstanceError):selection._json='{}'
        with self.assertRaisesRegex(ValueError,'Unknown Front suspension'):template_input(self.project)

    def test_authored_mapping_order_survives_admission_and_detached_returns(self):
        points=[[0,0,0],[.1,0,0],[0,.1,0]]
        self.definition['fixed_mounts']={'engine':points,'accessory':copy.deepcopy(points)}
        self.definition['future_template_notes']={'zeta':{'second':2,'first':1},'alpha':'retained'}
        self.project['Components'].extend([
            dict(Id='engine',Name='Engine',MvpRole='engine',Template='bulk'),
            dict(Id='accessory',Name='Accessory',Template='bulk')])
        path=self.root/'template.json';path.write_text(json.dumps(self.definition))
        saved=path.read_bytes()
        accepted=template_input(self.project)
        definition,raw,source,_=accepted.as_tuple()
        self.assertEqual(list(definition['fixed_mounts']),['engine','accessory'])
        self.assertEqual(list(definition['hardpoints']['FL']),list(self.definition['hardpoints']['FL']))
        self.assertEqual(list(definition['future_template_notes']),['zeta','alpha'])
        self.assertEqual(list(definition['future_template_notes']['zeta']),['second','first'])
        self.assertEqual(raw,saved)
        result=self.worker()
        self.assertEqual(result.returncode,0,result.stderr)
        expected=['engine_0','engine_1','engine_2','accessory_0','accessory_1','accessory_2']
        self.assertEqual(list(json.loads((self.root/'mounts.json').read_bytes()))[-6:],expected)
        definition['fixed_mounts'].clear();definition['hardpoints']['FL'].clear()
        definition['future_template_notes']['zeta'].clear();source['Components'].clear()
        self.project['Components'].clear()
        returned=accepted.as_tuple()[0]
        self.assertEqual(list(returned['fixed_mounts']),['engine','accessory'])
        self.assertEqual(list(returned['hardpoints']['FL']),list(self.definition['hardpoints']['FL']))
        self.assertEqual(list(returned['future_template_notes']['zeta']),['second','first'])
        self.assertEqual(list(accepted.mount_plan())[-6:],expected)
        self.assertEqual(path.read_bytes(),saved)

    def test_catalog_unknown_role_and_unresolved_association_refuse_without_mutation(self):
        for case in ('selected role','base role','joint owner','association'):
            catalog=copy.deepcopy(self.catalog)
            first=catalog['mvp_template_sets'][0]
            option=next(o for o in first['options'] if o['id']==first['default'])
            if case=='selected role':option['roles'].append('unregistered_engineering_role')
            elif case=='base role':catalog['mvp_base_roles'].append('unregistered_engineering_role')
            elif case=='joint owner':option['joint_requests'][0]['role']='unregistered_engineering_role'
            else:catalog['mvp_base_associations'][0]['to_role']='unregistered_engineering_role'
            before=copy.deepcopy(self.project)
            with self.subTest(case=case),self.assertRaisesRegex(ValueError,'unregistered_engineering_role'):
                configuration(catalog,self.project)
            self.assertEqual(self.project,before)

    def test_worker_accepts_historical_template_and_preserves_extension_fields(self):
        self.project.pop('MvpTemplates') # historical omission means declared catalog defaults
        template_bytes=(self.root/'template.json').read_bytes()
        result=self.worker()
        self.assertEqual(result.returncode,0,result.stderr)
        mounts=json.loads((self.root/'mounts.json').read_bytes())
        self.assertEqual(len(mounts),18)
        self.assertEqual(mounts['FL_shock_top'],dict(position=[.3,1,.6],mode='joint'))
        self.assertEqual((self.root/'template.json').read_bytes(),template_bytes)
        self.assertEqual(json.loads((self.root/'project.json').read_bytes()),self.project)

    def test_worker_refusals_preserve_existing_output_and_saved_inputs(self):
        original=copy.deepcopy(self.project)
        cases={
            'unknown category':lambda p:p['MvpTemplates'].append(dict(Category='not_a_category',Template='unused')),
            'duplicate category':lambda p:p['MvpTemplates'].append(copy.deepcopy(p['MvpTemplates'][0])),
            'null choice':lambda p:p['MvpTemplates'].append(None),
            'unknown option':lambda p:p['MvpTemplates'][0].update(Template='unknown_option'),
            'null option':lambda p:p['MvpTemplates'][0].update(Template=None),
            'wrong choice container':lambda p:p.update(MvpTemplates={}),
            'unknown component role':lambda p:p['Components'][0].update(MvpRole='unregistered_engineering_role'),
        }
        for name,edit in cases.items():
            self.project=copy.deepcopy(original);edit(self.project)
            output=self.root/'mounts.json';output.write_bytes(b'previous accepted output\n')
            template_bytes=(self.root/'template.json').read_bytes()
            with self.subTest(case=name):
                result=self.worker(output=output)
                self.assertNotEqual(result.returncode,0)
                self.assertIn('ValueError:',result.stderr)
                self.assertEqual(output.read_bytes(),b'previous accepted output\n')
                self.assertEqual((self.root/'template.json').read_bytes(),template_bytes)
                self.assertEqual(json.loads((self.root/'project.json').read_bytes()),self.project)

    def test_reviewed_template_cannot_invent_a_selected_category(self):
        definition=copy.deepcopy(self.definition)
        definition['templates']['unknown_category']='unknown_option'
        (self.root/'template.json').write_text(json.dumps(definition))
        output=self.root/'mounts.json';output.write_bytes(b'previous accepted output\n')
        result=self.worker()
        self.assertNotEqual(result.returncode,0)
        self.assertIn('ValueError:',result.stderr)
        self.assertEqual(output.read_bytes(),b'previous accepted output\n')

    def test_frame_current_validates_template_and_mounts_before_readiness_output(self):
        output=self.root/'readiness.json'
        output.write_bytes(b'previous readiness result\n')
        self.project['MvpTemplates'][0]['Template']='unknown_option'
        result=self.worker('frame-current',output)
        self.assertNotEqual(result.returncode,0,result.stderr)
        self.assertIn('Unknown Front suspension',result.stderr)
        self.assertEqual(output.read_bytes(),b'previous readiness result\n')
        self.project['MvpTemplates'][0]['Template']='double_wishbone'
        self.definition['hardpoints']['FL'].pop('shock_top')
        path=self.root/'template.json'
        path.write_text(json.dumps(self.definition))
        saved=path.read_bytes()
        result=self.worker('frame-current',output)
        self.assertNotEqual(result.returncode,0,result.stderr)
        self.assertIn('shock_top',result.stderr)
        self.assertEqual(output.read_bytes(),b'previous readiness result\n')
        self.assertEqual(path.read_bytes(),saved)

    def test_unresolved_device_refuses_before_output_or_generation_scratch(self):
        drive=independent_drive()
        self.definition.update(version=2,driveline=drive)
        for role in ('engine','cvt','rl_wheel'):
            self.project['Components'].append(dict(Id=role,Name=role,MvpRole=role,Template='bulk'))
        for owner in ('engine','cvt'):
            self.definition['fixed_mounts'][owner]=[[0,0,0],[.1,0,0],[0,.1,0]]
        path=self.root/'template.json';path.write_text(json.dumps(self.definition))
        successful=self.worker()
        self.assertEqual(successful.returncode,0,successful.stderr)
        output=self.root/'mounts.json';prior=output.read_bytes()
        for field in ('connection','device port'):
            invalid=copy.deepcopy(self.definition)
            if field=='connection':invalid['driveline']['connections'][-1]['b']='missing_endpoint'
            else:invalid['driveline']['devices'][-1]['ports'][0]['endpoint']='missing_endpoint'
            path.write_text(json.dumps(invalid));saved=path.read_bytes()
            with self.subTest(case=field):
                result=self.worker()
                self.assertNotEqual(result.returncode,0)
                self.assertIn('ValueError:',result.stderr)
                self.assertEqual(output.read_bytes(),prior)
                self.assertEqual(path.read_bytes(),saved)
                new_output=self.root/('vehicle-'+field.replace(' ','-'))
                result=self.worker('vehicle',new_output)
                self.assertNotEqual(result.returncode,0)
                self.assertFalse(new_output.exists())
                self.assertFalse(new_output.with_name(new_output.name+'.generation').exists())


if __name__=='__main__':unittest.main()
