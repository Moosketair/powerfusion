"""Reproduce synthetic alpha.2/alpha.3 equivalence and control resource costs."""
import argparse
from hashlib import sha256
import importlib
import json
from pathlib import Path
import sys
import tempfile
from time import process_time
import tracemalloc
from types import ModuleType

ROOT = Path(__file__).resolve().parents[1]


def load(alias, root, module):
    pkg = ModuleType(alias)
    pkg.__path__ = [str(root / "custom_components/powerfusion")]
    sys.modules[alias] = pkg
    return importlib.import_module(f"{alias}.{module}")


def replay(engine, days, wall, *, mem=False):
    digest = sha256()
    if mem:
        tracemalloc.start()
    since = process_time()
    hours = int(days * 24)
    events = updates = 0
    for t in range(0, hours * 3600, 4):
        i = t // 4
        # EAST and SINSTS are asynchronous, include idle plateaus, actual
        # interruptions and counter ruptures. All sources here are fictitious.
        for dt, source, value, unit in (
            (0., "apparent", (4400 + (i % 40) * 11) if i % 2137 > 11 else None, "VA"),
            (.75, "energy", 1_000_000 + (i % 15003) - (i % 9 == 8)
             if i % 1703 > 100 else None, "Wh"),
        ):
            now = t + dt
            wall[0] = 1_700_000_000. + now
            engine.report(now, source, value, unit)
            digest.update(repr((engine.watts, engine.deadline, engine.total_wh, engine.covered_s,
                                engine.method, engine.status)).encode())
            events += 1
            if hasattr(engine, "observation") and engine.observation.refresh(engine):
                updates += 1
    result = {"events": events, "cpu_us_per_event": round(1e6 * (process_time() - since) / events, 3),
              "digest": digest.hexdigest(), "attribute_views": updates}
    if mem:
        result["traced_retained_bytes"], result["traced_peak_bytes"] = tracemalloc.get_traced_memory()
        tracemalloc.stop()
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference", type=Path, required=True, help="directory of a v0.1.0-alpha.2 Git archive")
    parser.add_argument("--days", type=int, default=8, choices=range(1, 31))
    parser.add_argument("--memory", action="store_true", help="trace allocations (inflates CPU times)")
    args = parser.parse_args()
    wall = [1_700_000_000.]
    reference = load("pf_reference_profile", args.reference, "availability").Availability(0.)
    candidate = load("pf_candidate_profile", ROOT, "observation").ObservedAvailability(
        0., 1., 0., clock=lambda: wall[0])
    a = replay(reference, args.days, wall, mem=args.memory)
    wall[0] = 1_700_000_000.
    b = replay(candidate, args.days, wall, mem=args.memory)
    assert a["digest"] == b["digest"]
    store = importlib.import_module("pf_candidate_profile.energy_store")
    with tempfile.TemporaryDirectory() as name:
        path = Path(name) / "ledger"
        length = 20
        since = process_time()
        for _ in range(length):
            store.write_total(path, candidate.total_wh, candidate.observation.horizons.snapshot())
        cost = (process_time() - since) * 1000 / length
        read_total, _ = store.read_ledger(path)
        assert read_total == candidate.total_wh
        print(json.dumps({"reference": a, "candidate": b, "ledger_bytes": path.stat().st_size,
                          "checkpoint_cpu_ms": round(cost, 3)}, indent=2))


if __name__ == "__main__":
    main()
