"""Rejected sensitivity check, deliberately absent from the model registry."""
import argparse
import json
from pathlib import Path

from curves_07 import CurveAvailability
from profiles_07 import profiles
from trial07 import evaluate, read_private, report


class ProportionalCheck(CurveAvailability):
    def _accept_ratio(self, ratio, stamped):
        super()._accept_ratio(ratio, stamped)
        if self.correction is None or self.soft_failure:
            return
        east = self.values["energy"]
        a = next(self._windows(east, 120.), None)
        b = next(self._windows(east, 60.), None)
        if not (a and b and a[0] >= 100. and b[0] >= 45.):
            return
        dt, wh, vah = a[0]-b[0], a[1]-b[1], a[2]-b[2]
        if min(wh, b[1]) < 6*self.digital_quantum or min(vah, b[2]) <= 0.:
            return
        p1, p2 = vah/dt, b[2]/b[0]
        if min(p1, p2) > .70 * max(p1, p2):
            return
        f1, f2 = float(wh)/vah, float(b[1])/b[2]
        if abs(f1-f2) <= .06 and max(f1, f2) < .95:
            self.parameter = float(a[1])/a[2]
            self.correction = None


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--private", type=Path)
    folder = parser.parse_args().private
    result = {"synthetic": profiles({"proportional": ProportionalCheck})}
    if folder:
        parts, _ = read_private(folder)
        for label, selection in [("older", parts[:2]), ("week", parts[2:3])]:
            data, east = [], 0
            for part in selection:
                seg, delta, *_ = evaluate(ProportionalCheck, part)
                data.extend(seg)
                east += delta
            result[label] = report(data, east)
    print(json.dumps(result, indent=2, allow_nan=False))
