"""Safety and timer checks for the experimental G replay only."""
from collections import Counter
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    from compare_g07 import PhaseG, floor_bound, timeline, ReplayClock
    from trial07 import phase_fixture, plateau, track
    from test_curves_07 import east, va
finally:
    sys.path.pop(0)


def running(step=2, **options):
    a = PhaseG(0., **options)
    for t in range(0, 301, 6):
        va(a, t, 1200 + (t//6) % 2)
        east(a, t, 1000 + t//6*step)
    return a


class PhaseTests(unittest.TestCase):
    def test_wait_then_observed_rise(self):
        a = running()
        w, due = a.watts, a.deadline
        east(a, 306, 1109)
        self.assertEqual((a.method, a.deadline, a.watts), ("awaiting_pair", 308, w))
        start = a.total_wh
        va(a, 307, 4800)
        self.assertAlmostEqual(a.total_wh, start + w/3600)
        self.assertEqual((a.method, a.deadline), ("phase_guard", due))
        self.assertTrue(a.ratio_disputed)
        self.assertAlmostEqual(a.watts, 4799.5)
        self.assertEqual(len(a.points), 1)
        self.assertEqual(len(a.roots), 1)
        self.assertIsNone(a.parameter_at)
        self.assertIsNone(a.local_at)
        for t in (313, 320, 329):
            va(a, t, 4800+t)
            self.assertEqual(a.deadline, due)
            self.assertLessEqual(a.watts, a.va)
        a.tick(330)
        self.assertIsNone(a.watts)
        self.assertIsNone(a.pending)
        va(a, 331, 4999)
        self.assertIsNone(a.watts)

    def test_no_new_calibration_until_fresh_ratio(self):
        a = running()
        east(a, 306, 1109)
        va(a, 307, 4800)
        east(a, 312, 1115)
        self.assertEqual(a.deadline, 330)
        self.assertTrue(a.ratio_disputed)
        east(a, 318, 1121)
        self.assertFalse(a.ratio_disputed)
        self.assertIsNone(a.pending)
        self.assertEqual(a.method, "adaptive_ratio")
        self.assertEqual(a.local_at, 318.)
        self.assertEqual(a.deadline, 337.)
        self.assertGreaterEqual(a.points[0][0], 306.)

    def test_repeated_conflict_disables_guard(self):
        a = running()
        east(a, 306, 1105)
        self.assertEqual(a.method, "phase_guard")
        for t in range(312, 480, 6):
            va(a, t, 1200+t%5)
            east(a, t, 1105+5*((t-306)//6))
            if t >= 318:
                self.assertIsNone(a.watts)
                self.assertIsNone(a.pending)
        self.assertTrue(a.ratio_disputed)

    def test_wait_never_renewed_by_equal_or_cached_input(self):
        a = running()
        east(a, 306, 1109)
        va(a, 307, 1200)
        va(a, 307.2, 1200, sample_at=307.1)
        va(a, 307.4, 4800, cached=True)
        self.assertEqual(a.deadline, 308)
        a.advance(308)
        self.assertIsNone(a.watts)
        va(a, 308.001, 4800)
        self.assertIsNone(a.watts)

    def test_wait_boundary_and_rejected_late_va(self):
        for arrival, stamp, val, allowed in ((308., 308., 4800, True),
                                              (308.01, 308., 4800, False),
                                              (307., 305.9, 500, False),
                                              (307., 307., 1201, False)):
            a = running()
            east(a, 306, 1109)
            va(a, arrival, val, received_at=stamp)
            self.assertEqual(a.watts is not None, allowed)
            if allowed:
                self.assertEqual(a.deadline, 330.)

    def test_prior_spikes_excluded_from_all_new_fits(self):
        for jump in (15, 29):
            a = running(step=1)
            for t in range(306, 427, 6):
                va(a, t, 1200+(t//6)%2)
                east(a, t, 1000+jump+t//6)
                if t < 318:
                    self.assertIsNone(a.watts)
                else:
                    self.assertAlmostEqual(a.watts, 600., delta=1.)
                self.assertGreaterEqual(a.points[0][0], 306.)

    def test_previous_9000w_8000va_witness(self):
        a = PhaseG(0.)
        for t in range(0, 511, 6):
            va(a, t, 8000 + (t//6) % 2)
            east(a, t, 1000+min(t,300)//6+15*(max(t-300,0)//6))
            if 354 <= t < 378:
                self.assertLessEqual(a.deadline or 0., 378.)
            if t >= 378:
                self.assertIsNone(a.watts)
        self.assertTrue(a.ratio_disputed)

    def test_loss_zero_or_invalid_immediately_stops_hold(self):
        for confirm in (True, False):
            for fault in ("zero", "loss", "invalid", "reset", "clock", "binding", "late", "jump"):
                with self.subTest(fault=fault, confirm=confirm):
                    a = running()
                    east(a, 306, 1109)
                    if confirm:
                        va(a, 306.5, 4900)
                    if fault == "zero":
                        va(a, 307, 0)
                    elif fault == "loss":
                        va(a, 307, None)
                    elif fault == "invalid":
                        east(a, 307, float("nan"))
                    elif fault == "reset":
                        east(a, 307, 20)
                    elif fault == "clock":
                        a.advance(305)
                    elif fault == "binding":
                        a.invalidate(307, "source_binding_changed")
                    elif fault == "late":
                        a.reject_late_source("apparent")
                    else:
                        east(a, 307, 1300)
                    self.assertIsNone(a.pending)
                    self.assertIsNone(a.watts)
                    done = a.total_wh
                    a.tick(370)
                    self.assertEqual(done, a.total_wh)

    def test_invalid_inputs_cannot_seed_a_guard(self):
        rows, _, _ = phase_fixture(10000, 12345, fault=True)
        a, _, _ = timeline(PhaseG, rows, 1800)
        self.assertEqual(a.covered_s, 0.)
        self.assertEqual(a.total_wh, 0.)
        self.assertFalse(a.counters["pending_pair"])

    def test_east_timer_is_prospective_and_bounded(self):
        a = running(step=1)
        east(a, 312, 1052)
        w, total = a.watts, a.total_wh
        self.assertEqual(a.deadline, 330.)
        a.tick(331.5)
        self.assertAlmostEqual(a.total_wh, total+18*w/3600.)
        self.assertEqual(a.method, "east_mean")
        self.assertAlmostEqual(a.watts, 600.)
        self.assertEqual(a.deadline, 342)
        a.tick(400)
        self.assertIsNone(a.watts)
        self.assertAlmostEqual(a.total_wh, total+(18*w+10.5*600)/3600.)

    def test_stale_east_or_disabled_fallback(self):
        for fallback, when in ((False, 330.), (True, 342.), (True, 350.)):
            a = running(step=1, fallback=fallback)
            east(a, 312, 1052)
            a.tick(when)
            self.assertIsNone(a.watts)

    def test_timer_does_not_replace_too_different_mean(self):
        a = running(step=1)
        va(a, 301, 2500)
        east(a, 312, 1052)
        a.tick(331)
        self.assertIsNone(a.watts)

    def test_low_load_and_coincident_timeline(self):
        for w in (75, 150):
            t = plateau(w)[0]
            a, line, _ = timeline(PhaseG, t, 1800)
            self.assertEqual(a.method, "east_mean")
            self.assertEqual(line.integral(1800), track(PhaseG, t, 1800)[1].integral(1800))

    def test_fractional_clock_and_fifo_integrals(self):
        a = PhaseG(0., .1)
        for i in range(610):
            t = i+0.125
            va(a, t, 1400+i%3)
            east(a, t, (10000+3*i)/10)
            self.assertEqual(len(a.points), len(a.roots))
            if a.watts is not None:
                self.assertTrue(0 <= a.watts <= a.va)
                self.assertLessEqual(a.deadline, t+30.)

    def test_analytic_lower_bound_without_double_count(self):
        rows = [(0,"se",100),(0,"sv",500),(1000,"e",101),(10000,"e",102),
                (50000,"v",None),(60000,"v",600),(70000,"v",620),
                (71000,"e",108),(81000,"e",110)]
        bounds = floor_bound((2, 10000, 120000, rows))
        self.assertEqual(bounds["invalid_until_eligible_s"], 31.)
        self.assertEqual(bounds["unrefreshed_east_s"], 19.)
        self.assertEqual(bounds["total_s"], 50.)

    def test_bounded_weight_and_proportional_floor(self):
        a = PhaseG(0.)
        a.va = 1000.
        for f in (.1, .3, .6, .95, 1.):
            for c in (0., 200., 500., 800., 5000.):
                out = a._power(f, c)
                base = max(.5*f*a.va, a.va-c)
                self.assertLessEqual(abs(out-base), abs(f*a.va-base)+1e-8)
                self.assertTrue(0. <= out <= a.va)
                if base >= 500.:
                    self.assertEqual(out, base)

    def test_scoring_boundary_cannot_cancel_delayed_callback(self):
        def simulate(boundaries):
            a = running(step=1)
            east(a, 312, 1052)
            clock = ReplayClock(1.5)
            gaps = []
            times = Counter()
            for boundary in boundaries:
                snapshot = clock(a, boundary, gaps, times, True, True)
            self.assertEqual(a.counters["east_on_timer"], 1)
            self.assertEqual(gaps, [[330., 331.5]])
            self.assertAlmostEqual(times["east_mean"], 8.5)
            self.assertEqual(a.deadline, 342.)
            a.advance(340.)
            self.assertAlmostEqual(snapshot[0], a.total_wh)
            self.assertAlmostEqual(snapshot[1], a.covered_s)
            return snapshot
        self.assertEqual(simulate([340.]), simulate([319., 330., 330.5, 331., 331.5, 340.]))
