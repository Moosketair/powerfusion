"""Experimental, meter-only candidates. No registration in Home Assistant."""
from collections import deque
from importlib import import_module
from math import sqrt

from replay_03 import Availability, pkg

MAX_AGE = import_module(pkg.__name__ + ".acquisition").MAX_AGE
SPAN = 120.
MIN_SPAN = 30.
RETRY = 15.
PHASE_SCREEN = 8.


class CurveAvailability(Availability):
    """Use the same energy ledger, explicit invalidations and evidence TTL as A4."""

    def __init__(self, now, quantum=1., total_wh=0., *, curve="G", fallback=True):
        if curve not in ("G", "H"):
            raise ValueError("experimental curve")
        super().__init__(now, quantum, total_wh, fallback=fallback)
        self.curve = curve
        self.mode = "trial_" + curve
        self.roots = deque(maxlen=self.points.maxlen)
        self._reset_curve()

    def _reset_curve(self):
        self.root_hours = 0.
        self.roots.clear()
        self.correction = self.local_at = None
        self.soft_failure = self.retry_allowed = False

    def _break(self, reason):
        super()._break(reason)
        self._reset_curve()

    def advance(self, now):
        old, va, at = self.now, self.va, self.va_at
        if not super().advance(now):
            return False
        if at is not None:
            self.root_hours += sqrt(va) * max(0., min(now, at + MAX_AGE) - old) / 3600.
        while len(self.roots) > len(self.points):
            self.roots.popleft()
        return True

    def _estimate(self, east, stamped, progressed):
        self.soft_failure = self.retry_allowed = False
        super()._estimate(east, stamped, progressed)
        self.roots.append(self.root_hours)

    def _windows(self, east, maximum):
        """Oldest first. All windows end at this change and have full VA evidence."""
        for (t, e0, vah0, covered0), root in zip(self.points, self.roots, strict=True):
            dt = self.now - t
            if dt > maximum:
                continue
            delta = east - e0
            if dt < 10. or delta < 2 * self.digital_quantum:
                break
            vah = self.apparent_vah - vah0
            if (vah > 0. and abs(self.apparent_covered_s - covered0 - dt) < 1e-6
                    and self._east_fits(dt, delta)):
                yield dt, delta, vah, self.root_hours - root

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
        dt, de, vah, _ = recent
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
            for duration, delta, area, _ in self._windows(east, upper):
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
            dt, de, vah, root = window
            denom = dt / 3600. if self.curve == "G" else root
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
        dt, delta, vah, _ = short
        avg = vah * 3600. / dt
        long = window[2] * 3600. / window[0]
        if (abs(long - avg) >= max(1000., .2 * max(long, avg))
                and abs(avg - self.va) <= .1 * max(avg, self.va)
                and self._ratio_fits(delta, vah)):
            self.counters["short_shape"] += 1
            return short
        return window

    def _from_apparent(self):
        ratio, method = super()._from_apparent()
        if self.correction is None:
            return ratio, method
        scale = 1. if self.curve == "G" else sqrt(self.va)
        corrected = self.va - self.correction * scale
        return max(.5 * ratio, corrected), "additive" if self.curve == "G" else "root_adjusted"
