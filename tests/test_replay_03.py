from pathlib import Path
import sys
import unittest

TOOLS = Path(__file__).resolve().parents[1] / "tools"
sys.path.insert(0, str(TOOLS))
try:
    from replay_03 import Timeline, cadence, exact_scores, new_engine, responses, synthetic_feed, trace
finally:
    sys.path.remove(str(TOOLS))


class Replay03Tests(unittest.TestCase):
    def test_exact_common_fractional_windows_and_independent_oracle(self):
        baseline, candidate = Timeline(), Timeline()
        baseline.set(.25, 100, 1.5)
        candidate.set(.75, 200, 1.75)
        for timeline in (baseline, candidate):
            timeline.set(2.)
        common = exact_scores([100, 200], {"old": baseline, "new": candidate})
        self.assertEqual(common["old"]["coverage_pct"], 37.5)
        self.assertEqual(common["new"]["coverage_pct"], 37.5)
        self.assertAlmostEqual(common["old"]["mae_w"], 50. / .75)
        self.assertAlmostEqual(common["new"]["signed_wh"], 25. / 3600.)

    def test_no_cadence_update_when_same_time_batch_ends_unavailable(self):
        engine = new_engine("bounded_east", 0)
        reports = [(0., "energy", 0, None, "sample"), (12., "energy", 2, None, "sample"),
                   (24., "energy", 4, None, "sample"), (24., "apparent", None, None, "unavailable")]
        timeline = trace(engine, synthetic_feed(engine, reports, False), 36.)
        self.assertEqual(timeline.updates, [(12., 42.)])
        self.assertEqual(cadence(timeline), {"intervals": 0})

    def test_response_reports_censoring_and_prior_abstention(self):
        x = Timeline()
        x.set(13, 200, 16)
        x.set(16)
        actual = responses(x, [(10, 0, 200), (18, 200, 300)], 21)
        self.assertEqual(actual["delays_s"], [3])
        self.assertEqual(actual["no_prior_output"], 2)
        self.assertEqual(actual["censored"], 1)
