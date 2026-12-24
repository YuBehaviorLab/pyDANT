"""Create six synthetic RTarrays for a local walkthrough of the DANT App.

These simulated spikes and intentionally blank contacts exercise the interface.
They are not a validation dataset for the tracker or waveform reconstruction.
"""

from collections import Counter
from pathlib import Path

import numpy as np
from scipy.io import savemat


def make_demo(folder):
    folder.mkdir(parents=True, exist_ok=False)
    rng = np.random.default_rng(12)
    x = np.tile([0, 32], 48)
    y = np.repeat(np.arange(48) * 15, 2)
    grid = dict(xcoords=x, ycoords=y, kcoords=np.ones(x.size), chanMap=np.arange(1, x.size + 1))
    sample = np.arange(64)
    cells = rng.uniform(size=(48, 8))
    for day in range(6):
        press = np.arange(1500, 265000, 2400)
        trials = np.column_stack((press, press + 850, press + 1200))
        events = dict(EventTimings=trials.ravel(), EventMarkers=np.tile([3, 5, 6], press.size),
                      CorrectIndex=np.arange(1, press.size + 1))
        units, notes, counts = [], [], Counter()
        for j, (lat, width, amp, rebound, interval, shape, phase, depth) in enumerate(cells):
            if (j + 3 * day) % 13 < 2:
                continue
            xc = 32 * lat + rng.normal(0, 1.5)
            yc = 83 + 11.4 * j + 14 * depth + day * 4 + rng.normal(0, 1)
            extent = np.exp(-0.5 * (((x - xc) / 32) ** 2 + ((y - yc) / 26) ** 2))
            t = sample - 28 - rng.normal(0, .3)
            pulse = -np.exp(-0.5 * (t / (1.3 + 1.7 * width)) ** 2)
            pulse += (0.15 + .35 * rebound) * np.exp(-0.5 * ((t - 7) / 4.0) ** 2)
            wave = (90 + 130 * amp) * extent[:, None] * pulse
            wave += rng.normal(0, 1.1, wave.shape)
            peak = extent.argmax()
            if (j + day) % 15 == 0:
                wave[peak + 2] = 0  # Blank one interior contact above the peak.
            channel = int(peak + 1)
            counts[channel] += 1
            notes.append([channel, counts[channel], 1])
            k = 1.1 + 3 * shape
            times = np.cumsum(rng.gamma(k, (60 + interval * 180) / k, 6000))
            locked = press + phase * 1450 + rng.normal(0, 22, press.size)
            units.append(dict(timings=np.sort(np.r_[times[times < 270000], locked]), wave_mean=wave))
        r = dict(Units=dict(SpikeNotes=notes, SpikeTimes=units, ChanMap=grid), Behavior=events,
                 Meta=dict(Subject="Demo", fileTimeSecs=270))
        savemat(folder / f"RTarray_Demo_202501{day + 10}.mat", {"r": r}, do_compression=True)
    print(f"Scan this folder in DANT App → {folder}")


if __name__ == "__main__":
    make_demo(Path(__file__).resolve().parents[1] / "demo")
