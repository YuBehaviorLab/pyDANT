"""Data-free checks for 38-site scores and the separate review snapshot."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from tools.verify_dant_audit import sha, window_edges
from window_scores import VERSION, update
from waveform_windows import METHOD


class WindowTests(unittest.TestCase):
    def test_unavailable_score_does_not_reuse_original(self):
        rows = [dict(UnitA='a', UnitB='b', Waveform_r='0.99', bayes=0.98)]
        result = update(rows, [(None, 0.8, 20, None)])[0]
        self.assertEqual(result['Waveform_method'], METHOD)
        self.assertEqual(result['Waveform_r'], '')
        self.assertEqual(result['P_same_38'], '')
        self.assertIsNone(result['bayes'])
        self.assertEqual(result['ACG_r'], '0.8')
        with self.assertRaises(ValueError):
            update(rows, [])

    def test_report_uses_new_scores_and_detects_changes(self):
        with TemporaryDirectory() as directory:
            app = Path(directory)
            selected = app / 'selected.csv'
            selected.write_text('UnitID\na\nb\n')
            rats = {name: dict(run='abc', edges=[dict(p=0.1)]) for name in ('RatB', 'RatA')}
            signature = hashlib.sha256(VERSION.encode())
            for name in sorted(rats):
                root = app / 'browser/cache' / name / 'windows_v1'
                root.mkdir(parents=True)
                (root / 'folds.npz').write_bytes(b'test')
                (root / 'metadata.json').write_text('{}')
                fit = root / 'model.json'
                fit.write_text(json.dumps(dict(version=VERSION, folds=sha(root / 'folds.npz'),
                                               library=sha(root / 'metadata.json'))))
                screen = root / 'screen.json'
                screen.write_text(json.dumps(dict(version=VERSION, model=sha(fit), original='old',
                                                  run='abc', selection=sha(selected), edges=[dict(p=0.97)])))
                signature.update(sha(screen).encode())
            policy = dict(version=VERSION, sha256=signature.hexdigest())
            layers = window_edges(app, 'old', policy, selected, rats)
            self.assertEqual(layers['RatA']['edges'][0]['p'], 0.97)
            self.assertEqual(rats['RatA']['edges'][0]['p'], 0.1)
            with self.assertRaises(ValueError):
                window_edges(app, 'wrong', policy, selected, rats)
            screen.write_text(screen.read_text().replace('0.97', '0.52'))
            with self.assertRaises(ValueError):
                window_edges(app, 'old', policy, selected, rats)
