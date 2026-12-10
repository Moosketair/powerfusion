"""Causal ZLinky estimation and accounting on one monotonic receipt clock."""
from collections import Counter, deque
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation
from math import isfinite

from .sampling import APPARENT_UNITS, ENERGY_UNITS, normalize

MAX_AGE = 30.
WINDOW = 60.
CONTROL_HORIZON = 300.
PROVISIONAL_MODE = "window"


@dataclass(frozen=True)
class Control:
    duration_s: float
    east_wh: float
    estimated_wh: float

    @property
    def error_wh(self):
        return self.estimated_wh - self.east_wh

    @property
    def error_pct(self):
        return 100 * self.error_wh / self.east_wh


class Acquisition:
    """Unchanged observed values do not extend a deadline by default.

    No stored observation seeds the runtime. Only the previously committed
    energy total can be restored. All intervals are integrated forward.
    """

    def __init__(self, now, quantum=1., total_wh=0., *, mode=PROVISIONAL_MODE, renew_equal=False):
        if (mode not in {"window", "derivative", "nominal"}
                or not all(isfinite(x) for x in (now, quantum, total_wh)) or quantum <= 0 or total_wh < 0):
            raise ValueError("invalid acquisition parameters")
        self.started = self.now = now
        self.quantum = quantum
        self.digital_quantum = Decimal(str(quantum))
        self.mode = mode
        self.renew_equal = renew_equal  # for isolated comparative replay only
        self.total_wh = total_wh
        self.covered_s = 0.
        self.apparent_vah = 0.
        self.va = self.va_at = None
        self.watts = self.deadline = None
        self.parameter = self.parameter_at = None
        self.anchor = self.control = None
        self.values = {}
        self.points = deque(maxlen=256)
        self.counters = Counter()
        self.status = "waiting_sources"
        self.control_horizon = CONTROL_HORIZON

    def _no_output(self, reason):
        self.watts = self.deadline = None
        self.parameter = self.parameter_at = None
        self.anchor = self.control = None
        self.status = reason

    def _break(self, reason):
        self._no_output(reason)
        self.va = self.va_at = None
        self.apparent_vah = 0.
        self.points.clear()

    def advance(self, now):
        if not isfinite(now) or now < self.now:
            self._break("clock_fault")
            return False
        if self.watts is not None:
            dt = max(0., min(now, self.deadline) - self.now)
            self.total_wh += self.watts * dt / 3600.
            self.covered_s += dt
        if self.va is not None:
            dt = max(0., min(now, self.va_at + MAX_AGE) - self.now)
            self.apparent_vah += self.va * dt / 3600.
        self.now = now
        if self.va_at is not None and now >= self.va_at + MAX_AGE:
            self._break("stale_apparent")
        elif self.parameter_at is not None and now >= self.parameter_at + MAX_AGE:
            self._no_output("stale_energy")
        if self.points and now - self.points[-1][0] >= MAX_AGE:
            self.points.clear()
        return True

    def invalidate(self, now, reason):
        if self.advance(now):
            self._break(reason)

    def report(self, now, source, value, unit=None):
        if not self.advance(now):
            return
        self.counters[f"{source}_reports"] += 1
        val = normalize(value, unit, ENERGY_UNITS if source == "energy" else APPARENT_UNITS)
        # Reject nonsensical magnitudes before any multiply/add can overflow.
        if val is None or val > (1e13 if source == "energy" else 1e6):
            self._break("invalid_source")
            self.counters["invalid"] += 1
            return
        if source == "energy":
            # Keep EAST subtraction and both evidence thresholds invariant to
            # binary float round-off in kWh -> Wh conversions.
            try:
                val = Decimal(str(value)) * int(ENERGY_UNITS[unit])
            except InvalidOperation:
                self._break("invalid_source")
                self.counters["invalid"] += 1
                return
        previous = self.values.get(source)
        if previous == val:
            self.counters[f"{source}_equal"] += 1
            if not self.renew_equal:
                return
        self.values[source] = val
        if source == "apparent":
            self.va, self.va_at = val, now
            self._publish()
            return
        if previous is not None and val < previous:
            self._break("counter_reset")
            self.counters["resets"] += 1
            return
        if self.va is None:
            self.status = "waiting_sources"
            return
        while self.points and now - self.points[0][0] > WINDOW:
            self.points.popleft()
        point = (now, val, self.apparent_vah)
        if self.points:
            start, east0, apparent0 = self.points[0]
            duration, east, vah = now - start, val - east0, self.apparent_vah - apparent0
            if duration >= 10. and east >= 2 * self.digital_quantum and vah > 0.:
                east = float(east)
                if east > vah + 2 * self.quantum:
                    self._no_output("inconsistent_window")
                    self.points.clear()
                else:
                    self.parameter = {"nominal": .8, "window": min(1., east / vah),
                                      "derivative": 3600. * east / duration}[self.mode]
                    self.parameter_at = now
        self.points.append(point)
        self._publish()
        self._compare(val)

    def _publish(self):
        if self.parameter_at is None or self.va_at is None:
            if self.status not in {"counter_reset", "stale_energy", "inconsistent_window"}:
                self.status = "waiting_evidence"
            return
        self.watts = (min(self.va, self.parameter) if self.mode == "derivative"
                      else self.va * self.parameter)
        self.deadline = min(self.va_at, self.parameter_at) + MAX_AGE
        self.status = "estimated"

    def _compare(self, east):
        if self.watts is None:
            return
        current = (self.now, east, self.total_wh, self.covered_s)
        if self.anchor is None:
            self.anchor = current
            return
        t0, e0, total0, covered0 = self.anchor
        duration = self.now - t0
        if duration < self.control_horizon:
            return
        ref = east - e0
        if ref >= 10 * self.digital_quantum and abs(self.covered_s - covered0 - duration) < 1e-6:
            self.control = Control(duration, float(ref), self.total_wh - total0)
        else:
            self.control = None
        self.anchor = current

    def stop(self, now):
        self.advance(now)
        self._break("stopped")
