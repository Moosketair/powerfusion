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
    """Match unconsumed reports in arrival order, within the skew limit.

    Times describe writes to HA, not acquisition by the meter. A cache replay
    with a new HA timestamp is indistinguishable from a genuine equal reading.
    """
    def __init__(self, quantum=1., max_skew=2.5, max_age=30.):
        self.models={k:Estimator(k,quantum,max_age) for k in ('fixed','regime')}
        self.max_skew=max_skew
        self.max_age=max_age
        self.status='waiting'
        self.last_pair=None
        self.last_reports={}
        self.pending={}
        self.last_energy=None
        self.last_now=None
        self.oldest_paired_report=None
        self.segment=0
        self.last_result={}
        self.capture=deque(maxlen=20000)

    def invalidate(self,status,*,keep_pending=False):
        for model in self.models.values(): model.reset()
        if self.last_pair is not None:
            self.segment+=1
        self.status=status
        self.last_pair=None
        self.oldest_paired_report=None
        self.last_result={}
        if not keep_pending:
            self.pending.clear()

    def expire(self,now):
        if self.last_now is not None and now < self.last_now-1:
            self.invalidate('clock_changed')
            self.last_reports.clear()
            self.last_energy=None
            self.capture.clear()
        self.last_now=now
        if self.oldest_paired_report is not None and now-self.oldest_paired_report>self.max_age:
            self.invalidate('stale',keep_pending=True)
        for source,(timestamp,_) in list(self.pending.items()):
            if now-timestamp>self.max_age:
                del self.pending[source]

    def report(self,now,source,reading):
        self.expire(now)
        if reading is None:
            self.invalidate('source_unavailable')
            return
        timestamp=reading.time
        if not isfinite(timestamp) or timestamp>now:
            self.invalidate('stale')
            return
        if source in self.last_reports and timestamp<=self.last_reports[source]:
            return
        if now-timestamp>self.max_age:
            self.invalidate('stale')
            return
        self.last_reports[source]=timestamp
        val=normalize(reading.value,reading.unit,ENERGY_UNITS if source=='energy' else APPARENT_UNITS)
        if val is None:
            status='source_unavailable' if reading.value in ('unknown','unavailable') else 'invalid_source'
            self.invalidate(status)
            return
        if source=='energy':
            if self.last_energy is not None and val<self.last_energy-1e-6:
                self.invalidate('counter_reset')
            self.last_energy=val
        self.pending[source]=(timestamp,val)
        if len(self.pending)<2:
            return
        (te,e),(ts,s)=self.pending['energy'],self.pending['apparent']
        if abs(te-ts)>self.max_skew:
            del self.pending['energy' if te<ts else 'apparent']
            if self.last_pair is None:
                self.status='waiting_sync'
            return
        self.pending.clear()
        t=(te+ts)/2
        self.last_pair=t
        self.oldest_paired_report=min(te,ts)
        self.capture.append((t,e,s,self.segment))
        self.last_result={key:model.add(t,e,s) for key,model in self.models.items()}
        r=self.last_result['regime']
        self.status=r.status if r is not None else 'waiting_evidence'
