"""Suspended front-hub force and moment sweeps with four declared chassis supports."""
import argparse
import hashlib
import importlib.util
import json
import subprocess
import threading
from pathlib import Path
from types import SimpleNamespace
import zipfile

import numpy as np

HERE = Path(__file__).resolve().parent
spec = importlib.util.spec_from_file_location('disturbance', HERE / 'probe-crash-instability.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)


def settings(m, corner, steering, pins, reverse, control, combined=False, intermediate=False):
    template = m['template_definition']
    if template['templates']['front_suspension'] != 'double_wishbone' or m['steering_contract']['kind'] != 'translating_rack':
        raise ValueError('Steering fixture requires front double wishbones and a translating rack')
    if len(set(pins)) != 4 or not set(pins) <= set(m['chassis_nodes']):
        raise ValueError('Select four distinct chassis nodes in FL, FR, RL, RR order')
    pos = lambda n: np.asarray(m['nodes'][n]['position'], dtype=float)
    supports = np.array([pos(n) for n in pins])
    lateral = supports[0] - supports[1]
    if (lateral[0] < .1 or np.linalg.norm(lateral[1:]) > 1e-5
            or not np.allclose(supports[2] - supports[3], [supports[2, 0] - supports[3, 0], 0, 0], atol=1e-5)
            or supports[2, 0] <= supports[3, 0] or supports[2, 1] - supports[0, 1] < .1):
        raise ValueError('Supports must provide matching lateral pairs and longitudinal separation')
    fractions = {}
    for name, wheel in m['wheels'].items():
        a, b = [pos(wheel['nodes'][n]) for n in ('axis_in', 'axis_out')]
        hub = np.array(m['template_definition']['hardpoints'][name]['hub'])
        fraction = float((hub - a) @ (b - a) / ((b - a) @ (b - a)))
        if not 0 <= fraction <= 1 or np.linalg.norm(a + fraction * (b - a) - hub) > 1e-6:
            raise ValueError(f'{name} CAD hub must lie on the supported axle span')
        fractions[name] = fraction
    sequence = [(0, 0), (250, 0), (500, 0), (0, 0), (-250, 0), (-500, 0), (0, 0),
                (0, 20), (0, 40), (0, 0), (0, -20), (0, -40), (0, 0)]
    if combined:
        sequence = [(0, 0), (-250, 20), (-500, 40), (0, 0), (-500, -40),
                    (0, 0), (500, 40), (0, 0), (250, -20), (500, -40), (0, 0)]
    if intermediate:
        sequence = [(0, 0), (-375, 30), (0, 0), (-375, -30), (0, 0),
                    (375, 30), (0, 0), (375, -30), (0, 0)]
    sign = 0 if control else -1 if reverse else 1
    return dict(kind='steering_load', corner=corner, steering=steering, supports=pins,neutral_fixture=True,
                fractions=fractions, bias_n=m['expected_dry_mass_kg'] * 9.81 / 4,
                settle_s=6., block_s=3., ramp_s=.65, levels=[[f*sign, t*sign] for f, t in sequence])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest', type=Path)
    parser.add_argument('--profile', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--supports', nargs=4, metavar=('FL', 'FR', 'RL', 'RR'), required=True)
    parser.add_argument('--corner', choices=('FL', 'FR'), required=True)
    parser.add_argument('--steering', type=float, required=True)
    parser.add_argument('--archive', type=Path, help='Use the ZIP physics with the manifest as its CAD datum')
    parser.add_argument('--archive-model', default='mochi_pickup_test')
    parser.add_argument('--archive-config', default='baja_10hp.pc')
    parser.add_argument('--reverse-order', action='store_true')
    parser.add_argument('--control', action='store_true')
    combined = parser.add_mutually_exclusive_group()
    combined.add_argument('--combined', action='store_true',
                          help='Apply simultaneous lateral force and yaw moment for a held-out comparison')
    combined.add_argument('--intermediate-combined', action='store_true',
                          help='Hold out all four sign combinations at 375 N and 30 N m')
    combined.add_argument('--transient', action='store_true',
                          help='Record two ramp rates for pure and combined transient loads')
    parser.add_argument('--travel-mm', nargs=4, type=float, metavar=('FL', 'FR', 'RL', 'RR'),
                        help='Hold the four CAD hub heights at these travel offsets in mm; default is constant vertical force')
    a = parser.parse_args()
    if not -1 <= a.steering <= 1:
        parser.error('Steering must lie between -1 and +1')
    if a.transient and (a.travel_mm is None or a.control):
        parser.error('The transient protocol needs the four measured hub heights')
    if 'beamng.drive.x64.exe' in subprocess.check_output(
        ['tasklist','/FI','IMAGENAME eq BeamNG.drive.x64.exe','/FO','CSV','/NH'],text=True
    ).lower():
        raise SystemExit('Close the active BeamNG session before launching the isolated fixture')
    m, folder = probe.intake(a.manifest)
    a.output.mkdir(parents=True, exist_ok=False)
    if a.archive:
        original_model = m['model']
        m = json.loads(json.dumps(m).replace(original_model, a.archive_model))
        a.supports = [name.replace(original_model, a.archive_model) for name in a.supports]
        m['config'] = a.archive_config
        folder = a.output / 'sealed-physics'
        folder.mkdir()
        prefix = 'vehicles/' + a.archive_model + '/'
        with zipfile.ZipFile(a.archive) as archive:
            for name in archive.namelist():
                path = Path(name.removeprefix(prefix))
                if name.startswith(prefix) and path.suffix in ('.jbeam','.pc','.lua'):
                    if path.is_absolute() or '..' in path.parts:
                        raise ValueError('Invalid archive vehicle path')
                    dest = folder / path
                    dest.parent.mkdir(parents=True,exist_ok=True)
                    dest.write_bytes(archive.read(name))
        main = json.loads((folder/m['main_jbeam']).read_bytes())[m['main_part']]
        positions = {row[0]: np.array(row[1:4]) for row in main['nodes'][1:] if isinstance(row,list)}
        if any(name not in positions or not np.allclose(positions[name], node['position'],rtol=0,atol=1e-7)
               for name,node in m['nodes'].items()):
            raise ValueError('Archive node positions differ from the supplied CAD datum')
        if not (folder/m['config']).is_file():
            raise ValueError('Archive configuration is missing')
        devices = {}
        for device_type, name, parent, port, options in main['powertrain'][1:]:
            device = dict(type=device_type,inputIndex=port)
            if parent != 'dummy':
                device['inputName'] = parent
            if 'gearRatio' in options:
                device['gearRatio'] = options['gearRatio']
            previous = m['device_contract']['devices'].get(name,{})
            if 'torqueReactionNodes' in previous:
                device['torqueReactionNodes'] = previous['torqueReactionNodes']
            devices[name] = device
        m['device_contract']['devices'] = devices
    e = settings(m, a.corner, a.steering, a.supports, a.reverse_order, a.control, a.combined,
                 a.intermediate_combined)
    if a.travel_mm is not None:
        travel = np.asarray(a.travel_mm, dtype=float) / 1000
        if not np.isfinite(travel).all():
            parser.error('Prescribed hub travel must be finite')
        frame_z = m['nodes'][a.supports[0]]['position'][2]
        points = m['template_definition']['hardpoints']
        e.update(settle_s=9., block_s=4., travel_m=dict(zip(('FL','FR','RL','RR'),travel.tolist())),
                 hub_z_above_support_m={c:points[c]['hub'][2]-frame_z for c in points},
                 height_k_n_m=80000., height_c_ns_m=800., height_velocity_filter_s=.015, height_i_n_ms=220000., vertical_limit_n=10000.)
    if a.transient:
        sign = -1 if a.reverse_order else 1
        levels, ramps = [(0,0)], [.36]
        for ramp in (.12,.36):
            for force,moment in ((375,0),(0,-30),(375,-30)):
                levels.extend(((sign*force,sign*moment),(0,0)))
                ramps.extend((ramp,.36))
        e.update(levels=levels,ramp_by_block_s=ramps,block_s=2.6,sample_seconds=.005,transient=True)
    hook = HERE / 'steering_load_recorder.lua'
    inputs = [a.manifest, hook, Path(__file__), Path(probe.__file__), Path(probe.base.__file__),
              *([a.archive] if a.archive else []),
              *[f for f in folder.rglob('*') if f.suffix in ('.jbeam', '.pc', '.lua')]]
    hashes = {str(f): hashlib.sha256(f.read_bytes()).hexdigest() for f in inputs}
    options = SimpleNamespace(output=a.output.resolve(), candidate='baseline', scenario='steering_load',
                              duration=e['settle_s'] + len(e['levels']) * e['block_s'],
                              force=0., axis=[1., 0., 0.], speed=0.)
    def pin(part, manifest):
        for row in part['nodes'][1:]:
            if isinstance(row, list) and row[0] in a.supports:
                if not isinstance(row[-1], dict):
                    row.append({})
                row[-1]['fixed'] = True
    project = probe.HarnessProject(userpath=a.profile, source=folder, runs=options.output.parent, test_timeout=480.)
    result = dict(scope=__doc__, source_sha256=hashes, qualification_status='diagnostic')
    with probe.base.probe.ProbeSession(project, 'vehicle', cancel=threading.Event(), no_ui=True) as session:
        probe.run_case(session, options, m, folder, hashes, inputs, result, None, recorder_hook=hook.read_text(),
                       excitation=e, prepare_main=pin, fixed_nodes=a.supports, suspended_height_m=3.)
    if result.get('completion', {}).get('status') != 'completed' or not result.get('sources_unchanged'):
        raise SystemExit(result.get('error') or result.get('completion', {}).get('reason') or 'Incomplete wheel-load test')


if __name__ == '__main__':
    main()
