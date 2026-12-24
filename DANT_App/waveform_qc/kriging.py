"""Within-unit spatial interpolation in micrometres, on the native probe grid."""

import numpy as np

# Match Spikes.krigWaveform(..., 0, 'TargetSites', xy) at the selected sites.
PARAMETERS = dict(sigma_x_um=20.0, sigma_y_um=30.0, ridge=0.01)
RULE = dict(
    min_units=8,
    max_twin_error=0.01,
    min_separation_pitches=3,
    neighbor_r=0.90,
    min_balance=0.35,
    min_relative_amplitude=0.20,
    max_fraction=0.20,
    review_fraction=0.40,
    max_x_um=45.0,
    max_y_pitches=3,
    min_donors=3,
)


def krig_waveform(waves, sites, target, sigma_x_um=20.0, sigma_y_um=30.0, ridge=0.01):
    """Return the prediction and spatial weights. Inputs are measured donors only.

    The same weights apply at all time samples. No motion shift, intercept,
    baseline subtraction, or post-hoc gain adjustment is applied.
    """
    xy = np.asarray(sites, float)
    q = np.asarray(target, float).reshape(1, 2)
    w = np.asarray(waves, float)
    if (
        w.ndim != 2
        or xy.shape != (len(w), 2)
        or not len(w)
        or not np.isfinite(w).all()
        or not np.isfinite(xy).all()
        or not np.isfinite(q).all()
        or (xy == q).all(axis=1).any()
        or min(sigma_x_um, sigma_y_um) <= 0
        or ridge < 0
    ):
        raise ValueError("Supply finite donor traces and distinct target coordinates")

    def kernel(a, b):
        dx, dy = np.abs(a[:, None, :] - b[None, :, :]).transpose(2, 0, 1)
        return np.exp(-dx / sigma_x_um - dy / sigma_y_um)

    system = kernel(xy, xy) + ridge * np.eye(len(xy))
    weights = np.linalg.solve(system, kernel(q, xy)[0])
    return weights @ w, weights


def local_support(xyz, target, pitch, reliable):
    """Limit donors to acquired, unflagged sites of this shank. Remove the target."""
    x, y, shank = xyz[target]
    selected = (xyz[:, 2] == shank) & (np.abs(xyz[:, 0] - x) <= RULE["max_x_um"])
    selected &= np.abs(xyz[:, 1] - y) <= RULE["max_y_pitches"] * pitch
    selected[target] = False
    return np.array([k for k in np.flatnonzero(selected) if k in reliable], int)


def estimate(w, xyz, triple, nearby, magnitude, peak):
    """Interpolate *inside* measured signal. The target trace is never consulted.

    triple comes from geometry() and names the contacts one native pitch below
    and above the target, in its own column. No fallback for an absent flank.
    """
    lo, i, hi = triple
    if not np.isfinite(peak) or peak <= 0 or lo not in nearby or hi not in nearby:
        return None
    if (
        not np.all(xyz[[lo, hi], 0] == xyz[i, 0])
        or not np.all(xyz[[lo, hi], 2] == xyz[i, 2])
        or not xyz[lo, 1] < xyz[i, 1] < xyz[hi, 1]
    ):
        return None
    a, b = magnitude[[lo, hi]]
    floor = peak * RULE["min_relative_amplitude"]
    if not np.isfinite([a, b]).all() or min(a, b) < max(
        floor, RULE["min_balance"] * max(a, b)
    ):
        return None
    ids = nearby[
        np.isfinite(magnitude[nearby])
        & (magnitude[nearby] >= floor)
        & (xyz[nearby, 2] == xyz[i, 2])
        & (nearby != i)
    ]
    if len(ids) < RULE["min_donors"]:
        return None
    ids = np.sort(ids)
    centered = w[ids].astype(float)
    centered -= centered.mean(axis=1, keepdims=True)
    centered /= np.linalg.norm(centered, axis=1, keepdims=True)
    left, right = np.searchsorted(ids, [lo, hi])
    corr = centered @ centered[[left, right]].T
    flank_r = float(np.clip(corr[left, 1], -1, 1))
    if flank_r < RULE["neighbor_r"]:
        return None
    # Additional donors must resemble at least one of the two strong flanks.
    donors = ids[corr.max(axis=1) >= RULE["neighbor_r"]]
    if len(donors) < RULE["min_donors"]:
        return None
    pred, weights = krig_waveform(w[donors], xyz[donors, :2], xyz[i, :2], **PARAMETERS)
    if not np.isfinite(pred).all() or np.ptp(pred) <= 0:
        return None
    return pred, donors, weights, flank_r
