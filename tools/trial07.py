"""Reproducible, offline 07 lab. No production service or recording is required for synthetic runs."""
import argparse
from collections import Counter
from functools import partial
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean

from curves_07 import Availability, CurveAvailability
from replay_06 import quality, track, phase_fixture, high_steps

MODELS = {"A4": Availability, "G": partial(CurveAvailability, curve="G"),
          "H": partial(CurveAvailability, curve="H")}
BLOCK = 300_000
INPUTS = {"in.dat": "301486005ce340683e989c181fc4b08fa2f2765ffa4ed5993f9a15fd468f3ca3",
          "bins.json": "040b4f0f0833e8deb22bec673854c6ed03a73464867b18a81aad0ecc96bbef7d"}


FRESH = {"fresh.dat": "44c793701eb6d3d18438308fc230f5f2fba3359aa40a562071c8e0fcae43cc11",
         "fresh.json": "c12df906c1da7a6f4f26c0d3dc12e08875b33af44d11cadce99c1694de5bd29b"}


def parse(raw, count=4):
    parts = []
    for line in raw.splitlines():
        if line.startswith("#"):
            _, n, start, end = line.split()
            n, start, end = int(n), int(start), int(end)
            if n != len(parts) or not 0 <= start < end or (end - start) % BLOCK:
                raise ValueError("invalid segment")
            rows = []
            parts.append((n, start, end, rows))
            continue
        if not parts:
            raise ValueError("segment header required")
        t, kind, value = line.split()
        t = int(t)
        value = None if value == "?" else int(value)
        if (kind not in {"se", "sv", "e", "v"} or not 0 <= t <= end
                or (rows and rows[-1][0] > t) or (kind.startswith("s") and t != 0)
                or (value is not None and value < 0)):
            raise ValueError("invalid input row")
        rows.append((t, kind, value))
    if len(parts) != count or any(not part[-1] for part in parts):
        raise ValueError("wrong number of non-empty segments")
    return parts


def read_private(folder, fresh=False):
    files = {}
    for name, digest in (FRESH if fresh else INPUTS).items():
        raw = (folder / name).read_bytes()
        if sha256(raw).hexdigest() != digest:
            raise ValueError("pilot input differs from the frozen experiment")
        files[name] = raw.decode("ascii")
    if fresh:
        return parse(files["fresh.dat"], 1), json.loads(files["fresh.json"])
    return parse(files["in.dat"]), json.loads(files["bins.json"])


def old_mask(n, start, rows):
    excluded = set()
    last = None
    if n < 2:
        for t, kind, _ in rows:
            if kind == "e" and t >= start:
                if last is not None and t - last > 75_000:
                    excluded.update(range((last-start)//BLOCK, (t-start-1)//BLOCK + 1))
                last = t
    return excluded


def observe(engine, edge, gaps, times, since=None):
    """Count gaps exactly, splitting at the deadline even between two reports."""
    left = max(engine.now, since) if since is not None else engine.now
    until = max(left, min(edge, engine.deadline)) if engine.deadline is not None else left
    if until > left:
        times[engine.method] += until - left
        if engine.watts < 50 and engine.va is not None and engine.va > 200:
            times["low_output"] += min(until, engine.va_at + 30.) - left
    if edge > until:
        if gaps and gaps[-1][1] == until:
            gaps[-1][1] = edge
        else:
            gaps.append([until, edge])


def evaluate(cls, part, *, mask=True, before=None):
    n, start, end, rows = part
    excluded = old_mask(n, start, rows) if mask else set()
    engine = cls(0.)
    i = 0
    data, gaps, boundaries = [], [], []
    old = latest = None
    snapshots = {}
    times = Counter()
    for stop in range(start, end+1, BLOCK):
        j = (stop-start)//BLOCK - 1
        score = j >= 0 and j not in excluded
        while i < len(rows) and rows[i][0] <= stop:
            t, kind, value = rows[i]
            i += 1
            if kind.startswith("s"):
                snapshots[kind[1:]] = value
                continue
            if kind == "e":
                latest = t, value
            last = snapshots.get(kind)
            snapshots[kind] = value
            if value is not None and (last is None or value == last):
                continue  # initial states and first numeric recoveries are untrusted
            if before is not None:
                before(engine, t/1000., gaps, times, score, False)
            elif score:
                observe(engine, t/1000., gaps, times)
            engine.report(t/1000., "energy" if kind == "e" else "apparent", value,
                          "Wh" if kind == "e" else "VA")
        if before is not None:
            total, covered = before(engine, stop/1000., gaps, times, score, True)
        else:
            if score:
                observe(engine, stop/1000., gaps, times)
            engine.advance(stop/1000.)
            total, covered = engine.total_wh, engine.covered_s
        new = (latest[1] if latest else None, total, covered)
        if (j+1) % 288 == 0:
            boundaries.append(new[0])
        if score:
            de = None if old[0] is None or new[0] is None else new[0]-old[0]
            eligible = de is not None and 0 < de < 1260 and stop-latest[0] < 30_000
            data.append((j, de, new[1]-old[1], max(0., 300.-(new[2]-old[2])), eligible))
        if old is None:
            first = new
        old = new
    east = sum(x[1] for x in data) if excluded else new[0]-first[0]
    losses = [b-a for a, b in gaps]
    if abs(sum(losses) - sum(x[3] for x in data)) > 1e-5:
        raise ArithmeticError("deadline and ledger disagree")
    return data, east, losses, times, engine.counters, boundaries


def report(rows, east):
    wh = sum(x[2] for x in rows)
    valid = [x for x in rows if x[4]]
    full = [x for x in valid if x[3] < 1e-6]
    strong = [x for x in valid if x[1] >= 5000/12]
    low = [x for x in valid if x[1] <= 500/12]

    def err(a):
        return round(mean(abs(d[2]-d[1]) for d in a), 4) if a else None

    loss = sum(x[3] for x in rows)
    return dict(blocks=len(rows), reference_Wh=east, Wh=round(wh, 3), pct=round(100*(wh/east-1), 4),
                missing_s=round(loss, 3), coverage=round(100*(1-loss/(300*len(rows))), 4),
                mae5=err(valid), n5=len(valid), high=err(strong), n_high=len(strong),
                low=err(low), n_low=len(low), complete_mae=err(full), n_full=len(full),
                complete_bias_Wh=round(sum(x[2]-x[1] for x in full), 3),
                incomplete_bias_Wh=round(sum(x[2]-x[1] for x in valid if x[3] >= 1e-6), 3))


def replay(parts, bins):
    results = {}
    groups = [("older", [0, 1]), ("week", [2]), ("check", [3])]
    if len(parts) == 1:
        groups = [("fresh", [0])]
    for label, selection in groups:
        all_rows = {"recorded": [], "hybrid": []}
        results[label] = out = {}
        for model, cls in MODELS.items():
            data, east, gaps, times, counts = [], 0, [], Counter(), Counter()
            for n in selection:
                seg, delta, losses, seconds, counters, boundaries = evaluate(cls, parts[n], mask=label == "older")
                if model == "A4":
                    for j, de, _, _, valid in seg:
                        ref, a, lost_a, b, lost_b = bins[n][j]
                        if ref != de:
                            raise ValueError("misaligned Recorder blocks")
                        all_rows["recorded"].append((j, de, a, lost_a, valid))
                        all_rows["hybrid"].append((j, de, b, lost_b, valid))
                data.extend(seg)
                east += delta
                gaps.extend(losses)
                times.update(seconds)
                counts.update(counters)
            all_rows[model] = data
            out[model] = dict(gaps=len(gaps), over_60s=sum(g >= 60 for g in gaps),
                              longest_s=round(max(gaps, default=0), 3),
                              seconds={k: round(v, 3) for k, v in times.items()},
                              counts_including_warmup=counts)
        for group, models in [("common_all", list(all_rows)), ("common_with_hybrid", ["hybrid", "G", "H"])]:
            indices = [i for i in range(len(data))
                       if all(all_rows[m][i][4] and all_rows[m][i][3] < 1e-6 for m in models)]
            for m in models:
                sub = [all_rows[m][i] for i in indices]
                out.setdefault(m, {})[group] = report(sub, sum(x[1] for x in sub)) if sub else None
        for model, rows in all_rows.items():
            out[model]["overall"] = report(rows, east)
            if label == "week":
                days = [rows[j:j+288] for j in range(0, len(rows), 288)]
                out[model]["days_pct"] = [report(day, right-left)["pct"] if None not in (left, right) else None
                                          for day, left, right in zip(days, boundaries[:-1], boundaries[1:], strict=True)]
    return results


def plateau(power):
    # Identical apparent values have no field-level proof.
    rows = [(t, "apparent", 300, "VA", {}) for t in range(0, 1800, 6)]
    rows += [(t, "energy", power*t//3600, "Wh", {}) for t in range(0, 1800, 6)]
    return rows, [power]*1800, ()


def synthetic(models=MODELS, tracker=track, baseline="A4"):
    result = {}
    for seed in (701, 12345, 72341, 97129):
        scenarios = {"steps": high_steps(seed),
                     "conflict": phase_fixture(10000, seed, fault=True),
                     "burst": phase_fixture(10000, seed, batch=True)}
        for watts in (150, 1000, 5000, 7000, 8000, 10000, 12000):
            scenarios[str(watts)] = phase_fixture(watts, seed)
        if seed == 701:
            for watts in (75, 150):
                scenarios[f"flat_{watts}"] = plateau(watts)
        for label, (rows, truth, steps) in scenarios.items():
            runs = {m: tracker(cls, rows, len(truth)) for m, cls in models.items()}
            key = f"{seed}_{label}"
            result[key] = {}
            for m in models:
                if m == baseline:
                    continue
                # The lot 06 helper names its two positions alpha3 and alpha4.
                base, trial = quality([runs[baseline], runs[m]], truth, steps).values()
                result[key][m] = {"baseline": base, "candidate": trial}
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", type=Path, help="frozen private 4-segment pilot bundle")
    parser.add_argument("--fresh", type=Path, help="frozen private 25-minute control bundle")
    args = parser.parse_args()
    result = synthetic() if args.private is None and args.fresh is None else {}
    if args.private:
        result.update(replay(*read_private(args.private)))
    if args.fresh:
        result.update(replay(*read_private(args.fresh, fresh=True)))
    print(json.dumps(result, indent=2, allow_nan=False))
