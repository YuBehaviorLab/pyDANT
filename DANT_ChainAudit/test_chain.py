"""Small synthetic checks. No lab installation or network needed."""

import json
import tempfile
import unittest
from pathlib import Path

import numpy as np
import pandas as pd
from scipy.io import savemat
from scipy.ndimage import gaussian_filter1d

from audit import Audit
from features import choose_config
from model import Model
from sources import Raw, block, catalog, existing_sdf, sdf


class TestChainAudit(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        # Target 10 has an interior vacancy. Track 11 is a donor with two members.
        rows = [
            ("t1", 1, 10, 1, 120),
            ("t3", 3, 10, 1, 130),
            ("d2", 2, 11, 1, 125),
            ("d3", 3, 11, 1, 150),
            ("start", 0, 12, 1, 132),
            ("end", 4, 13, 1, 115),
            ("wrong", 2, 14, 2, 125),
            ("far", 2, 15, 1, 230),
        ]
        u = pd.DataFrame(rows, columns=["UnitName", "SessionName", "ClusterID", "ShankID", "Depth"])
        u["RatName"] = "A"
        u["Channel"] = 5
        u["NumInChannel"] = 1
        u["Region"] = "M1"
        u.to_csv(self.root / "Units.csv", index=False)
        self.source = (self.root / "Units.csv").read_bytes()
        # Deliberately shuffle both indices relative to Units.csv.
        spike, wave = [], []
        with (self.root / "SpikeTimes.bin").open("wb") as st, (self.root / "Waveforms.bin").open(
            "wb"
        ) as wf:
            for n, name in enumerate(reversed(u.UnitName)):
                t = np.arange(0, 6000, 15 + n, dtype="<f8")
                w = (np.sin(np.arange(64) / 10) * (n + 1)).astype("<f8")
                spike.append((name, st.tell(), len(t)))
                wave.append((name, wf.tell(), 64))
                t.tofile(st)
                w.tofile(wf)
        for name, records, key in [
            ("SpikeTimes", spike, "NumSpikes"),
            ("Waveforms", wave, "NumSamples"),
        ]:
            pd.DataFrame(records, columns=["UnitName", "OffsetBytes", key]).to_csv(
                self.root / (name + "Index.csv"), index=False
            )
        self.cfg = choose_config(self.root)
        self.study = catalog(self.cfg["units"])[0]

    def load(self):
        return Audit(self.cfg, *self.study, self.root / "out", lambda text: None)

    def test_session_metadata_and_empty_days(self):
        units = self.study[1].copy()
        units["TaskFamily"] = "LeverPress"
        units.to_csv(self.root / "Units.csv", index=False)
        self.study = catalog(self.cfg["units"])[0]
        (self.root / "Sessions.csv").write_text(
            "RatName,Region,SessionName,TaskFamily,Task,CueTypes\n"
            "A,M1,1,Wait,Wait2BpodLearning,Tone\n"
            "A,M1,2,SRT,TwoFPs,Tone\n"
            "A,M1,2,Passive,Passive_Tone,Tone;Flash\n"
            "A,M1,10,AutoShaping,,\n"
            "A,M2,1,Flash,,\n"
            "B,M1,11,Other,,\n"
        )
        view = self.load().overview()
        self.assertEqual(view["sessions"], ["0", "1", "2", "3", "4", "10"])
        info = view["sessionInfo"]
        self.assertEqual(info[0], {"TaskFamily": "LeverPress"})
        self.assertEqual(info[1]["Task"], "Wait2BpodLearning")
        self.assertEqual(info[1]["TaskFamily"], "Wait")
        self.assertEqual(info[2]["TaskFamily"], "SRT;Passive")
        self.assertEqual(info[2]["CueTypes"], "Tone;Flash")
        self.assertEqual(info[-1], {"TaskFamily": "AutoShaping"})

    def test_approve_link_reopen_reverse_export_and_undo(self):
        a = self.load()
        self.assertEqual(a.overview()["sessionInfo"], [{}] * 5)
        decision = dict(op="approve", track="10", unit="t3", other="t1")
        saved = a.change(dict(decision, version="initial"))
        record = saved["actions"][-1]
        day = record["audit_date"]
        self.assertRegex(day, r"^\d{4}-\d{2}-\d{2}$")
        a = self.load()
        self.assertEqual(a.detail("10", 3)["members"][1]["prev"]["approvedOn"], day)
        reverse = a.compare(a.b.index["t3"], a.b.index["t1"])["pair"]
        self.assertEqual(reverse["approvedAt"], record["at"])
        self.assertFalse(a.review)
        self.assertEqual(a.assign, a.b.tracks.tolist())
        with self.assertRaisesRegex(ValueError, "changed"):
            a.change(dict(decision, version=saved["version"]))
        with self.assertRaisesRegex(ValueError, "adjacent"):
            a.change(dict(decision, other="d2", version=saved["version"]))
        updated = a.change(dict(op="review", track="10", note="OK", version=saved["version"]))
        review = next(t for t in updated["tracks"] if t["track"] == "10")
        self.assertEqual(review["approved"], 1)
        self.assertEqual(review["reviewedOn"], updated["actions"][-1]["audit_date"])
        self.assertEqual(a.detail("10", 3)["note"], "OK")
        folder = Path(a.export(updated["version"])["folder"])
        links = pd.read_csv(folder / "Links.csv", keep_default_na=False).set_index("UnitA")
        self.assertTrue(links.loc["t1", "Approved"])
        self.assertEqual(links.loc["t1", "ApprovalDate"], day)
        self.assertEqual(links.loc["t1", "ApprovedAtUTC"], record["at"])
        self.assertEqual(links.loc["d2", "ApprovalDate"], "")
        self.assertEqual(pd.read_csv(folder / "Actions.csv").iloc[0]["other"], "t1")
        rows = pd.read_csv(folder / "Assignments.csv").set_index("UnitName")
        self.assertEqual(rows.loc["t1", "ClusterReviewDate"], review["reviewedOn"])
        a.change(dict(decision, unit="t1", other="t3", op="withdraw", version=updated["version"]))
        self.assertFalse(self.load().approvals)
        a.change(dict(op="undo", version=a.state["version"]))
        self.assertEqual(self.load().links["10"][0]["approvedAt"], record["at"])
        self.assertEqual(self.source, (self.root / "Units.csv").read_bytes())

    def test_inserting_or_detaching_breaks_approval(self):
        a = self.load()
        decision = dict(op="approve", track="10", unit="t3", other="t1")
        a.change(dict(decision, version="initial"))
        a.change(dict(op="approve", track="11", unit="d2", other="d3", version=a.state["version"]))
        a.change(
            dict(
                op="move", track="10", unit="d2", donor="11", confirmed=True, version=a.state["version"]
            )
        )
        self.assertFalse(self.load().approvals)
        with self.assertRaisesRegex(ValueError, "adjacent"):
            a.change(dict(decision, version=a.state["version"]))
        a.change(dict(op="undo", version=a.state["version"]))
        self.assertEqual(len(a.approvals), 2)
        a.change(dict(op="detach", track="10", unit="t1", version=a.state["version"]))
        self.assertEqual(len(a.approvals), 1)
        self.assertTrue(a.links["11"][0]["approvedOn"])

    def test_legacy_review_without_local_date(self):
        a = self.load()
        a.change(dict(op="review", track="10", version="initial", note="Old note"))
        state = json.loads(a.log.read_text())
        day = state["actions"][0].pop("audit_date")
        a.log.write_text(json.dumps(state))
        old = self.load()
        self.assertEqual(old.detail("10", 3)["note"], "Old note")
        self.assertEqual(next(t for t in old.summary if t["track"] == "10")["reviewedOn"], day)
        folder = Path(old.export(state["version"])["folder"])
        self.assertEqual(pd.read_csv(folder / "Actions.csv").iloc[0]["audit_date"], day)

    def test_windows_and_anchors(self):
        a = self.load()
        d = a.detail("10", 3)
        self.assertEqual([s["kind"] for s in d["slots"]], ["before", "gap", "after"])
        self.assertEqual([s["options"][0]["name"] for s in d["slots"]], ["start", "d2", "end"])
        gap = d["slots"][1]["options"]
        self.assertEqual(len(gap), 1)
        self.assertEqual(gap[0]["overlap"], 1)
        self.assertEqual(len(gap[0]["comp"]), 2)
        self.assertIsNone(gap[0]["support"])
        self.assertFalse(a.model.models)
        self.assertEqual(a.b.n[a.b.index["far"]], 400)
        self.assertEqual(a.b.n[a.b.index["t1"]], len(np.arange(0, 6000, 22)))
        json.dumps(d, allow_nan=False)

    def test_edit_export_reopen_and_undo(self):
        a = self.load()
        move = dict(op="move", unit="d2", track="10", donor="11", confirmed=True, version="initial")
        a.change(move)
        other = self.load()
        self.assertEqual(len(other.members["10"]), 3)
        self.assertEqual(len(other.members["11"]), 1)
        with self.assertRaises(ValueError):
            other.change(move)
        folder = Path(other.export(other.state["version"])["folder"])
        df = pd.read_csv(folder / "Assignments.csv", dtype=str).set_index("UnitName")
        self.assertTrue(df.index.is_unique)
        self.assertEqual(df.loc["d2", "ClusterID"], "11")
        self.assertEqual(df.loc["d2", "AuditedClusterID"], "10")
        self.assertTrue((folder / "Links.csv").exists())
        other.change(dict(op="undo", version=other.state["version"]))
        self.assertEqual(other.assign, other.b.tracks.tolist())
        other.change(dict(op="detach", track="10", unit="t1", version=other.state["version"]))
        self.assertIsNone(other.assign[other.b.index["t1"]])
        self.assertEqual(self.source, (self.root / "Units.csv").read_bytes())

    def test_collisions_donor_and_shank(self):
        a = self.load()
        for name, donor in [("d3", "11"), ("d2", "12"), ("wrong", "14")]:
            with self.assertRaises(ValueError):
                a.change(
                    dict(
                        op="move", track="10", unit=name, donor=donor, confirmed=True, version="initial"
                    )
                )
        self.assertFalse(a.log.exists())

    def test_raster_window_and_unmodified_rate(self):
        times = np.array([0.0, 700, 999.25, 1000, 1499.875, 1500, 2200])
        response = sdf(times, dict(Trigger=[4000, 1000, np.nan], Press=[np.nan]), "test")
        self.assertEqual(response["window"], (-300, 500))
        self.assertEqual(list(response["curves"]), ["Trigger"])
        d = response["curves"]["Trigger"]
        self.assertEqual(d["n"], 2)
        self.assertEqual(d["raster"], [[-300, -0.75, 0, 499.875], []])
        counts = np.zeros(80)
        counts[[0, 29, 30, 79]] = 1
        np.testing.assert_equal(d["t"], np.arange(-295, 500, 10))
        np.testing.assert_equal(d["v"], gaussian_filter1d(counts * 50, 2.5).round(4))

    def test_binary_rasters_use_only_matching_correct_events(self):
        (self.root / "Behavior.csv").write_text(
            "RatName,SessionName,Performance,TriggerTime,RewardTime,ReleaseTime\n"
            "A,1,Correct,3000,3200,\nA,1,Correct,1000,,\nA,1,Late,2000,2300,2200\n"
            "B,1,Correct,1000,1200,1100\nA,3,Correct,2000,2200,2100\n"
        )
        b = self.load().b
        result = b.trace(b.index["t1"])["sdf"]
        self.assertIn("correct trials", result["label"])
        self.assertEqual(set(result["curves"]), {"Trigger", "Reward"})
        train = np.arange(0, 6000, 22)
        for k, events in [("Trigger", [1000, 3000]), ("Reward", [3200])]:
            d = result["curves"][k]
            expected = [[t - e for t in train if e - 300 <= t < e + 500] for e in events]
            self.assertEqual(d["raster"], expected)
            self.assertEqual(d["n"], len(events))
        self.assertFalse(b.trace(b.index["d2"])["sdf"]["curves"])
        json.dumps(result, allow_nan=False)

    def test_saved_rasters_use_only_trials_in_the_mean(self):
        def marker(t, y):
            return dict(event_time=t, t_sdf=[-20, 0, 20], data_sdf=y)

        trials = [
            dict(outcome="Correct", trigger=marker(7000, [0, 1, 2]), poke=marker(7100, [1, 2, 3])),
            dict(outcome="Late", trigger=marker(2000, [4, 5, 6])),
            dict(outcome="Correct", trigger=marker(3000, [1, np.nan, 3])),
            dict(outcome="Correct", trigger=marker([], [5, 3, 2])),
            dict(outcome="Correct", trigger=marker(1000, [4, 3, 2])),
        ]
        savemat(
            self.root / "t1.mat", {"s": dict(unit_id="t1", sdfs_trials=np.array(trials, dtype=object))}
        )
        self.cfg["saved"] = str(self.root)
        b = self.load().b
        result = b.trace(b.index["t1"])["sdf"]
        self.assertIn("Saved SDF", result["label"])
        self.assertEqual(set(result["curves"]), {"Trigger", "Poke"})
        self.assertEqual(result["curves"]["Poke"]["raster"], [[]])
        d = result["curves"]["Trigger"]
        self.assertEqual(d["t"], [-20, 0, 20])
        self.assertEqual(d["v"], [2, 2, 2])
        self.assertEqual(d["n"], 2)
        self.assertEqual(d["raster"], [[t - 1000 for t in range(0, 6000, 22) if 700 <= t < 1500], []])
        json.dumps(result, allow_nan=False)

    def test_raw_marks_only_first_valve_per_correct_press(self):
        behavior = dict(
            Labels=np.array(["LeverPress", "Trigger", "LeverRelease", "ValveOnset"], dtype=object),
            LabelMarkers=[1, 2, 3, 4],
            EventTimings=[50, 1000, 1100, 1200, 1300, 1350, 2000, 2100, 2200, 2300, 3000, 3150],
            EventMarkers=[4, 1, 2, 3, 4, 4, 1, 2, 3, 4, 1, 3],
            CorrectIndex=[1, 3],
        )
        units = dict(
            SpikeNotes=[5, 1], SpikeTimes=dict(timings=[1101.25, 1280], wave_mean=np.arange(64.0))
        )
        path = self.root / "raw.mat"
        savemat(path, {"r": dict(Behavior=behavior, Units=units)})
        with Raw(path) as raw:
            t, _ = raw.get(self.study[1].iloc[0])
            curves = sdf(t, *raw.events())["curves"]
        self.assertEqual(curves["Trigger"]["raster"], [[1.25, 180]])
        self.assertEqual(curves["Reward"]["raster"], [[-198.75, -20]])
        self.assertEqual(curves["Release"]["raster"], [[-98.75, 80], []])
        self.assertEqual(curves["Press"]["n"], 2)

    def test_all_pairs_patterns(self):
        from consistency import review

        cube = [
            [None if i == j else 0.97 if i < 4 and j < 4 else 0.01 for i in range(5)] for j in range(5)
        ]
        self.assertTrue(review(cube)["rows"][4]["outlier"])
        cube[4][0] = cube[0][4] = None
        self.assertFalse(review(cube)["rows"][4]["isolated"])
        groups = [
            [None if i == j else 0.96 if i % 2 == j % 2 else 0.04 for i in range(6)] for j in range(6)
        ]
        result = review(groups)
        self.assertEqual(len(result["conflicts"]), 1)
        self.assertEqual(result["stats"]["scored"], 15)
        self.assertFalse(any(d["outlier"] for d in result["rows"]))
        self.assertFalse(review([[None] * 4 for _ in range(4)])["conflicts"])

    def test_long_range_inspection_is_read_only(self):
        a = self.load()
        a.change(dict(op="move", unit="d2", track="10", donor="11", confirmed=True, version="initial"))
        before = a.log.read_bytes()
        self.assertEqual(a.detail("10", 3)["check"]["stats"]["total"], 3)
        a.compare(a.b.index["t1"], a.b.index["t3"])
        with self.assertRaisesRegex(ValueError, "adjacent"):
            a.change(dict(op="approve", unit="t1", other="t3", track="10", version=a.state["version"]))
        export = Path(a.export(a.state["version"])["folder"])
        self.assertEqual(len(pd.read_csv(export / "AllPairs.csv")), 3)
        self.assertEqual(len(pd.read_csv(export / "MemberSupport.csv")), 8)
        self.assertEqual(a.log.read_bytes(), before)

    def test_mat_inputs(self):
        trial = dict(
            outcome="Correct",
            press=dict(event_time=200.0, t_sdf=[-50.0, 0, 50.0], data_sdf=[1.0, 2.0, 3.0]),
        )
        path = self.root / "test.mat"
        savemat(path, {"s": dict(unit_id="t1", sdfs_trials=trial)})
        self.assertEqual(existing_sdf(path, "t1")["curves"]["Press"]["v"], [1.0, 2.0, 3.0])
        with self.assertRaises(ValueError):
            existing_sdf(path, "different")
        savemat(
            path,
            {
                "r": dict(
                    Units=dict(
                        SpikeNotes=[5, 1, 1, 0],
                        SpikeTimes=dict(timings=[50.0, 105.0, 125.0], wave_mean=np.arange(64.0)),
                    )
                )
            },
        )
        with Raw(path) as raw:
            t, w = raw.get(self.study[1].iloc[0])
            self.assertEqual(len(w), 64)
            self.assertEqual(sdf(t, dict(Press=[100]), "test")["curves"]["Press"]["n"], 1)

    def test_paired_positions_and_candidates_do_not_change_scoring(self):
        before = self.load()
        self.assertTrue(all(row["position"] is None for row in before.detail("10", 3)["members"]))
        sidecar = self.root / "positions.csv"
        table = pd.DataFrame(
            [
                ("t3", 3, 13, 145, 13, 130, 15),
                ("d2", 2, 12, 120, 12, 125, -5),
                ("t1", 1, 11, 100, 11, 120, -20),
                ("end", 4, 13, 0, 13, 0, 4),
            ],
            columns="UnitName SessionName XRaw_um YRaw_um XCorrected_um YCorrected_um MotionShift_um".split(),
        )
        table.to_csv(sidecar, index=False)
        after = self.load()
        self.assertEqual(after.b.metric, "Depth only")
        self.assertEqual(after.links, before.links)
        d = after.detail("10", 3)
        self.assertEqual(d["members"][0]["position"], dict(raw=[11, 100], corrected=[11, 120]))
        self.assertEqual(d["members"][1]["position"]["corrected"], [13, 130])
        self.assertEqual(d["slots"][1]["options"][0]["position"]["raw"], [12, 120])
        self.assertIsNone(d["slots"][0]["options"][0]["position"])  # no record
        self.assertIsNone(d["slots"][2]["options"][0]["position"])  # inconsistent shift
        json.dumps(d, allow_nan=False)
        after.change(
            dict(op="move", unit="d2", track="10", donor="11", confirmed=True, version="initial")
        )
        self.assertEqual(after.detail("10", 3)["members"][1]["position"]["corrected"], [12, 125])
        table.loc[0, "SessionName"] = 9
        table.to_csv(sidecar, index=False)
        mismatch = self.load().detail("10", 3)
        self.assertIn("mismatch", mismatch["probe"]["note"])
        self.assertIsNone(mismatch["members"][0]["position"])

    def test_cross_correlation_and_reversed_pair(self):
        a = self.load()
        bank = a.b
        i, j = a.members["10"]
        signal = np.exp(-(((np.arange(64) - 31) / 1.8) ** 2))
        bank.wave[i] = -signal
        bank.wave[j] = np.r_[bank.wave[i, 2:], 0.0, 0.0] * 2.5 + 1
        m = Model(bank, lambda text: None)
        q = m.pair(i, j)
        self.assertEqual(q["shiftB"], 2)
        self.assertEqual(m.pair(j, i)["shiftB"], -2)
        self.assertEqual(m.pair(j, i)["w"], q["w"])
        self.assertAlmostEqual(q["zeroR"], np.corrcoef(bank.wave[[i, j], 2:-2])[0, 1], places=6)
        self.assertAlmostEqual(q["w"], 1, places=6)
        a.model = m
        a.rebuild()
        export = Path(a.export("initial")["folder"])
        edge = pd.read_csv(export / "Links.csv").query("ClusterID == 10").iloc[0]
        self.assertAlmostEqual(edge.WaveRZeroLag, q["zeroR"])
        self.assertEqual(edge.ShiftB_samples, 2)
        bank.wave[[i, j]] = np.tile([-1.0, 1.0], 32)
        self.assertEqual(Model(bank, lambda text: None).pair(i, j)["shiftB"], 0)
        bank.wave[j] = 0
        unknown = Model(bank, lambda text: None).pair(i, j)
        self.assertIsNone(unknown["shiftB"])
        self.assertIsNone(unknown["w"])

    def test_shared_contacts_have_one_lag_and_independent_frames(self):
        a = self.load()
        b = a.b
        i, j = a.members["10"]
        n = len(b.names)
        # Different storage orders of electrodes and of units must not affect either panel.
        ids = np.tile(np.arange(4), (n, 1))
        rng = np.random.default_rng(91)
        waves = rng.normal(size=(n, 4, 64))
        waves[j] = np.roll(waves[i, ::-1], 1, axis=1)
        ids[j] = ids[i, ::-1]
        b.patches = (ids, waves, np.ptp(waves, axis=2) ** 2)
        pair = Model(b, lambda text: None).pair(i, j)
        self.assertEqual(pair["shiftB"], -1)
        self.assertAlmostEqual(pair["w"], 1)
        order = np.arange(n)[::-1]
        b.probe.grid = np.array([[11, 100, 1], [43, 100, 1], [27, 120, 1], [59, 120, 1]], float)
        contacts = np.stack((ids, ids[:, ::-1]), axis=1)[order]
        frames = np.stack((waves, waves[:, ::-1]), axis=1)[order]
        b.probe.attach_views(b, order, contacts, frames)
        self.assertIsNone(b.probe.templates)  # A unit on shank 2 cannot use shank 1 contacts.
        b.probe.grid = np.vstack((b.probe.grid, b.probe.grid + [250, 0, 1]))
        contacts[b.shank[order] == 2] += 4
        b.probe.attach_views(b, order, contacts, frames)
        shown = b.trace(i)
        self.assertEqual(shown["sites"][0][:2], [11, 100])
        self.assertEqual(shown["rawSites"][0][:2], [59, 120])
        self.assertEqual(shown["rawSites"][0][2], waves[i, -1].round(3).tolist())
        ids[j] += 4
        pair = Model(b, lambda text: None).pair(i, j)
        self.assertIsNone(pair["w"])
        self.assertIsNone(pair["shiftB"])

    def test_bounds_and_missing_features(self):
        with self.assertRaises(ValueError):
            block(np.ones(8), 7, 2)
        with self.assertRaises(ValueError):
            block(np.ones(8), 8, 8)
        a = self.load()
        a.b.acg[:] = 0
        m = Model(a.b, lambda text: None)
        i, j = m.original["10"]
        self.assertIsNone(m.pair(i, j)["p"])
        self.assertEqual(m.pair(i, j)["reason"], "ACG unavailable")


if __name__ == "__main__":
    unittest.main()
