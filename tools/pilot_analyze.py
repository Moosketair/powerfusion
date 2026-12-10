"""Compare the five shipped estimators on minimized, unlabelled pilot traces."""
import argparse
from bisect import bisect_left
from collections import Counter, defaultdict
from dataclasses import dataclass, field
import importlib
import json
import math
from pathlib import Path
import statistics
import sys
import types
from pilot_bundle import open_bundle

# The integration package imports HA; these two modules themselves are pure Python.
pkg = types.ModuleType('powerfusion_pilot_pure')
pkg.__path__ = [str(Path(__file__).resolve().parents[1] / 'custom_components/powerfusion')]
sys.modules[pkg.__name__] = pkg
from_pure = importlib.import_module(pkg.__name__ + '.sampling')
Estimator, Reading, Sampler = from_pure.Estimator, from_pure.Reading, from_pure.Sampler
MODES = ('derivative', 'fixed', 'multiscale', 'adaptive', 'regime')
HORIZONS = (60, 300, 900)
MAX_AGE = 30


def describe(values):
    xs = sorted(values)
    if not xs:
        return {'n': 0}
    return {'n': len(xs), 'min': xs[0], 'median': statistics.median(xs),
            'p95': xs[math.ceil(.95 * len(xs)) - 1], 'max': xs[-1]}


def bucket(va):
    return '<300' if va < 300 else '300-999' if va < 1000 else '>=1000'


def paired(x, y):
    return x.get('epoch') == y.get('epoch') and x['v'] is not None and y['v'] is not None


def characterization(rows):
    gaps = [b['t'] - a['t'] for a, b in zip(rows, rows[1:])]
    old_new = [(a, b) for a, b in zip(rows, rows[1:]) if paired(a, b)]
    diffs = [abs(b['v'] - a['v']) for a, b in old_new if b['v'] != a['v']]
    observed = [r['v'] for r in rows if r['v'] is not None]
    return {'observations': len(rows), 'invalid': len(rows) - len(observed),
            'unchanged': sum(a['v'] == b['v'] for a, b in old_new), 'comparable': len(old_new),
            'gap_s': describe(gaps), 'gaps_over_30s': sum(g > 30 for g in gaps),
            'changed_steps': describe(diffs),
            'gcd_step': math.gcd(*(round(x * 1e6) for x in diffs)) / 1e6 if diffs else None,
            'range': [min(observed), max(observed)] if observed else None}


def observations(pubs):
    for r in pubs:
        yield {'t': r['t'], 'src': 'east', 'v': r['east'], 'epoch': r['epoch']}
        yield {'t': r['t'], 'src': 'va', 'v': r['va']}


@dataclass(frozen=True)
class Accepted:
    ready: float
    observation: float
    expiry: float
    energy: float
    va: float
    segment: int
    va_received: float


def events(rows):
    """Use production pairing. Emit a boundary at invalidation, not an estimate."""
    sampler = Sampler(max_age=MAX_AGE)
    epoch = None
    for r in rows:
        src, t, v = r['src'], r['t'], r['v']
        if src not in ('east', 'va'):
            continue
        previous = sampler.last_pair
        old_segment = sampler.segment
        if src == 'east' and r['epoch'] != epoch:
            if epoch is not None:
                # Offsets are reset in exported data; keep this boundary even
                # when the normalized numeric values would hide the decrease.
                sampler.invalidate('counter_reset')
            epoch = r['epoch']
        kind, unit = ('energy', 'Wh') if src == 'east' else ('apparent', 'VA')
        reading = None if r.get('restored') else Reading(t, v if v is not None else 'unavailable', unit)
        sampler.report(t, kind, reading)
        if old_segment != sampler.segment or (previous is not None and sampler.last_pair is None):
            yield t, None
        if sampler.last_pair is not None and sampler.last_pair != previous:
            mid, e, s, segment = sampler.capture[-1]
            yield t, Accepted(t, mid, sampler.oldest_paired_report + MAX_AGE, e, s, segment,
                              sampler.last_reports['apparent'])


@dataclass
class Block:
    start: Accepted
    estimates_wh: float = 0.
    va: list = field(default_factory=list)
    watts: list = field(default_factory=list)


class Performance:
    def __init__(self, mode):
        self.est = Estimator(mode)
        self.last = None
        self.covered = 0.
        self.coverage_by_va = Counter()
        self.blocks = {}
        self.energy_scores = defaultdict(list)
        self.steady_sd = []
        self.pending_step = None
        self.responses = []
        self.transitions = 0
        self.superseded_steps = 0
        self.no_prior_baseline = 0
        self.points = Counter()

    def advance(self, t, row):
        if self.last is not None:
            old, old_watts = self.last
            if old_watts is not None:
                dt = max(0., min(t, old.expiry) - old.ready)
                self.covered += dt
                self.coverage_by_va[bucket(old.va)] += dt
        else:
            old, old_watts = None, None
        if row is None:
            self.est.reset()
            self.last = None
            self.blocks.clear()
            self.pending_step = None
            return
        result = self.est.add(row.observation, row.energy, row.va)
        watts = result.watts if result is not None else None
        self.last = row, watts
        if watts is None:
            self.blocks.clear()
            self.pending_step = None
            return
        self.points[bucket(row.va)] += 1
        consecutive = old_watts is not None and row.segment == old.segment and t <= old.expiry
        if not consecutive:
            self.blocks.clear()
            self.pending_step = None
        else:
            if abs(row.va-old.va) >= max(100, .20 * max(row.va, old.va)):
                if self.pending_step is not None and row.va_received - self.pending_step[0] <= 30:
                    self.superseded_steps += 1
                self.pending_step = None
                if old.ready <= row.va_received:
                    self.transitions += 1
                    self.pending_step = (row.va_received, old_watts)
                else:
                    self.no_prior_baseline += 1
            if self.pending_step is not None:
                step_t, before = self.pending_step
                if t - step_t > 30:
                    self.pending_step = None
                elif abs(watts - before) >= 10:
                    self.responses.append(t - step_t)
                    self.pending_step = None
        for horizon in HORIZONS:
            block = self.blocks.get(horizon)
            if block is None:
                self.blocks[horizon] = Block(row, va=[row.va], watts=[watts])
                continue
            block.estimates_wh += old_watts * (t - old.ready) / 3600.
            block.va.append(row.va)
            block.watts.append(watts)
            if t - block.start.ready >= horizon:
                observed = row.energy - block.start.energy
                self.energy_scores[horizon].append((observed, block.estimates_wh - observed,
                                                    bucket(statistics.fmean(block.va)), t-block.start.ready))
                if horizon == 60 and max(block.va)-min(block.va) <= max(40, .1 * max(block.va)):
                    self.steady_sd.append(statistics.pstdev(block.watts))
                self.blocks[horizon] = Block(row, va=[row.va], watts=[watts])

    def summary(self, initial, end):
        self.advance(end, None)

        def summarize(vals):
            total = sum(v[0] for v in vals)
            errors = [v[1] for v in vals]
            covered = sum(v[3] for v in vals)
            return {'east_wh': total, 'block_coverage_pct': 100 * covered / (end - initial),
                    'absolute_wh': describe([abs(d) for d in errors]),
                    'absolute_pct': 100 * sum(abs(d) for d in errors) / total if total else None,
                    'bias_pct': 100 * sum(errors) / total if total else None}

        vals = self.energy_scores[300]
        return {'availability_pct': 100 * self.covered / (end - initial),
                'estimated_seconds_by_va': dict(self.coverage_by_va), 'points_by_va': dict(self.points),
                'east_coherence': {h: summarize(self.energy_scores[h]) for h in HORIZONS},
                'east_coherence_300s_by_va': {b: summarize([v for v in vals if v[2] == b])
                                             for b in ('<300', '300-999', '>=1000')},
                'steady_va_output_sd_w': describe(self.steady_sd),
                'va_step_responses': {'opportunities_with_baseline': self.transitions,
                                      'superseded_before_response': self.superseded_steps,
                                      'no_prior_baseline': self.no_prior_baseline,
                                      'response_s': describe(self.responses)},
                'independent_reference_mae_w': None}


def evaluate(rows, start, end):
    modes = {m: Performance(m) for m in MODES}
    skew, lag = [], []
    for t, item in events(r for r in rows if start <= r['t'] < end):
        if item is not None:
            lag.append(item.ready - item.observation)
            skew.append(2 * (item.ready - item.observation))
        for model in modes.values():
            model.advance(t, item)
    return {'pairs': len(skew), 'paired_skew_s': describe(skew),
            'wait_after_pair_midpoint_s': describe(lag),
            'modes': {k: model.summary(start, end) for k, model in modes.items()}}


def delta_series(rows):
    return [(b['t'], round(b['v'] - a['v'], 6)) for a, b in zip(rows, rows[1:])
            if paired(a, b) and b['v'] > a['v']]


def compare_timing(log_values, ha_values):
    by_value = defaultdict(list)
    for t, v in log_values:
        by_value[v].append(t)
    lags = []
    for t, v in ha_values:
        times = by_value[v]
        i = bisect_left(times, t)
        candidates = times[max(0, i - 1):i + 1]
        if candidates:
            offset = min((t - a for a in candidates), key=abs)
            if abs(offset) <= 5:
                lags.append(offset)
    return {'ha_candidates': len(ha_values), 'matching_value_within_5s_ha_minus_log_s': describe(lags)}


def natural_windows(rows):
    thresholds = {'pj_pac_salon': 300, 'pj_pac_chambres': 300, 'pj_eau': 1000, 'pj_cuisson': 500}
    indications = defaultdict(set)
    va_minutes = defaultdict(list)
    previous = {}
    edges = defaultdict(Counter)
    for r in rows:
        if r['v'] is None:
            previous.pop(r['src'], None)
            continue
        minute = int(r['t'] // 60)
        if r['src'] == 'va':
            va_minutes[minute].append(r['v'])
        if r['src'] in thresholds and r['v'] > thresholds[r['src']]:
            indications[minute].add(r['src'])
        if r['src'] in thresholds:
            src = r['src']
            active = r['v'] > thresholds[src]
            old_t, old_active = previous.get(src, (r['t'], active))
            if old_active != active and 0 < r['t'] - old_t <= 30:
                edges[src]['up' if active else 'down'] += 1
            previous[src] = (r['t'], active)
    counts = Counter(src for names in indications.values() for src in names)
    counts['coactivity_same_minute'] = sum(len(names) > 1 for names in indications.values())
    counts['low_va_observed_minutes'] = sum(max(v) < 300 and len(v) >= 2 for v in va_minutes.values())
    counts['steady_va_observed_minutes'] = sum(max(v) - min(v) <= max(40, .1 * max(v)) and len(v) >= 2
                                               for v in va_minutes.values())
    return {'minutes': dict(counts), 'threshold_crossings_within_30s': dict(edges)}


def co_changes(pubs):
    counts = Counter()
    for a, b in zip(pubs, pubs[1:]):
        if a['epoch'] != b['epoch'] or None in (a['east'], b['east'], a['va'], b['va']):
            continue
        east, va = a['east'] != b['east'], a['va'] != b['va']
        counts[('both' if va else 'east_only') if east else ('va_only' if va else 'neither')] += 1
    return dict(counts)


def summarize(rec, pubs, duration, log_start):
    mqtt = list(observations(pubs))
    sources = defaultdict(list)
    mqsrc = defaultdict(list)
    for r in rec:
        sources[r['src']].append(r)
    for r in mqtt:
        mqsrc[r['src']].append(r)
    rec_meta = {}
    for name in ('east', 'va'):
        rs = sources[name]
        rec_meta[name] = characterization(rs)
        rec_meta[name]['last_changed_equal_updated'] = sum(r['changed'] for r in rs)
        rec_meta[name]['last_reported_minus_updated'] = describe(
            [r['reported_delta'] for r in rs if 'reported_delta' in r])
    log_ha = {name: [r for r in sources[name] if log_start <= r['t'] < duration] for name in ('east', 'va')}
    via_logs = {
        'publication_gap_s': describe([b['t'] - a['t'] for a, b in zip(pubs, pubs[1:])]),
        'numerical_co_changes': co_changes(pubs),
        'last_seen_to_log_s': describe([r['last_seen_lag'] for r in pubs if 'last_seen_lag' in r]),
        'dated_meter_clock_fields': sum('current_date_lag' in r for r in pubs),
        'unverified_active': characterization([
            {'t': r['t'], 'v': r.get('unverified_active')} for r in pubs]),
        'east': characterization(mqsrc['east']), 'va': characterization(mqsrc['va']),
        'east_alignment': compare_timing(delta_series(mqsrc['east']), delta_series(log_ha['east'])),
        'va_alignment': compare_timing([(r['t'], r['v']) for r in mqsrc['va'] if r['v'] is not None],
                                       [(r['t'], r['v']) for r in log_ha['va'] if r['v'] is not None]),
    }
    return {
        'characterization': {'recorder': rec_meta, 'z2m_log': via_logs,
                             'natural_indicative_minutes': natural_windows(rec),
                             'recorder_daily_exploratory': [
                                 {name: {'observations': len(daysrc), 'gap_s': characterization(daysrc)['gap_s']}
                                  for name, daysrc in ((name, [r for r in sources[name] if day <= r['t'] < day+86400])
                                                       for name in ('east', 'va'))}
                                 for day in range(0, duration, 86400)]},
        'evaluation': {
            'rec_exploration': evaluate(rec, 0, duration / 2),
            'rec_validation': evaluate(rec, duration / 2, duration),
            'z2m_exploration': evaluate(mqtt, log_start, (log_start + duration) / 2),
            'z2m_validation': evaluate(mqtt, (log_start + duration) / 2, duration),
            'rec_same_hour_exploration': evaluate(rec, log_start, (log_start + duration) / 2),
            'rec_same_hour_validation': evaluate(rec, (log_start + duration) / 2, duration),
        },
    }


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--bundle', type=Path, required=True, help='private directory with two exports and manifest')
    p.add_argument('--manifest-sha256', help='expected manifest SHA-256 for a reference replay')
    args = p.parse_args()
    try:
        rec, pubs, manifest = open_bundle(args.bundle, args.manifest_sha256)
    except (OSError, ValueError, KeyError, TypeError) as err:
        p.error(str(err))
    result = summarize(rec, pubs, manifest['duration_s'], manifest['log_start_s'])
    result['recorder_restored_recoverable'] = manifest['recorder_restored_recoverable']
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
