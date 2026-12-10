"""Pure Python, causal estimators of imported active power from cumulative Wh and VA.
Timestamps are observation times, not guaranteed meter sampling times.
"""
from collections import deque
from dataclasses import dataclass
from math import isfinite


@dataclass(frozen=True)
class Point:
    t: float
    e: float
    s: float
    a: float  # integrated apparent energy (VAh)


@dataclass(frozen=True)
class Result:
    watts: float
    mean_w: float
    pf: float
    span_s: float
    energy_wh: float
    status: str


class Estimator:
    """No persistence by design for alpha: do not reuse an old load regime.

    'fixed' is a synchronized 60 s baseline; 'derivative' is a 60 s mean;
    'adaptive' estimates a regime coefficient using a prior and increasing
    apparent-energy evidence; 'multiscale' blends short and long windows.
    All use past observations only. No correction of official energy.
    """
    def __init__(self, mode='adaptive', quantum_wh=1.0, max_gap=30.0):
        if mode not in {'fixed', 'derivative', 'adaptive', 'multiscale', 'regime'}:
            raise ValueError('unknown mode')
        if not isfinite(quantum_wh) or quantum_wh <= 0 or max_gap <= 0:
            raise ValueError('invalid configuration')
        self.mode = mode
        self.q = quantum_wh
        self.max_gap = max_gap
        self.reset()

    def reset(self):
        self.points = deque()
        self.regime = None
        self.anchor_pf = None
        self.result = None

    @staticmethod
    def _clip(x):
        return min(1., max(0., x))

    @staticmethod
    def _ratio(first, last):
        da = last.a - first.a
        if da <= 0:
            return None
        return (last.e - first.e) / da

    def _window(self, t, seconds):
        # Use actual endpoints; never claim an exact nominal window.
        pts = self.points
        return next((x for x in pts if x.t >= t-seconds), pts[0])

    def add(self, t, e_wh, s_va):
        if not all(isfinite(x) for x in (t,e_wh,s_va)) or e_wh < 0 or s_va < 0:
            self.reset()
            return None
        old = self.points[-1] if self.points else None
        if old is not None:
            dt = t-old.t
            if dt <= 0:
                return self.result  # duplicate/out-of-order is not new evidence
            if dt > self.max_gap or e_wh < old.e-1e-6:
                self.reset()
                old = None
        if old is None:
            p = Point(t, e_wh, s_va, 0.)
            self.points.append(p)
            self.regime = p
            return None
        # Midpoint/trapezoidal quadrature; step time is unknown between reports.
        p = Point(t, e_wh, s_va, old.a + (s_va+old.s)*0.5*(t-old.t)/3600)
        self.points.append(p)
        while len(self.points) > 2 and self.points[1].t < t-600:
            self.points.popleft()
        base = self._window(t,60)
        dt = p.t-base.t
        if dt <= 0:
            return None
        mean = (p.e-base.e)*3600/dt
        r = self._ratio(base,p)
        if p.s == 0:
            self.result = Result(0., max(0.,mean), 0., dt, p.e-base.e, 'zero_apparent')
            self.regime=p
            self.anchor_pf=None
            return self.result
        if r is None:
            self.result = None
            return None
        base_pf=self._clip(r)
        first=base
        pf=base_pf
        status='warming_up' if dt < 30 else 'available'
        if self.mode in {'adaptive', 'regime'}:
            # Detect substantial apparent-power regime transitions. The crossing
            # interval is not evidence for the new load's power factor.
            if abs(p.s-old.s) >= max(100.,0.20*max(old.s, p.s)):
                self.anchor_pf = self.result.pf if self.result is not None else base_pf
                self.regime = p
            if self.regime is None or self.regime.t < self.points[0].t:
                self.regime = self.points[0]
            # Restrict to 180 seconds to track gradual/invisible PF changes.
            first = max((self.regime, self._window(t,180)), key=lambda x:x.t)
            ratio = self._ratio(first,p)
            prior = self.anchor_pf if self.anchor_pf is not None else base_pf
            evidence = p.a-first.a
            # Shrink low-information estimates toward the previous regime;
            # 3 VAh pseudo-observations, scaled to the meter's quantum.
            weight = evidence/(evidence+3*self.q) if evidence > 0 else 0.
            pf = self._clip((1-weight)*prior+weight*self._clip(ratio)) if ratio is not None else self._clip(prior)
            # Long periods with a PF change but no apparent-power step:
            # lean on the 30 s ratio only when its energy evidence is strong.
            short=self._window(t,30)
            if short.t >= first.t:
                sr=self._ratio(short,p)
                sa=p.a-short.a
                if sr is not None and sa >= 10*self.q and abs(sr-pf)>0.12:
                    w=min(0.65, sa/(sa+12*self.q))
                    pf=self._clip((1-w)*pf+w*self._clip(sr))
            status='available' if p.e-first.e >= 10*self.q else 'limited_evidence'
            if self.mode == 'regime':
                # During transitions, prefer evidence from the new regime. In
                # smoothly varying loads use the 60 s reference; at steady
                # loads use the longer span unless quantization-aware evidence
                # suggests that the PF has changed without a change of VA.
                recent=[x.s for x in self.points if x.t>=t-60]
                stable=max(recent)-min(recent)<=max(40.,0.12*max(recent))
                elapsed=t-self.regime.t
                if elapsed>45 and not stable:
                    first=base;pf=base_pf
                elif elapsed>45 and stable:
                    sa=p.a-short.a
                    sr=self._ratio(short,p)
                    uncertainty=2*self.q/sa if sa>0 else 1.
                    if sr is not None and abs(sr-pf)>max(.07,uncertainty):
                        pf=self._clip(sr)
                        first=short
                status='available' if p.e-first.e >= 10*self.q else 'limited_evidence' 
        elif self.mode == 'multiscale':
            # Smooth on stable low load; react faster when a short window has
            # enough information. This comparator does not segment on steps.
            weighted=total=0.
            for sec, prior in ((15,2.),(60,1.),(180,0.5)):
                f=self._window(t,sec); v=self._ratio(f,p); a=p.a-f.a
                if v is not None:
                    w=prior*min(1.,a/(12*self.q))
                    weighted+=w*self._clip(v);total+=w
            if total: pf=weighted/total
        watts = min(p.s,max(0.,mean)) if self.mode=='derivative' else pf*p.s
        self.result=Result(watts, max(0.,mean),pf,p.t-first.t,p.e-first.e,status)
        return self.result
