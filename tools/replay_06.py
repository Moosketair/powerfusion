"""Reproduce the phase/anchor comparison without using production as truth."""
import argparse
from collections import Counter
from importlib import import_module
import json
import math
from pathlib import Path
import random
from statistics import median, pstdev
import sys
import time
import tracemalloc

from profile_control import ROOT, load
from replay_02 import Timeline, feed, load_selected
from replay_03 import fixture

LOADS = (0, 25, 50, 75, 100, 150, 300, 500, 1000, 3000, 5000, 7000, 8000, 10000, 12000)
SEEDS = {"design": 701, "validation": 12345}


def phase_fixture(p, seed, *, fault=False, batch=False):
    """Arrival jitter applies to EAST only; the true p is constant."""
    rng = random.Random(seed)
    span = 1800
    phase = rng.randrange(6)
    va0 = 1000 if fault else (math.ceil(p / .995) if p else 0)
    rows = [(n, "apparent", va0 + (n // 2) % 2 if va0 else 0, "VA", {}) for n in range(0, span, 2)]
    for k, n in enumerate(range(1, span - 18, 6)):
        if batch and (k + phase) % 12 == 0:
            delay = 5.2  # two successive acquisitions arrive close together
        else:
            delay = 2.4 if (k + phase) % 6 == 0 else rng.uniform(.14, .37)
        rows.append((n + delay, "energy", 100_000 + p * n // 3600, "Wh", {}))
    return rows, [p] * span, ()


def high_steps(seed):
    """Large active and PF transitions on independent receipt clocks."""
    rng = random.Random(seed)
    span = 1800
    step_times = [255 + i * 275 + seed % 9 for i in range(5)]
    levels, pfs = (1000, 8000, 12000, 5000, 10000, 3000), (.86, .995, .99, .75, .96, .65)
    truth, apparent, cumulative = [], [], [0]
    for t in range(span):
        k = sum(t >= transition for transition in step_times)
        truth.append(levels[k])
        apparent.append(math.ceil(levels[k] / pfs[k]))
        cumulative.append(cumulative[-1] + truth[-1])
    rows = [(t + rng.uniform(.14, .37), "apparent", apparent[t] + (t // 2) % 2, "VA", {})
            for t in range(0, span - 3, 2)]
    rows.extend((t + (2.4 if t // 6 % 6 == 0 else rng.uniform(.14, .37)), "energy",
                 100_000 + cumulative[t] // 3600, "Wh", {}) for t in range(1, span - 3, 6))
    return rows, truth, [(t, levels[i], levels[i + 1]) for i, t in enumerate(step_times)]


def track(cls, rows, end, start=0.):
    engine, timeline = cls(start), Timeline()
    methods = {}
    for t, source, value, unit, options in sorted(rows, key=lambda row: row[0]):
        if t < start or t >= end:
            continue
        engine.report(t, source, value, unit, **options)
        timeline.set(t, engine.watts, engine.deadline)
        methods[t] = engine.method
    timeline.set(end)
    engine.advance(end)
    wh, covered = timeline.integral(end)
    assert math.isclose(wh, engine.total_wh, abs_tol=1e-6) and math.isclose(covered, engine.covered_s, abs_tol=1e-6)
    return engine, timeline, methods


def quality(runs, truth, steps, warm=120):
    end = len(truth)
    cuts = sorted({*range(warm, end + 1), *(x for _, t, _ in runs for x in t.starts + t.ends if warm < x < end)})
    samples = [[[], Counter(), 0, False] for _ in runs]
    joint = [[] for _ in runs]
    for left, right in zip(cuts, cuts[1:]):
        dt, actual = right - left, truth[int(left)]
        values = [t.value(left) for _, t, _ in runs]
        for i, watts in enumerate(values):
            own, _, outages, in_gap = samples[i]
            if watts is None:
                samples[i][2:4] = [outages + (not in_gap), True]
                continue
            samples[i][3] = False
            own.append((watts, actual, dt))
            if all(w is not None for w in values):
                joint[i].append((watts, actual, dt))
    result = []
    for data, shared, (engine, timeline, methods) in zip(samples, joint, runs):
        own, method_s, outages, _ = data
        for t, e in zip(timeline.starts, timeline.ends):
            method_s[methods[t]] += max(0., e - max(t, warm))
        def summarize(seq):
            coverage = sum(dt for _, _, dt in seq)
            real = sum(p * dt for _, p, dt in seq)
            err = sum((w - p) * dt for w, p, dt in seq)
            errors = sorted((abs(w - p), dt) for w, p, dt in seq)
            p95, accumulated = None, 0.
            for deviation, weight in errors:
                accumulated += weight
                if accumulated >= .95 * coverage:
                    p95 = deviation
                    break
            return {"s": round(coverage, 3), "MAE_W": round(sum(err * dt for err, dt in errors) / coverage, 3)
                    if coverage else None, "P95_W": round(p95, 3) if p95 is not None else None,
                    "bias_pct": round(100 * err / real, 4) if real else None}
        responses = []
        for i, (t, before, after) in enumerate(steps):
            stop = min(t + 60, steps[i + 1][0] if i + 1 < len(steps) else end)
            direction = 1 if after > before else -1
            level = (before + after) / 2
            responses.append(next((x - t for x in [t, *(u for u in timeline.starts if t < u < stop)]
                                   if (w := timeline.value(x)) is not None and direction * (w - level) >= 0), None))
        own_score = summarize(own)
        values = [v for i in range(warm, end) if (v := timeline.value(i)) is not None]
        result.append({"availability_pct": round(100 * own_score["s"] / (end - warm), 3),
                       "outages": outages, "outage_s": round(end - warm - own_score["s"], 3),
                       "rejections_session": engine.counters["inconsistent"],
                       "alternates_session": engine.counters["ratio_alternate_accepted"],
                       "own": own_score, "common": summarize(shared),
                       "method_s": {k: round(v, 3) for k, v in method_s.items() if v},
                       "latency_s": responses, "std_W_1Hz": round(pstdev(values), 3) if values else None,
                       "global_bias_pct": round(100 * ((timeline.integral(end)[0] - timeline.integral(warm)[0])
                                                       * 3600 - sum(truth[warm:])) / sum(truth[warm:]), 4)
                       if sum(truth[warm:]) else None})
    return dict(zip(("alpha3", "alpha4"), result))


def real_inputs(classes, r02, bundle):
    class BaselineRejections(classes[0]):
        def __init__(self, start):
            super().__init__(start)
            self.causes = Counter()

        def _inconsistent(self, east):
            # Inspect the frozen alpha.3 caller, not a second implementation
            # of its anchor selection. The instrumentation never feeds it data.
            frame = sys._getframe(1)
            assert frame.f_code is classes[0]._estimate.__code__
            state = frame.f_locals
            if "average" not in state:
                reason = "east_step_envelope"
            else:
                dt, delta, _ = state["average"]
                if delta > 36000. * dt / 3600. + 2 * self.quantum:
                    reason = "east_window_envelope"
                else:
                    _, active, apparent = state["ratio"]
                    assert active > apparent + 2 * self.quantum
                    reason = "active_apparent_mismatch"
            self.causes[reason] += 1
            super()._inconsistent(east)

    class CandidateRejections(classes[1]):
        def __init__(self, start):
            super().__init__(start)
            self.causes = Counter()

        def _inconsistent(self, east, kind, width):
            self.causes[kind] += 1
            super()._inconsistent(east, kind, width)

    def compare_rows(rows, end, start=0):
        result = []
        for cls in (BaselineRejections, CandidateRejections):
            engine = cls(start)
            for _ in feed(engine, rows):
                pass
            engine.advance(end)
            result.append({"coverage_pct": round(100 * engine.covered_s / (end - start), 3),
                           "rejections": engine.counters["inconsistent"],
                           "rejection_causes": dict(engine.causes),
                           "alternates": engine.counters["ratio_alternate_accepted"],
                           "integrated_wh": round(engine.total_wh, 3)})
        return result
    data = {}
    if r02:
        for i in (1, 2):
            raw = json.loads((r02 / f"window{i}.json").read_text())
            rows = [{"t": t, "src": s, "v": v, "epoch": 0} for t, e, a in raw
                    for s, v in (("va", a), ("east", e))]
            data[f"r02_window_{i}"] = compare_rows(rows, 420)
    if bundle:
        recorder, mqtt = load_selected(bundle)
        for key, rows in (("recorder", recorder), ("publications", mqtt)):
            end = rows[-1]["t"] + 1
            start = end - (172800 if key == "recorder" else 1200)
            data[key] = compare_rows([r for r in rows if r["t"] >= start], end, start)
    return data


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--reference", type=Path, required=True, help="archive of public alpha.3")
    p.add_argument("--stage", choices=SEEDS, default="validation")
    p.add_argument("--r02-private", type=Path)
    p.add_argument("--bundle", type=Path)
    p.add_argument("--profile", action="store_true")
    args = p.parse_args()
    seed = SEEDS[args.stage]
    classes = [load(alias, path, "availability").Availability
               for alias, path in (("pf06_ref", args.reference), ("pf06_candidate", ROOT))]
    result = {}

    def run(label, rows, truth, steps):
        runs = [track(cls, rows, len(truth)) for cls in classes]
        result[label] = quality(runs, truth, steps)

    for watts in LOADS:
        run(str(watts), *phase_fixture(watts, seed))
    run("batch_10000", *phase_fixture(10000, seed, batch=True))
    run("contradiction_10000_vs_1000", *phase_fixture(10000, seed, fault=True))
    run("high_steps", *high_steps(seed))
    for name in ("resistive", "inverter", "pf_constant_va", "faults"):
        raw, truth, steps = fixture(name, seed)
        rows = [(t, source, value, "VA" if source == "apparent" else "Wh",
                 {"cached": True} if origin == "cache" else {}) for t, source, value, _, origin in raw]
        run(name, rows, truth, steps)
    profiles = {}
    if args.profile:
        rows, truth, _ = phase_fixture(10000, seed)
        rows = sorted(rows)
        observed = [import_module(alias + ".observation").ObservedAvailability
                    for alias in ("pf06_ref", "pf06_candidate")]
        for label, engines in (("engine", classes), ("with_observation", observed)):
            scores = []
            for cls in engines:
                def work():
                    for _ in range(16):
                        wall = [1_700_000_000.]
                        a = cls(0, 1., 0., clock=lambda: wall[0]) if label == "with_observation" else cls(0)
                        for t, s, v, unit, opt in rows:
                            wall[0] = 1_700_000_000. + t
                            a.report(t, s, v, unit, **opt)
                            if label == "with_observation":
                                a.observation.refresh(a)
                t = time.process_time()
                work()
                cpu = (time.process_time() - t) * 1e6 / (16 * len(rows))
                tracemalloc.start()
                work()
                peak = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
                scores.append({"cpu_us_per_event": round(cpu, 3), "peak_bytes": peak})
            profiles[label] = scores
    print(json.dumps({"stage": args.stage, "synthetic": result, "profiling_alpha3_alpha4": profiles,
                      "observed_no_power_truth_alpha3_alpha4": real_inputs(classes, args.r02_private, args.bundle)},
                     indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
