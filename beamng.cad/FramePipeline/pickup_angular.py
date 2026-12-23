"""Compile a reviewed bilateral angular mode on declared CAD suspension mount patches."""
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import tempfile
import zipfile

import numpy as np
from frame_harness.build import node_table


def validate(mode):
    if not isinstance(mode, dict):
        raise ValueError('Expected a reviewed pickup angular mode')
    patches = mode.get('patches')
    if (not isinstance(patches, list) or len(patches) != 2 or
            any(not isinstance(name, str) or not name for name in patches) or patches[0] == patches[1]):
        raise ValueError('A bilateral mode needs two distinct CAD mount roles')
    offsets = np.asarray(mode.get('support_offsets'), dtype=float)
    if offsets.shape != (3, 3) or not np.isfinite(offsets).all():
        raise ValueError('A pickup mode needs three finite support offsets in mount-spacing units')
    limits = [mode.get(key) for key in ('spring_Nm_rad', 'yield_Nm', 'strength_Nm')]
    if (any(type(v) not in (int, float) or not math.isfinite(v) or not 0 < v < 1e30 for v in limits)
            or limits[1] >= limits[2]):
        raise ValueError('Invalid angular stiffness or yield and ultimate torques')
    return offsets


def patch_basis(pivot, mate):
    transverse = mate - pivot
    scale = np.linalg.norm(transverse)
    if scale < 1e-8:
        raise ValueError('Coincident suspension mounts')
    transverse = transverse / scale
    # Keep longitudinal and vertical signs consistent on opposite sides.
    longitudinal = np.cross([0., 0., 1.], transverse)
    if abs(longitudinal[1]) < 1e-6:
        raise ValueError('Expected transverse suspension mount pair in vehicle coordinates')
    longitudinal /= np.linalg.norm(longitudinal)
    vertical = np.cross(transverse, longitudinal)
    if longitudinal[1] < 0:
        longitudinal = -longitudinal
    return np.array([transverse, longitudinal, vertical]), scale


def apply(part, mode):
    offsets = validate(mode)
    patches = part.get('cadMountPatches', {})
    nodes = node_table(part)
    def position(name):
        return np.asarray(nodes[name]['position'], dtype=float)
    if any(name not in patches or len(patches[name].get('parents', [])) != 1 for name in mode['patches']):
        raise ValueError('Reviewed suspension mount pair no longer exists')
    pair = [patches[name] for name in mode['patches']]
    bars = part.get('torsionbars', [['id1:', 'id2:', 'id3:', 'id4:']])
    inherited = {}
    existing = set()
    for row in bars[1:]:
        if isinstance(row, dict):
            inherited.update(row)
        else:
            ids = tuple(row[:4])
            existing.update((ids, ids[::-1]))
    if set(inherited) - {'spring', 'damp', 'deform', 'strength'}:
        raise ValueError('Unreviewed inherited torsion-bar properties on this graph')
    edges = {frozenset(row[:2]) for row in part['beams'][1:] if isinstance(row, list)}
    result = []
    for patch, mate in (pair, pair[::-1]):
        pivot, = patch['parents']
        origin = position(pivot)
        axes, scale = patch_basis(origin, position(mate['parents'][0]))
        supports = list(dict.fromkeys(patch['frame_supports']))
        local = np.array([(position(n)-origin) @ axes.T / scale for n in supports]).reshape(-1, 3)
        found = []
        for offset in offsets:
            match = np.flatnonzero(np.linalg.norm(local-offset, axis=1) <= 1e-5)
            if len(match) != 1:
                raise ValueError('Pickup support geometry changed or is ambiguous; review this calibration')
            found.append(supports[int(match[0])])
        ids = (found[0], pivot, found[1], found[2])
        if len(set(ids)) != 4 or ids in existing or any(frozenset(ab) not in edges for ab in zip(ids, ids[1:])):
            raise ValueError('Reviewed angular path requires three existing beam edges and a unique four-node mode')
        existing.update((ids, ids[::-1]))
        result.append([*ids, dict(spring=mode['spring_Nm_rad'], damp=0., deform=mode['yield_Nm'], strength=mode['strength_Nm'])])
    part.setdefault('torsionbars', bars).extend(result)
    return result


def build_revision(archive, calibration, output):
    """Reproduce a tested calibration on its original completed mod without rebuilding historical CAD."""
    record = json.loads(calibration.read_bytes())
    if (record.get('format') != 'beamng-cad-pickup-revision' or record.get('version') != 1
            or not re.fullmatch(r'[a-z][a-z0-9_]*', record.get('model', ''))):
        raise ValueError('Choose a supported pickup revision record')
    model = record['model']
    main = f'vehicles/{model}/{model}.jbeam'
    if output.exists():
        raise FileExistsError('Choose a fresh pickup revision output directory')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as temp:
        stage = Path(temp)/'revision'
        stage.mkdir()
        destination = stage/(model+'.zip')
        with archive.open('rb') as stream:
            digest = sha256()
            for block in iter(lambda: stream.read(1024*1024), b''):
                digest.update(block)
            if digest.hexdigest() != record['archive_sha256']:
                raise ValueError('This calibration was reviewed against a different vehicle archive')
            stream.seek(0)
            with zipfile.ZipFile(stream) as src, zipfile.ZipFile(destination, 'x', zipfile.ZIP_DEFLATED, compresslevel=2) as dst:
                if len(src.namelist()) != len(set(src.namelist())) or main not in src.namelist():
                    raise ValueError('Missing or ambiguous source archive entries')
                parts = json.loads(src.read(main))
                rows = apply(parts[model], record['pickup_angular_mode'])
                for entry in src.infolist():
                    data = json.dumps(parts, separators=(',', ':'), allow_nan=False).encode() if entry.filename == main else src.read(entry)
                    dst.writestr(entry.filename, data)
        receipt = dict(model=model, archive_sha256=digest.hexdigest(), added_torsionbars=rows,
                       calibrated_archive_sha256=sha256(destination.read_bytes()).hexdigest())
        (stage/'pickup-revision.json').write_text(json.dumps(receipt, indent=2), encoding='utf-8')
        (stage/'calibration.json').write_text(json.dumps(record, indent=2), encoding='utf-8')
        stage.rename(output)
    return output/destination.name
