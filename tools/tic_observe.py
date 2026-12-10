"""Summarize only allowlisted TIC fields of one exact ZLinky publication log."""
import argparse
from collections import Counter
import json
import math
import statistics
import sys

from pilot_mqtt_logs import TOPIC, timestamp

FIELDS = ("current_summ_delivered", "apparent_power", "active_power", "rms_current",
          "rms_voltage", "apparent_power_ph_b", "active_power_ph_b", "last_seen",
          "current_date", "acquisition_interval")


def describe(data):
    a = sorted(data)
    if not a:
        return {"n": 0}
    return {"n": len(a), "median": statistics.median(a), "p95": a[math.ceil(.95 * len(a)) - 1],
            "max": a[-1]}


def observe(lines, topic):
    present, changed, joints = Counter(), Counter(), Counter()
    previous = None
    times, lag = [], []
    malformed = 0
    for line in lines:
        m = TOPIC.search(line)
        if not m or m[1] != topic:
            continue
        t = timestamp(line.split(" ", 1)[0])
        try:
            row = json.loads(m[2])
            if t is None or not isinstance(row, dict):
                raise ValueError
        except ValueError:
            malformed += 1
            continue
        if times and t < times[-1]:
            raise ValueError("publication log is not chronological")
        times.append(t)
        for key in FIELDS:
            if key in row and row[key] is not None:
                present[key] += 1
                if previous is not None and key in previous and previous[key] != row[key]:
                    changed[key] += 1
        if previous is not None and all(k in row and k in previous for k in FIELDS[:2]):
            e, s = (row[k] != previous[k] for k in FIELDS[:2])
            joints["both" if e and s else "east_only" if e else "sinsts_only" if s else "neither"] += 1
        if (seen := timestamp(row.get("last_seen"))) is not None:
            lag.append(t - seen)
        previous = {k: row[k] for k in FIELDS if k in row}
    gaps = [b-a for a, b in zip(times, times[1:])]
    return {"publications": len(times), "malformed": malformed, "present": dict(present),
            "changed": dict(changed), "east_sinsts_transitions": dict(joints),
            "publication_gap_s": describe(gaps), "gaps_over_30s": sum(g > 30 for g in gaps),
            "last_seen_to_emission_s": describe(lag)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--topic", required=True)
    print(json.dumps(observe(sys.stdin, parser.parse_args().topic), indent=2, allow_nan=False))
