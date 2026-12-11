"""Receipt-time energy comparisons; no estimator inputs or retrospective energy."""
from dataclasses import dataclass
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation
from math import isfinite

FINE_S, COARSE_S = 300, 1800
HORIZONS = {"hour": 3600, "day": 86400, "week": 604800, "since_start": None}
RETENTION = {FINE_S: 7200, COARSE_S: HORIZONS["week"] + 2 * COARSE_S}
EPS = 1e-6
MAX_WALL = 253402300799.  # UTC datetime limit
EAST_FIELDS = (4, 8, 10)


def utc(ts):
    return datetime.fromtimestamp(ts, timezone.utc).isoformat(timespec="milliseconds")


def numeric(value):
    return type(value) is int or (type(value) is float and isfinite(value))


@dataclass(frozen=True, slots=True)
class Aggregate:
    start: float
    end: float
    reference_s: float
    estimated_wh: float
    east_wh: Decimal
    covered_s: float
    compared_s: float
    compared_estimated_wh: float
    compared_east_wh: Decimal
    missing_observed_s: float
    missing_east_wh: Decimal
    continuous: bool = True

    @classmethod
    def interval(cls, start, end, duration, calculated, east, covered):
        if not isinstance(east, Decimal):
            east = Decimal(str(east))
        complete = covered > 0. and duration - covered <= EPS
        empty = covered == 0.
        return cls(start, end, duration, calculated, east, covered,
                   duration if complete else 0., calculated if complete else 0.,
                   east if complete else Decimal(0), duration if empty else 0.,
                   east if empty else Decimal(0))

    def append(self, other):
        if other.start < self.end:
            raise ValueError("overlapping comparison intervals")
        sums = tuple(a + b for a, b in zip(self.sums(), other.sums()))
        return Aggregate(self.start, other.end, *sums,
                         self.continuous and other.continuous and self.end == other.start)

    def sums(self):
        return (self.reference_s, self.estimated_wh, self.east_wh, self.covered_s,
                self.compared_s, self.compared_estimated_wh, self.compared_east_wh,
                self.missing_observed_s, self.missing_east_wh)

    def row(self):
        row = [self.start, self.end, *self.sums(), self.continuous]
        for i in EAST_FIELDS:
            row[i] = str(row[i])
        return row

    @classmethod
    def restore(cls, row):
        if not isinstance(row, list) or len(row) != 12 or type(row[-1]) is not bool:
            raise ValueError("invalid comparison aggregate")
        values = row.copy()
        for i, value in enumerate(values[:-1]):
            if i in EAST_FIELDS:
                try:
                    if not isinstance(value, str) or not 1 <= len(value) <= 64:
                        raise ValueError("invalid comparison reference")
                    decimal = Decimal(value)
                except InvalidOperation as err:
                    raise ValueError("invalid comparison reference") from err
                if not decimal.is_finite() or not 0 <= decimal <= 10**15:
                    raise ValueError("invalid comparison reference")
                values[i] = decimal
            elif not numeric(value) or not 0 <= value <= 1e15:
                raise ValueError("invalid comparison aggregate")
        a = cls(*values)
        if (not 0 <= a.start < a.end <= MAX_WALL or not 0 < a.reference_s <= a.end - a.start + .01
                or not 0 <= a.compared_s <= a.covered_s + EPS <= a.reference_s + 2 * EPS
                or a.missing_observed_s > a.reference_s - a.covered_s + EPS
                or a.compared_estimated_wh > a.estimated_wh + EPS
                or a.compared_east_wh + a.missing_east_wh > a.east_wh
                or (a.continuous and abs(a.reference_s - (a.end - a.start)) > .01)):
            raise ValueError("inconsistent comparison aggregate")
        return a


@dataclass(frozen=True, slots=True)
class Block:
    start: float
    end: float
    duration_s: float
    estimated_wh: float
    east_wh: float

    def row(self):
        return (self.start, self.end, self.duration_s, self.estimated_wh, self.east_wh)

    @classmethod
    def restore(cls, data):
        if (not isinstance(data, list) or len(data) != 5
                or not all(numeric(x) and 0 <= x < 1e15 for x in data)
                or not data[0] < data[1] <= MAX_WALL or data[4] <= 0
                or abs(data[1] - data[0] - data[2]) > .01):
            raise ValueError("invalid retained control")
        return cls(*data)


def energy(calculated, east, minimum_wh):
    east_wh = float(east)
    return {"estimated_kwh": calculated / 1000., "east_kwh": east_wh / 1000.,
            "deviation_kwh": (calculated - east_wh) / 1000.,
            "error_pct": 100. * (calculated - east_wh) / east_wh if east >= minimum_wh else None}


class Horizons:
    """Keep ordered sums, not individual samples. Never split an EAST delta."""

    def __init__(self, started, restored=None):
        self.started = started
        self.latest = started
        self.lifetime = self.block = None
        self.buckets = {step: {} for step in RETENTION}
        if restored is not None:
            self.restore(restored)

    def add(self, interval):
        self.lifetime = interval if self.lifetime is None else self.lifetime.append(interval)
        self.latest = max(self.latest, interval.end)
        for step, bins in self.buckets.items():
            idx = int(interval.end // step)
            bins[idx] = bins[idx].append(interval) if idx in bins else interval
        self.prune(self.latest)

    def prune(self, now):
        changed = False
        for step, bins in self.buckets.items():
            cutoff = int((now - RETENTION[step]) // step)
            while bins and (first := next(iter(bins))) < cutoff:
                bins.pop(first)
                changed = True
        return changed

    def snapshot(self):
        # Immutable objects and tuples: the executor can serialize after
        # observation has moved on without racing a mutation.
        return (1, self.started, self.latest, self.block, self.lifetime,
                tuple(self.buckets[FINE_S].values()), tuple(self.buckets[COARSE_S].values()))

    @staticmethod
    def encode(snapshot):
        version, started, latest, block, lifetime, fine, coarse = snapshot
        return [version, started, latest, block.row() if block else None,
                lifetime.row() if lifetime else None,
                [item.row() for item in fine], [item.row() for item in coarse]]

    def restore(self, data):
        if (not isinstance(data, list) or len(data) != 7 or type(data[0]) is not int or data[0] != 1
                or not all(numeric(x) for x in data[1:3])
                or not 0 <= data[1] <= data[2] <= MAX_WALL):
            raise ValueError("invalid longitudinal checkpoint")
        _, self.started, self.latest, block, lifetime, fine, coarse = data
        self.block = Block.restore(block) if block is not None else None
        self.lifetime = Aggregate.restore(lifetime) if lifetime is not None else None
        for record in (self.block, self.lifetime):
            if record and not self.started <= record.start < record.end <= self.latest:
                raise ValueError("comparison outside observed dates")
        for step, rows in ((FINE_S, fine), (COARSE_S, coarse)):
            if not isinstance(rows, list) or len(rows) > RETENTION[step] // step + 2:
                raise ValueError("too many comparison buckets")
            previous = self.started
            for row in rows:
                rec = Aggregate.restore(row)
                idx = int(rec.end // step)
                if (not self.lifetime or not self.lifetime.start <= rec.start < rec.end <= self.lifetime.end
                        or rec.start < previous or idx in self.buckets[step]):
                    raise ValueError("unordered comparison buckets")
                self.buckets[step][idx] = rec
                previous = rec.end

    def views(self, now, minimum_wh):
        views = {}
        for key, duration in HORIZONS.items():
            lower = max(self.started, now - duration) if duration is not None else self.started
            now = max(self.started, now)
            nominal = now - lower
            if duration is None:
                span = self.lifetime if self.lifetime and self.lifetime.end <= now else None
            else:
                step = FINE_S if key == "hour" else COARSE_S
                span = None
                for item in self.buckets[step].values():
                    if lower <= item.start and item.end <= now:
                        span = item if span is None else span.append(item)
            views[key] = describe(span, lower, now, nominal, minimum_wh)
        return views


def describe(span, lower, now, nominal, minimum_wh):
    available = span.covered_s if span else 0.
    result = {
        "requested_start": utc(lower), "requested_end": utc(now),
        "comparison_start": utc(span.start) if span else None,
        "comparison_end": utc(span.end) if span else None,
        "coverage_pct": round(min(100., 100. * available / nominal), 3) if nominal else None,
        "uncovered_s": round(max(0., nominal - available), 3),
        "global": None, "coherence": None, "missing": None,
    }
    if span is None:
        result["status"] = "no_comparable_bounds"
        return result
    duration = span.end - span.start
    result["reference_observed_s"] = round(span.reference_s, 3)
    if span.continuous:
        result["status"] = "bounded"  # exact on comparison_start..comparison_end, not nominal edges
        result["global"] = energy(span.estimated_wh, span.east_wh, minimum_wh)
    else:
        result["status"] = "reference_gaps"
    if span.compared_s:
        result["coherence"] = {
            **energy(span.compared_estimated_wh, span.compared_east_wh, minimum_wh),
            "compared_s": round(span.compared_s, 3),
        }
    if span.missing_observed_s or (span.continuous and duration - span.covered_s <= EPS):
        unknown = duration - span.covered_s - span.missing_observed_s
        result["missing"] = {"east_kwh": float(span.missing_east_wh) / 1000.,
                             "observed_s": round(span.missing_observed_s, 3),
                             "status": "partial" if unknown > EPS or not span.continuous else "known"}
    return result
