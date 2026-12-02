"""Load the rack and wishbone chassis ports on the sealed welded-frame graph."""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import uuid
import zipfile

from run import HERE, DriveSession, HarnessProject, checksum


def fixture(archive, manifest, model, supports):
    with zipfile.ZipFile(archive) as sealed:
        stock = json.loads(sealed.read(f'vehicles/{model}/{model}.jbeam'))[model]
    known = lambda name: name.replace(manifest['model']+'__',model+'__',1)
    welded = {part for part, attachment in manifest['frame_attachments'].items() if attachment=='welded'}
    nodes = {known(n) for n,data in manifest['nodes'].items() if data['component'] in welded}
    nodes.update(map(known,manifest['chassis_nodes']))
    part = {k:stock[k] for k in ('refNodes','slotType')}
    part['information'] = {'name':'Mochi welded frame port fixture'}
    for key,width in [('nodes',1),('beams',2),('torsionbars',4)]:
        rows = [row for row in stock[key][1:] if isinstance(row,list) and set(row[:width]) <= nodes]
        part[key] = [stock[key][0],*rows]
    for row in part['nodes'][1:]:
        row[-1].update(fixed=row[0] in supports,collision=False,selfCollision=False,staticCollision=False)
    if any(n not in nodes for n in supports+stock['refNodes'][1]):
        raise ValueError('Missing support or datum on the chassis')
    return part,welded


def plan(meta, manifest, model, supports, distributed_rack=False):
    known = lambda name: name.replace(manifest['model']+'__',model+'__',1)
    rack_parents = {known(parent) for c in manifest['fixed_attachment_contract'][manifest['steering_contract']['component']]['constraints']
                    for parent in c['selected_parents']}
    rack = [model+'__'+n for n in ('sh0019','sh0070')]
    if not set(rack)<=rack_parents:
        raise ValueError('Rack load sites must be declared chassis-side housing supports')
    tests = []
    for axis,name in [(0,'rack_lateral'),(1,'rack_fore_aft'),(2,'rack_vertical')]:
        tests.append(dict(id=name,sites=rack,axis=axis))
    for c in ('FL','FR'):
        for arm in ('upper','lower'):
            sites=[meta['corners'][c][f'{arm}_inner_{end}'] for end in ('front','rear')]
            tests.append(dict(id=f'{c}_{arm}_lateral',sites=sites,axis=0))
    if distributed_rack:
        tests.extend(dict(id=test['id']+'_distributed',sites=rack,
                          axis=test['axis'],load_sites=sorted(rack_parents))
                     for test in tests[:3])
    all_nodes=set(supports)|{n for t in tests for n in t.get('load_sites',t['sites'])}|set(rack)
    return sorted(all_nodes), tests


def main():
    p = argparse.ArgumentParser(description=__doc__)
    for name in ('archive','manifest','steering_meta','profile','output'):
        p.add_argument(name,type=Path)
    p.add_argument('--block-seconds', type=float, default=3.)
    p.add_argument('--rise-seconds', type=float, default=.5)
    p.add_argument('--relaxation-rate', type=float, default=0.,
                   help='Supplemental velocity damping in 1/s for static equilibrium measurements')
    p.add_argument('--supports', nargs=4, default=('sh0034','sh0085','sh0041','sh0092'),
                   metavar='STATION', help='Front left, front right, rear left and rear right support stations')
    p.add_argument('--distributed-rack', action='store_true',
                   help='Also apply each rack load over all declared chassis-side supports')
    args=p.parse_args()
    if not 0<args.rise_seconds<=args.block_seconds-1 or not 0<=args.relaxation_rate<=30:
        p.error('Allow a final second after the force ramp and select damping from 0 to 30 per second')
    meta=json.loads(args.steering_meta.read_bytes())
    if checksum(args.archive)!=meta['archive_sha256'] or checksum(args.manifest)!=meta['manifest_sha256']:
        raise ValueError('Frame inputs differ from the road test')
    if 'beamng.drive.x64.exe' in subprocess.check_output(
        ['tasklist','/FI','IMAGENAME eq BeamNG.drive.x64.exe','/FO','CSV','/NH'],text=True).lower():
        raise SystemExit('BeamNG already has an active session')
    args.output.mkdir(parents=True,exist_ok=False)
    stock='mochi_pickup_test'
    manifest=json.loads(args.manifest.read_bytes())
    supports=[stock+'__'+n for n in args.supports]
    if len(set(supports))!=4:
        p.error('Use four distinct support stations')
    part,welded=fixture(args.archive,manifest,stock,supports)
    names,tests=plan(meta,manifest,stock,supports,args.distributed_rack)
    rest={row[0]:row[1:4] for row in part['nodes'][1:] if row[0] in names}
    if set(names)!=set(rest):
        raise ValueError('A measurement or loading node is outside the frame')
    levels=[dict(id='zero',forces={})]
    for measured in tests:
        sites=measured.get('load_sites',measured['sites'])
        if set(sites)&set(supports):
            raise ValueError(f"Load case {measured['id']} applies force to a fixed support")
        for sign in (-1,1):
            direction=[sign*250/len(sites) if j==measured['axis'] else 0 for j in range(3)]
            levels += [dict(id=f"{measured['id']}_{sign:+d}", forces={n:direction for n in sites}),
                       dict(id='zero',forces={})]
    timing=dict(block_seconds=args.block_seconds,rise_seconds=args.rise_seconds,
                relaxation_rate=args.relaxation_rate)
    config=dict(archive_sha256=meta['archive_sha256'],manifest_sha256=meta['manifest_sha256'],
                welded_components=sorted(welded), supports=supports,rest=rest,levels=levels,test_cases=tests,**timing)
    (args.output/'reference.json').write_text(json.dumps(config,indent=2))
    mod='cad_welded_mochi'
    fixture_path=args.output/'fixture.jbeam'
    fixture_path.write_text(json.dumps({mod:part}))
    project=HarnessProject(userpath=args.profile,runs=args.output,startup_timeout=180,test_timeout=150)
    with DriveSession(project,'vehicle',no_ui=True) as session:
        session.visible_for_evidence=False
        stage=session.root/'mods/unpacked/vehicle_harness'
        vehicle=stage/'vehicles'/mod
        vehicle.mkdir(parents=True,exist_ok=True)
        shutil.copyfile(fixture_path,vehicle/(mod+'.jbeam'))
        (vehicle/'base.pc').write_text(json.dumps(dict(format=2,model=mod,parts={})))
        lua=stage/'lua'
        shutil.copyfile(HERE/'frame_ports.lua',lua/'vehicle/extensions/vehicleharness/recorder.lua')
        bridge=lua/'ge/extensions/session_bridge.lua'
        code=bridge.read_text()
        anchor='be:setEnabled(true);be:setSimulationTimeScale(1)'
        if code.count(anchor)!=1:raise ValueError('Unexpected frame fixture bridge')
        bridge.write_text(code.replace(anchor,'core_environment.setGravity(0);'+anchor))
        for rep in (1,2):
            if rep>1:session.retire()
            folder=args.output/str(rep)
            folder.mkdir()
            jid=uuid.uuid4().hex
            output=session.control/'results'/jid
            output.mkdir(parents=True)
            job=dict(id=jid,model=mod,config='base.pc',spawn_only=True,spawn_z=3.,
                    output='/settings/vehicle_harness/results/'+jid,duration=args.block_seconds*len(levels)+1,
                    names=names,supports=supports,levels=levels,**timing)
            (folder/'setup.json').write_text(json.dumps(job))
            try:
                result=session.execute(job,folder,output,capture=False)
                if result['status']!='completed':raise ValueError(result['reason'])
            finally:
                session.archive_logs(folder)
                if output.exists():session.archive_recording(output,folder)


if __name__=='__main__':
    main()
