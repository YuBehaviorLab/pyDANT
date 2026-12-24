"""Synthetic regression tests. No experimental data are required."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import jobs

import h5py
import numpy as np
import pandas as pd
from scipy.io import savemat

from arrays import Raw, discover, common_sites, event_arrays, probe_sessions, response, trials_csv
from benchmark import compare
from jobs import notebook
from pipeline import prepare, labels_for_csv


def synthetic(path, day, reverse=False):
    x = np.array([0.0, 1.0, 0.0])
    y = np.array([10.0, 10.0, 20.0])
    wave = np.array([[0.0, -5.0, 1.0], [0.0, -3.0, 1.0], [0.0, -2.0, 0.0]])
    if reverse:
        x, y, wave = x[::-1], y[::-1], wave[::-1]
    unit = {"timings": np.array([700.0, 721.0, 900.0, 1110.0, 1130.0, 2000.0]), "wave_mean": wave}
    r = {
        "Units": {
            "SpikeNotes": [[42, 1, 1], [42, 2, 2]],
            "SpikeTimes": [unit, unit],
            "ChanMap": {"xcoords": x, "ycoords": y, "kcoords": [1, 1, 1]},
        },
        "Behavior": {
            "EventTimings": [700, 740, 750, 910, 990, 1020],
            "EventMarkers": [3, 5, 6, 3, 5, 6],
            "CorrectIndex": [1],
        },
    }
    savemat(path / f"RTarray_Test_{day}.mat", {"r": r})


class AppTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        synthetic(self.root, "20250103")
        synthetic(self.root, "20250104", True)
        self.paths = {k: v[0] for k, v in discover(self.root)["Test"].items()}

    def test_sibling_engine(self):
        sibling = self.root / "pyDANT"
        (sibling / "pyDANT").mkdir(parents=True)
        (sibling / "pyDANT/Runner.py").touch()
        (sibling / "settings.json").touch()
        with patch.object(jobs, "APP", self.root / "DANT_App"), patch.dict("os.environ", {"PYDANT_HOME": ""}):
            self.assertEqual(jobs.engine(), sibling)

    def test_extract(self):
        sessions, maps = probe_sessions(self.paths, "Test")
        self.assertEqual(sessions[0]["good"], 1)
        self.assertEqual(len(common_sites(maps)), 3)
        self.assertEqual(len(common_sites(maps, high=10)), 2)
        cfg = dict(
            paths=self.paths,
            rat="Test",
            low=None,
            high=None,
            shank=None,
            min_sites=1,
            behavior="",
            events=True,
            region="M2",
        )
        catalog, peth, n = prepare(self.root, cfg, lambda msg: None)
        self.assertEqual(n, 3)
        self.assertTrue(peth)
        self.assertEqual(
            catalog.UnitName.tolist(), ["Test_20250103_Ch42_Unit1", "Test_20250104_Ch42_Unit1"]
        )
        self.assertEqual(len(pd.read_csv(self.root / "Excluded.csv")), 2)
        with h5py.File(self.root / "spikeInfo.mat") as f:
            d = f["spikeInfo"]
            w = [f[x[0]][()].T for x in d["Waveform"]]
            np.testing.assert_array_equal(w[0], w[1])
            self.assertEqual(f[d["PETH"][0, 0]].shape, (3000, 1))
            self.assertEqual(f[d["Xcoords"][0, 0]].shape, (1, 3))
        np.testing.assert_array_equal(np.fromfile(self.root / "Waveforms.bin", "<f8"), [0, -5, 1] * 2)

    def test_events(self):
        with Raw(Path(next(iter(self.paths.values())))) as raw:
            events = event_arrays(raw)
            self.assertEqual([len(v) for v in events], [1, 1, 2])
        s = response(np.array([600.1, 600.2]), [np.array([600])])
        t = response(np.array([600]), [np.array([600])])
        np.testing.assert_allclose(s, t)
        # MATLAB R2024a smoothdata impulse maximum × the Step8 bin scale.
        self.assertAlmostEqual(t[500], 8.07113642364763, places=10)
        self.assertTrue(np.isnan(response([], [np.array([])])).all())

    def test_csv(self):
        p = self.root / "behavior.csv"
        p.write_text(
            "RatName,SessionName,PressTime,ReleaseTime,RewardTime,Performance\nOther,20250103,999,1010,,Correct\nTest,20250103,800,890,914,Correct\nTest,20250103,960,1060,,Late\n"
        )
        events = event_arrays(None, trials_csv(p, "Test", ["20250103"]))
        self.assertEqual([v.tolist() for v in events], [[800], [890], [914]])
        with self.assertRaises(ValueError):
            trials_csv(p, "Test", ["20250104"])

    def test_kriging_before_export(self):
        from matwriter import spike_info
        from waveform_qc import screen, SITE_FIELDS

        base = -np.exp(-(((np.arange(64) - 25) / 4) ** 2))
        waves = np.array([base * value for value in (0, 1, 0, 0.9, 0.8, 0.01, 0.01, 0)])
        waves[2, :] = np.nan
        with spike_info(self.root / "spikeInfo.mat") as add:
            add(
                dict(
                    Waveform=waves,
                    Xcoords=np.zeros((8, 1)),
                    Ycoords=np.arange(8)[:, None] * 15,
                    Kcoords=np.ones((8, 1)),
                    SessionIndex=1,
                    Session="20250103",
                    RatName="Test",
                    Channel=2,
                    ChannelR=42,
                    Unit=1,
                    NumInChannel=1,
                )
            )
        pd.DataFrame(
            [(1, i + 1, i + 10, 0, 15 * i, 1, 15, "map") for i in range(8)], columns=SITE_FIELDS
        ).to_csv(self.root / "SiteChannels.csv", index=False)
        frame = pd.DataFrame(dict(UnitName=["Test_20250103_Ch42_Unit1"], PeakSite=[2], PeakY_um=[15.0]))
        base.astype("<f8").tofile(self.root / "Waveforms.bin")
        stats = screen(self.root, frame, "repair")
        self.assertEqual(stats["repaired"], 1)
        ledger = pd.read_csv(self.root / "WaveformQC/repairs.csv")
        self.assertEqual(ledger.channel.tolist(), [12])
        with h5py.File(self.root / "spikeInfo.mat") as f:
            corrected = f[f["spikeInfo/Waveform"][0, 0]][()].T
            self.assertTrue(np.isfinite(corrected).all())
            np.testing.assert_equal(corrected[[0, 1, 3, 4, 5, 6, 7]], waves[[0, 1, 3, 4, 5, 6, 7]])
        with h5py.File(self.root / "spikeInfo_original.mat") as f:
            np.testing.assert_equal(f[f["spikeInfo/Waveform"][0, 0]][()].T, waves)
        self.assertTrue((self.root / "WaveformQC" / ledger.png.iloc[0]).is_file())

    def test_ids(self):
        self.assertEqual(labels_for_csv([-1, 1, -1, 1, 2, 0]).tolist(), [3, 1, 4, 1, 2, 5])
        frame = pd.DataFrame(dict(RatName=["Test"] * 4, UnitName=list("abcd"), ClusterID=[1, 1, 4, 5]))
        fn = self.root / "ref.csv"
        frame.assign(ClusterID=[9, 9, 9, 0]).to_csv(fn, index=False)
        self.assertEqual(
            compare(frame, fn, "Test", self.root),
            dict(common=4, both=1, only_reference=2, only_python=0),
        )

    def test_replay_script(self):
        notebook(self.root)
        for cell in json.loads((self.root / "run.ipynb").read_text())["cells"]:
            if cell["cell_type"] == "code":
                compile("".join(cell["source"]), "run.ipynb", "exec")


if __name__ == "__main__":
    unittest.main()
