"""Rebuild a recorded chassis candidate from the sealed ZIP and rescore both fixtures."""
import argparse
import json
from pathlib import Path

import numpy as np

from distributed_rail_fit import (
    archive_part, damping_control, fixtures, largest, read_cad_scores, response, step_matrix,
)
from frame_load_path import edge, stiffness, table
from rail_span_screen import STEP_LIMIT, score
from run import checksum


def apply_candidate(part, receipt, chassis):
    if receipt['damping_control']:
        part,changes=damping_control(part)
        if changes!=receipt['damping_control']:
            raise ValueError('Recorded damping control does not replay on the sealed package')
    rows={edge(row[:2]):row[-1] for row in table(part,'beams') if set(row[:2])<=chassis}
    for change in receipt['offline_replacements']:
        nodes=tuple(change['nodes'])
        row=rows[nodes]
        if row['beamSpring']!=change['spring_before'] or change['spring_after']<=0:
            raise ValueError('Replacement must match the sealed spring and remain positive')
        if any(k.startswith('member') for k in row) or row.get('breakGroup'):
            raise ValueError('Replacement crosses a protected break or member path')
        row['beamSpring']=change['spring_after']
    for spring in receipt['offline_springs']:
        nodes=spring['nodes']
        if not set(nodes)<=chassis or spring['spring']<=0 or spring['damping']<0:
            raise ValueError('Added spring violates the fitted scope')
        if spring['kind']=='axial':
            if edge(nodes) in rows:
                raise ValueError('An added beam already exists in the sealed frame')
            part['beams'].append([*nodes,dict(beamSpring=spring['spring'],beamDamp=spring['damping'])])
        elif spring['kind']=='angular':
            part['torsionbars'].append([*nodes,dict(spring=spring['spring'],damp=spring['damping'])])
        else:
            raise ValueError('Unknown spring kind')
    return part


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for name in ('original','alternate','archive','audit','calibration','candidate','output'):
        cli.add_argument(name,type=Path)
    a=cli.parse_args()
    receipt=json.loads(a.candidate.read_bytes())
    archive=checksum(a.archive)
    if archive!=receipt['archive_sha256']:
        raise ValueError('Candidate source archive differs from the sealed package')
    frame=json.loads((a.original/'fixture.jbeam').read_bytes())['cad_welded_mochi']
    positions={r[0]:np.asarray(r[1:4]) for r in table(frame,'nodes')}
    chassis=set(positions)
    part=apply_candidate(archive_part(a.archive,'mochi_pickup_test'),receipt,chassis)
    step,_=step_matrix(part)
    peak=float(largest(step)[0][-1])
    if not np.isclose(peak,receipt['timestep']['assembled_fitted'],rtol=0,atol=1.e-7):
        raise ValueError('Rebuilt assembly differs from the fitted timestep operator')
    beams={edge(row[:2]):row[-1] for row in table(part,'beams') if set(row[:2])<=chassis}
    bars=[row for row in table(part,'torsionbars') if set(row[:4])<=chassis]
    K,indices=stiffness(beams,bars,positions)
    names=list(indices)
    scores={}
    for label,folder in (('original',a.original),('alternate',a.alternate)):
        if checksum(folder/'comparison.json')!=receipt['cad_reference_sha256'][label]:
            raise ValueError('Stored CAD scores differ from the fit receipt')
        setup=json.loads((folder/'reference.json').read_bytes())
        reference=read_cad_scores(folder,setup,a.audit,a.calibration)
        rebuilt=score(setup,response(K,fixtures(setup,names),names),reference)
        expected=receipt['results']['fitted'][label]
        if rebuilt.keys()!=expected.keys():
            raise ValueError('Different fixture cases were scored during replay')
        for case,observed in rebuilt.items():
            prior=expected[case]
            if (observed['pass_screen']!=prior['pass_screen']
                or not np.allclose(list(observed.values())[:-1],list(prior.values())[:-1],rtol=1.e-7,atol=1.e-8)):
                raise ValueError('Rebuilt response differs from recorded '+case)
        scores[label]=rebuilt
    a.output.write_text(json.dumps(dict(
        archive_sha256=archive,candidate_sha256=checksum(a.candidate),assembled_step=peak,step_limit=STEP_LIMIT,
        assembled_pass=peak<=STEP_LIMIT,results=scores,archive_unchanged=checksum(a.archive)==archive,
    ),indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
