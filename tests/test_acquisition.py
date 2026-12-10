import importlib
from math import fsum
from pathlib import Path
import sys
import types
import unittest

name = 'powerfusion_acquisition_test'
pkg = types.ModuleType(name)
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / 'custom_components/powerfusion')]
sys.modules[name] = pkg
Acquisition = importlib.import_module(name + '.acquisition').Acquisition


def prime(mode='window', total=0.):
    a = Acquisition(0, mode=mode, total_wh=total)
    a.report(0, 'apparent', 1200, 'VA')
    a.report(2, 'energy', 0, 'Wh')
    a.report(8, 'apparent', 1250, 'VA')
    a.report(13, 'energy', 2, 'Wh')
    assert a.watts is not None, a.status
    return a


class AcquisitionTests(unittest.TestCase):
    def test_unequal_intervals_and_async_va_update(self):
        a = prime()
        p = a.watts
        a.report(17.25, 'apparent', 2200, 'VA')
        q = a.watts
        self.assertGreater(q, p)
        a.advance(20.3)
        self.assertAlmostEqual(a.total_wh, (4.25*p + 3.05*q)/3600)
        self.assertAlmostEqual(a.covered_s, 7.3)
        self.assertEqual(a.deadline, 43)

    def test_duplicate_and_silence_never_extend_energy_or_apparent_deadline(self):
        a = prime()
        p = a.watts
        self.assertEqual(a.deadline, 38)
        a.report(35, 'apparent', 1250, 'VA')
        a.report(36, 'energy', 2, 'Wh')
        self.assertEqual(a.deadline, 38)
        a.advance(10000)
        self.assertIsNone(a.watts)
        self.assertAlmostEqual(a.total_wh, 25*p/3600)
        a.report(10001, 'apparent', 1250, 'VA')
        self.assertIsNone(a.va)

    def test_duplicate_energy_does_not_extend_model_when_va_changes(self):
        a = prime()
        a.report(30, 'apparent', 1100, 'VA')
        a.report(40, 'energy', 2, 'Wh')
        self.assertEqual(a.deadline, 43.)
        a.advance(43)
        self.assertIsNone(a.watts)
        self.assertEqual(a.status, "stale_energy")

    def test_incomplete_va_start_and_zero_energy_do_not_invent_factor(self):
        a = Acquisition(0)
        a.report(0, 'energy', 5, 'Wh')
        a.report(4, 'apparent', 700, 'VA')
        a.report(15, 'energy', 6, 'Wh')
        a.report(26, 'energy', 6, 'Wh')
        self.assertEqual(len(a.points), 1)
        self.assertIsNone(a.watts)

    def test_reset_unavailability_and_restore_do_not_join_coverage(self):
        for update in ("reset", "invalid", "unit", "huge"):
            with self.subTest(update=update):
                a = prime()
                a.control_horizon = 10
                p = a.watts
                if update == "reset":
                    a.report(16, 'energy', 1, 'Wh')
                elif update == "invalid":
                    a.report(16, 'apparent', None)
                elif update == "unit":
                    a.report(16, 'energy', 5, 'J')
                else:
                    a.report(16, 'apparent', '1e100', 'VA')
                a.advance(40)
                self.assertIsNone(a.control)
                self.assertIsNone(a.watts)
                self.assertAlmostEqual(a.total_wh, 3*p/3600)

    def test_control_endpoints_at_east_events_and_integral_not_corrected(self):
        a = Acquisition(0)
        curve = []
        prior = None
        for t in range(0, 330, 5):
            for when, kind, value, unit in ((t, 'apparent', 4400+t%13, 'VA'),
                                             (t+1, 'energy', int(t*.9), 'Wh')):
                if prior is not None:
                    old_from, old_watts, old_expiry = prior
                    curve.append((old_from, min(when, old_expiry), old_watts))
                a.report(when, kind, value, unit)
                prior = (when, a.watts, a.deadline) if a.watts is not None else None
            if a.control is not None:
                break
        c = a.control
        self.assertIsNotNone(c)
        self.assertEqual(c.duration_s, 300)
        self.assertEqual(c.east_wh, 270)
        separately_integrated = fsum(max(0., min(end, a.now)-max(start, a.now-300))*watts
                                     for start, end, watts in curve)/3600.
        self.assertAlmostEqual(c.estimated_wh, separately_integrated)
        self.assertNotEqual(c.estimated_wh, c.east_wh)
        self.assertAlmostEqual(c.error_pct, 100*c.error_wh/c.east_wh)
        original = a.total_wh
        a.advance(a.now)
        self.assertEqual(a.total_wh, original)

    def test_short_control_suppresses_insufficient_denominator(self):
        a = prime()
        a.control_horizon = 10
        a.report(20, 'apparent', 1300, 'VA')
        a.report(24, 'energy', 3, 'Wh')
        self.assertIsNotNone(a.watts)
        self.assertIsNone(a.control)

    def test_exact_thresholds_are_invariant_to_kwh_rounding(self):
        for unit, vals in (('kWh', ('0.989', '0.991', '1.001')), ('Wh', (989, 991, 1001))):
            with self.subTest(unit=unit):
                a = Acquisition(0)
                a.control_horizon = 10.
                a.report(0, 'apparent', 4000, 'VA')
                a.report(0, 'energy', vals[0], unit)
                a.report(10, 'energy', vals[1], unit)
                self.assertIsNotNone(a.watts)
                a.report(20, 'energy', vals[2], unit)
                self.assertEqual(a.control.east_wh, 10.)

    def test_stop_reload_and_backwards_clock_never_replay_old_power(self):
        a = prime(total=73)
        a.stop(16)
        self.assertGreater(a.total_wh, 73)
        a.advance(50)
        b = Acquisition(100, total_wh=a.total_wh)
        b.advance(10000)
        self.assertEqual(a.total_wh, b.total_wh)
        self.assertIsNone(b.watts)
        a = prime()
        a.advance(20)
        total = a.total_wh
        a.report(19, 'apparent', 2200, 'VA')
        a.advance(60)
        self.assertEqual(a.total_wh, total)
        self.assertIsNone(a.watts)

    def test_raw_history_is_bounded_even_under_dense_burst(self):
        a = Acquisition(0)
        a.report(0, 'apparent', 1000, 'VA')
        for i in range(1, 2000):
            a.report(i/1000., 'energy', i/1000., 'Wh')
        self.assertEqual(len(a.points), 256)
        self.assertIsNone(a.watts)
