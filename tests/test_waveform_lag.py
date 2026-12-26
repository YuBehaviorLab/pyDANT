"""Regression tests for waveform shifts in both tracking stages."""
import contextlib
import io
from pathlib import Path
import tempfile
import unittest

import numpy as np

from pyDANT.IterativeClustering import computeAllSimilarityMatrix, computeWaveformSimilarityMatrix


def run_matrix(waves, sites=3, **settings):
    cfg = dict(waveformCorrection=dict(n_nearest_channels=sites, **settings))
    xy = np.c_[np.arange(waves.shape[1]), np.zeros(waves.shape[1])]
    with contextlib.redirect_stderr(io.StringIO()):
        return computeWaveformSimilarityMatrix(cfg, waves, xy, return_lags=True)


def oracle(waves, i, j, channels, limit):
    """Compare without matrix operations. Preserve the original maximum over windows."""
    samples = waves.shape[2]
    result = []
    for t in range(waves.shape[3]):
        for a in (i, j):
            peak = np.ptp(waves[a, :, :, t], axis=1).argmax()
            ids = np.argsort(abs(np.arange(waves.shape[1]) - peak))[:channels]
            for shift in range(-limit, limit + 1):
                x = waves[i, ids, limit:samples-limit, t]
                y = waves[j, ids, limit-shift:samples-limit-shift, t]
                result.append((np.corrcoef(x.ravel(), y.ravel())[0, 1], shift))
    return max(result, key=lambda item: (item[0], -abs(item[1])))


class WaveformLag(unittest.TestCase):
    def setUp(self):
        self.rng = np.random.default_rng(73)

    def test_native_setting_and_run_snapshot(self):
        from pyDANT import waveformLagSamples
        from pyDANT.Runner import _tracking_settings
        original = {"waveformCorrection": {"n_nearest_channels": 38}}
        self.assertEqual(waveformLagSamples(original), 2)
        with contextlib.redirect_stdout(io.StringIO()):
            settings = _tracking_settings(original)
        self.assertNotIn("max_lag_samples", original["waveformCorrection"])
        self.assertEqual(settings["waveformCorrection"]["max_lag_samples"], 2)
        settings["waveformCorrection"]["max_lag_samples"] = 0
        self.assertEqual(waveformLagSamples(settings, 64), 0)

    def test_known_shifts_avoid_wrap(self):
        base = self.rng.normal(size=(3, 64))
        for lag in range(-2, 3):
            b = np.zeros_like(base)
            b[:, 2-lag:62-lag] = base[:, 2:62]
            # Very different values in the discarded edges.
            b[:, :2-lag] = -43
            b[:, 62-lag:] = 106
            x = np.stack([base, b])
            initial = x.copy()
            r, shifts = run_matrix(x)
            self.assertEqual(shifts[0, 1], lag)
            self.assertEqual(shifts[1, 0], -lag)
            self.assertAlmostEqual(r[0, 1], 6., places=6)
            np.testing.assert_array_equal(x, initial)

    def test_shared_shift_channels_templates_and_legacy(self):
        x = self.rng.normal(size=(7, 6, 28, 2))
        # Different contacts disagree on the best lag. Do not optimize them separately.
        x[1, 0, 2:, 0] = x[0, 0, :-2, 0]
        x[1, 1, :-2, 0] = x[0, 1, 2:, 0]
        for limit in (0, 1, 2):
            z, shifts = run_matrix(x, max_lag_samples=limit)
            np.testing.assert_array_equal(z, z.T)
            np.testing.assert_array_equal(shifts, -shifts.T)
            self.assertTrue(np.all(np.isinf(np.diag(z))))
            for i, j in zip(*np.triu_indices(len(x), 1)):
                r, shift = oracle(x, i, j, 3, limit)
                self.assertAlmostEqual(np.tanh(z[i, j]), r)
                self.assertEqual(shifts[i, j], shift)

    def test_coverage_flat_sign_and_configuration(self):
        x = self.rng.normal(size=(2, 3, 12))
        x[0] = 0
        z, lag = run_matrix(x)
        self.assertEqual((z[0, 1], lag[0, 1]), (0, 0))
        x[0] = np.arange(12)
        x[1] = -x[0]
        self.assertLess(run_matrix(x)[0][0, 1], -5.99)
        np.testing.assert_array_equal(run_matrix(np.ones((1, 1, 8)), 1)[1], [[0]])
        for bad in (-1, 1.5, True, 6):
            with self.assertRaisesRegex(ValueError, 'max_lag_samples'):
                run_matrix(x, max_lag_samples=bad)

    def test_saved_result_is_used_in_feature_stack(self):
        with tempfile.TemporaryDirectory() as folder:
            x = self.rng.normal(size=(2, 3, 64))
            x[1, :, :-2] = x[0, :, 2:]
            root = Path(folder)
            np.save(root / 'isi.npy', np.zeros((2, 4)))
            np.save(root / 'channel_locations.npy', np.c_[np.arange(3), np.zeros(3)])
            cfg = dict(path_to_data=folder, output_folder=folder,
                       waveformCorrection=dict(n_nearest_channels=3))
            with contextlib.redirect_stderr(io.StringIO()):
                stack, names = computeAllSimilarityMatrix(cfg, x, ['Waveform'])
                np.testing.assert_allclose(stack[:, :, names.index('Waveform')], 6)
                np.testing.assert_array_equal(np.load(root / 'waveform_lag_samples.npy'),
                                              [[0, 2], [-2, 0]])
                computeAllSimilarityMatrix(cfg, x, [])
                np.testing.assert_array_equal(np.load(root / 'waveform_lag_samples.npy'), 0)
