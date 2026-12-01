"""Screen the sealed frame load path under both measured support layouts."""
import argparse
import json
from pathlib import Path
import sys

import numpy as np
from scipy.sparse.linalg import splu

from frame_port_compare import cad_frame, frame_prediction, relative
from run import checksum

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / 'beamng.cad' / 'FramePipeline'))
from frame_support_reduction import edge, stiffness, table
from frame_harness.torsion import gradient


def matched_wrench(setup):
    """Redistribute each two-site rack load without changing its net force or moment."""
    original = {row['id']:row['forces'] for row in setup['levels'] if row['forces']}
    rows = []
    for test in setup['test_cases']:
        if 'load_sites' not in test:
            continue
        names = test['load_sites']
        center = np.mean([setup['rest'][n] for n in test['sites']], axis=0)
        matrix = np.block([[np.eye(3) for _ in names],
                           [np.cross(np.asarray(setup['rest'][n])-center, np.eye(3)).T for n in names]])
        for sign in (-1,1):
            label = test['id'].removesuffix('_distributed') + f'_{sign:+d}'
            forces = original[label]
            force = np.sum(list(forces.values()), axis=0)
            moment = sum(np.cross(np.asarray(setup['rest'][n])-center, vector) for n,vector in forces.items())
            target = np.r_[force, moment]
            distributed = np.linalg.lstsq(matrix, target, rcond=None)[0]
            if np.max(abs(matrix@distributed-target))>1e-8:
                raise ValueError(f'Rack supports cannot transfer the prescribed wrench for {label}')
            rows.append(dict(id=test['id']+f'_matched_wrench_{sign:+d}',
                             test_id=test['id'],forces=dict(zip(names,distributed.reshape(-1,3).tolist()))))
    return rows


def work_displacement(positions, forces):
    """Force-weighted displacement in mm, using displacements already in mm."""
    return float(sum(np.dot(force,positions[n]) for n,force in forces.items())/250)


def screen(folder, frame):
    setup = json.loads((folder/'reference.json').read_bytes())
    fixture = json.loads((folder/'fixture.jbeam').read_bytes())['cad_welded_mochi']
    xyz = {r[0]:np.asarray(r[1:4]) for r in table(fixture, 'nodes')}
    beams = {edge(row[:2]):row[-1] for row in table(fixture,'beams')}
    bars = list(table(fixture,'torsionbars'))
    if len(beams)!=len(fixture['beams'])-1 or any(
        options.get('beamPrecompression',1)!=1 or options['beamSpring']<0 for options in beams.values()
    ) or any(row[-1]['spring']<0 for row in bars):
        raise ValueError('Rate bound requires distinct nonnegative unstressed spring tangents')
    matrix, indices = stiffness(beams, bars, xyz)
    free = np.setdiff1d(np.arange(matrix.shape[0]), [3*indices[n]+c for n in setup['supports'] for c in range(3)])
    solve = splu(matrix[free][:,free]).solve
    axial = [(nodes, (xyz[nodes[1]]-xyz[nodes[0]])/np.linalg.norm(xyz[nodes[1]]-xyz[nodes[0]]),
              row['beamSpring']) for nodes,row in beams.items()]
    angular = [(row[:4],gradient(np.array([xyz[n] for n in row[:4]])),row[-1]['spring']) for row in bars]
    setup['levels'].extend(matched_wrench(setup))
    cad = [frame_prediction(frame,setup,mapping) for mapping in (True,False)]
    tests = {test['id']:test for test in setup['test_cases']}
    rack = tests['rack_lateral']['sites']
    pivots = sorted({n for key,test in tests.items() if not key.startswith('rack_') for n in test['sites']})
    results = {}
    for stage in setup['levels']:
        forces = stage['forces']
        if not forces:
            continue
        label = stage['id']
        test = tests[stage.get('test_id',label.rsplit('_',1)[0])]
        load = np.zeros(matrix.shape[0])
        for n,vector in forces.items():
            i = 3*indices[n]
            load[i:i+3] = vector
        u = np.zeros_like(load)
        u[free] = solve(load[free])
        if np.linalg.norm((matrix@u-load)[free])>1e-4:
            raise ValueError(f'Sealed graph equilibrium residual for {label}')
        disp = {n:u[3*i:3*i+3]*1000 for n,i in indices.items()}
        share = [(rate*(axis@(disp[b]-disp[a]))**2, 'axial', (a,b)) for (a,b),axis,rate in axial]
        share.extend((rate*np.sum(directions*np.array([disp[n] for n in names]))**2,'angular',names)
                     for names,directions,rate in angular)
        energy = (load@u)*1e6
        if not np.isclose(sum(v for v,_,_ in share),energy,atol=0,rtol=1e-6):
            raise ValueError(f'Energy closure failed for {label}')
        work = work_displacement(disp,forces)
        cad_work = [work_displacement(v[label],forces) for v in cad]
        # Increasing every rate to twice baseline gives a PSD upper bound on
        # stiffness, and therefore a lower bound on work for any such rate fit.
        results[label] = dict(relative_linear_mm=relative(disp,test,rack,pivots).tolist(),
                              relative_cad_mm=[relative(v[label],test,rack,pivots).tolist() for v in cad],
                              collocated_linear_mm=work, collocated_cad_mm=cad_work,
                              minimum_collocated_error_factor_at_2x=work/(2*max(cad_work)),
                              enforced_2x_work_lower_bound_mm=work/2,
                              highest_energy_rows=[dict(fraction=float(e/energy),kind=k,nodes=n)
                                                   for e,k,n in sorted(share,key=lambda r:r[0],reverse=True)[:8]])
    return dict(supports=setup['supports'], archive_sha256=setup['archive_sha256'],
                reference_sha256=checksum(folder/'reference.json'),fixture_sha256=checksum(folder/'fixture.jbeam'),
                results=results)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('original','alternate','audit','calibration','output'):
        parser.add_argument(name,type=Path)
    args = parser.parse_args()
    specs = [json.loads((p/'reference.json').read_bytes()) for p in (args.original,args.alternate)]
    keys = ('archive_sha256','manifest_sha256','welded_components')
    if any(specs[0][k]!=specs[1][k] for k in keys):
        raise ValueError('Front load layouts must share the same sealed inputs')
    frame = cad_frame(args.audit,args.calibration,specs[0]['welded_components'])
    results = {name:screen(folder,frame) for name,folder in (('original',args.original),('alternate',args.alternate))}
    args.output.write_text(json.dumps(results,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
