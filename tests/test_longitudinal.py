import asyncio
from datetime import datetime, timezone
from decimal import Decimal
import importlib
import json
import random
from types import SimpleNamespace
import unittest

from test_availability import Availability, name

Aggregate = importlib.import_module(name + ".longitudinal").Aggregate
Horizons = importlib.import_module(name + ".longitudinal").Horizons
Observation = importlib.import_module(name + ".observation")
Observed = Observation.ObservedAvailability
Telemetry = importlib.import_module(name + ".telemetry").Telemetry
diagnostics = importlib.import_module(name + ".diagnostics")
WALL = 1_700_000_000.


class FixtureClock:
    def __init__(self):
        self.mono = 0.
        self.shift = 0.

    def __call__(self):
        return WALL + self.mono + self.shift

    def up(self, engine, t, *args, **kw):
        self.mono = t
        if args:
            engine.report(t, *args, **kw)
        else:
            engine.advance(t)

    def fill(self, engine, t1, t2):
        for t in range(t1, t2, 8):
            self.up(engine, t, "apparent", 1100 + t % 7, "VA")
            self.up(engine, t + 1, "energy", 61_000_000 + 2 * t // 8, "Wh")


def restored(horizons):
    return json.loads(json.dumps(Horizons.encode(horizons.snapshot())))


class HorizonTests(unittest.TestCase):
    def test_exact_bounds_and_distinct_meanings(self):
        h = Horizons(WALL)
        for start, end, east, observed, covered in ((1, 37, 100, 95, 36), (37, 70, 50, 0, 0),
                                                    (70, 100, 50, 15, 13), (100, 131, 200, 220, 31)):
            h.add(Aggregate.interval(WALL + start, WALL + end, end - start, observed, east, covered))
        view = h.views(WALL + 160, 10)["since_start"]
        self.assertEqual(view["global"], {"estimated_kwh": .330, "east_kwh": .4,
                                         "deviation_kwh": -.07, "error_pct": -17.5})
        self.assertEqual(view["coherence"]["error_pct"], 5.)  # (315-300)/300, not mean(-5%, 10%)
        self.assertEqual(view["coherence"]["compared_s"], 67.)
        self.assertEqual(view["missing"], {"east_kwh": .05, "observed_s": 33., "status": "partial"})
        self.assertEqual(view["coverage_pct"], 50.)
        self.assertEqual(view["uncovered_s"], 80.)
        self.assertNotEqual(view["comparison_start"], view["requested_start"])
        self.assertNotEqual(view["comparison_end"], view["requested_end"])
        self.assertEqual(Horizons(0., restored(h)).views(WALL + 160, 10), h.views(WALL + 160, 10))

    def test_unknown_reference_does_not_make_global_or_missing_up(self):
        h = Horizons(WALL)
        h.add(Aggregate.interval(WALL, WALL + 30, 30, 5, 6, 30))
        h.add(Aggregate.interval(WALL + 80, WALL + 110, 30, 0, 4, 0))
        view = h.views(WALL + 130, 10)["hour"]
        self.assertEqual(view["status"], "reference_gaps")
        self.assertIsNone(view["global"])
        self.assertIsNone(view["coherence"]["error_pct"])
        self.assertEqual(view["missing"]["east_kwh"], .004)
        self.assertEqual(view["missing"]["status"], "partial")

    def test_zero_reference_has_signed_deviation_but_no_ratio(self):
        h = Horizons(WALL)
        h.add(Aggregate.interval(WALL, WALL + 60, 60, 2, 0, 60))
        view = h.views(WALL + 60, 10)["hour"]
        self.assertEqual(view["global"]["deviation_kwh"], .002)
        self.assertIsNone(view["global"]["error_pct"])
        self.assertEqual(view["missing"], {"east_kwh": 0., "observed_s": 0., "status": "known"})

    def test_fractional_quantum_threshold_uses_exact_east_sums(self):
        minimum = 10 * Decimal("0.07")
        for value, defined in (("0.69999999999999999", False), ("0.70", True), ("0.70000000000000001", True)):
            with self.subTest(value=value):
                h = Horizons(WALL)
                split = Decimal("0.28")
                h.add(Aggregate.interval(WALL, WALL + 30, 30, .3, split, 30))
                h.add(Aggregate.interval(WALL + 30, WALL + 60, 30, .3, Decimal(value) - split, 30))
                for d in (h, Horizons(0., restored(h))):
                    view = d.views(WALL + 60, minimum)["hour"]
                    self.assertEqual(view["global"]["error_pct"] is not None, defined)
                    self.assertEqual(view["coherence"]["error_pct"] is not None, defined)
        # Exercise the observer's own quantum wiring, without float rounding.
        w = FixtureClock()
        a = Observed(0, .07, 0., clock=w)
        w.up(a, 1, "energy", "100.00", "Wh")
        w.up(a, 13, "energy", "100.70", "Wh")
        a.observation.refresh(a)
        self.assertEqual(a.observation.attributes["horizons"]["hour"]["global"]["error_pct"], -100.)

    def test_rolling_retention_and_no_partial_bucket_proration(self):
        h = Horizons(WALL)
        step = 97
        n = 9 * 86400 // step
        for i in range(n):
            start = WALL + i * step
            h.add(Aggregate.interval(start, start + step, step, 1, 2, step))
        now = WALL + n * step
        values = h.views(now, 10)
        for key, width, resolution in (("hour", 3600, 300), ("day", 86400, 1800), ("week", 604800, 1800)):
            with self.subTest(key=key):
                view = values[key]
                self.assertEqual(view["status"], "bounded")
                self.assertLessEqual(view["uncovered_s"], resolution + step)
                self.assertGreaterEqual(view["uncovered_s"], 0.)
                self.assertAlmostEqual(view["global"]["estimated_kwh"] * 1000.,
                                       (width - view["uncovered_s"]) / step, places=5)
        self.assertEqual(values["since_start"]["global"]["east_kwh"], n * .002)
        self.assertLessEqual(len(h.buckets[300]), 25)
        self.assertLessEqual(len(h.buckets[1800]), 339)
        self.assertEqual(Horizons(0., restored(h)).views(now, 10), values)

    def test_bad_checkpoint_is_not_reinterpreted_as_empty(self):
        h = Horizons(WALL)
        h.add(Aggregate.interval(WALL, WALL + 60, 60, 2, 3, 60))
        for error in (lambda d: d[4].__setitem__(2, -1), lambda d: d[5].append(d[5][0]),
                      lambda d: d[4].__setitem__(1, WALL + 1), lambda d: d.__setitem__(0, True)):
            data = restored(h)
            error(data)
            with self.assertRaises(ValueError):
                Horizons(0., data)


class ObservationTests(unittest.TestCase):
    def test_engine_has_same_state_and_energy_on_identical_input(self):
        wall = FixtureClock()
        observed, reference = Observed(0, 1, 600., clock=wall), Availability(0, 1, 600.)
        rng = random.Random(543)
        keys = vars(reference).keys()
        for i in range(1, 8001):
            if i % 200 == 0:
                # Wall clock jumps cannot influence the engine.
                wall.shift += rng.choice([-3600, 7200])
            if i % 499 == 0:
                for engine in (reference, observed):
                    wall.mono = i
                    engine.invalidate(i, "source_binding_changed")
            elif i % 4:
                source, val, unit = rng.choice([("apparent", rng.randrange(1000), "VA"),
                                               ("energy", rng.randrange(1 + i // 10), "Wh")])
                for engine in (reference, observed):
                    wall.up(engine, i, source, val, unit, cached=i % 77 == 0,
                            observed_equal=i % 51 == 0, received_at=i - (3 if i % 47 == 0 else .03))
            else:
                for engine in (reference, observed):
                    wall.up(engine, i)
            self.assertEqual({key: vars(observed)[key] for key in keys}, vars(reference))

    def test_block_survives_loss_reload_and_is_not_recomputed(self):
        w = FixtureClock()
        a = Observed(0, 1, 1234., clock=w)
        w.fill(a, 0, 352)
        o = a.observation
        self.assertTrue(o.refresh(a))
        saved = o.horizons.block
        self.assertEqual(o.attributes["freshness"], "fresh")
        self.assertGreaterEqual(saved.duration_s, 300.)
        w.up(a, 352, "apparent", None)
        self.assertTrue(o.refresh(a))
        self.assertEqual(o.attributes["freshness"], "historical")
        self.assertIs(o.horizons.block, saved)
        w.mono = 800
        b = Observed(800, 1, a.total_wh, restored(o.horizons), clock=w)
        p = b.observation
        self.assertEqual(p.horizons.block, saved)
        self.assertEqual(b.total_wh, a.total_wh)
        self.assertTrue(p.refresh(b))
        self.assertEqual(p.attributes["freshness"], "historical")
        self.assertEqual(p.attributes["age_s"], WALL + 800 - saved.end)
        w.fill(b, 800, 840)
        view = p.horizons.views(WALL + 840, 10)["since_start"]
        self.assertIsNone(view["global"])
        self.assertIsNotNone(view["coherence"])

    def test_unknown_east_breaks_on_reset_invalid_and_long_silence(self):
        w = FixtureClock()
        a = Observed(0, 1, 0., clock=w)
        for t, value in ((1, 100), (16, 105), (32, 1), (48, 6), (50, None),
                         (64, 10), (80, 14), (430, 50), (445, 55)):
            w.up(a, t, "energy", value, "Wh")
        h = a.observation.horizons
        self.assertEqual(h.lifetime.east_wh, 19.)
        self.assertIsNone(h.views(WALL + 445, 10)["since_start"]["global"])
        self.assertEqual(a.observation.telemetry.inconsistent["reference_gap"], 1)

    def test_sinsts_inconsistency_does_not_cut_a_plausible_east_reference(self):
        w = FixtureClock()
        a = Observed(0, 1, 0., clock=w)
        w.up(a, 0, "apparent", 100, "VA")
        w.up(a, 0, "energy", 100, "Wh")
        w.up(a, 5, "energy", 101, "Wh")
        w.up(a, 12, "energy", 111, "Wh")
        self.assertEqual(a.status, "inconsistent_window")
        self.assertIsNone(a.watts)
        w.up(a, 24, "energy", 114, "Wh")
        h = a.observation.horizons
        view = h.views(WALL + 24, 1)["hour"]
        self.assertEqual(view["global"]["east_kwh"], .014)
        self.assertEqual(view["global"]["estimated_kwh"], 0.)
        self.assertEqual(view["missing"], {"east_kwh": .014, "observed_s": 24., "status": "known"})
        # A true EAST jump is rejected by the reference's own envelope,
        # irrespective of whether the power estimator processes that window.
        w.up(a, 25, "energy", 10_000, "Wh")
        w.up(a, 35, "energy", 10_002, "Wh")
        self.assertEqual(h.lifetime.east_wh, 16.)
        self.assertFalse(h.lifetime.continuous)

    def test_late_invalid_east_marks_a_retained_block_and_rejects_a_crossing_block(self):
        w = FixtureClock()
        a = Observed(0, 1, 0., clock=w)
        w.fill(a, 0, 352)
        o = a.observation
        o.refresh(a)
        self.assertEqual(o.attributes["freshness"], "fresh")
        previous = o.horizons.block
        w.up(a, 352)
        o.reject_late_east(a.now)
        self.assertIsNotNone(a.watts)
        o.refresh(a)
        self.assertEqual(o.attributes["freshness"], "historical")
        w.fill(a, 352, 650)
        self.assertIsNotNone(a.control)
        self.assertEqual(o.horizons.block, previous)
        self.assertEqual(o.telemetry.controls["late_invalid_east"], 1)
        w.fill(a, 656, 1000)
        o.refresh(a)
        self.assertEqual(o.attributes["freshness"], "fresh")
        self.assertGreater(o.horizons.block.start, previous.end)

    def test_fractional_plausibility_limit_is_inclusive_for_reference_only(self):
        for end, accepted in (("110.09999999999999999", True), ("110.10", True),
                              ("110.10000000000000001", False)):
            with self.subTest(end=end):
                w = FixtureClock()
                a = Observed(0, .05, 0., clock=w)
                base = Availability(0, .05, 0.)
                for engine in (a, base):
                    w.up(engine, 1, "energy", "100.00", "Wh")
                    w.up(engine, 2, "energy", end, "Wh")
                self.assertEqual({key: vars(a)[key] for key in vars(base)}, vars(base))
                o = a.observation
                self.assertEqual(o.horizons.lifetime is not None, accepted)
                self.assertEqual(o.telemetry.inconsistent["reference_interval"], 0 if accepted else 1)

    def test_clock_discontinuity_never_stitches_deltas_or_relabels_blocks(self):
        w = FixtureClock()
        a = Observed(0, 1, 0., clock=w)
        w.fill(a, 0, 352)
        o = a.observation
        original = o.horizons.block
        good_until = o.horizons.lifetime.end
        w.shift = -3600
        w.fill(a, 352, 424)
        self.assertEqual(o.horizons.lifetime.end, good_until)
        o.refresh(a)
        self.assertIsNone(o.attributes["horizons"])
        self.assertIsNone(o.attributes["age_s"])
        self.assertEqual(o.attributes["freshness"], "historical")
        w.shift = 7200
        w.fill(a, 424, 456)
        self.assertEqual(o.horizons.block, original)
        self.assertGreater(o.horizons.lifetime.end, good_until)
        self.assertFalse(o.horizons.lifetime.continuous)

    def test_spring_daylight_change_is_not_a_utc_discontinuity(self):
        tz = importlib.import_module("zoneinfo").ZoneInfo("Europe/Paris")
        before = datetime(2026, 3, 29, 0, 59, 55, tzinfo=timezone.utc).timestamp()
        clock = [before]
        a = Observed(0, 1, 0., clock=lambda: clock[0])
        a.report(0, "energy", 100, "Wh")
        clock[0] += 15.
        a.report(15, "energy", 103, "Wh")
        self.assertNotEqual(datetime.fromtimestamp(before, tz).utcoffset(),
                            datetime.fromtimestamp(clock[0], tz).utcoffset())
        self.assertEqual(a.observation.clock_epoch, 0)
        view = a.observation.horizons.views(clock[0], 10)["since_start"]
        self.assertEqual(view["reference_observed_s"], 15.)
        self.assertEqual(view["global"]["east_kwh"], .003)

    def test_attributes_throttled_and_diagnostics_do_not_export_local_history(self):
        w = FixtureClock()
        a = Observed(0, 1, 1234., clock=w)
        o = a.observation
        self.assertTrue(o.refresh(a))
        for t in range(1, 100):
            w.up(a, t, "energy", 61_000_000 + t, "Wh")
            self.assertFalse(o.refresh(a))
        runtime = SimpleNamespace(engine=a, observation=o, storage_error=False, committed_wh=a.total_wh)
        result = asyncio.run(diagnostics.async_get_config_entry_diagnostics(None, SimpleNamespace(runtime_data=runtime)))
        self.assertEqual(result["format"], "powerfusion-summary-v4")
        self.assertIn("ha_source_events", result["timing"])
        self.assertNotRegex(json.dumps(result), "61000099|1234|2023-11|horizons|block_start")

    def test_telemetry_splits_availability_at_deadlines(self):
        w = FixtureClock()
        a = Observed(0, 1, 0., clock=w)
        w.up(a, 1, "energy", 1, "Wh")
        w.up(a, 11, "energy", 3, "Wh")
        w.up(a, 80)
        stats = a.observation.telemetry.summary(80)
        self.assertEqual(stats["power_method_s"], {"east_mean": 30.})
        self.assertEqual(stats["outages"], 2)
        self.assertEqual(stats["outage_s"], 50.)
        self.assertEqual(stats["max_outage_s"], 39.)
        self.assertEqual(stats["evidence_expirations"], {"east_mean": 1, "east": 1})
        telemetry = Telemetry()
        for t in (0., 1., 3., 10., 70.):
            telemetry.ha_power_update(t, True)
        telemetry.ha_power_update(71., False)
        self.assertEqual(telemetry.ha_state_updates, 6)
        self.assertEqual(telemetry.quantile(.5), {"upper_s": 2})
        self.assertEqual(telemetry.quantile(.95), {"upper_s": 60})
