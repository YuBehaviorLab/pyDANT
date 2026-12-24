"""All inputs are generated in private temporary directories. No animal data needed."""

import csv
import json
from waveform_qc.kriging import krig_waveform, estimate
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import h5py
import numpy as np
from waveform_qc import touchup as t


class Checks(unittest.TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.xyz = np.c_[np.zeros(8), np.arange(8) * 15, np.ones(8)]
        samples = np.arange(64)
        v = -np.exp(-(((samples - 24) / 4) ** 2))
        self.w = np.random.default_rng(8).normal(0, 0.01, (12, 8, 64))
        self.w[:, 1] = v
        self.w[:, 3] = v * 0.8
        self.w[:, 2] = self.w[:, 6]
        self.w[:, 4] = v * 0.6

    def detect(self):
        return [x for x in t.inspect(self.w, self.xyz, range(8)) if x[-1]["reason"] == "supported"]

    def test_session_twin(self):
        ok = self.detect()
        self.assertEqual(len(ok), 12)
        self.assertEqual(ok[0][-1]["twin_site"], 7)
        ids = np.array(json.loads(ok[0][-1]["donor_sites"])) - 1
        np.testing.assert_array_equal(ids, [1, 3, 4])
        ref = krig_waveform(self.w[0, ids], self.xyz[ids, :2], self.xyz[2, :2])[0]
        np.testing.assert_allclose(ok[0][4], ref)
        self.assertFalse(np.allclose(ref, 0.9 * self.w[0, 1]))

    def test_local_dip_without_support(self):
        self.w[:, 6] *= -1
        self.assertEqual(self.detect(), [])
        self.assertIn(
            "no_independent_site_evidence",
            [x[-1]["reason"] for x in t.inspect(self.w, self.xyz, range(8))],
        )

    def test_few_units(self):
        self.w = self.w[:4]
        self.assertEqual(self.detect(), [])

    def test_different_shanks_and_inactive_donor(self):
        self.xyz[6, 2] = 2
        self.assertEqual(self.detect(), [])
        self.xyz[6, 2] = 1
        self.assertFalse(any(x[1] == 2 for x in t.inspect(self.w, self.xyz, [0, 1, 2, 4, 5, 6, 7])))

    def test_flat_missing_and_bad_donors(self):
        self.w[0, 2] = 0
        self.w[1, 2] = np.nan
        ok = self.detect()
        self.assertEqual([x[-1]["evidence"] for x in ok], ["flat", "all_nan"])
        self.w[:, 3] *= -1
        self.assertEqual(self.detect(), [])

    def test_intact_and_edge_sites(self):
        self.w[:, 2] = (self.w[:, 1] + self.w[:, 3]) / 2
        self.w[:, 0] = 0
        self.assertEqual(self.detect(), [])

    def test_no_edge_of_signal_and_no_unilateral_support(self):
        self.w[:, 1] = 0
        self.w[:, 5] = self.w[:, 3]
        self.assertEqual(self.detect(), [])
        self.w[:, 7] = 0
        self.assertFalse(any(res[1] == 7 for res in t.inspect(self.w, self.xyz, range(8))))

    def test_never_bridge_an_unrecorded_site_or_a_gap(self):
        self.xyz[3:, 1] += 15
        self.assertEqual(self.detect(), [])
        self.xyz[3:, 1] -= 15
        self.assertFalse(any(z[1] == 2 for z in t.inspect(self.w, self.xyz, [0, 1, 3, 4, 5, 6, 7])))

    def test_two_flanks_alone_are_insufficient(self):
        self.w[:, 4] = 0
        self.assertEqual(self.detect(), [])

    def test_two_dimensional_weights_and_masking(self):
        sites = np.array([[809.0, 3315.0], [809.0, 3345.0], [777.0, 3330.0]])
        w = self.w[0, [1, 3, 4]]
        target = np.array([809.0, 3330.0])
        val, weights = krig_waveform(w, sites, target)
        # Independent solve in the orientation used by the MATLAB reference.
        kernel = np.array(
            [
                [1, np.exp(-1), np.exp(-2.1)],
                [np.exp(-1), 1, np.exp(-2.1)],
                [np.exp(-2.1), np.exp(-2.1), 1],
            ]
        )
        expected = np.exp([-0.5, -0.5, -1.6]) @ np.linalg.inv(kernel + 0.01 * np.eye(3))
        np.testing.assert_allclose(val, expected @ w, atol=1e-14)
        np.testing.assert_allclose(weights, expected)
        with self.assertRaises(ValueError):
            krig_waveform(w, sites, sites[1])
        self.w[:, 2] = np.nan
        self.assertTrue(all(np.isfinite(z[4]).all() for z in self.detect()))

    def test_no_chained_fills(self):
        self.w[:, 2:4] = 0
        self.assertEqual(self.detect(), [])

    def make(self):
        p = self.base / "input.mat"
        with h5py.File(p, "w") as h:
            g = h.create_group("spikeInfo")
            for key in ("Xcoords", "Ycoords", "Kcoords", "SessionIndex", "Waveform"):
                ref = g.create_dataset(key, (len(self.w), 1), dtype=h5py.ref_dtype)
                for i, w in enumerate(self.w):
                    if key == "Waveform":
                        val = w.T
                    elif key == "SessionIndex":
                        val = [[1]]
                    else:
                        val = self.xyz[:, ["Xcoords", "Ycoords", "Kcoords"].index(key)][None, :]
                    ref[i, 0] = h.create_dataset(f"#refs#/{key}_{i}", data=val).ref
        return p

    def test_no_sparse_mask_gap(self):
        # A pitch inferred from an intersection can be twice the acquired spacing.
        self.assertEqual(list(t.inspect(self.w, self.xyz, range(8), {i: 7.5 for i in range(8)})), [])

    def test_duplicate_reference(self):
        p = self.make()
        with h5py.File(p, "r+") as f:
            ds = f["spikeInfo/Waveform"]
            ds[1, 0] = ds[0, 0]
        with self.assertRaisesRegex(ValueError, "Aliased"):
            t.scan(p, None, None, None)

    def test_map_duplicate_and_incompatible_coordinates(self):
        p = self.base / "map.csv"
        for header, key in [
            ("session_index,site_1based,channel", "1,2,2\n1,2,3"),
            ("session_index,site_1based,channel,x_um", "1,2,2,150"),
        ]:
            p.write_text(header + "\n" + key + "\n")
            with self.assertRaises(ValueError):
                t.mapping(p, 8, self.xyz)


if __name__ == "__main__":
    unittest.main()
