"""Compare bounded TIC candidates against 02 on exact synthetic and sealed real windows."""
import argparse
from bisect import bisect_right
import gc
from importlib import import_module
import json
import math
from pathlib import Path
import random
import statistics
import time
import tracemalloc

from replay_02 import (Acquisition, DAY, Timeline, compare_common, errors, feed, intervals,
                       load_selected, pkg, score)

Availability = import_module(pkg.__name__ + ".availability").Availability
LOADS = (0, 25, 50, 75, 100, 150, 200, 300, 500, 1000, 2000, 5000, 10000, 12000)
MODES = ("ratio_02", "derivative_02", "adaptive_ratio", "bounded_east")


def new_engine(name, start):
    if name.endswith("_02"):
        return Acquisition(start, mode={"ratio_02": "window", "derivative_02": "derivative"}[name])
    return Availability(start, fallback=name.startswith("bounded"))


def trace(engine, times, end):
    timeline = Timeline()
    timeline.updates = []
    last_t = output = previous = None
    for t in times:
        if last_t is not None and t != last_t:
            if output != previous and output[0] is not None:
                timeline.updates.append((last_t, output[1]))
            previous = output
        timeline.set(t, engine.watts, engine.deadline)
        output = (engine.watts, engine.deadline, getattr(engine, "method", None))
        last_t = t
    if last_t is not None and output != previous and output[0] is not None and last_t < end:
        timeline.updates.append((last_t, output[1]))
    timeline.set(end)
    engine.advance(end)
    wh, covered = timeline.integral(end)
    assert math.isclose(wh, engine.total_wh, abs_tol=1e-6) and abs(covered - engine.covered_s) < 1e-6
    return timeline


def cadence(timeline, start=0):
    spacing = sorted(b-a for (a, deadline), (b, _) in zip(timeline.updates, timeline.updates[1:])
                     if a >= start and a < b <= deadline
                     and (timeline.integral(b)[1] - timeline.integral(a)[1]) >= b-a-1e-6)
    if not spacing:
        return {"intervals": 0}
    return {"intervals": len(spacing), "median_s": statistics.median(spacing),
            "p95_s": spacing[math.ceil(.95 * len(spacing))-1],
            "within_1_to_5_pct": 100 * sum(1 <= dt <= 5 for dt in spacing) / len(spacing)}


def real(rows, start, end):
    rows = [r for r in rows if start <= r["t"] < end]
    blocks = list(intervals(rows))
    timelines = {}
    for name in MODES:
        engine = new_engine(name, start)
        timelines[name] = trace(engine, feed(engine, rows), end)
    residuals = {mode: errors(t, blocks) for mode, t in timelines.items()}
    shared = compare_common(blocks, residuals)
    pair = compare_common(blocks, {m: residuals[m] for m in ("ratio_02", "bounded_east")})
    return {
        "eligible_east_blocks": len(blocks),
        "estimates": {m: {
            "coverage_pct": 100 * t.integral(end)[1] / (end - start),
            "own": score(list(residuals[m].values())), "common": shared[m],
            "common_02_bounded": pair.get(m),
            "cadence": cadence(t, start),
        } for m, t in timelines.items()},
    }


def fixture(name, seed, load=None, dither=False):
    """Truth is a one-second piecewise constant active load, not received EAST."""
    rng = random.Random(seed)
    end = 1200
    split = seed % 29
    transitions = (170 + split, 405 + split, 635 + split, 870 + split)
    steps = []
    truth, apparent = [], []
    for s in range(end):
        i = bisect_right(transitions, s)
        if load is not None:
            p = load
            va = math.ceil(p / .81) + (s % 2 if dither and p else 0)
        elif name == "resistive":
            p = va = (75, 850, 150, 2400, 25)[i]
        elif name == "pf_constant_va":
            p, va = (75, 420, 120, 350, 60)[i], 500
        elif name == "inverter":
            p = (80, 650, 200, 1000, 125)[i] + (s % 37) * (1 if i % 2 == 0 else 6)
            va = round(p / (.67 + .003 * (s % 31)))
        else:
            p, va = (300, 150, 1000, 50, 300)[i], (430, 250, 1400, 100, 430)[i]
        truth.append(p)
        apparent.append(va)
        if s in transitions and p != truth[s-1]:
            steps.append((s, truth[s-1], p))
    cumulative = [rng.randrange(3600)]
    for p in truth:
        cumulative.append(cumulative[-1] + p)

    def lost(s, source):
        return name == "faults" and (120 <= s < 186 or 300 <= s < 385 and source == "apparent"
                                     or 540 <= s < 635 and source == "energy" or 810 <= s < 885)

    reports = []
    for source, period, first in (("apparent", 3, 0), ("energy", 5, 1)):
        for s in range(first + seed % period, end, period):
            if lost(s, source):
                continue
            delay = rng.uniform(.05, .85)
            if name == "faults" and 420 <= s < 530 and s % 3 == 0:
                delay += 12.
            value = apparent[s] if source == "apparent" else 1_000_000 + cumulative[s] // 3600
            t = s + delay
            if t < end:
                reports.append((t, source, value, s, "sample"))
            if name == "faults" and 180 < s < 300 and s % 5 == 0:
                # Both identical republish and delayed stale changed payload.
                reports.append((t + .2, source, value, s, "cache"))
                reports.append((t + 16., source, value, s, "cache"))
    if name == "faults":
        reports += [(810., "energy", None, None, "unavailable"),
                    (820., "apparent", None, None, "restored")]
    return sorted(reports), truth, steps


def synthetic_feed(engine, reports, instrumented):
    for t, source, value, sample_at, origin in reports:
        unit = "VA" if source == "apparent" else "Wh"
        if instrumented and origin in {"sample", "cache"}:
            engine.report(t, source, value, unit, sample_at=sample_at, cached=origin == "cache")
        else:
            engine.report(t, source, value, unit)
        yield t


def exact_scores(truth, subset, start=0, end=None):
    end = len(truth) if end is None else end
    cut = {float(x) for x in range(start, end + 1)}
    for t in subset.values():
        cut.update(x for x in (*t.starts, *t.ends) if start < x < end)
    stats = {k: [0., 0., 0., 0., 0.] for k in subset}
    cuts = sorted(cut)
    for a, b in zip(cuts, cuts[1:]):
        values = {k: t.value(a) for k, t in subset.items()}
        if any(v is None for v in values.values()):
            continue
        dt, actual = b - a, truth[int(a)]
        for k, value in values.items():
            e = value - actual
            s = stats[k]
            s[0] += dt
            s[1] += dt * abs(e)
            s[2] += dt * e
            s[3] += dt * value
            s[4] += dt * value * value
    return {k: {
        "coverage_pct": 100 * dt / (end - start),
        "mae_w": abs_ws / dt if dt else None,
        "signed_wh": ws / 3600. if dt else None,
        "sd_w": math.sqrt(max(0., w2s / dt - (total / dt)**2)) if dt else None,
    } for k, (dt, abs_ws, ws, total, w2s) in stats.items()}


def responses(timeline, steps, end):
    result = {"delays_s": [], "no_response": 0, "already_across": 0, "censored": 0, "no_prior_output": 0}
    for idx, (t, before, after) in enumerate(steps):
        midpoint, rising = (before + after) / 2., after > before
        def reached(w):
            return w is not None and (w >= midpoint if rising else w <= midpoint)

        prior = timeline.value(t - 1e-6)
        limit = min(t + 30, steps[idx + 1][0] if idx + 1 < len(steps) else end)
        if prior is None:
            result["no_prior_output"] += 1
        elif reached(prior):
            result["already_across"] += 1
            continue
        candidates = [t] + [x for x in timeline.starts if t < x < limit]
        hit = next((x for x in candidates if reached(timeline.value(x))), None)
        if hit is None:
            result["censored" if limit < t + 30 else "no_response"] += 1
        else:
            result["delays_s"].append(round(hit - t, 3))
    result["within_10s"] = sum(x < 10 for x in result["delays_s"])
    return result


def synthetic_case(name, seed, load=None, dither=False):
    reports, truth, steps = fixture(name, seed, load, dither)
    timelines, proven = {}, ("adaptive_proven", "bounded_proven")
    for mode in (*MODES, *proven):
        engine = new_engine(mode, 0)
        timelines[mode] = trace(engine, synthetic_feed(engine, reports, mode in proven), len(truth))
    own = {m: exact_scores(truth, {m: t})[m] for m, t in timelines.items()}
    result = {
        "own": own, "common_unproven": exact_scores(truth, {m: timelines[m] for m in MODES}),
        "common_02_bounded": exact_scores(truth, {m: timelines[m] for m in ("ratio_02", "bounded_east")}),
        "common_bounded_proven": exact_scores(truth, {m: timelines[m] for m in ("bounded_east", "bounded_proven")}),
        "cadence": {m: cadence(t, len(truth)-600 if load is not None else 0) for m, t in timelines.items()},
    }
    if load is not None:
        result["steady"] = {m: exact_scores(truth, {m: t}, len(truth)-600)[m] for m, t in timelines.items()}
    else:
        result["response"] = {m: responses(t, steps, len(truth)) for m, t in timelines.items()}
    if name == "faults":
        result["fault_window_coverage_pct"] = {
            f"{a}-{b}": {m: 100 * (t.integral(b)[1] - t.integral(a)[1]) / (b - a)
                         for m, t in timelines.items()}
            for a, b in ((150, 186), (330, 385), (570, 635), (810, 885))
        }
    return result


def profile():
    reports, truth, _ = fixture("inverter", 704)
    result = {}
    for mode in MODES:
        runs = []
        for i in range(5):
            gc.collect()
            if i == 4:
                tracemalloc.start()
            before = time.process_time()
            for _ in range(32):
                engine = new_engine(mode, 0)
                for _ in synthetic_feed(engine, reports, False):
                    pass
                engine.advance(len(truth))
            if i == 4:
                _, peak = tracemalloc.get_traced_memory()
                tracemalloc.stop()
            else:
                runs.append((time.process_time() - before) * 1e6 / (32 * len(reports)))
        result[mode] = {"cpu_us_per_event": statistics.median(runs), "tracemalloc_peak_bytes": peak}
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path)
    p.add_argument("--profile", action="store_true")
    p.add_argument("--stage", choices=("exploration", "tuning", "validation"), required=False)
    args = p.parse_args()
    if args.profile:
        out = profile()
    else:
        if args.stage is None:
            p.error("--stage is required outside profiling")
        i = ("exploration", "tuning", "validation").index(args.stage)
        seed = (701, 831, 12345)[i]
        out = {"stage": args.stage, "seed": seed,
               "steady": {str(load): {"fixed_va": synthetic_case("steady", seed, load),
                                      "dither_va": synthetic_case("steady", seed, load, True)}
                          for load in LOADS},
               "dynamic": {name: synthetic_case(name, seed)
                           for name in ("resistive", "pf_constant_va", "inverter", "faults")}}
        if args.bundle:
            recorder, mqtt = load_selected(args.bundle)
            a, b = ((0, 3), (3, 4), (4, 6))[i]
            out["recorder"] = real(recorder, a*DAY, b*DAY)
            out["emission"] = real(mqtt, 6*DAY - 3600 + i*1200, 6*DAY - 2400 + i*1200)
    print(json.dumps(out, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
