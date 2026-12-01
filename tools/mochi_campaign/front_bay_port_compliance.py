"""Use independent attachment excitations with the original support layout."""
import numpy as np
from scipy.linalg import eigh

from frame_port_compare import cad_port_maps
from front_bay_section_transfer import cad_fixture


def original_attachment_loads(frame, setup, names, free):
    """Return the CAD-whitened force basis for lower pivots and rack ports."""
    ports = list(dict.fromkeys(n for test in setup['test_cases']
                              if test['id'] == 'rack_lateral' or '_lower_' in test['id']
                              for n in test['sites']))
    directions = [(node, axis) for node in ports for axis in np.eye(3)]
    stages = [{'forces': {n: axis}} for n, axis in directions]
    columns = np.zeros((3 * len(names), len(directions)))
    for i, (n, axis) in enumerate(directions):
        j = 3 * names.index(n)
        columns[j:j + 3, i] = axis
    if not np.all(np.linalg.norm(columns[free], axis=0) > 0.):
        raise ValueError('An independent original attachment load acts on a support')
    geometry = {n: setup['rest'][n] for n in ports}
    maps = cad_port_maps(frame, geometry, span_mapping=True)
    applied = np.column_stack([maps[n].T @ axis for n, axis in directions])
    displacement, _ = cad_fixture(frame, setup, stages)
    work = applied.T @ displacement
    scale, vector = eigh(.5 * (work + work.T))
    if scale[-1] <= 0. or scale[0] < -1.e-8 * scale[-1]:
        raise ValueError('Independent CAD attachment loads have invalid elastic work')
    keep = scale > 1.e-5 * scale[-1]
    transform = vector[:, keep] / np.sqrt(scale[keep])
    basis = columns[free] @ transform
    if np.max(abs(transform.T @ work @ transform - np.eye(basis.shape[1]))) > 1.e-6:
        raise ValueError('Original attachment work failed the CAD reciprocity check')
    return basis, dict(ports=ports, modes=int(keep.sum()), cad_work_eigenvalues=scale.tolist())


def attachment_work(factor, basis, links):
    """Return the log-compliance error and its derivative per native spring."""
    displacement = factor.solve(basis)
    compliance = basis.T @ displacement
    value, direction = eigh(.5 * (compliance + compliance.T))
    if np.any(value <= 0.):
        raise ValueError('An original attachment mode is mechanically indefinite')
    ratio = np.log(value)
    strain = links.T @ (displacement @ direction)
    slope = -np.mean(strain**2 * (ratio / value)[None, :], axis=1)
    return float(.5 * np.mean(ratio**2)), slope, value
