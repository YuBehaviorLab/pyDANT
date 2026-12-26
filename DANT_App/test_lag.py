"""Test lag selection, engine capability checks, and replay metadata."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import jobs
from pipeline import engine_settings


class LagSelection(unittest.TestCase):
    def test_config(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "pyDANT").mkdir()
            module = root / "pyDANT/IterativeClustering.py"
            template = root / "settings.json"
            template.write_text(
                json.dumps(
                    dict(
                        waveformCorrection=dict(
                            n_nearest_channels=38, max_lag_samples=2, bad_channel_mode="repair"
                        ),
                        spikeLocation=dict(n_nearest_channels=20),
                        motionEstimation={},
                    )
                )
            )
            self.assertIsNone(jobs.lag_default(root))
            with self.assertRaises(ValueError):
                jobs.selected_lag(2, None)
            module.write_text("def waveformLagSamples(settings): pass")
            default = jobs.lag_default(root)
            self.assertEqual(default, 2)
            self.assertEqual(jobs.selected_lag(None, default), 2)
            for bad in [False, -1, 0.5, "3", "1.5"]:
                with self.assertRaises(ValueError):
                    jobs.selected_lag(bad, default)
            files = {"20250101": ["a"], "20250102": ["b"]}
            with patch.object(jobs, "array_list", return_value=files), patch.object(
                jobs, "engine", return_value=root
            ):
                for lag in [0, 1, 2]:
                    cfg = jobs.configuration(
                        dict(dates=list(files), rat="Test", max_lag_samples=str(lag))
                    )
                    self.assertEqual(cfg["max_lag_samples"], lag)
                    settings = engine_settings(template, root, True, False, cfg["max_lag_samples"])
                    self.assertEqual(settings["waveformCorrection"]["max_lag_samples"], lag)
                    self.assertEqual(settings["waveformCorrection"]["bad_channel_mode"], "off")
                    self.assertEqual(cfg["qc"], "repair")
            jobs.notebook(root)
            self.assertIn("max_lag_samples", (root / "run.ipynb").read_text())
