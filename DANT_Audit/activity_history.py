"""Local, read-only autocorrelograms for the original DANT tracks of A and B."""
from functools import lru_cache
import numpy as np

from measurements import spikes, acg
from s01_unit_features import ACG_MAX, ACG_SIG, ACG_NSPK

SHORT_MS = 30


def short_rate(st):
    """Positive-lag pairs per spike per second, in 1 ms bins. Exclude self pairs."""
    hist = np.zeros(SHORT_MS, dtype=np.int64)
    for lag in range(1, min(len(st), 5000)):
        dt = st[lag:] - st[:-lag]
        dt = dt[dt < SHORT_MS]
        if not len(dt):
            break
        hist += np.bincount(dt.astype(int), minlength=SHORT_MS)
    return hist * (1000.0 / max(1, len(st)))


@lru_cache(maxsize=384)
def recording(rat, index):
    times = spikes(rat, index)
    if len(times) < 2:
        return dict(error="Too few spikes")
    intervals = np.diff(times)
    if not np.isfinite(times).all() or np.any(intervals < 0):
        raise ValueError("Invalid spike times")
    used = times[:ACG_NSPK]
    # Keep the actual screening definition and a separate unsmoothed zoom.
    smooth = acg(used)
    if len(smooth) != ACG_MAX or not np.isfinite(smooth).all():
        raise ValueError("Invalid autocorrelogram")
    return dict(used=len(used), short_isi=int((intervals < 2).sum()), intervals=len(intervals),
                smooth=smooth.tolist(), short_hz=short_rate(used).tolist())


def acg_history(rat, req):
    """Only allow named recordings from this subject, never arbitrary input paths."""
    selected = [req.get("a")]
    if req.get("b") is not None:
        selected.append(req["b"])
    if any(not isinstance(u, str) or u not in rat.byname for u in selected):
        raise ValueError("Select valid recordings for this rat.")
    tracks = {rat.units[rat.byname[u]]["track"] for u in selected}
    ids = sorted((i for t in tracks for i in rat.members[t]),
                 key=lambda i: (rat.units[i]["date"], i))
    rows = []
    for i in ids:
        try:
            data = recording(rat, i)
        except (KeyError, OSError, IndexError, TypeError, ValueError, OverflowError):
            data = dict(error="Spike data unavailable")
        rows.append(dict(unit=rat.names[i], **data))
    return dict(rows=rows, bin_ms=1, max_ms=ACG_MAX, short_ms=SHORT_MS,
                sigma_ms=ACG_SIG, spike_limit=ACG_NSPK)
