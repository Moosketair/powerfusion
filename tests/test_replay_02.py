import json
from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
try:
    from replay_02 import Timeline, compare_common, errors, response
    from tic_observe import observe
finally:
    sys.path.remove(str(TOOLS))


class Replay02Tests(unittest.TestCase):
    def test_intersection_covers_every_reported_model(self):
        blocks = [(0, 300, 11), (300, 600, 12)]
        res = compare_common(blocks, {'old': {0: (1., 11), 1: (1., 12)},
                                      'candidate': {0: (1., 11), 1: (1., 12)},
                                      'ablation': {1: (2., 12)}})
        self.assertEqual({r['blocks'] for r in res.values()}, {1})
        self.assertEqual(len({r['windows_sha256'] for r in res.values()}), 1)
        self.assertEqual(res['ablation']['absolute_pct'], 200/12)
    def test_strict_common_window_excludes_partial_coverage(self):
        x = Timeline()
        x.set(10, 3600, 20)
        x.set(25, 1800, 40)
        x.set(45)
        self.assertEqual(errors(x, [(10, 40, 17), (25, 40, 10), (26, 30, 2)]),
                         {1: (-2.5, 10), 2: (0.0, 2)})

    def test_response_is_not_attributed_across_a_coverage_gap(self):
        x = Timeline()
        x.set(0, 100, 8)
        x.set(13, 400, 28)
        x.set(28)
        rows = [{'t': 0, 'src': 'va', 'v': 400}, {'t': 7, 'src': 'va', 'v': 800}]
        self.assertEqual(response(x, rows), {'trials': 1, 'delay_s': {'n': 0}})

    def test_tic_observation_does_not_export_other_topics_or_identifiers(self):
        payload = {'current_summ_delivered': 12345, 'apparent_power': 925, 'serial': 'private'}
        lines = []
        for i, topic, data in ((0, 'lab/Linky', payload), (1, 'lab/other', {'east': 'secret'}),
                               (2, 'lab/Linky', dict(payload, apparent_power=920))):
            lines.append(f"2000-01-01T10:00:0{i}Z MQTT publish: topic '{topic}', payload '{json.dumps(data)}'\n")
        res = observe(lines, 'lab/Linky')
        self.assertEqual(res['publications'], 2)
        self.assertEqual(res['east_sinsts_transitions'], {'sinsts_only': 1})
        self.assertNotRegex(json.dumps(res), 'private|secret|serial|12345|925|lab/')
