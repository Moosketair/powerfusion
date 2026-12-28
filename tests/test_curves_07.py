"""Pure lab tests. No HA or private pilot data needed."""
import math
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
try:
    from trial07 import MODELS, CurveAvailability, evaluate, old_mask, parse, phase_fixture, plateau, track
finally:
    sys.path.pop(0)


def east(engine, t, value, **kw):
    engine.report(t, "energy", value, "Wh", **kw)


def va(engine, t, value, **kw):
    engine.report(t, "apparent", value, "VA", **kw)


def baseline(curve="G", end=120, wh_step=1):
    engine = MODELS[curve](0.)
    for t in range(0, end+1, 6):
        va(engine, t, 1200 + (t//6) % 2)
        east(engine, t, 1000 + (t//6)*wh_step)
    return engine


class Curves07(unittest.TestCase):
    def test_unknown_curve_rejected(self):
        with self.assertRaises(ValueError):
            CurveAvailability(0, curve="learned")

    def test_fixed_va_cold_start_and_low_load(self):
        for m in ("G", "H"):
            for p, duration in [(150, 1680), (75, 1050)]:
                engine, line, _ = track(MODELS[m], plateau(p)[0], 1800)
                self.assertAlmostEqual(line.integral(1800)[1] - line.integral(120)[1], duration)
                self.assertEqual(engine.method, "east_mean")
                self.assertAlmostEqual(engine.watts, p)
                self.assertIsNone(engine.va)

    def test_actual_formulas_with_constant_apparent(self):
        for m in ("G", "H"):
            a = MODELS[m](0.)
            for t in range(0, 121, 6):
                va(a, t, 1600, sample_at=t)
                east(a, t, 1000 + t//6*2)
            self.assertAlmostEqual(a.watts, 1200.)
            before = a.total_wh
            va(a, 120, 4000)
            self.assertAlmostEqual(a.watts, 3600. if m == "G" else 4000. - 10.*math.sqrt(4000.))
            self.assertEqual(a.total_wh, before)
            va(a, 121, 100)
            self.assertAlmostEqual(a.watts, 37.5)

    def test_no_expiry_extension_or_interpolation(self):
        for m in ("G", "H"):
            a = baseline(m, wh_step=1)
            t = a.deadline
            self.assertEqual(t, 150)
            va(a, 145, 1200)
            east(a, 146, 1020)
            va(a, 147, 1000, cached=True)
            self.assertEqual(a.deadline, t)
            a.advance(t)
            self.assertIsNone(a.watts)
            before = a.total_wh
            a.advance(600)
            self.assertEqual(before, a.total_wh)
            east(a, 601, 1040)
            self.assertIsNone(a.watts)
            self.assertEqual(len(a.roots), 1)
            self.assertEqual(before, a.total_wh)

    def test_explicit_loss_blocks_mean_and_invalidates_curve(self):
        for m in ("G", "H"):
            a = baseline(m, wh_step=1)
            va(a, 121, None)
            self.assertIsNone(a.correction)
            self.assertFalse(a.roots)
            before = a.total_wh
            for t in (125, 140, 155):
                east(a, t, 1000+t//6)
                self.assertIsNone(a.watts)
            va(a, 156, 1001)
            east(a, 157, 1030)
            east(a, 169, 1032)
            self.assertIsNotNone(a.watts)
            self.assertEqual(before, a.total_wh)

    def test_counter_drop_clock_and_rebind(self):
        for m in ("G", "H"):
            a = baseline(m, wh_step=1)
            east(a, 121, 100)
            self.assertEqual(a.status, "counter_reset")
            self.assertEqual(len(a.points), len(a.roots))
            self.assertIsNone(a.correction)
            self.assertFalse(a.advance(119))
            self.assertEqual(a.status, "clock_fault")
            self.assertEqual(a.root_hours, 0)
            a.invalidate(122, "source_binding_changed")
            self.assertEqual(a.blocked, {"energy", "apparent"})

    def test_no_positive_output_from_unproven_zero(self):
        for m in ("G", "H"):
            a = baseline(m, wh_step=1)
            va(a, 121, 0)
            self.assertIsNone(a.watts)
            va(a, 122, 0, sample_at=122.)
            self.assertEqual(a.watts, 0.)
            east(a, 123, 1021)
            east(a, 136, 1030)
            self.assertIsNone(a.watts)
            self.assertTrue(a.ratio_disputed)

    def test_explicit_contradiction_never_backfilled(self):
        for m in ("G", "H"):
            rows, truth, _ = phase_fixture(10000, 12345, fault=True)
            a, _, _ = track(MODELS[m], rows, len(truth))
            self.assertEqual(a.total_wh, 0)
            self.assertEqual(a.covered_s, 0)
            self.assertTrue(a.ratio_disputed)

    def test_mismatch_after_good_epoch(self):
        for m in ("G", "H"):
            a = baseline(m, end=300, wh_step=1)
            east(a, 306, 1080)  # far beyond 1200 VA, but below the EAST step envelope
            self.assertIsNone(a.watts)
            self.assertTrue(a.ratio_disputed)
            self.assertEqual(a.counters["phase_screen_refused"], 1)
            self.assertEqual(a.counters["retry_muted"], 1)
            before = a.total_wh
            for i in range(1, 7):
                va(a, 306+i*6, 1200+i)
                east(a, 306+i*6, 1080+i*30)
                self.assertIsNone(a.watts)
            self.assertEqual(a.total_wh, before)
            self.assertTrue(a.ratio_disputed)
            self.assertGreater(a.counters["window_reset_complete"], 0)

    def test_restore_only_total(self):
        for m in ("G", "H"):
            a = baseline(m, wh_step=1)
            a.stop(122)
            fresh = MODELS[m](150., total_wh=a.total_wh)
            self.assertIsNone(fresh.watts)
            self.assertIsNone(fresh.correction)
            self.assertFalse(fresh.points)
            self.assertEqual(fresh.total_wh, a.total_wh)

    def test_late_invalid_and_index_spike(self):
        for m in ("G", "H"):
            a = baseline(m, wh_step=1)
            east(a, 121, 1100)
            self.assertEqual(a.window_failure, "east_step_envelope")
            self.assertFalse(a.watts)
            a.reject_late_source("energy")
            self.assertFalse(a.points)
            self.assertIsNone(a.local_at)
            self.assertIn("energy", a.blocked)

    def test_fifo_alignment_and_limits(self):
        for m in ("G", "H"):
            a = MODELS[m](0.)
            for i in range(1500):
                va(a, i, 5000+i%2)
                east(a, i, 1000+i)
                self.assertEqual(len(a.points), len(a.roots))
                self.assertLessEqual(len(a.points), 256)
                if i > 30:
                    self.assertTrue(0 < a.watts <= a.va)
                    self.assertLessEqual(a.deadline, min(a.parameter_at, a.va_at)+30.)
            self.assertAlmostEqual(a.watts, 3600., delta=1.)

    def test_parser_refuses_malformed_input(self):
        for raw in ("", "0 e 3", "# 0 0 12", "# 0 0 300000\n1 x 5", "# 0 0 300000\n2 v 1\n1 v 3"):
            with self.assertRaises(ValueError):
                parse(raw)

    def test_mask_and_gap_boundaries(self):
        rows = [(0,"se",100),(0,"sv",300),(100000,"e",101),(305000,"e",103)]
        self.assertEqual(old_mask(0, 0, rows), {0, 1})
        self.assertFalse(old_mask(2, 0, rows))
        for m in MODELS:
            data, east_wh, gaps, *_ = evaluate(MODELS[m], (2, 100000, 700000, rows))
            self.assertEqual(east_wh, 2)
            self.assertEqual(sum(r[3] for r in data), sum(gaps))
            self.assertEqual(gaps, [205., 365.])

    def test_isolated_spike_not_reused_for_shape(self):
        for m in ("G", "H"):
            for jump in (15, 29):
                a = baseline(m, end=300)
                for t in range(306, 427, 6):
                    va(a, t, 1200 + (t//6) % 2)
                    east(a, t, 1000 + jump + t//6)
                    if t < 318:
                        self.assertIsNone(a.watts)
                    else:
                        self.assertAlmostEqual(a.watts, 600., delta=1.)
                    self.assertEqual(len(a.points), len(a.roots))
                    self.assertGreaterEqual(a.points[0][0], 306.)

    def test_alternate_age_and_unqualified_shape(self):
        for m in ("G", "H"):
            for stop, expected, deadline in ((180, "long_alternate", 330.),
                                             (240, "medium_alternate", 330.)):
                a = MODELS[m](0.)
                e = 1000
                for t in range(0, 301, 6):
                    e += 1 if t <= stop else 2
                    va(a, t, 1200 + (t//6) % 2)
                    east(a, t, e)
                va(a, 306, 1201)
                east(a, 306, e+5)
                self.assertEqual(a.counters[expected], 1)
                self.assertEqual(a.deadline, deadline)
                if stop == 180:
                    self.assertIsNone(a.correction)
                    self.assertEqual(a.method, "adaptive_ratio")
                    self.assertEqual(a.counters["shape_refused"], 1)
                a.advance(deadline)
                self.assertIsNone(a.watts)

    def test_medium_and_long_cannot_chain_on_9000w_8000va(self):
        for m in ("G", "H"):
            a = MODELS[m](0.)
            for t in range(0, 511, 6):
                va(a, t, 8000 + (t//6) % 2)
                east(a, t, 1000 + min(t, 300)//6 + 15*(max(t-300, 0)//6))
                if 354 <= t < 378:
                    self.assertLessEqual(a.deadline or 0., 378.)
                if t >= 378:
                    self.assertIsNone(a.watts)
            self.assertTrue(a.ratio_disputed)
