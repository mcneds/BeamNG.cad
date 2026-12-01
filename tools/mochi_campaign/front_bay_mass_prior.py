"""Find an original-fixture mass prior compatible with the protected assembly."""
import argparse
import json
from pathlib import Path

import numpy as np

from distributed_rail_fit import archive_part, damping_control, read_cad_scores, step_matrix
from fit_cross_section_vehicle import axial_rates
from frame_harness.build import node_table
from rail_fixture_mass_bound import (
    AssemblyHeadroom, AssemblyLoadWorkBound, mass_moment_screen, rail_mass_groups, rail_station_weights,
)
from run import checksum


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    for key in ('original','archive','audit','calibration','rail_spans','output'):
        cli.add_argument(key,type=Path)
    cli.add_argument('--maximum-transfer-kg',type=float,default=50.)
    cli.add_argument('--protected-step-limit',type=float,default=3.08)
    cli.add_argument('--protected-topology',type=Path,help='Retain the original rack-link stiffnesses in this recipe')
    cli.add_argument('--work-ratios',type=float,nargs='+',default=(.85,.95,1.10),
                     help='Original-only work targets in order of preference, expressed as a fraction of CAD')
    args=cli.parse_args()
    load=lambda p:json.loads(p.read_bytes())
    original=load(args.original/'reference.json')
    source=checksum(args.archive)
    if source!=original['archive_sha256']:
        raise ValueError('Mass prior differs from the sealed frame')
    fixture=node_table(load(args.original/'fixture.jbeam')['cad_welded_mochi'])
    part,_=damping_control(archive_part(args.archive,'mochi_pickup_test'))
    native=node_table(part)
    names=sorted(fixture)
    positions={n:fixture[n]['position'] for n in names}
    base=np.array([fixture[n]['options']['nodeWeight'] for n in names])
    headroom=AssemblyHeadroom(part,fixture.keys(),names)
    expected=read_cad_scores(args.original,original,args.audit,args.calibration)
    training=AssemblyLoadWorkBound(headroom,original,expected)
    protected=set()
    if args.protected_topology:
        previous=load(args.protected_topology)
        if previous['archive_sha256']!=source:
            raise ValueError('Protected topology differs from the sealed frame')
        protected={tuple(pair) for pair in previous['protected_rack_links']}
    for (_,pair),row in axial_rates(part,fixture.keys()).items():
        if pair not in protected:
            row['beamSpring']=0.
    guard=AssemblyHeadroom(part,fixture.keys(),names,step_matrix(part)[0],cap=args.protected_step_limit)
    groups=rail_mass_groups(args.rail_spans,args.audit,source,positions)
    weights=rail_station_weights(positions,groups)
    # The unloaded static fixture disables collisions on every row. Use
    # the sealed assembled options to preserve the physical mass policy.
    floor=np.minimum(base,[.30 if native[n]['options'].get('collision') else .05 for n in names])
    trials=[]
    for ratio in args.work_ratios:
        record=mass_moment_screen(
            positions,base,np.zeros(len(names),dtype=bool),training,None,rail_groups=groups,headroom=headroom,
            donor_floor=0.,minimum_mass=floor,transfer_limit=args.maximum_transfer_kg,
            work_ratio=ratio,rail_weights=weights,step_guard=guard,safeguard=True)
        trials.append(dict(work_ratio=ratio,result=record))
        print(f'Original work target {ratio:.2f} {record["status"]}',flush=True)
        if record['status']=='feasible_for_work_floor':
            break
    result=dict(archive_sha256=source,audit_sha256=checksum(args.audit),
                source_setup_sha256=checksum(args.original/'reference.json'),rail_spans_sha256=checksum(args.rail_spans),
                max_transfer_kg=args.maximum_transfer_kg,protected_step_limit=args.protected_step_limit,
                collision_mass_source='sealed_assembled_archive',trials=trials)
    if record['status']=='feasible_for_work_floor':
        result['mass_changes_kg']=record['mass_changes_kg']
        result['selected_work_ratio']=ratio
    else:
        options=[t['result'] for t in trials if 'best_guarded_mass_candidate' in t['result']]
        if options:
            nearest=min(options,key=lambda option:option['best_observed_work_ratio'])
            result['mass_changes_kg']=nearest['best_guarded_mass_candidate']['mass_changes_kg']
            result['selected_work_ratio']=nearest['best_observed_work_ratio']
    if args.protected_topology:
        result['protected_topology_sha256']=checksum(args.protected_topology)
    args.output.write_text(json.dumps(result,indent=2,allow_nan=False),encoding='utf-8')


if __name__=='__main__':
    main()
