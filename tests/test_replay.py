import csv
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class ReplayTests(unittest.TestCase):
    def replay(self, samples, quantum, *, version=2, wrapped=True):
        body = {'format': f'powerfusion-observations-v{version}', 'samples': samples, 'quantum_wh': quantum}
        with tempfile.TemporaryDirectory() as name:
            fixture = Path(name) / 'diagnostics.json'
            fixture.write_text(json.dumps({'data': body} if wrapped else body))
            csv_text = subprocess.check_output(
                [sys.executable, ROOT / 'tools/benchmark.py', '--diagnostics', fixture],
                text=True, stderr=subprocess.STDOUT,
            )
        return {r['mode']: r for r in csv.DictReader(csv_text.splitlines())}

    def test_change_of_segment_prevents_block_across_outage_and_missing_truth_stays_blank(self):
        rows = [{'timestamp': t, 'east_wh': t, 'sinsts_va': 4500} for t in range(0, 321, 5)]
        legacy = self.replay(rows, 1, version=1, wrapped=False)
        segmented = self.replay([dict(row, segment=i//32) for i, row in enumerate(rows)], 1)
        for mode, result in segmented.items():
            self.assertEqual(legacy[mode]['blocks'], '1')
            self.assertEqual(result['blocks'], '0')
            self.assertEqual(result['mae_w'], '')
            self.assertEqual(result['p95_w'], '')

    def test_diagnostics_quantum_is_used(self):
        rows = [{'timestamp': t, 'east_wh': t*.03, 'sinsts_va': 180 if t < 80 else 900, 'segment': 0}
                for t in range(0, 601, 5)]
        q1, q10 = self.replay(rows, 1), self.replay(rows, 10)
        self.assertEqual(q1['fixed'], q10['fixed'])
        self.assertNotEqual(q1['adaptive']['block_error_pct'], q10['adaptive']['block_error_pct'])

    def test_v2_without_segment_does_not_fall_back_to_legacy(self):
        rows = [{'timestamp': t, 'east_wh': t, 'sinsts_va': 4500} for t in (0, 5)]
        for invalid in ({}, {'segment': None}, {'segment': -1}, {'segment': True}):
            with self.subTest(invalid=invalid), self.assertRaises(subprocess.CalledProcessError) as err:
                # Only one row lacks a valid segment; the whole export is rejected.
                self.replay([dict(rows[0], segment=0), dict(rows[1], **invalid)], 1)
            self.assertEqual(err.exception.returncode, 2)
            self.assertIn('v2 diagnostics require a non-negative integer segment', err.exception.output)
