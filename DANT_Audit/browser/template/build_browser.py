#!/usr/bin/env python3
"""Browser data encoding and pooled display trials."""
from __future__ import annotations

import base64
import json

import numpy as np
import pandas as pd



def encode(array, dtype):
    """Lossless little-endian arrays, usable by a browser without fetch or a server."""
    values = np.ascontiguousarray(array, dtype=dtype)
    if not np.isfinite(values).all():
        raise ValueError("Nonfinite waveform, site or rate")
    return base64.b64encode(values.tobytes()).decode("ascii")


def save_script(path, variable, obj):
    payload = json.dumps(obj, separators=(",", ":"), ensure_ascii=False, allow_nan=False)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(f"{variable}={payload};\n", encoding="utf-8")
    tmp.replace(path)


def pooled_trials(ephys, rat, events):
    # The same event validity criteria as psth_input, without stratification.
    b = pd.read_csv(ephys / "Behavior.csv", dtype={"SessionName": str})
    keep = (b.RatName.eq(rat) & b.Performance.eq("Correct") & b.Cue.eq(1)
            & b.FP.gt(0) & np.isfinite(b[events]).all(axis=1)
            & (b.PressTime < b.TriggerTime) & (b.TriggerTime < b.ReleaseTime))
    return {key: frame[events].to_numpy()
            for key, frame in b.loc[keep].sort_values("PressTime").groupby("SessionName")}
