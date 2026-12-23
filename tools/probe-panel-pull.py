"""Apply a measured normal point force to each independently fastened panel on a fresh vehicle.

Use --sites-only to inspect the clamped-bolt linear response without starting Drive.
Use --match <baseline-output>/sites.json to repeat the pull near the same CAD position.
Use --drag-m 0.45 for a chassis-relative moving spring grip followed by release.
This reproducible displacement input approximates a slow hand drag.
These are diagnostic measurements, not a physical qualification.
"""
import argparse
import copy
import csv
from functools import partial
import hashlib
import importlib.util
import json
import math
from pathlib import Path
import sys
import threading
from types import SimpleNamespace

import numpy as np
from scipy.linalg import solve

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'beamng.cad/FramePipeline'))
from components import expand
from frame_harness.projection import axial_columns
from frame_harness.component_tests import mount_connections, mount_observation_matches
from rigid_bracing import gradient

spec = importlib.util.spec_from_file_location('crash_probe', ROOT/'tools/probe-crash-instability.py')
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)
START, PULL_DURATION, RAMP, END = 3., 2., .5, 8.
DRAG_RAMP, DRAG_DURATION = 2.25, 2.5
GRIP_ANCHORS = ['diagnostic_grip_anchor_'+axis for axis in 'xyz']


def stage_grip(part, manifest, *, node, distance):
    """Instrument only the owned run's main part and corresponding manifest."""
    positions = {row[0]: row[1:4] for row, _ in expand(part['nodes'])}
    if any(name in positions or name in manifest['nodes'] for name in GRIP_ANCHORS):
        raise ValueError('Vehicle already contains a diagnostic grip anchor name')
    origin = np.asarray(positions[node], float)
    mass = .01
    for axis, name in enumerate(GRIP_ANCHORS):
        position = origin.copy()
        position[axis] += distance
        xyz = position.tolist()
        part['nodes'].append([name,*xyz,dict(group=['diagnostic_grip_only'],fixed=True,collision=False,
                                             staticCollision=False,selfCollision=False,nodeWeight=mass)])
        part['beams'].append([node,name,dict(beamType='|NORMAL',beamSpring=0.,beamDamp=0.,beamStrength=1e30,
                                            beamDeform=1e30,beamPrecompression=1.,breakGroup='',
                                            disableMeshBreaking=True,disableTriangleBreaking=True)])
        manifest['nodes'][name] = dict(position=xyz,mass_kg=mass,component='diagnostic_grip_only')
    manifest['explicit_beams'] += len(GRIP_ANCHORS)
    manifest['expected_dry_mass_kg'] += mass*len(GRIP_ANCHORS)


def grip_result(run, completion, force_limit):
    def receipt(name):
        data = json.loads((run/name).read_bytes())
        if any(not completion.get(key) or data.get(key)!=completion[key] for key in ('job_id','session_id')):
            raise ValueError(f'Native grip receipt identity mismatch in {name}')
        return data
    identity = receipt('native-grip-identity.json')
    release = receipt('native-grip-release.json')
    if (identity.get('anchors')!=GRIP_ANCHORS or len(set(identity.get('beam_cids',[])))!=3
            or identity.get('inactive_at_spawn') is not True):
        raise ValueError('Native grip fixture inventory differs')
    peak = release['peak_n']
    if not math.isfinite(peak) or peak<0:
        raise ValueError('Invalid native grip load')
    verified = (0<peak<=force_limit and release.get('released') is True and release['active_steps']>0
                and release['zero_load_release_steps']>0 and release['verified_release_s']>=END-START-DRAG_DURATION-.1)
    return dict(verified=verified,peak_net_load_n=peak,force_limit_n=force_limit,active_steps=release['active_steps'],
                zero_load_release_steps=release['zero_load_release_steps'],verified_release_s=release['verified_release_s'])


def clamped_response(points, names, part, fixed, targets, directions):
    index = {name: i for i, name in enumerate(names)}
    local = [(row, opts) for row, opts in expand(part['beams']) if all(n in index for n in row[:2])]
    edges = [[index[n] for n in row[:2]] for row, _ in local]
    cols, _, axes = axial_columns(points, edges)
    stiffness = (cols * [opts['beamSpring'] for _, opts in local]) @ cols.T
    for (a,b),axis,(_,opts) in zip(edges,axes,local):
        ratio=opts.get('beamPrecompression',1.)
        if ratio!=1.:
            # Initial axial tension also resists motion perpendicular to the beam.
            transverse=opts['beamSpring']*(1-ratio)*(np.eye(3)-np.outer(axis,axis))
            i,j=slice(3*a,3*a+3),slice(3*b,3*b+3)
            stiffness[i,i]+=transverse
            stiffness[j,j]+=transverse
            stiffness[i,j]-=transverse
            stiffness[j,i]-=transverse
    for row, opts in expand(part.get('torsionbars', [[]])):
        if all(n in index for n in row[:4]):
            ids = [index[n] for n in row[:4]]
            dofs = [3*i+d for i in ids for d in range(3)]
            g = gradient(points[ids]).ravel()
            stiffness[np.ix_(dofs,dofs)] += opts['spring'] * np.outer(g,g)
    free = [3*i+d for i in range(len(names)) if i not in fixed for d in range(3)]
    load = np.zeros((len(stiffness),len(targets)))
    for j,(i,normal) in enumerate(zip(targets,directions)):
        load[3*i:3*i+3,j] = normal
    rhs = load[free]
    response = solve(stiffness[np.ix_(free,free)],rhs,assume_a='pos')
    compliance = np.sum(response*rhs,axis=0)*1000
    if not np.all(np.isfinite(compliance) & (compliance>0)):
        raise ValueError('Invalid clamped panel compliance')
    return compliance


def panel_site(owner, display, manifest, part, mounts, locations, match=None, most_compliant=False):
    names = sorted(manifest['mass_allocations'][owner])
    index = {n:i for i,n in enumerate(names)}
    p = np.array([locations[n] for n in names])
    fixed = sorted({index[n] for mount in mounts for edge in mount_connections(mount) for n in edge if n in index})
    faces = np.asarray([[index[n] for n in row[:3]] for row,_ in expand(part['triangles'])
                        if all(n in index for n in row[:3])],dtype=int)
    if not len(faces) or not fixed:
        raise ValueError(f'{display} needs a collision surface and a physical fastener')
    normals = np.cross(p[faces[:,1]]-p[faces[:,0]],p[faces[:,2]]-p[faces[:,0]])
    areas = np.linalg.norm(normals,axis=1)
    if np.any(areas<=1e-12):
        raise ValueError(f'{display} has a degenerate collision triangle')
    targets = sorted(set(faces.ravel())-set(fixed))
    if not targets:
        raise ValueError(f'{display} has no collision vertex separate from its fasteners')
    adjacent = [np.flatnonzero(np.any(faces==i,axis=1)) for i in targets]
    representative = [indices[np.argmax(areas[indices])] for indices in adjacent]
    directions = normals[representative]/areas[representative,None]
    clearance = np.linalg.norm(p[targets,None]-p[fixed],axis=2).min(axis=1)
    compliance = None
    error_message = None
    try:
        compliance = clamped_response(p,names,part,fixed,targets,directions)
    except (ValueError,np.linalg.LinAlgError) as error:
        error_message = str(error)
        if most_compliant:
            raise ValueError(f'{display} cannot rank pull sites with its bolts clamped: {error}') from error
    if match is None:
        j = int(np.argmax(compliance if most_compliant else clearance))
        sign = 1 if directions[j,np.argmax(abs(directions[j]))]>=0 else -1
        separation = angle = None
    else:
        reference = np.asarray(match['xyz'],float)
        axis = np.asarray(match['axis'],float)
        if reference.shape!=(3,) or axis.shape!=(3,) or not np.all(np.isfinite(reference)) or not np.isclose(np.linalg.norm(axis),1.):
            raise ValueError(f'{display} has an invalid reference position or normal')
        distances = np.linalg.norm(p[targets]-reference,axis=1)
        j = int(np.argmin(distances))
        dot = float(directions[j]@axis)
        sign = 1 if dot>=0 else -1
        separation = float(distances[j])
        angle = float(np.degrees(np.arccos(np.clip(abs(dot),0,1))))
    i = targets[j]
    site = dict(id=owner, name=display, node=names[i], xyz=p[i].tolist(), axis=(sign*directions[j]).tolist(),
                face=[names[k] for k in faces[representative[j]]], sign=sign,
                node_mass_g=1000*manifest['nodes'][names[i]]['mass_kg'], bolt_distance_m=float(clearance[j]),
                match_distance_m=separation, match_normal_angle_deg=angle, clamped_bolts=len(fixed))
    # A singular clamp diagnostic is itself evidence. A valid surface and
    # force direction still allow the actual native pull to run.
    if compliance is not None:
        site.update(mm_per_n=float(compliance[j]),median_mm_per_n=float(np.median(compliance)),
                    worst_mm_per_n=float(np.max(compliance)))
    else:
        site['clamped_response_error'] = error_message
    return site


def select_sites(manifest,part,display_names,selection=(),matches=None,most_compliant=False):
    if matches is not None and most_compliant:
        raise ValueError('Choose a matched site or the most compliant site')
    roles = manifest['component_roles']
    mounts = {}
    for mount in manifest['mounts']:
        owner = mount['child']
        if mount.get('group') and roles.get(owner)=='panel':
            mounts.setdefault(owner,[]).append(mount)
    if not mounts:
        raise ValueError('The manifest has no independently fastened panels')
    owners = list(mounts)
    if selection:
        owners = []
        for requested in selection:
            candidates = [o for o in mounts if o==requested or display_names.get(o)==requested]
            if len(candidates)!=1:
                raise ValueError(f'Unknown or ambiguous panel {requested!r}; select its component ID')
            if candidates[0] not in owners:
                owners.append(candidates[0])
    locations = {r[0]:r[1:4] for r,_ in expand(part['nodes'])}
    result = {}
    for owner in owners:
        if matches is not None and owner not in matches:
            raise ValueError(f'The baseline sites do not include component {owner}')
        result[owner] = panel_site(owner,display_names.get(owner,owner),manifest,part,mounts[owner],locations,
                                   None if matches is None else matches[owner],most_compliant)
    return result


def summarize(path, completion, force, drag_m=None):
    native_reason=completion.get('reason')
    result = dict(complete=False,samples=0,native_status=completion.get('status'),native_reason=native_reason,
                  reason=native_reason)
    end=completion.get('simulated_seconds')
    if isinstance(end,(int,float)) and math.isfinite(end):
        result['native_end_s']=end
        result['loading_started']=end>=START
    if not path.is_file():
        return result|dict(reason=result['reason'] or 'Missing panel-pull.csv')
    columns = ('time_s','force_n','target_displacement_m','target_relative_speed_m_s',
               'max_panel_beam_engineering_strain','broken_panel_beams','broken_mount_beams')
    try:
        with path.open(newline='',encoding='utf-8-sig') as stream:
            rows=list(csv.DictReader(stream))
            data = np.asarray([[float(row[k]) for k in columns] for row in rows],float)
            if rows and 'max_beam_strain_from_cad' in rows[0]:
                cad_strain=np.asarray([float(row['max_beam_strain_from_cad']) for row in rows])
                if not np.isfinite(cad_strain).all() or np.any(cad_strain<0):
                    raise ValueError('Invalid panel beam strain from CAD geometry')
                result['max_beam_strain_from_cad']=float(cad_strain.max())
            if drag_m is not None:
                travel=np.array([float(row['commanded_travel_m']) for row in rows])
                if not np.isfinite(travel).all():
                    raise ValueError('Invalid grip travel')
        if len(data)<2 or not np.isfinite(data).all() or np.any(np.diff(data[:,0])<=0) or np.any(data<0):
            raise ValueError('Nonfinite, negative, empty or out-of-order panel telemetry')
        if np.any(data[:,5:]!=np.floor(data[:,5:])):
            raise ValueError('Invalid broken beam counts')
    except (KeyError,ValueError,TypeError) as error:
        return result|dict(reason=native_reason or str(error),telemetry_error=str(error))
    t,load,disp,speed,strain,internal,mount = data.T
    result.update(samples=len(t),last_s=float(t[-1]),peak_force_n=float(max(load)),
                  peak_displacement_m=float(max(disp)),final_displacement_m=float(disp[-1]),
                  peak_relative_speed_m_s=float(max(speed)),max_panel_strain=float(max(strain)),
                  broken_panel_beams=int(max(internal)),broken_mount_beams=int(max(mount)))
    if drag_m is None:
        exercised=np.isclose(max(load),force) and load[-1]==0
    else:
        release=START+DRAG_DURATION
        held=(t>=START+DRAG_RAMP+.01)&(t<release-.01)
        released=t>=release+.01
        first_release=(t>=release+.01)&(t<=release+.2)
        exercised=(held.any() and released.any() and np.allclose(travel[held],drag_m)
                   and np.all(travel[released]==0) and np.all(load[released]==0)
                   and 0<max(load)<=force*(1+1e-8))
        result.update(commanded_peak_travel_m=float(max(abs(travel))),
                      peak_speed_first_200ms_after_release_m_s=float(max(speed[first_release])) if first_release.any() else None,
                      final_relative_speed_m_s=float(speed[-1]))
    if (t[0]>START+.1 or t[-1]<END-.1 or np.max(np.diff(t))>.1 or not exercised):
        result['reason'] = result['reason'] or 'Recording did not cover loading, hold and release'
    elif result['native_status']=='completed':
        duration = completion.get('simulated_seconds')
        result['complete'] = isinstance(duration,(int,float)) and math.isfinite(duration) and duration>=END-.05
        if not result['complete']:
            result['reason'] = 'Native recorder did not reach the end of the case'
    return result


def shape_response(path, rest):
    """Measure collision-surface distortion and handedness after rigid motion."""
    rest = np.asarray(rest, float)
    centered = rest - rest.mean(axis=0)
    if len(rest)<3 or np.linalg.matrix_rank(centered)<2:
        raise ValueError('Collision surface needs three noncollinear vertices')
    samples = np.loadtxt(path, delimiter=',', skiprows=1, ndmin=2)
    if (not samples.size or samples.shape[1]!=5 or len(samples)%len(rest) or
            not np.isfinite(samples).all()):
        raise ValueError('Incomplete or nonfinite collision-surface recording')
    frames = samples.reshape(-1,len(rest),5)
    times = frames[:,0,0]
    if (np.any(np.diff(times)<=0) or np.any(frames[:,:,0]!=times[:,None]) or
            np.any(frames[:,:,1]!=np.arange(len(rest)))):
        raise ValueError('Invalid collision-surface sample order')
    world = frames[:,:,2:]
    local = world - world.mean(axis=1,keepdims=True)
    def deviations_from(reference, handedness=1):
        u,_,vh = np.linalg.svd(reference.T @ local)
        u[:,:,-1] *= handedness*np.linalg.det(u @ vh)[:,None]
        return np.linalg.norm(local - reference @ (u @ vh),axis=2)

    deviations = deviations_from(centered)
    peak = np.unravel_index(np.argmax(deviations),deviations.shape)
    result = dict(samples=len(times),first_s=float(times[0]),last_s=float(times[-1]),
                peak_vertex_deviation_m=float(deviations[peak]),peak_s=float(times[peak[0]]),
                peak_vertex_index=int(peak[1]),final_vertex_deviation_m=float(deviations[-1].max()),
                peak_rms_m=float(np.sqrt(np.mean(deviations**2,axis=1)).max()))
    # A wide CAD tetrahedron witnesses the sign change independently of the
    # global fit. Flat sheets have no geometric handedness to observe.
    a=int(np.argmax(np.linalg.norm(centered,axis=1)))
    b=int(np.argmax(np.linalg.norm(rest-rest[a],axis=1)))
    baseline_axis=rest[b]-rest[a]
    c=int(np.argmax(np.linalg.norm(np.cross(baseline_axis,rest-rest[a]),axis=1)))
    normal=np.cross(baseline_axis,rest[c]-rest[a])
    depth=(rest-rest[a])@normal/np.linalg.norm(normal)
    d=int(np.argmax(abs(depth)))
    # Native single-precision coordinates are read back in metres.
    resolution=max(1e-6,np.linalg.norm(baseline_axis)*1e-6)
    if abs(depth[d])<=resolution:
        result['handedness']=dict(status='not_observable',cad_depth_m=float(abs(depth[d])))
    else:
        indices=[int(a),int(b),c,d]
        cad_volume=float(depth[d]*np.linalg.norm(normal)/6)
        tet=world[:,indices]
        volume=np.linalg.det(tet[:,1:]-tet[:,:1])/6
        reflected=deviations_from(centered,-1)
        def rms(errors):
            return np.sqrt(np.mean(errors**2,axis=1))
        # A single local bend can momentarily flatten or turn one face.
        # Reject a global mirror only when both independent observations agree.
        mirrored=(volume/cad_volume < -resolution/abs(depth[d])) & (rms(reflected)+resolution < rms(deviations))
        flipped=np.flatnonzero(mirrored)
        first=int(flipped[0]) if len(flipped) else None
        result['handedness']=dict(status='mirrored' if len(flipped) else 'preserved',
            witness_vertex_indices=indices,cad_signed_volume_m3=cad_volume,cad_depth_m=float(abs(depth[d])),
            minimum_volume_ratio=float((volume/cad_volume).min()),final_volume_ratio=float(volume[-1]/cad_volume),
            mirrored_samples=len(flipped),final_mirrored=bool(mirrored[-1]),
            last_sample_before_first_mirror_s=float(times[first-1]) if first is not None and first>0 else None,
            first_mirrored_sample_s=float(times[first]) if first is not None else None,
            final_proper_fit_rms_m=float(rms(deviations)[-1]),final_reflected_fit_rms_m=float(rms(reflected)[-1]),
            final_reflected_fit_max_m=float(reflected[-1].max()))
    baseline = int(np.argmin(abs(times-START)))
    if abs(times[baseline]-START)<.03 and times[-1]>START+.05:
        loaded = deviations_from(local[baseline])[baseline:]
        result.update(pull_shape_change_m=float(loaded.max()),recovered_shape_change_m=float(loaded[-1].max()))
    return result


def fastener_result(path, completion, mounts, samples):
    if not path.is_file():
        raise ValueError('Missing native panel fastener inventory')
    report = json.loads(path.read_bytes())
    if (not completion.get('job_id') or not completion.get('session_id') or report.get('status')!=completion.get('status') or
            any(report.get(key)!=completion[key] for key in ('job_id','session_id')) or
            report.get('samples')!=samples):
        raise ValueError('Fastener recording identity or sample count differs')
    expected = {mount['id']:mount for mount in mounts}
    rows = report['fasteners']
    if not expected or len(expected)!=len(mounts) or len(rows)!=len(expected) or {r['id'] for r in rows}!=set(expected):
        raise ValueError('Fastener recording inventory differs from the build')
    for row in rows:
        if type(row.get('broken')) is not int or type(row.get('total')) is not int or not 0<=row['broken']<=row['total']:
            raise ValueError('Invalid final broken fastener count')
        if not mount_observation_matches(expected[row['id']],row,row['broken']):
            raise ValueError('Unverified native fastener inventory: '+row['id'])
    return rows


def trace_topology(manifest, part, owner, mounts):
    members = sorted(manifest['mass_allocations'][owner])
    inside = set(members)
    bolt_edges = {frozenset(e) for mount in mounts for e in mount['edges']}
    all_connections = [e for mount in mounts for e in mount_connections(mount)]
    parents = sorted({n for edge in all_connections for n in edge if n not in inside})
    selected = members+parents
    beams = [dict(nodes=row[:2],spring=o['beamSpring'],damping=o['beamDamp'],
                  fastener=frozenset(row[:2]) in bolt_edges)
             for row,o in expand(part['beams'])
             if all(n in inside for n in row[:2]) or frozenset(row[:2]) in bolt_edges]
    hinges = [dict(nodes=row[:4],spring=o['spring'],damping=o['damp']) for row,o in expand(part.get('torsionbars',[[]]))
              if all(n in inside for n in row[:4])]
    surface = {n for row,_ in expand(part['triangles']) if all(k in inside for k in row[:3]) for n in row[:3]}
    bolt_nodes = {n for edge in all_connections for n in edge if n in inside}
    nodes = [dict(name=n,mass_kg=manifest['nodes'][n]['mass_kg'],rest_xyz_m=manifest['nodes'][n]['position'],
                  surface=n in surface,bolt=n in bolt_nodes,parent=n not in inside) for n in selected]
    result=dict(component=owner,nodes=nodes,beams=beams,hinges=hinges,
                coordinates='Compiled rest geometry and native world-space positions/velocities in SI units')
    points=[{'id':m['id'],'nodes':m['coupler_nodes'],'tag':m['coupler_tag']} for m in mounts if m.get('representation')=='point_coupler']
    if points:result['couplers']=points
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--output',type=Path,required=True,help='New directory for this campaign')
    parser.add_argument('--component',action='append',default=[],help='Component ID or unique display name; repeat to select several')
    selection=parser.add_mutually_exclusive_group()
    selection.add_argument('--match',type=Path,help='sites.json from the comparison build')
    selection.add_argument('--most-compliant',action='store_true',
                           help='Pull the collision vertex with the largest predicted deflection under a normal load with the bolts clamped')
    parser.add_argument('--additional-sites',type=Path,action='append',default=[],metavar='FILE',
                        help='Repeat the listed panels at additional matched locations in the same game session')
    parser.add_argument('--force',type=float,help='Point load in newtons (default 10). A moving grip stops and fails if its measured net load exceeds this limit (default 1000).')
    parser.add_argument('--drag-m',type=float,help='Signed chassis-relative grip travel in metres. Move over 2.25 s, hold 0.25 s, then release.')
    parser.add_argument('--sites-only',action='store_true')
    parser.add_argument('--game',type=Path,help='BeamNG.drive installation; defaults to the harness configuration')
    parser.add_argument('--profile',type=Path,help='Dedicated harness profile; defaults to a fresh profile under --output')
    parser.add_argument('--trace-window',nargs=2,type=float,metavar=('START_S','END_S'),
                        help='Record every physics step of the selected panels during this simulated time interval')
    args = parser.parse_args()
    if args.drag_m is not None and (not math.isfinite(args.drag_m) or args.drag_m==0):
        parser.error('Grip travel must be finite and nonzero')
    if args.force is None:
        args.force=10. if args.drag_m is None else 1000.
    if not math.isfinite(args.force) or args.force<0:
        parser.error('Force must be finite and nonnegative')
    if args.drag_m is not None and args.force==0:
        parser.error('Moving-grip force cap must be positive')
    if args.trace_window and not 0<=args.trace_window[0]<args.trace_window[1]<=END:
        parser.error(f'Trace window must be inside the recorded 0..{END:g} s')
    manifest,source = probe.intake(args.manifest)
    part = json.loads((source/manifest['main_jbeam']).read_bytes())[manifest['main_part']]
    snapshot = args.manifest.parent/'project.snapshot.json'
    components = json.loads(snapshot.read_bytes())['Components'] if snapshot.exists() else []
    names = {c['Id']:c['Name'] for c in components}
    matches = None if args.match is None else {r['id']:r for r in json.loads(args.match.read_bytes()).values()}
    sites = select_sites(manifest,part,names,args.component,matches,args.most_compliant)
    additional=[]
    for path in args.additional_sites:
        raw=path.read_bytes()
        requests={r['id']:r for r in json.loads(raw).values()}
        if not requests or not requests.keys()<=sites.keys():
            parser.error('Additional sites must identify panels selected for this campaign')
        selected=select_sites(manifest,part,names,list(requests),requests)
        additional.append((hashlib.sha256(raw).hexdigest(),selected))
    all_independent = {m['child'] for m in manifest['mounts'] if m.get('group')}
    unavailable = {owner:names.get(owner,owner) for owner,role in manifest['component_roles'].items()
                   if role=='panel' and owner not in all_independent}
    output = args.output.resolve()
    profile = (args.profile or output/'profile').resolve()
    if output.is_relative_to(args.manifest.resolve().parent) or profile.is_relative_to(args.manifest.resolve().parent):
        parser.error('Choose output and profile paths outside the source vehicle')
    if not args.sites_only:
        project = probe.HarnessProject.load()
        project.source,project.userpath,project.runs = source,profile,output
        if args.game:project.game=args.game.resolve()
        if not project.executable.is_file():
            parser.error('BeamNG.drive executable not found; supply --game')
        if output.is_relative_to(profile) or (profile.exists() and (not profile.is_dir() or any(profile.iterdir()))):
            parser.error('Choose an empty dedicated profile outside the recording directories')
    output.mkdir(parents=True,exist_ok=False)
    probe.write_json(output/'sites.json',sites)
    for index,(_,selected) in enumerate(additional,1):
        probe.write_json(output/f'additional-sites-{index}.json',selected)
    for site in sites.values():
        print(site['id'],site['name'],site['node'],site.get('mm_per_n','unavailable'),'mm/N',flush=True)
    if unavailable:
        print('Panels without independent fasteners:',', '.join(unavailable.values()),flush=True)
    if args.sites_only:
        return 0
    inputs = [args.manifest,*[f for f in source.rglob('*') if f.is_file() and f.suffix in ('.jbeam','.pc','.lua')]]
    hashes = {str(f):hashlib.sha256(f.read_bytes()).hexdigest() for f in inputs}
    recorder = Path(__file__).with_name('panel-pull-recorder.lua').read_text(encoding='utf-8')
    outcomes = dict(purpose='Native point-load diagnostic; no physical qualification',force_n=args.force,
                    site_policy='most_compliant' if args.most_compliant else 'matched' if args.match else 'furthest_from_bolts',
                    panels_without_independent_fasteners=unavailable,
                    manifest_sha256=hashes[str(args.manifest)],start_s=START,ramp_s=RAMP,
                    force_duration_s=PULL_DURATION,end_s=END,panels={})
    if args.drag_m is not None:
        outcomes.pop('force_n')
        outcomes.update(purpose='Chassis-relative drag with three native solver springs in the private fixture',
                        force_limit_n=args.force,drag_m=args.drag_m,grip_spring_n_m=4000.,
                        helper_distance_m=max(4.,8.*abs(args.drag_m)),ramp_s=DRAG_RAMP,force_duration_s=DRAG_DURATION)
    if args.match:
        outcomes['match_sites_sha256']=hashlib.sha256(args.match.read_bytes()).hexdigest()
    cases=[(owner,site,None) for owner,site in sites.items()]
    if additional:
        outcomes['additional_pulls']=[]
        cases.extend((owner,site,reference) for reference,selected in additional for owner,site in selected.items())
    with probe.base.probe.ProbeSession(project,'vehicle',cancel=threading.Event()) as session:
        for number,(owner,site,reference) in enumerate(cases,1):
            run = output/f'panel-{number:02d}'
            run.mkdir()
            options = SimpleNamespace(output=run,candidate='baseline',scenario='panel_pull',duration=END,
                                      axis=site['axis'],force=args.force,speed=0)
            mounts = [m for m in manifest['mounts'] if m['child']==owner and m.get('group')]
            surface = sorted({n for face,_ in expand(part['triangles'])
                              if all(n in manifest['mass_allocations'][owner] for n in face[:3]) for n in face[:3]})
            excitation = dict(kind='panel_pull',node=site['node'],frame=part['refNodes'][1][:3],
                              face=site['face'],sign=site['sign'],members=list(manifest['mass_allocations'][owner]),
                              surface=surface,
                              fasteners=mounts,
                              steering=0.,start_s=START,force_n=args.force,duration_s=PULL_DURATION,ramp_s=RAMP)
            fixture = {}
            if args.drag_m is not None:
                excitation.update(drag_m=args.drag_m,grip_spring_n_m=outcomes['grip_spring_n_m'],
                                  native_anchors=GRIP_ANCHORS,helper_distance_m=outcomes['helper_distance_m'],
                                  duration_s=DRAG_DURATION,ramp_s=DRAG_RAMP)
                fixture = dict(prepare_main=partial(stage_grip,node=site['node'],distance=excitation['helper_distance_m']),
                               fixed_nodes=GRIP_ANCHORS)
            if args.trace_window:
                topology=trace_topology(manifest,part,owner,mounts)
                probe.write_json(run/'panel-trace-topology.json',topology)
                excitation['trace']=dict(window=args.trace_window,nodes=[n['name'] for n in topology['nodes']])
            native = dict(qualification_status='not_qualified',component_id=owner,display_name=site['name'])
            try:
                probe.run_case(session,options,copy.deepcopy(manifest),source,hashes,inputs,native,site['node'],
                               recorder_hook=recorder,excitation=excitation,**fixture)
            except Exception as error:
                native['error']=str(error)
                session.close_process()
            completion=native.get('completion',{})
            if not completion and (run/'completion.json').is_file():
                saved=json.loads((run/'completion.json').read_bytes())
                expected=json.loads((run/'job.json').read_bytes())
                if saved.get('job_id')==expected.get('id') and saved.get('session_id')==session.id:
                    completion=saved
            row = summarize(run/'panel-pull.csv',completion,args.force,args.drag_m)
            if args.drag_m is not None:
                try:
                    row['native_grip']=grip_result(run,completion,args.force)
                    row['peak_force_n']=row['native_grip']['peak_net_load_n']
                    if not row['native_grip']['verified']:
                        row.update(complete=False,reason=row.get('reason') or 'Native grip load or release failed verification')
                except (KeyError,ValueError,TypeError,OSError) as error:
                    row.update(complete=False,reason=row.get('reason') or str(error),grip_error=str(error))
            row.update(name=site['name'],case=run.name,node=site['node'],sources_unchanged=native.get('sources_unchanged',False),
                       match_distance_m=site['match_distance_m'],match_normal_angle_deg=site['match_normal_angle_deg'])
            try:
                shape=shape_response(run/'panel-shape.csv',[manifest['nodes'][n]['position'] for n in surface])
                shape['peak_vertex']=surface[shape.pop('peak_vertex_index')]
                if 'witness_vertex_indices' in shape['handedness']:
                    shape['handedness']['witness_vertices']=[surface[i] for i in shape['handedness'].pop('witness_vertex_indices')]
                row['collision_shape']=shape
                if shape['handedness']['status']=='mirrored':
                    row['shape_failure']='Formed panel reversed its CAD handedness during the pull'
                if row['complete'] and (shape['first_s']>.1 or shape['last_s']<END-.1):
                    raise ValueError('Collision-surface recording missed spawn or recovery')
            except (OSError,ValueError,np.linalg.LinAlgError) as error:
                row.update(complete=False,shape_error=str(error),reason=row.get('reason') or str(error))
            try:
                row['fasteners']=fastener_result(run/'panel-fasteners.json',completion,
                                                mounts,row.get('samples'))
            except (KeyError,ValueError,TypeError) as error:
                row.update(complete=False,reason=row.get('reason') or str(error))
            if native.get('error') or not row['sources_unchanged']:
                error=native.get('error') or 'Source vehicle changed during this run'
                row.update(complete=False,diagnostic_error=error,reason=row.get('native_reason') or error)
            if reference is None:
                outcomes['panels'][owner]=row
            else:
                outcomes['additional_pulls'].append(dict(row,component_id=owner,match_sites_sha256=reference))
            probe.write_json(output/'outcomes.json',outcomes)
            print(site['name'],row,flush=True)
    return int(not all(row['complete'] and not row.get('shape_failure')
                       for row in [*outcomes['panels'].values(),*outcomes.get('additional_pulls',[])]))


if __name__=='__main__':
    raise SystemExit(main())
