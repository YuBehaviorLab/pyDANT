"""Read-only adapter for the lab's MATLAB v7.3 RTarray session files.

This is NOT an EventTable reconstruction. Pass the canonical MATLAB EventTable
(exported to CSV or a DataFrame) for event_sdf computations. Only the tested
HDF5 struct layout is supported; MATLAB class objects are not decoded.
"""
from pathlib import Path
import re
import numpy as np


def _chars(ds):
    return ''.join(chr(int(v)) for v in ds[()].ravel())


class RSession:
    """Context-managed, selective HDF5 access. Unit row indices are zero-based."""
    def __init__(self, path):
        self.path = Path(path)
        self._f = None

    def __enter__(self):
        import h5py
        self._f = h5py.File(self.path, 'r')
        try:
            self.r = self._f['r']
            self.notes = np.asarray(self.r['Units/SpikeNotes'][()]).T
            self._timings = self.r['Units/SpikeTimes/timings']
            if self.notes.ndim != 2 or self.notes.shape[1] < 2 or len(self.notes) != self._timings.size:
                raise ValueError('Unsupported SpikeNotes/SpikeTimes layout')
            self.subject = _chars(self.r['Meta/Subject'])
            self.datetime = _chars(self.r['Meta/DateTime'])
        except Exception:
            self._f.close()
            self._f = None
            raise
        return self

    def __exit__(self, *args):
        self._f.close()
        self._f = None

    def units(self):
        """One row per unit; preserve MATLAB row number for cross-checking."""
        import pandas as pd
        return pd.DataFrame(dict(row=np.arange(len(self.notes)), matlab_row=np.arange(1,len(self.notes)+1),
                                 channel=self.notes[:,0].astype(int), unit=self.notes[:,1].astype(int)))

    def _row(self, unit):
        if isinstance(unit, (int, np.integer)):
            if not 0 <= unit < len(self.notes):
                raise IndexError('Unit row outside session')
            return int(unit)
        if isinstance(unit, str):
            match = re.search(r'Ch(\d+)_Unit(\d+)$', unit)
            if not match:
                raise ValueError('Use Ch123_Unit1 or (channel, unit)')
            unit = tuple(map(int, match.groups()))
        if len(unit) != 2:
            raise ValueError('Expected (channel, unit)')
        ix = np.flatnonzero(np.all(self.notes[:,:2] == unit, axis=1))
        if len(ix) != 1:
            raise ValueError(f'Expected exactly one matching unit, got {len(ix)}')
        return int(ix[0])

    def spikes(self, unit):
        """Return original spike timestamps in milliseconds, without binning."""
        idx = self._row(unit)
        # HDF5 reverses MATLAB array dimensions; flatten in file C order.
        ref = self._timings[np.unravel_index(idx, self._timings.shape)]
        ds = self._f[ref]
        if ds.attrs.get('MATLAB_empty', 0):
            return np.empty(0, float)
        return np.asarray(ds[()], dtype=float).ravel()

    def raw_events(self):
        """Raw marker stream, not a per-trial EventTable."""
        import pandas as pd
        b = self.r['Behavior']
        labels = [_chars(self._f[ref]) for ref in b['Labels'][()].ravel()]
        lookup = dict(zip(b['LabelMarkers'][()].ravel(), labels))
        marker = b['EventMarkers'][()].ravel()
        time = b['EventTimings'][()].ravel()
        return pd.DataFrame(dict(time_ms=time, marker=marker.astype(int), event=[lookup.get(x,'Unknown') for x in marker]))

    def trial_metadata(self):
        """Outcome and nominal FP only; does not infer trigger or poke times."""
        import pandas as pd
        b = self.r['Behavior']
        outcomes = [_chars(self._f[ref]) for ref in b['Outcome'][()].ravel()]
        return pd.DataFrame(dict(matlab_trial=np.arange(1,len(outcomes)+1), outcome=outcomes,
                                 FP=b['Foreperiods'][()].ravel()))

    def event_sdfs(self, unit, events, **kwargs):
        """Compute SDFs using a supplied canonical event table (not raw markers)."""
        from .event_sdf import compute_event_sdfs
        import pandas as pd
        if isinstance(events, (str, Path)):
            events = pd.read_csv(events, keep_default_na=False, na_values=['NaN','nan',''])
        required = {'outcome','t_press','t_trigger','t_release','t_poke'}
        if not required.issubset(events.columns):
            raise ValueError(f'Missing canonical event columns: {required-set(events.columns)}')
        # A present but missing event value is valid; a nonnumeric timestamp is not.
        events = events.copy()
        for name in required-{'outcome'}:
            events[name] = pd.to_numeric(events[name], errors='raise')
        return compute_event_sdfs(self.spikes(unit), events, **kwargs)
