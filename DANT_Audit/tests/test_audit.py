"""Data-free checks for setup, scoring and release of the final selection."""
import csv
from pathlib import Path
import tempfile
import unittest

import numpy as np

import rat_bayes
from save_curation import complete
from tools.new_audit import preflight, setup


class BayesTests(unittest.TestCase):
    def test_close_similar_pairs_rank_higher(self):
        rng = np.random.default_rng(3)
        same = rng.uniform([.92, .91, 1], [.99, .99, 12], size=(60, 3))
        other = rng.uniform([.2, .2, 30], [.7, .8, 90], size=(80, 3))
        x = np.vstack([same, other])
        model = rat_bayes.fit(x, np.arange(len(x)) < len(same), len(other))
        scores = rat_bayes.predict(model, np.array([[.96, .98, 5], [.3, .4, 65]]))
        self.assertTrue(0 <= scores[1] < scores[0] <= 1)

    def test_out_of_range_or_incomplete_pairs(self):
        for x in ([.9, .8, 100], [1.2, .8, 20], [.8, np.nan, 7], [.8, .9, -1]):
            with self.subTest(x=x), self.assertRaises(ValueError):
                rat_bayes.indices([x])


class StudyTests(unittest.TestCase):
    """Fixtures exercise CSV and file checks only. No binary data are decoded."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.src = self.base / "input"
        e = self.src / "Ephys"
        e.mkdir(parents=True)
        track = self.src / "ANMs/Rat01/DANT_Output"
        track.mkdir(parents=True)
        (track.parent / "DANT_Output.csv").touch()
        for file in ["spikeInfo.mat", "Waveforms.mat", "Output.mat"]:
            (track / file).touch()
        for file in ["SpikeTimes.bin", "CorrectedWaveformsIndex.mat",
                     "CorrectedWaveforms.bin", "ChannelLocations.bin", "Waveforms.bin"]:
            (e / file).write_bytes(bytes(16))

        def table(name, header, rows):
            with (self.src / name).open("w", newline="") as file:
                w = csv.writer(file)
                w.writerow(header.split())
                w.writerows(rows)

        days = ["20250101", "20250102"]
        names = [f"Rat01_{day}_Ch1_Unit1" for day in days]
        table("rats.csv", "RatName ElectrodeType", [["Rat01", "Neuropixels 2.0"]])
        table("Ephys/Units.csv",
              "RatName SessionName UnitName ClusterID ShankID Channel NumInChannel Unit Depth MeanFiringRate",
              [["Rat01", d, n, 1, 1, 1, 1, 1, 150, 5] for d, n in zip(days, names)])
        table("Ephys/SpikeTimesIndex.csv", "UnitName OffsetBytes NumSpikes",
              [[n, 8*i, 1] for i, n in enumerate(names)])
        table("Ephys/Sessions.csv", "RatName SessionName Task TaskFamily",
              [["Rat01", d, "SRT", "SRT"] for d in days])
        table("Ephys/Behavior.csv",
              "RatName SessionName TrialID Task TaskFamily Performance FP PressTime TriggerTime ReleaseTime "
              "Cue CueTypes ExtraToneTimes ExtraToneVolume",
              [["Rat01", d, 1, "SRT", "SRT", "Correct", 750, 0, 750, 915, 1, "Tone", "", ""] for d in days])
        table("Behavior_reviewed.csv", "RatName SessionName TrialID Performance FP",
              [["Rat01", d, 1, "Correct", 750] for d in days])
        table("selected.csv", "UnitID ClusterID", [[names[0], 1]])
        self.second = names[1]

    def test_repeated_cluster(self):
        with (self.src / "selected.csv").open("a") as f:
            f.write(f"{self.second},1\n")
        with self.assertRaisesRegex(ValueError, "duplicate representative"):
            preflight(self.src)

    def test_isolated_setup(self):
        app = Path(__file__).resolve().parents[1]
        study = self.base / "study"
        setup(app, self.src, study, app/"support/m2py")
        self.assertTrue((study/"data/Ephys").samefile(self.src/"Ephys"))
        for file in ["study_input.py", "server.py", "browser/template/index.html",
                     "psth/compute.py", "features/code/s01_unit_features.py",
                     "browser/prepare_windows.py", "window_scores.py", "waveform_windows.py",
                     "window_panel.css", "window_panel.js", "window_plot_entry.js"]:
            self.assertTrue((study/"DANT_Audit"/file).is_file(), file)
        self.assertFalse((study/"DANT_Audit/results").exists())
        with self.assertRaisesRegex(ValueError, "Already present"):
            setup(app, self.src, study, app/"support/m2py")

    def test_outstanding_votes_are_drafts(self):
        state = dict(kept=1, pending=0, holds=0,
                     rows=[dict(rat="Rat01", catalog=True, held=False)],
                     counts={k: dict(needed=0, pending=0, conflicts=0) for k in ["Rat01", "All rats"]})
        self.assertTrue(complete(state))
        for name in ("needed", "conflicts", "pending"):
            state["counts"]["Rat01"][name] = 1
            self.assertFalse(complete(state))
            state["counts"]["Rat01"][name] = 0


if __name__ == "__main__":
    unittest.main()
