"""dupaudit.common: data access for the cross-session duplicate-neuron audit (2026-12-14).

Reads the lab export in data/Ephys (read-only):
  Units.csv                      one row per unit (UnitName, ClusterID = DANT track, Depth = motion-corrected, ShankID)
  SpikeTimes.bin + SpikeTimesIndex.csv     spike times (ms, session clock), Units.csv row order
  CorrectedWaveforms.bin + ChannelLocations.bin + CorrectedWaveformsIndex.mat
                                 DANT-corrected (kriged) mean waveforms on the 14 sites nearest the peak, in DANT's
                                 common reference-probe frame, and those sites' (x, y) in um. Only DANT units; their
                                 index order is Units.csv order without the r_all units, which come first. Ephys.check_mapping() verifies this on any rows.
  Waveforms.bin                  mean waveform on the (uncorrected) peak channel, 64 samples, Units.csv order
  Behavior.csv                   trial events (ms, same clock as the spikes)
"""
import os
from pathlib import Path
import numpy as np
import pandas as pd

HERE = Path(__file__).resolve()
AUDIT = HERE.parents[1]                                         # the work folder holding code/ (outputs go next to it)


def _find_root():
    """Find the study folder from M2_ROOT or the nearest parent with data/Ephys."""
    if os.environ.get("M2_ROOT"):
        return Path(os.environ["M2_ROOT"])
    for p in HERE.parents:
        if (p / "data" / "Ephys" / "Units.csv").exists():
            return p
    raise FileNotFoundError("data/Ephys not found above this folder; set M2_ROOT")


ROOT = _find_root()
EPHYS = ROOT / "data" / "Ephys"
COHORT_CSV = ROOT / "Results" / "Fig_M2Ephys_SRTST" / "Data" / "ToneModulation_20261209" / "Step7a_test.csv"

ANCHORS = {}


def out_dir(rat, tag):
    d = AUDIT / f"pilot_{rat}_{tag}"
    for sub in ("cache", "tables", "figures"):
        (d / sub).mkdir(parents=True, exist_ok=True)
    return d


def load_units():
    return pd.read_csv(EPHYS / "Units.csv", dtype={"SessionName": str})


def load_behavior(rat):
    cols = ["RatName", "SessionName", "TrialID", "Task", "FP", "Performance", "PressTime", "TriggerTime", "ReleaseTime"]
    B = pd.read_csv(EPHYS / "Behavior.csv", dtype={"SessionName": str}, usecols=cols)
    return B[B.RatName == rat].reset_index(drop=True)


def load_cohort():
    return set(pd.read_csv(COHORT_CSV, usecols=["UnitID"]).UnitID)


def np1_xy(channel):
    """Uncorrected site position of a 1-based Neuropixels 1.0 channel (standard staggered map; y from the tip)."""
    ch = np.asarray(channel, int) - 1
    return np.array([43, 11, 59, 27])[ch % 4].astype(float), (ch // 2) * 20.0


class Ephys:
    def __init__(self):
        import h5py
        self.units = load_units()
        idx = pd.read_csv(EPHYS / "SpikeTimesIndex.csv")
        assert (idx.UnitName.values == self.units.UnitName.values).all(), "SpikeTimesIndex.csv and Units.csv differ"
        self.sp_off = (idx.OffsetBytes.values // 8).astype(np.int64)
        self.sp_n = idx.NumSpikes.values.astype(np.int64)
        self.spikes = np.memmap(EPHYS / "SpikeTimes.bin", dtype="<f8", mode="r")
        with h5py.File(EPHYS / "CorrectedWaveformsIndex.mat", "r") as f:
            self.cw = {k: np.asarray(f[k]).ravel().astype(np.int64) for k in
                       ("len_corrected", "len_locations", "n_channels", "offset_bytes_corrected", "offset_bytes_locations")}
        self.first_dant = len(self.units) - len(self.cw["n_channels"])
        self.wf = np.memmap(EPHYS / "CorrectedWaveforms.bin", dtype="<f8", mode="r")
        self.loc = np.memmap(EPHYS / "ChannelLocations.bin", dtype="<f8", mode="r")
        self.wf_peak = np.memmap(EPHYS / "Waveforms.bin", dtype="<f8", mode="r")
        self.row = pd.Series(np.arange(len(self.units)), index=self.units.UnitName.values)

    def spike_times(self, row):
        return np.array(self.spikes[self.sp_off[row]:self.sp_off[row] + self.sp_n[row]])

    def corrected(self, row):
        """(n_sites x 64 waveform, n_sites x 2 site positions) or (None, None) for non-DANT units."""
        i = row - self.first_dant
        if i < 0 or self.cw["len_corrected"][i] == 0:
            return None, None
        nc = self.cw["n_channels"][i]
        o, ol = self.cw["offset_bytes_corrected"][i] // 8, self.cw["offset_bytes_locations"][i] // 8
        w = np.array(self.wf[o:o + self.cw["len_corrected"][i]]).reshape((nc, 64), order="F")
        xy = np.array(self.loc[ol:ol + self.cw["len_locations"][i]]).reshape((nc, 2), order="F")
        return w, xy

    def peak_waveform(self, row):
        return np.array(self.wf_peak[row * 64:(row + 1) * 64])

    def check_mapping(self, rows):
        """Best correlation, over the 14 sites, between each unit's corrected waveform and its exported peak-channel
        waveform. Values near 1 confirm that the corrected-waveform index lines up with Units.csv (an index shifted by
        one row drops to 0.2-0.8 for some units)."""
        out = []
        for r in rows:
            w, _ = self.corrected(r)
            if w is None:
                out.append(np.nan); continue
            p = self.peak_waveform(r)          # best-matching site: kriging can move the largest site (NP 2.0)
            out.append(max(np.corrcoef(w[k], p)[0, 1] for k in range(len(w))))
        return np.array(out)
