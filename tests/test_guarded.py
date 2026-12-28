"""Parity of the production estimator and the frozen lab, including telemetry."""
import importlib
import random
import unittest

from test_availability import name
from test_phase_07 import PhaseG

ObservedG = importlib.import_module(name + ".observation").ObservedG


class GuardedIntegration(unittest.TestCase):
    def setUp(self):
        self.wall = 1700000000.
        self.a = ObservedG(0., 1., 0., clock=lambda: self.wall)
        self.ref = PhaseG(0.)

    def apply(self, t, what, value=None, **options):
        self.wall = 1700000000. + t
        for engine in self.ref, self.a:
            if what == "tick":
                engine.tick(t)
            else:
                engine.report(t, what, value, "VA" if what == "apparent" else "Wh", **options)
        for key in ("watts", "total_wh", "covered_s", "deadline", "method", "status",
                    "correction", "ratio_disputed", "blocked", "parameter_at", "confirmed"):
            self.assertEqual(getattr(self.ref, key), getattr(self.a, key), (key, t))
        self.assertEqual(self.ref.counters, self.a.counters)

    def start(self, step=2):
        for t in range(0, 301, 6):
            self.apply(t, "apparent", 1200 + (t//6) % 2)
            self.apply(t, "energy", 1000 + t//6*step)

    def test_silence_after_confirmed_phase(self):
        self.start()
        self.apply(306., "energy", 1109)
        self.assertEqual(self.a.method, "awaiting_pair")
        self.apply(307., "apparent", 4800)
        self.assertEqual(self.a.method, "phase_guard")
        self.apply(331., "tick")
        self.assertIsNone(self.a.watts)
        telemetry = self.a.observation.telemetry
        self.assertEqual(telemetry.causes_s["expired_local_proof"], 1.)
        self.assertEqual(telemetry.method_s["phase_guard"], 23.)

    def test_idle_wait_times_out_and_never_renews(self):
        self.start()
        self.apply(306., "energy", 1109)
        self.apply(307., "apparent", 1200, observed_equal=True)
        self.apply(309., "tick")
        self.assertEqual(self.a.observation.telemetry.causes_s["pair_timeout"], 1.)
        self.assertIsNone(self.a.watts)
        self.apply(310., "apparent", 4800)
        self.assertIsNone(self.a.watts)

    def test_disputed_data_cannot_cross_explicit_loss(self):
        self.start()
        self.apply(306., "energy", 1109)
        self.apply(307., "apparent", 4800)
        self.apply(308., "energy", None)
        self.assertIsNone(self.a.watts)
        total = self.a.total_wh
        self.apply(309., "apparent", 4801)
        self.apply(329., "tick")
        self.assertEqual(total, self.a.total_wh)

    def test_real_clock_late_timer(self):
        self.start(step=1)
        self.apply(312., "energy", 1052)
        self.apply(331.5, "tick")
        self.assertEqual(self.a.method, "east_mean")
        self.assertEqual(self.a.observation.telemetry.causes_s["expired_sinsts"], 1.5)
        self.apply(343., "tick")
        self.assertEqual(self.a.observation.telemetry.method_s["east_mean"], 10.5)

    def test_frozen_engine_parity_through_mixed_reports(self):
        rng = random.Random(127)
        t = 0.
        index = 10000
        for i in range(3000):
            t += rng.choice((.125, 1., 2., 4., 7., 8., 33.))
            if i % 11 == 0:
                self.apply(t, "tick")
            elif rng.random() < .5:
                self.apply(t, "apparent", rng.choice((None, 0, 200, 520, 2000, 6000, 11000)))
            else:
                index += rng.randrange(0, 7)
                self.apply(t, "energy", index, received_at=t-.1)

    def test_delayed_east_does_not_buy_time(self):
        self.start()
        self.apply(306., "energy", 1109, received_at=304.)
        self.assertIsNone(self.a.watts)
        self.apply(308., "apparent", 4800)
        self.assertIsNone(self.a.watts)

    def test_aligned_delayed_pair_keeps_receipt_deadline(self):
        self.start()
        self.apply(306., "energy", 1109, received_at=305.)
        self.assertEqual(self.a.deadline, 307.)
        self.apply(306.5, "apparent", 4800, received_at=305.25)
        self.assertEqual(self.a.method, "phase_guard")
        self.assertEqual(self.a.deadline, 330.)

    def test_duplicate_wakeup_never_adds_energy_to_the_gap(self):
        self.start(step=1)
        self.apply(312., "energy", 1052)
        old, w = self.a.total_wh, self.a.watts
        self.apply(330.2, "apparent", 1200, observed_equal=True)
        self.assertEqual(self.a.method, "east_mean")
        self.assertIsNone(self.a.va_at)
        self.assertEqual(self.a.deadline, 342.)
        self.assertAlmostEqual(self.a.total_wh, old + 18*w/3600)
        self.apply(330.5, "tick")
        self.apply(340., "energy", 1052, observed_equal=True)
        self.assertEqual(self.a.deadline, 342.)
        self.apply(343., "tick")
        self.assertAlmostEqual(self.a.total_wh, old + (18*w + 11.8*600)/3600)
        self.assertIsNone(self.a.watts)

    def test_invalid_signal_never_triggers_fallback(self):
        self.start(step=1)
        self.apply(312., "energy", 1052)
        self.apply(330.2, "apparent", None, observed_equal=True)
        self.assertIsNone(self.a.watts)
        self.assertEqual(self.a.counters["east_on_equal_wakeup"], 0)
