"""Receipt-time ZLinky candidate with independent evidence lifetimes."""
from decimal import Decimal
from math import isfinite

from .acquisition import Acquisition, MAX_AGE, WINDOW, east_value

LONG_WINDOW = 300.
MAX_PROOF_DELAY = 2.
EAST_ENVELOPE_W = 36_000.
EAST_WH_PER_S = Decimal(str(EAST_ENVELOPE_W)) / 3600


class Availability(Acquisition):
    """Keep 02 as a replay reference, not a second runtime estimator."""

    def __init__(self, now, quantum=1., total_wh=0., *, fallback=True):
        super().__init__(now, quantum, total_wh)
        self.mode = "bounded_east" if fallback else "adaptive_ratio"
        self.fallback = fallback
        self.apparent_covered_s = 0.
        self.blocked = set()
        self.last_observation = {}
        self.cut_at = now
        self.method = self.average = self.average_at = None
        self.zero_proven = False
        self.window_failure = None
        self.ratio_disputed = False

    def _no_output(self, reason):
        self.watts = self.deadline = self.method = None
        self.anchor = self.control = None
        self.status = reason

    def _break(self, reason):
        super()._break(reason)
        self.parameter = self.parameter_at = self.average = self.average_at = None
        self.apparent_covered_s = 0.
        self.zero_proven = False
        self.cut_at = self.now

    def invalidate(self, now, reason):
        if reason == "source_binding_changed":
            self.blocked.update(("energy", "apparent"))
        super().invalidate(now, reason)

    def reject_late_source(self, source):
        """Discard the current epoch on an invalid observation, without acquiring it."""
        self.blocked.add(source)
        self._break("late_invalid_east" if source == "energy" else "late_invalid_sinsts")

    def advance(self, now):
        if not isfinite(now) or now < self.now:
            self._break("clock_fault")
            self.counters["clock_faults"] += 1
            return False
        if self.deadline is not None:
            dt = max(0., min(now, self.deadline) - self.now)
            self.total_wh += self.watts * dt / 3600.
            self.covered_s += dt
        if self.va_at is not None:
            dt = max(0., min(now, self.va_at + MAX_AGE) - self.now)
            self.apparent_vah += self.va * dt / 3600.
            self.apparent_covered_s += dt
        self.now = now
        if self.deadline is not None and now >= self.deadline:
            self._no_output("evidence_expired")
        if self.va_at is not None and now >= self.va_at + MAX_AGE:
            self.va = self.va_at = self.parameter = self.parameter_at = None
            self.counters["apparent_expired"] += 1
        if self.parameter_at is not None and now >= self.parameter_at + MAX_AGE:
            self.parameter = self.parameter_at = None
        if self.average_at is not None and now >= self.average_at + MAX_AGE:
            self.average = self.average_at = None
        while self.points and now - self.points[0][0] > LONG_WINDOW:
            self.points.popleft()
        return True

    def report(self, now, source, value, unit=None, *, received_at=None, sample_at=None,
               cached=False, observed_equal=False):
        """Only callers with field-level acquisition provenance may pass sample_at.

        A trusted sample must be on the same monotonic timebase. Neither the
        apparent integral nor calculated energy starts before HA processing.
        """
        if not self.advance(now):
            return
        self.counters[f"{source}_reports"] += 1
        if cached:
            self.counters[f"{source}_cached"] += 1
            return
        received_at = now if received_at is None else received_at
        if sample_at is not None and (
            not isfinite(sample_at) or not 0. <= received_at - sample_at
            or now - sample_at > MAX_PROOF_DELAY
            or sample_at <= self.last_observation.get(source, -float("inf"))
        ):
            self.counters[f"{source}_rejected_proof"] += 1
            return
        stamped = received_at if sample_at is None else sample_at
        if (not 0. <= now - stamped <= MAX_PROOF_DELAY or stamped < self.cut_at
                or stamped < self.last_observation.get(source, -float("inf"))):
            self.counters[f"{source}_rejected_receipt"] += 1
            return
        val = east_value(source, value, unit)
        if val is None:
            self.blocked.add(source)
            self._break("invalid_source")
            self.counters["invalid"] += 1
            return
        previous = self.values.get(source)
        equal = observed_equal or previous == val
        if equal:
            self.counters[f"{source}_equal"] += 1
        if sample_at is None:
            if equal:
                self.counters[f"{source}_unproven_equal"] += 1
                return
            self.counters[f"{source}_observed_change"] += 1
        else:
            self.counters[f"{source}_proven"] += 1
        self.last_observation[source] = stamped
        self.values[source] = val
        if source in self.blocked:
            self.blocked.remove(source)
            late_reason = "late_invalid_east" if source == "energy" else "late_invalid_sinsts"
            if self.blocked and self.status == late_reason:
                # Another source still blocks the estimator. Do not retain
                # the more specific cause for the field that just recovered.
                self.status = "invalid_source"
        if source == "energy" and previous is not None and val < previous:
            self._break("counter_reset")
            self.counters["resets"] += 1
            # Start a new EAST epoch below, without using any prior VA evidence.
        if source == "apparent":
            # A report during the other channel's explicit interruption cannot
            # produce power, but may be in date when that channel recovers.
            self.va, self.va_at = val, stamped
            self.zero_proven = val == 0. and sample_at is not None
            self._publish(False)
            return
        if equal:
            # An equal physical EAST sample is normal even under load. It
            # proves neither progress nor an independent zero active power.
            self.counters["east_proven_no_progress"] += 1
            # Seed a new segment only; repeated equals are not rolling anchors.
            if self.points:
                return
        if self.blocked:
            return
        self._estimate(val, stamped, previous is not None and val > previous)

    def _estimate(self, east, stamped, progressed):
        point = (self.now, east, self.apparent_vah, self.apparent_covered_s)
        renewed = False
        if progressed and self.points:
            t, e0, _, _ = self.points[-1]
            if not self._east_fits(self.now - t, east - e0):
                self._inconsistent(east, "east_step_envelope", self.now - t)
                return
            # Prefer the oldest qualifying anchor in 60 s; only extend if no
            # qualifying short anchor exists, using at most 300 s of history.
            short_east = long_east = short_ratio = long_ratio = None
            zero_ratio = None
            minimum = 2 * self.digital_quantum
            for t, e0, vah0, covered0 in self.points:
                dt, de = self.now - t, east - e0
                if dt < 10. or de < minimum:
                    break  # both quantities are monotone within the segment
                short = dt <= WINDOW
                data = dt, de, self.apparent_vah - vah0
                if short and short_east is None:
                    short_east = data
                if not short and long_east is None:
                    long_east = data
                vah = data[2]
                if self.va_at is not None and abs(self.apparent_covered_s - covered0 - dt) < 1e-6:
                    if vah <= 0.:
                        if zero_ratio is None:
                            zero_ratio = data
                        continue
                    if short:
                        if short_ratio is None:
                            short_ratio = data
                        # The newest prior point has the largest VAh prefix.
                        # If even its window has positive area, no newer
                        # zero-area candidate exists. Instantaneous VA is
                        # not equivalent (a positive sample at now adds 0).
                        if self.points[-1][2] < self.apparent_vah:
                            break
                    elif long_ratio is None:
                        long_ratio = data

            ratio, average = short_ratio or long_ratio, short_east or long_east
            if average is not None:
                dt, delta, _ = average
                if not self._east_fits(dt, delta):
                    self._inconsistent(east, "east_window_envelope", dt)
                    return
                if zero_ratio is not None and not self._east_fits(zero_ratio[0], zero_ratio[1]):
                    self._inconsistent(east, "east_window_envelope", zero_ratio[0])
                    return
                if zero_ratio is not None and not self._ratio_fits(zero_ratio[1], 0.):
                    width, active, _ = zero_ratio
                    self._window_event("active_apparent_mismatch", width, float(active))
                    self._window_event("east_fallback_refused")
                    self._inconsistent(east, "active_apparent_mismatch", width)
                    return
                if ratio is not None:
                    width, active, apparent = ratio
                    if not self._east_fits(width, active):
                        self._inconsistent(east, "east_window_envelope", width)
                        return
                    if not self._ratio_fits(active, apparent):
                        self._window_event("active_apparent_mismatch", width, float(active) - apparent)
                        ratio = self._alternate_ratio(east, width)
                        if ratio is None:
                            # Do not publish a mean that would mask an
                            # unresolved contradiction with present SINSTS.
                            self._window_event("east_fallback_refused")
                            self._inconsistent(east, "active_apparent_mismatch", width)
                            return
                        self._window_event("ratio_alternate_accepted", ratio[0])
                else:
                    self._window_event("sinsts_nonpositive_integral" if zero_ratio is not None
                                       else "sinsts_coverage_insufficient", dt)
                self.average, self.average_at = 3600. * float(delta) / dt, stamped
                renewed = True
            if ratio is not None:
                self._accept_ratio(ratio, stamped)
        self.points.append(point)
        self._publish(renewed)
        if renewed and ratio is None:
            if self.method == "east_mean":
                self._window_event("east_fallback_accepted")
            elif self.method is None:
                self._window_event("east_fallback_refused")
        if progressed:
            self._compare(east)

    def _accept_ratio(self, ratio, stamped):
        _, delta, vah = ratio
        self.parameter, self.parameter_at = min(1., float(delta) / vah), stamped
        self.ratio_disputed = False

    def _from_apparent(self):
        return self.va * self.parameter, "adaptive_ratio"

    def _east_fits(self, dt, energy):
        return energy <= EAST_WH_PER_S * Decimal(str(dt)) + 2 * self.digital_quantum

    def _ratio_fits(self, energy, vah):
        return energy <= Decimal(str(vah)) + 2 * self.digital_quantum

    def _alternate_ratio(self, east, failed_width):
        """Retry only newer real anchors, keeping the right bound and both guards."""
        for t, e0, vah0, covered0 in self.points:
            dt, de = self.now - t, east - e0
            if dt < 10. or de < 2 * self.digital_quantum:
                break
            if dt >= failed_width:
                continue
            vah = self.apparent_vah - vah0
            if (vah > 0. and abs(self.apparent_covered_s - covered0 - dt) < 1e-6
                    and self._east_fits(dt, de) and self._ratio_fits(de, vah)):
                return dt, de, vah
        return None

    def _window_event(self, kind, width=None, excess=None):
        self.counters[kind] += 1

    def _inconsistent(self, east, kind, width):
        self._window_event("window_reset_complete", width)
        self._break("inconsistent_window")
        if kind == "active_apparent_mismatch":
            # Clearing the apparent integral is not evidence that the
            # contradiction disappeared. Require a compatible new ratio.
            self.ratio_disputed = True
        self.window_failure = kind
        self.counters["inconsistent"] += 1
        self.points.append((self.now, east, 0., 0.))

    def _publish(self, renewed):
        if self.blocked:
            return
        if self.ratio_disputed:
            self.status = "inconsistent_window"
            self.window_failure = "active_apparent_mismatch"
            return
        if self.va == 0.:
            if not self.zero_proven:
                self._no_output("zero_unproven")
                return
            self.watts, self.deadline, self.method = 0., self.va_at + MAX_AGE, "zero_apparent"
        elif self.parameter_at is not None and self.va_at is not None:
            self.watts, self.method = self._from_apparent()
            self.deadline = min(self.parameter_at, self.va_at) + MAX_AGE
        elif self.fallback and self.average_at is not None and (renewed or self.method == "east_mean"):
            self.watts, self.deadline, self.method = self.average, self.average_at + MAX_AGE, "east_mean"
            if self.va is not None and self.va < self.watts:
                self.watts = self.va
                self.deadline = min(self.deadline, self.va_at + MAX_AGE)
        else:
            if self.watts is not None:
                self._no_output("waiting_evidence")
            elif self.status not in {"counter_reset", "inconsistent_window", "evidence_expired"}:
                self.status = "waiting_evidence"
            return
        self.status = "estimated"
