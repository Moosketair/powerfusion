"""Experimental causal G adaptation. No HA entry point."""
from dataclasses import dataclass

from curves_07 import CurveAvailability, MAX_AGE

PAIR_S = 2.
PHASE_S = 4.
RECENT_S = 8.
WAIT_SCREEN_VA = 3600.  # screening only, never a power estimate


@dataclass(frozen=True)
class Pending:
    at: float
    until: float
    va: float
    ratio: float
    correction: float | None
    excess: float
    step: float
    seconds: float


class PhaseG(CurveAvailability):
    """Quarantine a mismatched interval. Never use that interval in a new fit."""

    # Separate switches for the offline ablation study, never exposed by HA.
    pair = True
    timer = True
    smooth = True

    def __init__(self, now, quantum=1., total_wh=0., *, fallback=True):
        super().__init__(now, quantum, total_wh, fallback=fallback)
        self.rise = 0.
        self.checked = False
        self.mode = "lab_phase_g"
        self.pending = None
        self.confirmed = False

    def _break(self, reason):
        self.pending = None
        self.rise = 0.
        self.confirmed = False
        super()._break(reason)

    def advance(self, now):
        result = super().advance(now)
        p = self.pending
        if p and (now >= p.until or (not self.confirmed and now > p.at + PAIR_S)):
            self.pending = None
            self.confirmed = False
        return result

    def report(self, now, source, value, unit=None, **options):
        old = self.va
        old_at = self.va_at
        # The periodic callback can run after a state_reported event. An
        # accepted duplicate is also a wake-up, never a fresh observation.
        key = f"{source}_unproven_equal"
        equal_before = self.counters[key]
        due = self._east_due(now)
        super().report(now, source, value, unit, **options)
        if due and self.counters[key] > equal_before:
            self._publish(True)
            self.counters["east_on_equal_wakeup"] += 1
        if source == "apparent" and self.va is not None and (self.va_at != old_at or self.va != old):
            self.rise = (max(0., self.va-old)
                         if old_at is not None and now < old_at + MAX_AGE else 0.)

    def _estimate(self, east, stamped, progressed):
        self.checked = False
        super()._estimate(east, stamped, progressed)

    def _alternate_ratio(self, east, failed_width):
        self.checked = True
        return super()._alternate_ratio(east, failed_width)

    def _power(self, ratio, correction):
        proportional = ratio*self.va
        if correction is None:
            return proportional
        base = max(.5*proportional, self.va - correction)
        # When subtraction leaves less than half the current VA, ease
        # toward the accepted ratio. No coefficient or clock is trained.
        weight = (max(0., 1.-2.*base/self.va)*min(1., 2.*(1.-ratio))
                  if self.smooth else 0.)
        return base + weight*(proportional - base)

    def _from_apparent(self):
        return (self._power(self.parameter, self.correction),
                "adaptive_ratio" if self.correction is None else "additive")

    def _accept_ratio(self, ratio, stamped):
        self.pending = None
        self.confirmed = False
        super()._accept_ratio(ratio, stamped)

    def _inconsistent(self, east, kind, width):
        candidate = None
        if (self.pair and self.checked and kind == "active_apparent_mismatch" and not self.ratio_disputed
                and self.va and self.parameter_at is not None and self.local_at is not None
                and self.watts is not None and self.method in {"additive", "adaptive_ratio"}
                and self.now < self.local_at + MAX_AGE and 10. <= width <= 60.):
            recent = next(self._windows(east, 60.), None)
            if recent:
                _, de, vah, _ = recent
                last, old, _, _ = self.points[-1]
                extra = float(de) - vah - 2*self.quantum
                candidate = Pending(self.last_observation["energy"],
                                    min(self.local_at, self.parameter_at) + MAX_AGE,
                                    self.va, self.parameter, self.correction, extra,
                                    float(east-old), self.now-last)
        previous = self.watts, self.deadline
        if candidate or (self.pair and self.checked and kind == "active_apparent_mismatch"
                         and self.va and self.now - self.va_at <= PAIR_S
                         and self.method in {"east_mean", "phase_guard"}):
            self.retry_allowed = True
        self.pending = None
        self.confirmed = False
        super()._inconsistent(east, kind, width)
        if candidate:
            self.pending = candidate
            self.counters["pending_pair"] += 1
            if self.now - self.va_at <= RECENT_S and self._plausible(candidate, self.rise):
                self.confirmed = True
                self.counters["phase_early"] += 1
                self._publish(False)
            elif (self.now < candidate.at + PAIR_S
                  and candidate.step <= max(WAIT_SCREEN_VA, candidate.va) *
                  (candidate.seconds + PHASE_S) / 3600. + 2*self.quantum):
                self.watts = previous[0]
                self.deadline = min(previous[1], candidate.at + PAIR_S)
                self.method = "awaiting_pair"
                self.status = "estimated"
                self.counters["wait"] += 1

    def _plausible(self, p, rise):
        # This screens an already validated estimate, it cannot admit a
        # disputed EAST delta as a new calibration or renew the old one.
        margin = (PHASE_S*self.va + min(p.seconds, 12.)*rise)/3600.
        return (p.excess <= margin and
                p.step <= self.va*(p.seconds + PHASE_S)/3600. + 2*self.quantum)

    def _publish(self, renewed):
        super()._publish(renewed)
        p = self.pending
        if not p or not self.ratio_disputed:
            return
        if self.blocked or not self.va:
            self.pending = None
            self._no_output("inconsistent_window")
            return
        if not self.confirmed:
            if self.va_at < p.at or self.va == p.va or self.now > p.at + PAIR_S:
                if self.va != p.va:
                    self.pending = None
                    self._no_output("inconsistent_window")
                elif self.method == "awaiting_pair":
                    self.status = "estimated"
                return
            # Only a contemporaneous, changed VA can corroborate an isolated jump.
            rise = max(0., self.va - p.va)
            if not self._plausible(p, rise):
                self.pending = None
                self._no_output("inconsistent_window")
                return
            self.confirmed = True
            self.counters["phase_confirmed"] += 1
        self.watts = self._power(p.ratio, p.correction)
        self.method = "phase_guard"
        self.deadline = min(p.until, self.va_at + MAX_AGE)
        self.status = "estimated"

    def _east_due(self, now):
        due = self.deadline
        if (not self.timer or not self.fallback or due is None or self.blocked
                or self.ratio_disputed or self.soft_failure or self.va_at is None
                or self.method not in {"adaptive_ratio", "additive"}
                or due != self.va_at + MAX_AGE or self.average_at is None
                or not due <= now < self.average_at + MAX_AGE
                or self.average > self.va
                or abs(self.watts - self.average) > max(120., self.watts * .25)):
            return False
        return True

    def tick(self, now):
        """Actual timer time, never an interpolation into a previously elapsed gap."""
        if not self._east_due(now):
            return self.advance(now)
        if self.advance(now):
            self._publish(True)
            self.counters["east_on_timer"] += 1
            return True
        return False
