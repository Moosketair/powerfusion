"""Normalize and pair entity reports; no HA dependency for testability."""
from collections import deque
from dataclasses import dataclass
from math import isfinite
from .estimator import Estimator


@dataclass(frozen=True)
class Reading:
    time: float
    value: float
    unit: str


def normalize(value, unit, factors):
    try:
        val = float(value) * factors[unit]
    except (ValueError, KeyError, TypeError, OverflowError):
        return None
    return val if isfinite(val) and val >= 0 else None


ENERGY_UNITS={'Wh':1.,'kWh':1000.,'MWh':1e6}
APPARENT_UNITS={'VA':1.,'kVA':1000.}


class Sampler:
    """Strict observation-time pairing, with gap/staleness reset.

    Reports may have variable transport latency. No claim of meter-level sync.
    No extrapolation across stale gaps. Require both sources to have advanced.
    """
    def __init__(self, quantum=1., max_skew=2.5, max_age=30.):
        self.models={k:Estimator(k,quantum,max_age) for k in ('fixed','regime')}
        self.max_skew=max_skew
        self.max_age=max_age
        self.status='waiting'
        self.last_pair=None
        self.last_reports=None
        self.last_result={}
        self.last_row=None
        self.capture=deque(maxlen=20000)

    def invalidate(self,status):
        for model in self.models.values(): model.reset()
        self.status=status
        self.last_pair=None
        self.last_result={}
        self.last_row=None
        # Keep last_reports: do not reuse an old reading after an outage.

    def ingest(self, now, energy, apparent):
        if energy is None or apparent is None:
            self.invalidate('source_unavailable');return
        e=normalize(energy.value,energy.unit,ENERGY_UNITS)
        s=normalize(apparent.value,apparent.unit,APPARENT_UNITS)
        if e is None or s is None:
            self.invalidate('invalid_source');return
        times=(energy.time,apparent.time)
        if not all(isfinite(t) and -1 <= now-t <= self.max_age for t in times):
            self.invalidate('stale');return
        if self.last_pair is not None and now-self.last_pair>self.max_age:
            self.invalidate('stale')
        if abs(times[0]-times[1])>self.max_skew:
            if self.last_pair is None: self.status='waiting_sync'
            return
        if self.last_reports is not None and (times[0]<=self.last_reports[0] or times[1]<=self.last_reports[1]):
            return
        t=sum(times)/2
        self.last_reports=times
        self.last_pair=t
        self.last_row=(t,e,s)
        self.capture.append(self.last_row)
        self.last_result={key:model.add(t,e,s) for key,model in self.models.items()}
        r=self.last_result['regime']
        self.status=r.status if r is not None else 'waiting_evidence'
