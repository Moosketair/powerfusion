"""Bounded, session-only timing diagnostics (no individual samples)."""
from bisect import bisect_left
from collections import Counter
from math import ceil

INTERVAL_BOUNDS = (.1, .25, .5, 1, 2, 3, 5, 8, 10, 15, 20, 30, 45, 60, 120, 300, 900, 3600)


class Telemetry:
    def __init__(self):
        self.received = Counter()
        self.calculated = Counter()
        self.expired = Counter()
        self.inconsistent = Counter()
        self.controls = Counter()
        self.method_s = Counter()
        self.causes_s = Counter()
        self.window_causes_s = Counter()
        self.window_context = {}
        self.outages = 0
        self.open_s = self.longest_s = 0.
        self.outage_open = False
        self.ha_state_updates = self.power_updates = self.storage_errors = 0
        self.utc_epoch_changes = 0
        self.last_power_at = None
        self.intervals = [0] * (len(INTERVAL_BOUNDS) + 1)

    def observe(self, covered, method, uncovered, reason, window_failure=None):
        if covered > 0.:
            self.outage_open = False
            self.open_s = 0.
            self.method_s[method or "unknown"] += covered
        if uncovered > 0.:
            if not self.outage_open:
                self.outages += 1
                self.outage_open = True
            self.open_s += uncovered
            self.longest_s = max(self.longest_s, self.open_s)
            self.causes_s[reason] += uncovered
            if window_failure is not None:
                self.window_causes_s[window_failure] += uncovered

    def window_event(self, kind, va, width, excess, quantum):
        if kind not in {"active_apparent_mismatch", "ratio_alternate_accepted", "window_reset_complete"}:
            return
        context = self.window_context.setdefault(kind, {
            "apparent_va": Counter(), "window_s": Counter(), "active_minus_apparent_quanta": Counter(),
        })

        def category(value, bounds):
            return "unknown" if value is None else next((f"le_{b}" for b in bounds if value <= b), "above")

        context["apparent_va"][category(va, (150, 1000, 5000, 7000, 10000, 12000))] += 1
        context["window_s"][category(width, (10, 30, 60, 300))] += 1
        gap = excess / quantum if excess is not None else None
        context["active_minus_apparent_quanta"][category(gap, (2, 4, 8, 16, 32))] += 1

    def ha_power_update(self, now, changed_number):
        self.ha_state_updates += 1
        if changed_number:
            self.power_updates += 1
            if self.last_power_at is not None:
                self.intervals[bisect_left(INTERVAL_BOUNDS, now - self.last_power_at)] += 1
            self.last_power_at = now

    def quantile(self, fraction):
        rank = ceil(sum(self.intervals) * fraction)
        if not rank:
            return None
        for bound, count in zip(INTERVAL_BOUNDS, self.intervals):
            rank -= count
            if rank <= 0:
                return {"upper_s": bound}
        return {"over_s": INTERVAL_BOUNDS[-1]}

    def summary(self, duration):
        def seconds(items):
            return {key: round(value, 3) for key, value in items.items()}

        return {
            "ha_source_events": dict(self.received),
            "estimates_calculated": dict(self.calculated),
            "ha_power_state_updates": self.ha_state_updates,
            "ha_power_numeric_updates": self.power_updates,
            "ha_power_updates_per_min": round(60 * self.power_updates / duration, 3) if duration else None,
            "ha_power_interval_median": self.quantile(.5),
            "ha_power_interval_p95": self.quantile(.95),
            "power_method_s": seconds(self.method_s),
            "power_method_pct": {key: round(100 * value / duration, 3)
                                 for key, value in self.method_s.items()} if duration else {},
            "outages": self.outages,
            "outage_s": round(sum(self.causes_s.values()), 3),
            "max_outage_s": round(self.longest_s, 3),
            "outage_causes_s": seconds(self.causes_s),
            "evidence_expirations": dict(self.expired),
            "inconsistencies": dict(self.inconsistent),
            "window_outage_causes_s": seconds(self.window_causes_s),
            "window_context": {kind: {axis: dict(counts) for axis, counts in data.items()}
                               for kind, data in self.window_context.items()},
            "block_checks": dict(self.controls),
            "persistence_errors": self.storage_errors,
            "utc_epoch_changes": self.utc_epoch_changes,
        }
