"""Frozen G vs guarded G. Offline reproducible paired comparisons."""
import argparse
from collections import Counter
import json
from math import isclose, isfinite
from pathlib import Path
from statistics import median

from phase_07 import PhaseG, CurveAvailability
from profiles_07 import profiles
from replay_02 import Timeline
from trial07 import evaluate, observe, read_private, report, synthetic


class TimedOnly(PhaseG):
    pair = False
    smooth = False


class NoBlend(PhaseG):
    smooth = False


MAIN = {"G": CurveAvailability, "new": PhaseG}
ALL = {**MAIN, "timer": TimedOnly, "no_blend": NoBlend}


def wake(engine, edge, delay=0., inclusive=False):
    if not hasattr(engine, "tick") or engine.deadline is None:
        return None
    t = engine.deadline + delay
    return t if t < edge or (inclusive and t == edge) else None


class ReplayClock:
    """Observe intervals without making the scoring grid drive the engine."""

    def __init__(self, delay=0.):
        if not isfinite(delay) or delay < 0:
            raise ValueError("nonnegative timer latency required")
        self.delay = delay
        self.cursor = None

    def __call__(self, engine, edge, gaps, times, score, boundary):
        # Reports win a tie, then the timer, then the scoring snapshot.
        t = wake(engine, edge, self.delay, boundary)
        if t is not None:
            if score:
                observe(engine, t, gaps, times, self.cursor)
            engine.tick(t)
        if score:
            observe(engine, edge, gaps, times, self.cursor)
        self.cursor = edge
        if boundary:
            # Even a delayed callback spanning this boundary stays armed.
            dt = (max(0., min(edge, engine.deadline)-engine.now)
                  if engine.deadline is not None else 0.)
            return engine.total_wh + dt*(engine.watts or 0.)/3600., engine.covered_s + dt


def timeline(cls, rows, end, start=0.):
    engine, line, methods = cls(start), Timeline(), {}

    def record():
        line.set(engine.now, engine.watts, engine.deadline)
        methods[engine.now] = engine.method

    for t, source, value, unit, options in sorted(rows, key=lambda x: x[0]):
        if not start <= t < end:
            continue
        alarm = wake(engine, t)
        if alarm is not None:
            engine.tick(alarm)
            record()
        engine.report(t, source, value, unit, **options)
        record()
    alarm = wake(engine, end)
    if alarm is not None:
        engine.tick(alarm)
        record()
    line.set(end)
    engine.advance(end)
    wh, covered = line.integral(end)
    if not (isclose(engine.total_wh, wh, abs_tol=1e-6) and
            isclose(engine.covered_s, covered, abs_tol=1e-6)):
        raise ArithmeticError("timeline/ledger mismatch")
    return engine, line, methods


def floor_bound(part):
    """Lower bound under the original 30 s EAST, reset and recovery rules.
    Count no extra time for VA, recent incompatibility or timer scheduling.
    """
    _, start, end, rows = part
    blocked, seen, sums = set(), {}, Counter()
    recovery = False
    last = start
    expiry = 0
    anchor = None
    for t, kind, value in [*rows, (end, "", None)]:
        if t > start:
            if recovery:
                sums["invalid_until_eligible"] += t - last
            else:
                sums["unrefreshed_east"] += max(0, t-max(last, expiry))
            last = t
        if not kind:
            break
        if kind.startswith("s"):
            seen[kind[1:]] = value
            continue
        previous = seen.get(kind)
        seen[kind] = value
        if value is None:
            blocked.add(kind)
            recovery = True
            anchor = None
            continue
        if previous is None or value == previous:
            continue
        blocked.discard(kind)
        if kind == "e":
            expiry = t+30000
            if recovery and not blocked:
                if anchor is None:
                    anchor = t, value
                elif t-anchor[0] >= 10000 and value-anchor[1] >= 2:
                    recovery = False
    sums["total"] = sum(sums.values())
    return {k+"_s": v/1000 for k, v in sums.items()}


def pilot(folder, *, models=MAIN, delay=0.):
    if not isfinite(delay) or delay < 0:
        raise ValueError("nonnegative timer latency required")
    parts, bins = read_private(folder)
    extra, more = read_private(folder, fresh=True)
    parts += extra
    bins += more
    out = {"week_minimum": floor_bound(parts[2])}
    for name, ids in [("older", (0, 1)), ("week", (2,)), ("check", (3,)), ("fresh", (4,))]:
        outcome = out[name] = {}
        traces = {}
        for label, cls in models.items():
            chunks, losses, counters, seconds = [], [], Counter(), Counter()
            reference = 0
            for n in ids:
                seg, delta, gaps, times, counts, bounds = evaluate(
                    cls, parts[n], mask=name == "older",
                    before=ReplayClock(delay))
                if label == "G":
                    for j, de, _, _, valid in seg:
                        actual, a, ga, b, gb = bins[n][j]
                        if de != actual:
                            raise ValueError("meter alignment")
                        traces.setdefault("recorded", []).append((j, de, a, ga, valid))
                        traces.setdefault("hybrid", []).append((j, de, b, gb, valid))
                chunks.extend(seg)
                reference += delta
                seconds.update(times)
                counters.update(counts)
                losses.extend(gaps)
            traces[label] = chunks
            outcome[label] = dict(gaps=len(losses), max_s=round(max(losses, default=0), 3),
                                  median_s=round(median(losses), 3) if losses else None,
                                  over_30_s=sum(t >= 30. for t in losses),
                                  seconds={k: round(v, 3) for k, v in seconds.items()},
                                  counts_including_warmup=counters)
        for label, data in traces.items():
            row = outcome.setdefault(label, {})
            row["overall"] = report(data, reference)
            if name == "week":
                row["daily_pct"] = [report(data[i*288:(i+1)*288], b-a)["pct"]
                                    for i, (a, b) in enumerate(zip(bounds, bounds[1:]))]
        for key, subset in [("paired", ["G", "new", "hybrid"]), ("both", ["G", "new"])]:
            indices = [i for i in range(len(chunks))
                       if all(traces[m][i][4] and traces[m][i][3] < 1e-6 for m in subset)]
            for label in subset:
                sub = [traces[label][i] for i in indices]
                outcome[label][key] = report(sub, sum(x[1] for x in sub)) if sub else None
        for key, complete, after in (("regained", False, True), ("lost", True, False)):
            s = [(a, b) for a, b in zip(traces["G"], traces["new"], strict=True)
                 if a[4] and (a[3] < 1e-6) == complete and (b[3] < 1e-6) == after]
            outcome[key] = {"n": len(s)}
            if s:
                for i, label in enumerate(("G", "new")):
                    outcome[key][label] = report([r[i] for r in s], sum(a[1] for a, _ in s))
    return out


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", type=Path)
    parser.add_argument("--ablation", action="store_true")
    parser.add_argument("--delay", type=float, default=0.)
    args = parser.parse_args()
    models = ALL if args.ablation else MAIN
    if args.private:
        results = pilot(args.private, models=models, delay=args.delay)
    else:
        if args.delay:
            parser.error("--delay requires --private")
        results = {"profiles": profiles(models, timeline),
                   "fixtures": synthetic(models, timeline, "G")}
    print(json.dumps(results, indent=2, allow_nan=False))
