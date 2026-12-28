"""Non-invasive hooks on the qualified receipt-time engine."""
from decimal import Decimal
from time import time

from .acquisition import CONTROL_HORIZON, MAX_AGE
from .availability import Availability, EAST_WH_PER_S, LONG_WINDOW
from .guarded import GuardedG, PAIR_S
from .longitudinal import Aggregate, Block, EPS, Horizons, utc
from .telemetry import Telemetry

CONTROL_MAX_AGE_S = 2 * CONTROL_HORIZON
ATTRIBUTE_INTERVAL_S = 300.
CLOCK_STEP_S = .5
# This is a conservative reference comparison bound, not a freshness proof
# or a new estimate. The power engine never consumes these intervals.
REFERENCE_GAP_S = LONG_WINDOW


class Observation:
    def __init__(self, mono, restored=None, *, clock=time):
        self.clock = clock
        wall = clock()
        self.horizons = Horizons(wall, restored)
        self.offset = wall - mono
        self.wall = wall
        self.clock_epoch = 0
        self.clock_valid = wall >= self.horizons.latest
        self.telemetry = Telemetry()
        self.east_anchor = self.block_anchor = None
        self.late_east_cut_at = None
        self.last_attempt = None
        self.last_valid_mono = None
        self.revision = int(restored is None)
        self.next_attributes = mono
        self.horizon_attrs = None
        self.view_key = None
        self.attributes = {}
        self.current_state = self.current_reason = None
        self.expiry_cause = "evidence_expired"

    def advance_clock(self, mono):
        offset = self.clock() - mono
        if abs(offset - self.offset) >= CLOCK_STEP_S:
            self.offset = offset
            self.clock_epoch += 1
            self.telemetry.utc_epoch_changes += 1
            self.cut_reference()
        self.wall = self.offset + mono
        self.clock_valid = self.wall >= self.horizons.latest

    def cut_reference(self):
        self.east_anchor = None

    def reject_late_east(self, now):
        self.cut_reference()
        self.late_east_cut_at = now

    def east(self, engine, value):
        if not self.clock_valid or (self.east_anchor is None and self.horizons.lifetime
                                    and self.wall <= self.horizons.lifetime.end):
            return
        current = (engine.now, self.wall, value, engine.total_wh, engine.covered_s)
        previous, self.east_anchor = self.east_anchor, current
        if previous is None:
            return
        t0, wall0, value0, total0, covered0 = previous
        duration = engine.now - t0
        delta = value - value0
        ceiling = EAST_WH_PER_S * Decimal(str(duration)) + 2 * engine.digital_quantum
        if not (0. < duration <= REFERENCE_GAP_S and self.wall > wall0 and 0 <= delta <= ceiling):
            self.telemetry.inconsistent["reference_gap" if duration > REFERENCE_GAP_S else "reference_interval"] += 1
            return
        covered = max(0., min(duration, engine.covered_s - covered0))
        estimated = engine.total_wh - total0
        self.horizons.add(Aggregate.interval(wall0, self.wall, duration, estimated, delta, covered))
        self.revision += 1

    def compare(self, engine, previous):
        if engine.anchor is previous:
            return
        prior, self.block_anchor = self.block_anchor, (self.wall, self.clock_epoch, self.clock_valid)
        if previous is None:
            self.last_attempt = None
            return
        mark = engine.control
        if self.late_east_cut_at is not None and previous[0] <= self.late_east_cut_at:
            self.last_attempt = "late_invalid_east"
        elif mark is None:
            self.last_attempt = ("coverage_gap" if abs(engine.covered_s - previous[3]
                                                       - (engine.now - previous[0])) >= EPS
                                 else "east_delta_too_small")
        elif not (prior and prior[1] == self.clock_epoch and prior[2] and self.clock_valid):
            self.last_attempt = "clock_discontinuity"
        else:
            self.horizons.block = Block(prior[0], self.wall, mark.duration_s, mark.estimated_wh, mark.east_wh)
            self.horizons.latest = max(self.horizons.latest, self.wall)
            self.last_valid_mono = engine.now
            self.last_attempt = "valid"
            self.revision += 1
        self.telemetry.controls[self.last_attempt] += 1

    def refresh(self, engine, *, force=False):
        block = self.horizons.block
        age = None if block is None else (engine.now - self.last_valid_mono if self.last_valid_mono is not None
                                         else self.wall - block.end if self.clock_valid else None)
        fresh = (block is not None and age is not None and 0 <= age < CONTROL_MAX_AGE_S
                 and self.clock_valid and engine.control is not None and self.last_attempt == "valid"
                 and self.block_anchor is not None and self.block_anchor[1] == self.clock_epoch
                 and (self.late_east_cut_at is None or (self.last_valid_mono is not None
                                                       and self.last_valid_mono > self.late_east_cut_at)))
        if not self.clock_valid:
            state, reason = "suspended", "clock_discontinuity"
        elif engine.watts is None:
            state, reason = "waiting_power", engine.status
        elif engine.anchor is None:
            state, reason = "waiting_east", "no_east_anchor"
        elif self.late_east_cut_at is not None and engine.anchor[0] <= self.late_east_cut_at:
            state, reason = "collecting", "late_invalid_east"
        elif self.block_anchor is not None and self.block_anchor[1] != self.clock_epoch:
            state, reason = "collecting", "clock_discontinuity"
        elif self.last_attempt not in (None, "valid"):
            state, reason = "collecting", self.last_attempt
        else:
            state = "collecting"
            reason = "awaiting_recent_block" if age is not None and age >= CONTROL_MAX_AGE_S else None
        self.current_state, self.current_reason = state, reason
        freshness = "fresh" if fresh else "historical" if block is not None else "no_result"
        key = (block, freshness, self.clock_valid)
        periodic = engine.now >= self.next_attributes or block != (self.view_key[0] if self.view_key else None)
        if not force and not periodic and key == self.view_key:
            return False
        # A just-obsoleted value is flagged immediately; unrelated control
        # status, age and the large horizon map do not follow every report.
        if periodic or force or (self.view_key is not None and self.clock_valid != self.view_key[2]):
            self.next_attributes = engine.now + ATTRIBUTE_INTERVAL_S
            now = max(self.horizons.started, self.wall)
            self.horizon_attrs = self.horizons.views(now, 10 * engine.digital_quantum) if self.clock_valid else None
            self.horizon_as_of = utc(now) if self.clock_valid else None
        attrs = {"last_valid_at": utc(block.end) if block else None,
                 "block_start": utc(block.start) if block else None, "block_end": utc(block.end) if block else None,
                 "window_s": round(block.duration_s, 3) if block else None,
                 "coverage_pct": 100 if block else None,
                 "age_s": round(age, 1) if age is not None and age >= 0 and self.clock_valid else None,
                 "freshness": freshness, "control_state": state, "control_reason": reason,
                 "longitudinal_started_at": utc(self.horizons.started),
                 "horizons_as_of": self.horizon_as_of if self.clock_valid else None,
                 "horizons": self.horizon_attrs if self.clock_valid else None}
        changed = attrs != self.attributes
        self.view_key, self.attributes = key, attrs
        return changed


class _Observed:
    """Observe the selected engine without altering its decisions."""

    def __init__(self, now, quantum, total_wh, restored=None, *, clock=time):
        super().__init__(now, quantum, total_wh)
        self.observation = Observation(now, restored, clock=clock)

    def advance(self, now):
        old, until, method, status = self.now, self.deadline, self.method, self.status
        window_failure = self.window_failure
        pending = getattr(self, "pending", None)
        parameter, average, apparent = self.parameter_at, self.average_at, self.va_at
        good = super().advance(now)
        obs = self.observation
        if not good:
            obs.cut_reference()
            return good
        obs.advance_clock(now)
        covered = max(0., min(now, until) - old) if until is not None else 0.
        if until is not None and now >= until:
            east_at = parameter if method in {"adaptive_ratio", "additive"} else average if method == "east_mean" else None
            east_cut = east_at is not None and east_at + MAX_AGE == until
            va_cut = apparent is not None and apparent + MAX_AGE == until
            obs.expiry_cause = ("expired_east_and_sinsts" if east_cut and va_cut else
                                "expired_east" if east_cut else "expired_sinsts" if va_cut else "evidence_expired")
            if method == "phase_guard" and pending and pending.until == until:
                obs.expiry_cause = "expired_local_proof"
            elif method == "awaiting_pair" and pending and until == pending.at + PAIR_S:
                obs.expiry_cause = "pair_timeout"
            status = "evidence_expired"
        if status == "evidence_expired":
            status = obs.expiry_cause
        elif status in {"invalid_source", "late_invalid_east", "late_invalid_sinsts"}:
            status = ("invalid_east_and_sinsts" if self.blocked == {"energy", "apparent"} else
                      status if status != "invalid_source" else
                      "invalid_east" if "energy" in self.blocked else "invalid_sinsts")
        obs.telemetry.observe(covered, method, max(0., now - old - covered), status,
                              window_failure if status == "inconsistent_window" else None)
        expired = obs.telemetry.expired
        east = None
        for name, anchor in (("east_ratio", parameter), ("east_mean", average), ("sinsts", apparent)):
            if anchor is not None and now >= anchor + MAX_AGE:
                expired[name] += 1
                if name != "sinsts" and anchor != east:
                    expired["east"] += 1
                    east = anchor
        return good

    def report(self, now, source, value, unit=None, **options):
        tracked = (f"{source}_observed_change", f"{source}_proven")
        previous = sum(self.counters[key] for key in tracked)
        invalid, reset = self.counters["invalid"], self.counters["resets"]
        super().report(now, source, value, unit, **options)
        if source == "energy":
            if self.counters["invalid"] > invalid or self.counters["resets"] > reset:
                self.observation.cut_reference()
            if sum(self.counters[key] for key in tracked) > previous:
                # The independent reference also covers estimator abstention.
                # Its own adjacent-delta validation rejects EAST jumps;
                # SINSTS contradictions do not by themselves invalidate EAST.
                self.observation.east(self, self.values[source])

    def invalidate(self, now, reason):
        super().invalidate(now, reason)
        if reason == "source_binding_changed":
            self.observation.cut_reference()

    def stop(self, now):
        super().stop(now)
        self.observation.cut_reference()

    def _compare(self, east):
        previous = self.anchor
        super()._compare(east)
        self.observation.compare(self, previous)

    def _publish(self, renewed):
        super()._publish(renewed)
        if self.method is not None:
            self.observation.telemetry.calculated[self.method] += 1

    def _window_event(self, kind, width=None, excess=None):
        super()._window_event(kind, width, excess)
        self.observation.telemetry.window_event(kind, self.va, width, excess, self.quantum)

    def _inconsistent(self, east, kind, width):
        counts = self.observation.telemetry.inconsistent
        counts[kind] += 1
        if kind != "east_step_envelope":
            # Legacy category remains readable; do not sum it with detailed categories.
            counts["window_envelope"] += 1
        super()._inconsistent(east, kind, width)


class ObservedAvailability(_Observed, Availability):
    """Reference for reproducible pre-07 experiments."""


class ObservedG(_Observed, GuardedG):
    """The sole engine instantiated by the Home Assistant adapter."""
