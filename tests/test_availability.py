import importlib
from pathlib import Path
import sys
import types
import unittest

name = "powerfusion_availability_test"
pkg = types.ModuleType(name)
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / "custom_components/powerfusion")]
sys.modules[name] = pkg
Availability = importlib.import_module(name + ".availability").Availability


def east(a, t, wh, **kw):
    a.report(t, "energy", wh, "Wh", **kw)


def apparent(a, t, va, **kw):
    a.report(t, "apparent", va, "VA", **kw)


class AvailabilityTests(unittest.TestCase):
    def test_distinct_field_evidence_and_unproven_equality(self):
        a = Availability(0)
        apparent(a, 0, 1000)
        east(a, 1, 0)
        apparent(a, 9, 1001)
        east(a, 12, 2)
        self.assertEqual((a.method, a.deadline), ("adaptive_ratio", 39.))
        apparent(a, 35, 1001)
        east(a, 36, 2)
        apparent(a, 38, 1010, cached=True)
        self.assertEqual(a.deadline, 39.)
        a.advance(39)
        self.assertIsNone(a.watts)
        self.assertEqual(a.covered_s, 27.)
        self.assertEqual(a.counters["apparent_unproven_equal"], 1)
        self.assertEqual(a.counters["apparent_cached"], 1)

    def test_adapter_equality_without_session_value_is_not_evidence(self):
        a = Availability(0)
        apparent(a, 1, 1000, observed_equal=True)
        east(a, 2, 0)
        east(a, 14, 2)
        self.assertIsNone(a.va)
        self.assertEqual((a.method, a.deadline), ("east_mean", 44.))
        self.assertEqual(a.counters["apparent_unproven_equal"], 1)

    def test_trusted_equal_va_renews_from_sample_and_equal_east_does_not(self):
        a = Availability(0)
        apparent(a, 1, 1000, sample_at=0)
        east(a, 2, 1, sample_at=1)
        east(a, 13, 3, sample_at=12)
        self.assertEqual(a.deadline, 30)
        apparent(a, 27, 1000, sample_at=26)
        east(a, 30, 3, sample_at=29)
        self.assertEqual(a.deadline, 42.)
        for t, sample_at in ((31, 26), (32, 29), (33, 34), (34, float("nan"))):
            apparent(a, t, 2100, sample_at=sample_at)
        self.assertEqual(a.counters["apparent_rejected_proof"], 4)
        self.assertEqual(a.counters["east_proven_no_progress"], 1)
        a.advance(42)
        self.assertIsNone(a.watts)

    def test_apparent_proof_cannot_predate_a_newer_observation_or_cut(self):
        a = Availability(0)
        apparent(a, 3, 1000, received_at=2.5)
        apparent(a, 4, 1020, sample_at=2.3)
        self.assertEqual(a.va, 1000.)
        a.invalidate(4, "cut")
        apparent(a, 5, 1050, sample_at=3.8)
        self.assertIsNone(a.va)
        self.assertIsNone(a.deadline)

    def test_zero_needs_current_apparent_evidence(self):
        a = Availability(0)
        apparent(a, 0, 0)
        self.assertIsNone(a.watts)
        apparent(a, 2, 0, sample_at=1)
        self.assertEqual((a.method, a.watts, a.deadline), ("zero_apparent", 0., 31.))
        apparent(a, 30, 0)
        a.advance(31)
        self.assertIsNone(a.watts)
        self.assertEqual(a.covered_s, 29.)
        self.assertEqual(a.total_wh, 0.)

    def test_east_can_use_long_history_but_not_extend_a_hold(self):
        a = Availability(0)
        apparent(a, 0, 150)
        east(a, 0, 100)
        east(a, 60, 101)
        self.assertIsNone(a.watts)
        east(a, 120, 102)
        self.assertEqual((a.method, a.watts, a.deadline), ("east_mean", 60., 150.))
        east(a, 149, 102)
        a.advance(151)
        self.assertIsNone(a.watts)
        self.assertEqual(a.total_wh, .5)
        east(a, 501, 103)
        self.assertIsNone(a.watts)
        self.assertEqual(a.total_wh, .5)

    def test_live_cap_and_no_implicit_switch_after_cap_expires(self):
        a = Availability(0)
        east(a, 0, 0)
        apparent(a, 11, 250)
        east(a, 20, 2)
        self.assertEqual((a.method, a.watts, a.deadline), ("east_mean", 250., 41.))
        a.advance(42)
        self.assertIsNone(a.watts)
        east(a, 43, 4)
        self.assertEqual(a.method, "east_mean")
        self.assertAlmostEqual(a.watts, 3600. * 4 / 43)
        self.assertAlmostEqual(a.total_wh, 21. * 250 / 3600.)

    def test_apparent_gap_can_never_be_used_as_continuous_ratio(self):
        a = Availability(0, fallback=False)
        apparent(a, 0, 10_000)
        east(a, 1, 0)
        a.advance(40)
        apparent(a, 40, 1000)
        east(a, 43, 3)
        self.assertIsNone(a.watts)
        east(a, 57, 5)
        self.assertEqual(a.method, "adaptive_ratio")

    def test_explicit_loss_blocks_fallback_until_new_evidence_for_lost_field(self):
        a = Availability(0)
        apparent(a, 1, 1000)
        east(a, 2, 0)
        east(a, 14, 2)
        p = a.watts
        apparent(a, 15, None)
        apparent(a, 16, 1000)
        east(a, 21, 4)
        east(a, 32, 6)
        self.assertEqual(a.status, "invalid_source")
        self.assertIsNone(a.watts)
        apparent(a, 33, 900, cached=True)
        self.assertIsNone(a.watts)
        apparent(a, 34, 900)
        east(a, 35, 8)
        self.assertIsNone(a.watts)
        east(a, 46, 10)
        self.assertEqual(a.method, "adaptive_ratio")
        self.assertAlmostEqual(a.total_wh, p / 3600.)
        self.assertIsNone(a.control)

    def test_invalid_jump_cuts_both_mean_and_ratio(self):
        a = Availability(0)
        east(a, 1, 1000)
        east(a, 13, 1002)
        self.assertEqual(a.method, "east_mean")
        east(a, 14, 1020)
        self.assertEqual(a.status, "inconsistent_window")
        self.assertIsNone(a.watts)
        east(a, 15, 5)
        self.assertEqual(a.status, "counter_reset")
        self.assertIsNone(a.watts)
        self.assertEqual(a.covered_s, 1.)

    def test_meter_rebinding_requires_new_evidence_from_both_channels(self):
        a = Availability(0)
        apparent(a, 1, 1000)
        east(a, 2, 0)
        east(a, 14, 2)
        self.assertIsNotNone(a.watts)
        a.invalidate(15, "source_binding_changed")
        for t, value in ((16, 3), (30, 5), (45, 7)):
            east(a, t, value)
        self.assertIsNone(a.watts)
        self.assertEqual(a.blocked, {"apparent"})

    def test_restored_ledger_does_not_seed_the_engine(self):
        a = Availability(10, total_wh=7.)
        a.advance(1000)
        east(a, 1000, 100)
        self.assertEqual(a.total_wh, 7.)
        self.assertIsNone(a.watts)
        east(a, 1012, 102)
        a.stop(1013)
        total = a.total_wh
        a.advance(1200)
        self.assertEqual(a.total_wh, total)
        self.assertAlmostEqual(total, 7. + 2. / 12.)

    def test_delayed_ha_event_does_not_lengthen_hold(self):
        a = Availability(0)
        east(a, 2, 100, received_at=1)
        east(a, 12, 102, received_at=10)
        self.assertEqual(a.deadline, 40.)
        a.advance(40)
        east(a, 40, 103, received_at=37)
        self.assertIsNone(a.watts)
        self.assertEqual(a.counters["energy_rejected_receipt"], 1)
