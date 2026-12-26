"""No lab paths or experimental files needed."""

import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from pyDANT.WaveformQC import badChannelMode, krig_waveform, loadTrackingWaveforms, screenWaveforms


class WaveformQC(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.cfg = dict(
            path_to_data=str(self.root),
            output_folder=str(self.root / "out"),
            waveformCorrection=dict(bad_channel_mode="repair"),
        )
        self.xy = np.column_stack((np.zeros(8), np.arange(8) * 15))
        self.shank = np.ones(8)
        self.days = np.repeat([1, 2], 8)
        self.raw = np.random.default_rng(42).normal(0.0, 0.005, (16, 8, 64))
        v = -np.exp(-(((np.arange(64) - 26) / 5.0) ** 2))
        self.raw[:, 1] = v
        self.raw[:, 3] = 0.8 * v
        self.raw[:, 4] = 0.6 * v
        self.raw[:8, 2] = self.raw[:8, 6]  # session twin
        self.raw[8, 2] = 0
        self.raw[9, 2] = np.nan
        self.dir = self.root / "out/WaveformQC"

    def screen(self, mode="repair"):
        self.cfg["waveformCorrection"]["bad_channel_mode"] = mode
        np.save(self.root / "waveform_all.npy", self.raw)
        waves = self.raw.copy()
        with contextlib.redirect_stdout(io.StringIO()):
            screenWaveforms(self.cfg, waves, self.xy, self.shank, self.days)
        np.testing.assert_array_equal(self.raw, np.load(self.root / "waveform_all.npy"))
        return waves

    def test_local_same_shank_and_session(self):
        fixed = self.screen()
        ref, _ = krig_waveform(self.raw[0, [1, 3, 4]], self.xy[[1, 3, 4]], self.xy[2])
        expected = self.raw.copy()
        expected[:10, 2] = ref
        np.testing.assert_allclose(fixed, expected)
        with (self.dir / "repairs.csv").open() as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 10)
        self.assertEqual({r["evidence"] for r in rows}, {"session_twin", "flat", "all_nan"})
        self.assertEqual(json.loads((self.dir / "run.json").read_text())["review"], 6)
        # Motion uses the very same repairs. Verify the per-shank input order too.
        np.testing.assert_array_equal(loadTrackingWaveforms(self.cfg), fixed)
        subset = [11, 1, 8, 9]
        np.testing.assert_array_equal(loadTrackingWaveforms(self.cfg, subset), fixed[subset])
        with np.load(self.dir / "repairs.npz") as z:
            np.testing.assert_array_equal(self.raw[z["units"], z["sites"]], z["original"])

    def test_check_off_and_stale_file(self):
        self.raw[9, 2] = 0
        self.screen()
        for mode in ["off", "check"]:
            np.testing.assert_array_equal(self.screen(mode), self.raw)
            np.testing.assert_array_equal(loadTrackingWaveforms(self.cfg), self.raw)
        summary = json.loads((self.dir / "run.json").read_text())
        self.assertEqual((summary["eligible"], summary["repaired"]), (10, 0))
        self.assertEqual(badChannelMode(dict(waveformCorrection={})), "repair")
        with self.assertRaisesRegex(ValueError, "bad_channel_mode"):
            self.screen("unknown")

    def test_only_supported_interior_sites(self):
        self.raw[9, 2] = 0
        self.shank[1] = 2
        np.testing.assert_array_equal(self.screen(), self.raw)
        self.shank[1] = 1
        self.xy[3:, 1] += 15  # missing one entire row
        np.testing.assert_array_equal(self.screen(), self.raw)
        self.xy[:, 1] = np.arange(8) * 30
        # A partial acquisition can leave a regular grid at twice the real pitch.
        (self.root / "SiteChannels.csv").write_text(
            "session_index,site_1based,channel,pitch_um\n"
            + "".join(f"{s},{i},{i},15\n" for i in range(1, 9) for s in (1, 2))
        )
        np.testing.assert_array_equal(self.screen(), self.raw)

    def test_invalid_traces_stop_tracking(self):
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.screen("check")
        self.raw[0, 0, :] = np.nan  # edge, no lower flank
        self.raw[3, 2, 0] = np.nan  # partial loss, no blind repair
        with self.assertRaisesRegex(ValueError, "unresolved"):
            self.screen()
        self.assertTrue((self.dir / "unresolved.csv").exists())
