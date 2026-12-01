"""Condense fixed-rate interior coordinates for original-only static calibration."""
import numpy as np
from scipy.linalg import eigh
from scipy.sparse import coo_matrix
from scipy.sparse.csgraph import connected_components


def condense_unloaded(K, names, retain, relative_floor=1.e-10, return_lift=False, load_cases=None):
    """Form a Schur complement and reject appreciably coupled discarded modes.

    Supports and observed displacements must remain in the retained coordinates.
    Interior rates must remain fixed while using this operator.
    The optional lift recovers the elastic displacement of the passive nodes.
    For independent supported load cases the effective load is lift.T @ F.
    The passive interior contributes an additional constant load-work matrix.
    """
    if load_cases is not None and (not return_lift or load_cases.ndim != 2 or load_cases.shape[0] != K.shape[0]
                                   or not load_cases.shape[1] or not np.all(np.isfinite(load_cases))):
        raise ValueError('Loaded condensation requires matching force columns and the lift')
    retained = np.flatnonzero(np.repeat(retain, 3))
    passive = np.flatnonzero(np.repeat(~retain, 3))
    interior = K[passive][:, passive].tocsr()
    interior.eliminate_zeros()
    n, label = connected_components(interior, directed=False)
    coupling = K[passive][:, retained].tocsr()
    row = []
    column = []
    entries = []
    lift_rows = retained.tolist() if return_lift else []
    lift_columns = list(range(len(retained))) if return_lift else []
    lift_entries = [1.] * len(retained) if return_lift else []
    discarded = 0
    condition = 0.
    omitted = 0.
    omitted_load = 0.
    load_work = None if load_cases is None else np.zeros((load_cases.shape[1], load_cases.shape[1]))
    scale = float(np.max(abs(K.diagonal())))
    for group in range(n):
        ids = np.flatnonzero(label == group)
        block = interior[ids][:, ids].toarray()
        cross = coupling[ids]
        connected = np.unique(cross.indices)
        if not len(connected) and load_cases is None:
            continue
        root = np.sqrt(np.maximum(abs(block.diagonal()), scale * 1.e-18))
        scaled = block / root[:, None] / root[None, :]
        value, vectors = eigh(.5 * (scaled + scaled.T))
        if value[0] < -relative_floor * value[-1]:
            raise ValueError('A passive interior block has negative elastic stiffness')
        keep = value > relative_floor * value[-1]
        weighted = vectors.T @ (cross[:, connected].toarray() / root[:, None])
        if load_cases is not None:
            applied = vectors.T @ (load_cases[passive[ids]] / root[:, None])
            lost = np.linalg.norm(applied[~keep], axis=0) / np.maximum(np.linalg.norm(applied, axis=0), 1.e-30)
            omitted_load = max(omitted_load, float(lost.max()))
            if omitted_load > 1.e-8:
                raise ValueError('An independent force drives a discarded passive mode')
            supported = applied[keep] / np.sqrt(value[keep, None])
            load_work += supported.T @ supported
        discarded += int(np.count_nonzero(~keep))
        if not np.all(keep):
            # The near-null directions must be unobservable at the retained
            # coordinates. Also check their scale relative to the body tangent.
            excluded = weighted[~keep]
            ratio = np.linalg.norm(excluded) / max(np.linalg.norm(weighted), 1.e-30)
            omitted = max(omitted, float(ratio))
            if ratio > 1.e-8:
                raise ValueError('A near-null passive mode transfers appreciable load to the frame')
        if keep.any():
            modes = weighted[keep] / np.sqrt(value[keep, None])
            correction = modes.T @ modes
            row.extend(np.repeat(connected, len(connected)))
            column.extend(np.tile(connected, len(connected)))
            entries.extend(correction.ravel())
            if return_lift:
                solution = -(vectors[:, keep] @ (weighted[keep] / value[keep, None])) / root[:, None]
                lift_rows.extend(np.repeat(passive[ids], len(connected)))
                lift_columns.extend(np.tile(connected, len(ids)))
                lift_entries.extend(solution.ravel())
            condition = max(condition, float(value[-1] / value[keep][0]))
    correction = coo_matrix((entries, (row, column)), shape=(len(retained), len(retained))).tocsc()
    reduced = (K[retained][:, retained] - correction).tocsc()
    diagnostics = dict(passive_nodes=len(passive) // 3, retained_nodes=len(retained) // 3,
                       passive_components=n, discarded_near_null_modes=discarded,
                       maximum_relative_omitted_coupling=omitted, retained_block_condition=condition,
                       active_names=[name for name, keep in zip(names, retain) if keep])
    if return_lift:
        lift = coo_matrix((lift_entries, (lift_rows, lift_columns)),
                          shape=(K.shape[0], len(retained))).tocsc()
        if load_cases is not None:
            diagnostics.update(maximum_relative_omitted_load=omitted_load, passive_load_work_offset=load_work.tolist())
        return reduced, diagnostics, lift
    return reduced, diagnostics
