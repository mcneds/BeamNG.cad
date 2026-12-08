"""Place a frame-relative onboard view at the selected seat's exported CAD bounds."""
import math

import numpy as np


def bounds_center(meshes):
    bodies = [np.asarray(triangles).reshape(-1, 3) for _, triangles in meshes if len(triangles)]
    if not bodies:
        raise ValueError('Seat camera component has no exported geometry')
    lower = np.min([body.min(axis=0) for body in bodies], axis=0)
    upper = np.max([body.max(axis=0) for body in bodies], axis=0)
    if not np.isfinite([lower, upper]).all():
        raise ValueError('Seat camera component has invalid bounds')
    return (lower + upper) / 2


def attach(part, nodes, center, height):
    if isinstance(height, bool) or not isinstance(height, (int, float)) or not math.isfinite(height) or not 0 <= height <= 3:
        raise ValueError('Seat camera height must be between 0 and 3 metres')
    header, refs = part['refNodes'][:2]
    names = [refs[header.index(key)] for key in ('ref:', 'back:', 'up:')]
    origin, back, up = [np.asarray(nodes[name]['position']) for name in names]

    def unit(vector):
        length = np.linalg.norm(vector)
        if not math.isfinite(length) or length < 1e-8:
            raise ValueError('Seat camera requires distinct, non-collinear frame reference nodes')
        return vector / length

    # BeamNG onboard offsets use forward, the negative forward/up cross product,
    # and the orthogonalized up direction when idBack and idUp are supplied.
    forward = unit(origin - back)
    lateral = unit(np.cross(up - origin, forward))
    vertical = np.cross(forward, lateral)
    variable = '$cadSeatHeight'
    offset = {}
    for key, axis in zip('xyz', (forward, lateral, vertical)):
        base = float(axis @ (center - origin))
        offset[key] = base if axis[2] == 0 else f'$={base:.15g} + {variable} * {axis[2]:.15g}'

    def append_row(section, header, values):
        table = part.setdefault(section, [header])
        cells = [values.pop(key, [] if key.endswith(':') else '') for key in table[0]]
        table.append(cells + ([values] if values else []))

    append_row('variables', ['name', 'type', 'unit', 'category', 'default', 'min', 'max', 'title', 'description'],
               dict(name=variable, type='range', unit='m', category='Camera', default=height, min=0, max=3,
                    stepDis=0.001, title='Seat camera height', description='Eye height above the seat group center'))
    append_row('camerasInternal', ['type', 'idCam:', 'idRef:', 'idBack:', 'idUp:'],
               {'type': 'Seat', 'idCam:': names[0], 'idRef:': names[0], 'idBack:': names[1], 'idUp:': names[2],
                'offset': offset, 'isInside': True, 'fov': 75})
