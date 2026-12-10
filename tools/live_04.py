"""Passively evaluate only the emitted EAST/SINSTS pair, without exporting a trace."""
import argparse
from collections import Counter
import json
import sys

from pilot_mqtt_logs import TOPIC, timestamp
from pilot_record import Deindex, value
from replay_02 import errors, intervals, response, score
from replay_03 import cadence, new_engine, trace
from tic_observe import describe


def select(lines, topic, start, end):
    rows, counts = [], Counter()
    epoch = Deindex()
    last = None
    for line in lines:
        match = TOPIC.search(line)
        if not match or match[1] != topic:
            continue
        t = timestamp(line.split(" ", 1)[0])
        if t is None:
            counts["invalid_timestamp"] += 1
            continue
        if not start <= t < end:
            continue
        try:
            data = json.loads(match[2])
            if not isinstance(data, dict):
                raise ValueError
        except ValueError:
            counts["invalid_payload"] += 1
            continue
        t = round(t - start, 6)
        if last is not None and t < last:
            raise ValueError("publication log is not chronological")
        last = t
        east = value(data.get("current_summ_delivered"), 1000)
        va = value(data.get("apparent_power"), 1)
        if east is None or va is None:
            counts["incomplete"] += 1
        east, segment = epoch.add(east)
        rows.append((t, east, segment, float(va) if va is not None else None))
    return rows, counts


def feed(engine, rows):
    last_segment = last_east = last_va = None
    initialized = False
    for t, east, segment, va in rows:
        if initialized:
            if segment != last_segment:
                engine.report(t, "energy", None)
            engine.report(t, "energy", east, "Wh",
                          observed_equal=segment == last_segment and (last_east is None or east == last_east))
            engine.report(t, "apparent", va, "VA", observed_equal=last_va is None or va == last_va)
        else:
            # The first full payload could be entirely cached. It only
            # supplies a baseline for observing later field differences.
            initialized = True
            engine.advance(t)
        last_segment = segment
        last_east, last_va = east, va
        yield t


def measure(rows, counts, duration):
    # 04 changes the HA adapter only. The same receipt-time kernel is therefore
    # the 03 and 04 shadow; this stream has no HA cold-state/availability events.
    engine = new_engine("bounded_east", 0)
    held = Counter()
    def timed():
        last, method, deadline = 0., None, 0.
        for t in feed(engine, rows):
            if method is not None:
                held[method] += max(0., min(t, deadline) - last)
            last, method, deadline = t, engine.method, engine.deadline
            yield t
        if method is not None:
            held[method] += max(0., min(duration, deadline) - last)
    timeline = trace(engine, timed(), duration)
    gaps, cursor = [], 0.
    for a, b in zip(timeline.starts, timeline.ends):
        if a > cursor:
            gaps.append(a - cursor)
        cursor = b
    if cursor < duration:
        gaps.append(duration - cursor)
    obs = [r for t, east, epoch, va in rows for r in (
        {"t": t, "src": "east", "v": east, "epoch": epoch}, {"t": t, "src": "va", "v": va},
    )]
    blocks = list(intervals(obs))
    stable = []
    for start in range(0, duration - 59, 60):
        points = [(t, va) for t, _, _, va in rows if start <= t < start + 60]
        times = [start, *(t for t, _ in points), start + 60]
        values = [va for _, va in points if va is not None]
        if (len(values) == len(points) and len(values) >= 2 and max(values) - min(values) <= 2
                and max(b-a for a, b in zip(times, times[1:])) <= 30):
            stable.append(timeline.integral(start + 60)[1] - timeline.integral(start)[1])
    times = [r[0] for r in rows]
    _, coverage = timeline.integral(duration)
    bands = Counter()
    for a, b, watts in zip(timeline.starts, timeline.ends, timeline.watts):
        bands["below_150" if watts < 150 else "150_to_12000" if watts <= 12000 else "above_12000"] += b - a
    transitions = Counter()
    for a, b in zip(rows, rows[1:]):
        energy, apparent = a[1:3] != b[1:3], a[3] != b[3]
        transitions["both" if energy and apparent else "east_only" if energy
                    else "sinsts_only" if apparent else "neither"] += 1
    return {
        "basis": "Zigbee2MQTT emission, shared kernel 03/04, not the HA bus or physical time",
        "duration_s": duration, "publications": len(rows), "discard_counts": dict(counts),
        "publication_gap_s": describe([b-a for a, b in zip(times, times[1:])]),
        "transitions": dict(transitions),
        "init_from_first_publication_s": timeline.starts[0] - times[0] if timeline.starts else None,
        "covered_pct": 100 * coverage / duration,
        "estimated_w_band_covered_s": dict(bands),
        "method_covered_s": dict(held),
        "unavailable_run_s": describe(gaps),
        "cadence": cadence(timeline),
        "observed_sinsts_response": response(timeline, obs),
        "stable_va_minutes": len(stable),
        "stable_va_coverage_pct": 100 * sum(stable) / (60 * len(stable)) if stable else None,
        "eligible_east_blocks": len(blocks),
        "energy_check": score(list(errors(timeline, blocks).values())),
        "last_causal_control": ({"duration_s": engine.control.duration_s,
                                 "coverage_pct": 100, "signed_pct": engine.control.error_pct}
                                if engine.control is not None else None),
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--topic", required=True)
    p.add_argument("--start", type=int, required=True)
    p.add_argument("--end", type=int, required=True)
    a = p.parse_args()
    if not 0 < (duration := a.end - a.start) <= 900:
        p.error("observation must be between 1 and 900 seconds")
    rows, counts = select(sys.stdin, a.topic, a.start, a.end)
    print(json.dumps(measure(rows, counts, duration), indent=2, allow_nan=False))
    return 0 if rows else 2


if __name__ == "__main__":
    sys.exit(main())
