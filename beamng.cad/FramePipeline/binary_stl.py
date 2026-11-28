"""Bulk binary STL decoding for vehicle worker geometry."""
from os import fstat
from pathlib import Path
import struct

import numpy as np


def read_stl_array(path, mapping='XYZ'):
    """Read common STL orientations into a writable array for NumPy callers."""
    if mapping not in ('XYZ', 'X-ZY'):
        from prepare_frame import read_stl
        return np.asarray(read_stl(path, mapping), dtype=float)

    with Path(path).open('rb') as stream:
        header = stream.read(84)
        if len(header) != 84:
            raise ValueError('Truncated STL: ' + str(path))
        count, = struct.unpack_from('<I', header, 80)
        size = count * 50
        if not count or fstat(stream.fileno()).st_size != 84 + size:
            raise ValueError('Invalid or empty binary STL')
        data = stream.read(size + 1)
    if len(data) != size:
        raise ValueError('Invalid or empty binary STL')

    # Each facet stores a normal, three float32 vertices and a two-byte attribute.
    vertices = np.ndarray((count, 3, 3), dtype='<f4', buffer=data, offset=12, strides=(50, 12, 4))
    triangles = vertices.astype(float)
    if not np.isfinite(triangles).all():
        raise ValueError('Non-finite mesh coordinate')
    if mapping == 'X-ZY':
        y = triangles[..., 1].copy()
        triangles[..., 1] = -triangles[..., 2]
        triangles[..., 2] = y
    return triangles
