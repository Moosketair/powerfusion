"""Causal active power from Linky. Only the additive curve is shipped."""
from dataclasses import dataclass

from .acquisition import MAX_AGE
from .availability import Availability

SPAN = 120.
MIN_SPAN = 30.
RETRY = 15.
PHASE_SCREEN = 8.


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


class Additive(Availability):
    """Select a validated local ratio and an independent additive correction."""

    def __init__(self, now, quantum=1., total_wh=0.):
        super().__init__(now, quantum, total_wh)
        self.mode = "guarded_additive"
        self._reset_curve()

    def _reset_curve(self):
        self.correction = self.local_at = None
        self.soft_failure = self.retry_allowed = False

    def _break(self, reason):
        super()._break(reason)
        self._reset_curve()

    def _estimate(self, east, stamped, progressed):
        self.soft_failure = self.retry_allowed = False
        super()._estimate(east, stamped, progressed)

    def _windows(self, east, maximum):
        """Oldest first. All windows end at this change and have full VA evidence."""
        for t, e0, vah0, covered0 in self.points:
            dt = self.now - t
            if dt > maximum:
                continue
            delta = east - e0
            if dt < 10. or delta < 2 * self.digital_quantum:
                break
            vah = self.apparent_vah - vah0
            if (vah > 0. and abs(self.apparent_covered_s - covered0 - dt) < 1e-6
                    and self._east_fits(dt, delta)):
                yield dt, delta, vah

    def _alternate_ratio(self, east, failed_width):
        # Prefer admissible local evidence to a longer alternate. In a gross
        # mismatch do not allow older positive area to hide a recent conflict.
        local = super()._alternate_ratio(east, failed_width)
        if local is not None or not self.va or failed_width > 60.:
            return local
        recent = next(self._windows(east, 60.), None)
        if recent is None or recent[0] < MIN_SPAN:
            return None
        self.retry_allowed = (self.local_at is not None and self.now - self.local_at < RETRY)
        if self.ratio_disputed:
            return None
        dt, de, vah = recent
        screen = PHASE_SCREEN * max(vah / dt, self.va / 3600.)
        if float(de) > vah + 2 * self.quantum + screen:
            self.counters["phase_screen_refused"] += 1
            return None
        if self.local_at is None or self.now - self.local_at >= MAX_AGE:
            return None
        self.soft_failure = True
        # A longer window must pass the original 2-quantum test. The screen
        # above never grants admission on its own or modifies that test.
        for lower, upper, label in ((60., SPAN, "medium_alternate"), (SPAN, 300., "long_alternate")):
            for duration, delta, area in self._windows(east, upper):
                if duration <= lower:
                    break
                if self._ratio_fits(delta, area):
                    self.counters[label] += 1
                    return duration, delta, area
        return None

    def _inconsistent(self, east, kind, width):
        # Publish nothing during the retry. A new accepted ratio is required.
        if kind == "active_apparent_mismatch" and self.retry_allowed:
            self._no_output("inconsistent_window")
            self.ratio_disputed = True
            self.window_failure = kind
            self.counters["retry_muted"] += 1
            # Keep only live VA and a new right anchor. No integrated
            # history from before the disagreement may shape the recovery.
            self.points.clear()
            self._reset_curve()
            self.parameter = self.parameter_at = self.average = self.average_at = None
            self.points.append((self.now, east, self.apparent_vah, self.apparent_covered_s))
            return
        super()._inconsistent(east, kind, width)

    def _accept_ratio(self, ratio, stamped):
        super()._accept_ratio(ratio, stamped)
        if self.soft_failure:
            # A long rescue does not refresh the clock of the last local proof.
            self.parameter_at = min(stamped, self.local_at)
        else:
            self.local_at = stamped if ratio[0] <= 60. else None
        self.correction = None
        # Do not choose the shape window by the size of its residual.
        # It sets only a nonnegative correction after independent admission.
        window = next(self._windows(self.values["energy"], SPAN), None)
        if window is not None:
            window = self._shape_window(window)
            dt, de, vah = window
            denom = dt / 3600.
            if not self._ratio_fits(de, vah):
                self.counters["shape_refused"] += 1
                return
            if dt >= MIN_SPAN and denom > 0.:
                self.correction = max(0., vah - float(de)) / denom

    def _shape_window(self, window):
        """Shorten only after a large change and apparent convergence."""
        if window[0] <= 45.:
            return window
        short = next(self._windows(self.values["energy"], 45.), None)
        if short is None or short[0] < MIN_SPAN:
            return window
        dt, delta, vah = short
        avg = vah * 3600. / dt
        long = window[2] * 3600. / window[0]
        if (abs(long - avg) >= max(1000., .2 * max(long, avg))
                and abs(avg - self.va) <= .1 * max(avg, self.va)
                and self._ratio_fits(delta, vah)):
            self.counters["short_shape"] += 1
            return short
        return window


class GuardedG(Additive):
    """Bound temporary phase handling by the last valid local observation."""

    def __init__(self, now, quantum=1., total_wh=0.):
        super().__init__(now, quantum, total_wh)
        self.rise = 0.
        self.checked = False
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
        weight = max(0., 1.-2.*base/self.va)*min(1., 2.*(1.-ratio))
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
        if (self.checked and kind == "active_apparent_mismatch" and not self.ratio_disputed
                and self.va and self.parameter_at is not None and self.local_at is not None
                and self.watts is not None and self.method in {"additive", "adaptive_ratio"}
                and self.now < self.local_at + MAX_AGE and 10. <= width <= 60.):
            recent = next(self._windows(east, 60.), None)
            if recent:
                _, de, vah = recent
                last, old, _, _ = self.points[-1]
                extra = float(de) - vah - 2*self.quantum
                candidate = Pending(self.last_observation["energy"],
                                    min(self.local_at, self.parameter_at) + MAX_AGE,
                                    self.va, self.parameter, self.correction, extra,
                                    float(east-old), self.now-last)
        previous = self.watts, self.deadline
        if candidate or (self.checked and kind == "active_apparent_mismatch"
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
        if (not self.fallback or due is None or self.blocked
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
