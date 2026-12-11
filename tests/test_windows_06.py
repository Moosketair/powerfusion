from math import floor
import unittest

from test_availability import Availability, apparent, east
from test_longitudinal import Observed, FixtureClock


class WindowTests(unittest.TestCase):
    def test_receipt_phase_witness_from_a_physically_consistent_load(self):
        a = Availability(0)
        p = 9950
        rows = [(n, "apparent", 10000 + (n // 2) % 2, "VA") for n in range(0, 240, 2)]
        delays = (2.4, .15, .25, .3, .2, .3)
        rows += [(n + delays[n // 6 % 6], "energy", 100000 + floor(p * n / 3600), "Wh")
                 for n in range(1, 234, 6)]
        for row in sorted(rows):
            a.report(*row)
            if a.method == "adaptive_ratio":
                self.assertLessEqual(a.deadline, min(a.parameter_at, a.va_at) + 30)
                self.assertLessEqual(a.watts, a.va)
        self.assertGreater(a.counters["ratio_alternate_accepted"], 0)
        self.assertEqual(a.counters["inconsistent"], 0)
        a.advance(240)
        self.assertGreater(a.covered_s, 220.)

    def test_right_bound_and_quantum_do_not_move_on_alternate(self):
        a = Availability(0)
        apparent(a, 0, 10000)
        east(a, 2, 100)  # delayed oldest counter -> excess over apparent on this window
        east(a, 6, 115)
        east(a, 18, 147, received_at=17)
        self.assertEqual(a.counters["active_apparent_mismatch"], 1)
        self.assertEqual(a.counters["ratio_alternate_accepted"], 1)
        self.assertEqual(a.method, "adaptive_ratio")
        self.assertEqual(a.parameter_at, 17)
        self.assertEqual(a.deadline, 30)
        self.assertEqual(a.total_wh, 0)  # no repayment at acceptance

    def test_all_ratios_incompatible_no_repli_on_live_contradiction(self):
        clock = FixtureClock()
        a = Observed(0, 1, 0., clock=clock)
        for t in range(0, 121, 3):
            clock.up(a, t, "apparent", 1000 + t % 2, "VA")
            clock.up(a, t + .1, "energy", 10000 + 8 * t // 3, "Wh")
            self.assertIsNone(a.watts)
        self.assertGreater(a.counters["active_apparent_mismatch"], 0)
        self.assertEqual(a.counters["ratio_alternate_accepted"], 0)
        self.assertEqual(a.counters["east_fallback_accepted"], 0)
        self.assertEqual(a.total_wh, 0)
        o = a.observation
        self.assertEqual(o.telemetry.inconsistent["window_envelope"], o.telemetry.inconsistent["active_apparent_mismatch"])
        self.assertGreater(o.telemetry.window_causes_s["active_apparent_mismatch"], 0)
        self.assertIsNotNone(o.horizons.lifetime)
        self.assertEqual(o.horizons.lifetime.covered_s, 0.)
        self.assertTrue(o.horizons.lifetime.continuous)

    def test_dispute_clears_only_with_new_ratio_without_retroactive_energy(self):
        a = Availability(0)
        apparent(a, 0, 1000)
        east(a, 1, 100)
        east(a, 13, 135)
        self.assertTrue(a.ratio_disputed)
        east(a, 24, 164)
        self.assertIsNone(a.watts)
        apparent(a, 25, 12000)
        east(a, 27, 172)
        east(a, 39, 203)
        self.assertFalse(a.ratio_disputed)
        self.assertEqual(a.method, "adaptive_ratio")
        self.assertEqual(a.total_wh, 0.)
        a.advance(40)
        self.assertGreater(a.total_wh, 0.)

    def test_zero_sinsts_contradicts_positive_east_even_after_sinsts_expires(self):
        a = Availability(0)
        apparent(a, 0, 0)
        east(a, 1, 100)
        east(a, 13, 135)
        self.assertTrue(a.ratio_disputed)
        self.assertEqual(a.window_failure, "active_apparent_mismatch")
        east(a, 31, 185)
        self.assertIsNone(a.va)
        self.assertIsNone(a.watts)
        self.assertEqual(a.total_wh, 0.)
        apparent(a, 32, 12000)
        east(a, 34, 192)
        east(a, 45, 222)
        self.assertEqual(a.method, "adaptive_ratio")
        self.assertFalse(a.ratio_disputed)
        self.assertEqual(a.total_wh, 0.)

    def test_new_zero_area_contradiction_not_hidden_by_older_positive_window(self):
        a = Availability(0)
        apparent(a, 0, 12000)
        east(a, 1, 100)
        east(a, 14, 127)
        apparent(a, 15, 0)
        east(a, 16, 130)
        east(a, 28, 155)
        self.assertTrue(a.ratio_disputed)
        self.assertIsNone(a.watts)

    def test_coincident_positive_sinsts_adds_no_area_to_ending_window(self):
        for order in (("apparent", "energy"), ("energy", "apparent")):
            with self.subTest(order=order):
                a = Availability(0)
                apparent(a, 0, 12000)
                east(a, 1, 100)
                east(a, 14, 127)
                apparent(a, 15, 0)
                east(a, 16, 130)
                a.advance(28)
                before = a.total_wh
                values = {"apparent": (12001, "VA"), "energy": (141, "Wh")}
                for source in order:
                    a.report(28, source, *values[source])
                self.assertEqual(a.window_failure, "active_apparent_mismatch")
                self.assertTrue(a.ratio_disputed)
                self.assertIsNone(a.watts)
                a.advance(29)
                self.assertEqual(a.total_wh, before)

    def test_recovered_field_not_blamed_for_remaining_ratio_dispute(self):
        clock = FixtureClock()
        a = Observed(0, 1, 0., clock=clock)
        clock.up(a, 0, "apparent", 1000, "VA")
        clock.up(a, 1, "energy", 100, "Wh")
        clock.up(a, 13, "energy", 135, "Wh")
        clock.up(a, 14, "apparent", None, "VA")
        clock.up(a, 15, "apparent", 1001, "VA")
        self.assertEqual(a.status, "inconsistent_window")
        self.assertIsNone(a.watts)
        clock.up(a, 20)
        telemetry = a.observation.telemetry
        self.assertEqual(telemetry.causes_s["invalid_sinsts"], 1.)
        self.assertEqual(telemetry.window_causes_s["active_apparent_mismatch"], 6.)

    def test_two_late_latches_are_attributed_to_remaining_source_then_dispute(self):
        for first, last in (("apparent", "energy"), ("energy", "apparent")):
            with self.subTest(first=first):
                w = FixtureClock()
                a = Observed(0, 1, 0., clock=w)
                w.up(a, 0, "apparent", 1000, "VA")
                w.up(a, 1, "energy", 100, "Wh")
                w.up(a, 13, "energy", 135, "Wh")
                w.up(a, 14)
                a.reject_late_source(last)
                w.up(a, 15)
                a.reject_late_source(first)
                values = {"apparent": (1001, "VA"), "energy": (153, "Wh")}
                w.up(a, 16, first, *values[first])
                self.assertEqual(a.blocked, {last})
                self.assertEqual(a.status, "invalid_source")
                w.up(a, 20, last, *values[last])
                self.assertEqual(a.status, "inconsistent_window")
                self.assertFalse(a.blocked)
                self.assertIsNone(a.watts)
                w.up(a, 25)
                t = a.observation.telemetry
                self.assertEqual(t.causes_s["invalid_east_and_sinsts"], 1.)
                self.assertEqual(t.causes_s["invalid_east" if last == "energy" else "invalid_sinsts"], 4.)
                self.assertEqual(t.window_causes_s["active_apparent_mismatch"], 6.)

    def test_late_invalid_sinsts_cannot_reuse_old_points_or_start_fallback(self):
        a = Availability(0)
        apparent(a, 0, 1000)
        east(a, 1, 100)
        east(a, 14, 102)
        self.assertEqual(a.method, "adaptive_ratio")
        a.advance(15)
        committed = a.total_wh
        a.reject_late_source("apparent")
        self.assertEqual(a.status, "late_invalid_sinsts")
        self.assertFalse(a.points)
        east(a, 20, 107)
        east(a, 32, 110)
        apparent(a, 33, 1000)  # equal/cached sample is not recovery
        self.assertEqual(a.blocked, {"apparent"})
        self.assertIsNone(a.watts)
        self.assertEqual(a.total_wh, committed)

    def test_accumulated_east_outside_envelope_even_when_each_step_fits(self):
        a = Availability(0)
        for t in range(11):
            east(a, t, t * 11)
        self.assertIsNone(a.watts)
        self.assertEqual(a.window_failure, "east_window_envelope")
        self.assertEqual(a.counters["inconsistent"], 1)
        self.assertEqual(a.counters["window_reset_complete"], 1)

    def test_east_step_inclusive_fractional_and_exact_crossings(self):
        for addition, expected in (("110.10", None), ("110.10000000000000001", "east_step_envelope")):
            a = Availability(0, quantum=.05)
            east(a, 1., "100")
            east(a, 2., addition)
            self.assertEqual(a.window_failure, expected)

    def test_alternate_requires_continuous_apparent_and_minimum_age(self):
        a = Availability(30)
        a.points.extend([(10., 0, 0., 0.), (15., 30, 2., 10.), (21., 60, 12., 20.)])
        a.apparent_vah, a.apparent_covered_s = 100., 22.
        self.assertIsNone(a._alternate_ratio(90, 21.))
        a.apparent_covered_s = 25.
        self.assertEqual(a._alternate_ratio(90, 21.), (15., 60, 98.))


if __name__ == "__main__":
    unittest.main()
