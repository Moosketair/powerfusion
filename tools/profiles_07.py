"""Re-use the 56 simulated profiles from the initial JS screen (no pilot data)."""
from collections import Counter
import json
from math import floor, hypot
from trial07 import MODELS, track


def fixture(name, phase):
    seed = 9137 + phase * 197

    def rand():
        nonlocal seed
        seed = (seed * 1664525 + 1013904223) % 2**32
        return seed / 2**32

    ns, ne = 1+phase % 6, 1+(phase*3) % 7
    wh, old_s, old_e, change, old_w = .25, None, None, -100, 0
    rows, truth = [], []
    for t in range(7200):
        idx = (t//83) % 6
        w = (460, 2900, 470, 5100, 740, 2200)[idx]
        s = hypot(w, 560)
        if name == "varyingPF":
            s = w/(.57, .96, .78, .85, .67, .91)[idx]
        elif name == "steadyPF":
            s = w/.82
        elif name == "lowLoad":
            w = (160, 210, 310, 190, 430, 240)[idx]
            s = hypot(w, 290)
        elif name == "cycling":
            w = 640 + 3380*(t % 57 < 14) + 2450*(t % 384 < 155)
            s = hypot(w, 590)
        elif name == "longPlateau":
            w, s = 150, 300
        elif name == "badData":
            w, s = 6000, 3000
        if abs(w-old_w) >= 500:
            change = t
        old_w = w
        truth.append((w, t-change < 10))
        if t == ns:
            value = s if name == "longPlateau" else floor(s+8*(rand()-.5)+.5)
            if value != old_s:
                rows.append((t, "apparent", value, "VA", {}))
            old_s = value
            ns += 6 + (rand() > .5)
        if t == ne:
            value = floor(wh)
            if value != old_e:
                rows.append((t, "energy", value, "Wh", {}))
            old_e = value
            ne += 6 + (rand() > .5)
        wh += w/3600.
    # Previous screen applied simultaneous EAST first. Integer times permit
    # exact integration by sampling the start of every scored second.
    rows.sort(key=lambda row: (row[0], row[1] != "energy"))
    return rows, truth


def profiles(models=MODELS, tracker=track):
    out = {}
    for case in ("resistive", "varyingPF", "steadyPF", "lowLoad", "cycling", "longPlateau", "badData"):
        counters = {model: Counter() for model in models}
        for phase in range(8):
            rows, truth = fixture(case, phase)
            for model, cls in models.items():
                _, line, _ = tracker(cls, rows, 7200)
                c = counters[model]
                for t in range(300, 7200):
                    w, step = truth[t]
                    output = line.value(t)
                    c["reference"] += w
                    c["total"] += 1
                    if output is None:
                        continue
                    c["covered"] += 1
                    c["sum"] += output
                    c["absolute"] += abs(output-w)
                    if step:
                        c["step_s"] += 1
                        c["step_err"] += abs(output-w)
        out[case] = {
            model: {"covered_s": c["covered"], "available_pct": round(100*c["covered"]/c["total"], 4),
                    "mae_W": round(c["absolute"]/c["covered"], 3) if c["covered"] else None,
                    "transition_s": c["step_s"],
                    "first_10_s_mae_W": round(c["step_err"]/c["step_s"], 3) if c["step_s"] else None,
                    "global_pct": round(100*(c["sum"]/c["reference"]-1), 4)}
            for model, c in counters.items()}
    return out


if __name__ == "__main__":
    print(json.dumps(profiles(), indent=2, allow_nan=False))
