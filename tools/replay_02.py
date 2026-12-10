"""Reproduce the 02 comparison on the sealed, ZLinky-only subset of the 01 traces."""
import argparse
from bisect import bisect_right
import gc
import hashlib
import json
from pathlib import Path
import statistics
import time
import tracemalloc

from pilot_analyze import MODES, Estimator, describe, events, observations, pkg
from importlib import import_module

Acquisition = import_module(pkg.__name__ + ".acquisition").Acquisition
PIN = "dc2696ee2f4ad4867cde62353f3bc86a97f5903d873819a0e3b27fcf194eae77"
CHANNELS = {b'"src":"east"': "east", b'"src":"va"': "va"}
DAY = 86400


def load_selected(directory):
    raw = (directory / "manifest.json").read_bytes()
    if hashlib.sha256(raw).hexdigest() != PIN:
        raise ValueError("unexpected historical bundle")
    manifest = json.loads(raw)
    sets = []
    for name in ("recorder.jsonl", "zigbee2mqtt.jsonl"):
        expected = manifest["files"][name]
        digest, n, size = hashlib.sha256(), 0, 0
        out = []
        with (directory / name).open("rb") as f:
            for line in f:
                # The full checksum verifies the historical artifact; rows
                # outside EAST/SINSTS are not decoded or used by the experiment.
                digest.update(line)
                n += 1
                size += len(line)
                if name == "recorder.jsonl":
                    if not any(token in line for token in CHANNELS):
                        continue
                    row = json.loads(line)
                    if row["src"] in {"east", "va"}:
                        out.append(row)
                else:
                    row = json.loads(line)
                    out.append({k: row[k] for k in ("t", "east", "epoch", "va")})
        if (n, size, digest.hexdigest()) != (expected["lines"], expected["bytes"], expected["sha256"]):
            raise ValueError(f"{name}: bundle verification failed")
        sets.append(out)
    return sets[0], list(observations(sets[1]))


class Timeline:
    def __init__(self):
        self.starts, self.ends, self.watts, self.ws, self.seconds = [], [], [], [], []
        self.last = None

    def set(self, t, watts=None, deadline=None):
        if self.last is not None:
            since, old_w, expiry = self.last
            until = min(t, expiry)
            if until > since:
                self.starts.append(since)
                self.ends.append(until)
                self.watts.append(old_w)
                self.ws.append((self.ws[-1] if self.ws else 0.) + (until-since)*old_w)
                self.seconds.append((self.seconds[-1] if self.seconds else 0.) + until-since)
        self.last = (t, watts, deadline) if watts is not None else None

    def integral(self, t):
        i = bisect_right(self.starts, t) - 1
        if i < 0:
            return 0., 0.
        unelapsed = max(0., self.ends[i]-t)
        return (self.ws[i] - unelapsed*self.watts[i])/3600., self.seconds[i]-unelapsed

    def value(self, t):
        i = bisect_right(self.starts, t) - 1
        return self.watts[i] if i >= 0 and t < self.ends[i] else None


def make_legacy(rows, end, mode):
    estimator, timeline = Estimator(mode), Timeline()
    for t, item in events(rows):
        if item is None:
            estimator.reset()
            timeline.set(t)
        else:
            result = estimator.add(item.observation, item.energy, item.va)
            timeline.set(t, result.watts, item.expiry) if result is not None else timeline.set(t)
    timeline.set(end)
    return timeline


def feed(engine, rows):
    epoch = None
    for r in rows:
        t, val = r["t"], r["v"]
        if r["src"] == "east":
            if epoch is not None and r["epoch"] != epoch:
                engine.report(t, "energy", None)
            epoch = r["epoch"]
            engine.report(t, "energy", val, "Wh")
        else:
            engine.report(t, "apparent", val, "VA")
        yield t


def make_candidate(rows, start, end, mode, renew):
    engine, timeline = Acquisition(start, mode=mode, renew_equal=renew), Timeline()
    for t in feed(engine, rows):
        timeline.set(t, engine.watts, engine.deadline)
    timeline.set(end)
    engine.advance(end)
    # The independent experimental integrator must reproduce the runtime total.
    wh, covered = timeline.integral(end)
    assert abs(engine.total_wh-wh) < 1e-6 and abs(engine.covered_s-covered) < 1e-6
    return timeline


def intervals(rows, horizon=300):
    anchor = None
    for r in rows:
        if r["src"] != "east":
            continue
        t, e, epoch = (r[k] for k in ("t", "v", "epoch"))
        if e is None:
            anchor = None
            continue
        if anchor is None or anchor[2] != epoch:
            anchor = t, e, epoch
        elif t-anchor[0] >= horizon:
            if e-anchor[1] >= 10:
                yield anchor[0], t, e-anchor[1]
            anchor = t, e, epoch


def errors(timeline, blocks):
    out = {}
    for idx, (a, b, delta) in enumerate(blocks):
        wa, sa = timeline.integral(a)
        wb, sb = timeline.integral(b)
        if abs(sb-sa-(b-a)) < 1e-6:
            out[idx] = wb-wa-delta, delta
    return out


def score(errors):
    n = len(errors)
    if not n:
        return {"blocks": 0}
    east = sum(x[1] for x in errors)
    return {"blocks": n, "absolute_pct": 100*sum(abs(x[0]) for x in errors)/east,
            "signed_pct": 100*sum(x[0] for x in errors)/east}


def compare_common(blocks, residuals):
    shared = sorted(set.intersection(*(set(xs) for xs in residuals.values())))
    fingerprint = hashlib.sha256(json.dumps([blocks[i] for i in shared], separators=(",", ":")).encode())
    return {mode: {**score([xs[i] for i in shared]), "windows_sha256": fingerprint.hexdigest()}
            for mode, xs in residuals.items()}


def response(timeline, rows):
    steps = []
    old = None
    for r in rows:
        if r["src"] == "va":
            v = r["v"]
            if v is not None and old is not None and abs(v-old) >= max(100, .2*max(v, old)):
                steps.append(r["t"])
            old = v
    trials = 0
    responses = []
    for k, t in enumerate(steps):
        prior = timeline.value(t - 1e-7)
        if prior is None:
            continue
        trials += 1
        lim = min(t + 30., steps[k+1] if k+1 < len(steps) else float("inf"))
        i = max(0, bisect_right(timeline.starts, t)-1)
        covered_through = t
        while i < len(timeline.starts) and timeline.starts[i] < lim:
            if timeline.starts[i] > covered_through + 1e-6:
                break
            if timeline.ends[i] > t and abs(timeline.watts[i]-prior) >= 10:
                responses.append(max(timeline.starts[i]-t, 0.))
                break
            covered_through = max(covered_through, timeline.ends[i])
            i += 1
    return {"trials": trials, "delay_s": describe(responses)}


def evaluate(rows, start, end):
    rows = [r for r in rows if start <= r["t"] < end]
    blocks = list(intervals(rows))
    timelines = {f"old_{m}": make_legacy(rows, end, m) for m in MODES}
    for mode in ("derivative", "nominal", "window"):
        timelines[mode] = make_candidate(rows, start, end, mode, False)
    timelines["window_equal_ablation"] = make_candidate(rows, start, end, "window", True)
    residuals = {mode: errors(t, blocks) for mode, t in timelines.items()}
    common = compare_common(blocks, residuals)
    result = {m: {"coverage_pct": 100*t.integral(end)[1]/(end-start), "own_blocks": score(list(residuals[m].values())),
                "common_blocks": common[m],
                "observed_sinsts_response": response(t, rows)}
              for m, t in timelines.items()}
    for horizon in (60, 900):
        alt = list(intervals(rows, horizon))
        subset = {m: errors(timelines[m], alt) for m in ("old_fixed", "derivative", "window")}
        for m, x in compare_common(alt, subset).items():
            result[m].setdefault("alternate_common_horizons", {})[horizon] = x
    return result


def synthetic(va, pf, fluctuate=False):
    for t in range(0, 3600, 5):
        yield {"t": t, "src": "va", "v": va+(t//5%2 if fluctuate else 0)}
        yield {"t": t+2, "src": "east", "v": int(va*pf*(t+2)/3600.), "epoch": 0}


def synthetic_scores(va, pf, fluctuate):
    rows = list(synthetic(va, pf, fluctuate))
    expected = va*pf  # independent simulation oracle (1 VA perturbation bounded)
    models = {"old_fixed": make_legacy(rows, 3600, "fixed")}
    for m in ("window", "derivative", "nominal"):
        models[m] = make_candidate(rows, 0, 3600, m, False)
    return {m: {"coverage_pct": 100*t.integral(3600)[1]/3600.,
                "sd_w": statistics.pstdev(t.watts) if t.watts else None,
                "sample_mae_w": statistics.fmean(abs(w-expected) for w in t.watts) if t.watts else None}
            for m, t in models.items()}


def profile():
    rows = list(synthetic(1100, .8, True))
    out = {}
    for m in ("legacy", "window", "derivative"):
        measurements, peak = [], 0
        for rep in range(4):
            gc.collect()
            if rep == 3:
                tracemalloc.start()
            before = time.process_time()
            for _ in range(20):
                if m == "legacy":
                    for _ in events(rows):
                        pass
                else:
                    for _ in feed(Acquisition(0, mode=m), rows):
                        pass
            if rep != 3:
                measurements.append((time.process_time()-before)*1e6/(20*len(rows)))
            else:
                peak = tracemalloc.get_traced_memory()[1]
                tracemalloc.stop()
        out[m] = {"process_cpu_us_per_event": statistics.median(measurements), "tracemalloc_peak_bytes": peak}
    return out


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--bundle", type=Path)
    p.add_argument("--profile", action="store_true")
    args = p.parse_args()
    if args.profile:
        print(json.dumps(profile(), indent=2))
    else:
        if not args.bundle:
            p.error("--bundle is required for replay")
        recorder, mqtt = load_selected(args.bundle)
        out = {"synthetic": {"steady_low": synthetic_scores(100, .75, True),
                             "identical_va": synthetic_scores(600, .8, False),
                             "steady_moderate": synthetic_scores(600, .8, True)}}
        for split, start, end in (("exploration", 0, 3*DAY), ("tuning", 3*DAY, 4*DAY),
                                  ("validation", 4*DAY, 6*DAY), ("prior_validation", 3*DAY, 6*DAY)):
            out["recorder_" + split] = evaluate(recorder, start, end)
        for i, split in enumerate(("exploration", "tuning", "validation")):
            start = 6*DAY - 3600 + i*1200
            out["emission_" + split] = evaluate(mqtt, start, start+1200)
        print(json.dumps(out, indent=2, allow_nan=False))
