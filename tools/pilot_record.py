"""Export allowed Recorder states from a standalone, authorized offline snapshot."""
import argparse
from decimal import Decimal
import heapq
from itertools import repeat
import json
from pathlib import Path
import sqlite3
import sys

SOURCES = {
    'sensor.example_zlinky_east': 'east',
    'sensor.example_zlinky_sinsts': 'va',
    'sensor.example_aux_total': 'pj_total',
    'sensor.example_aux_a': 'pj_pac_salon',
    'sensor.example_aux_b': 'pj_pac_chambres',
    'sensor.example_aux_water': 'pj_eau',
    'sensor.example_aux_cooking': 'pj_cuisson',
}
UNITS = {'east': {'Wh': 1, 'kWh': 1000, 'MWh': 1000000},
         'va': {'VA': 1, 'kVA': 1000}, 'pj': {'W': 1, 'kW': 1000}}


def value(raw, scale, *, signed=False):
    try:
        x = Decimal(str(raw)) * scale
        if x.is_finite() and (signed or x >= 0) and abs(x) < Decimal('1e15'):
            return x
    except (ArithmeticError, TypeError, ValueError):
        pass
    return None


class Deindex:
    """Keep only index deltas within a monotone epoch, never the register total."""

    def __init__(self):
        self.previous = self.offset = None
        self.epoch = 0

    def add(self, x):
        if x is None:
            return None, self.epoch
        if self.previous is None or x < self.previous:
            self.epoch += self.previous is not None
            self.offset = x
        self.previous = x
        return float(x - self.offset), self.epoch


def records(db, start, end):
    db.execute('PRAGMA query_only=ON')
    index = Deindex()
    cursors = []
    for entity, alias in SOURCES.items():
        cursor = db.execute(
            """SELECT s.last_updated_ts, s.state_id, s.state, a.shared_attrs,
                      s.last_changed_ts, s.last_reported_ts
               FROM states_meta m JOIN states s USING(metadata_id)
               LEFT JOIN state_attributes a USING(attributes_id)
               WHERE m.entity_id=? AND s.last_updated_ts>=? AND s.last_updated_ts<?
               ORDER BY s.last_updated_ts, s.state_id""",
            (entity, start, end),
        )
        cursors.append(((t, sid, src, raw, attrs, lc, lr)
                        for (t, sid, raw, attrs, lc, lr), src in zip(cursor, repeat(alias))))
    for t, _, alias, raw, attrs, changed, reported in heapq.merge(*cursors):
        metadata = json.loads(attrs or '{}')
        unit = metadata.get('unit_of_measurement')
        scales = UNITS.get(alias, UNITS['pj'])
        restored = bool(metadata.get('restored'))
        x = value(raw, scales[unit], signed=alias.startswith('pj_')) if unit in scales and not restored else None
        item = {'t': round(t - start, 6), 'src': alias, 'v': float(x) if x is not None else None,
                'changed': changed is None or changed == t}
        if restored:
            item['restored'] = True
        if reported is not None:
            item['reported_delta'] = round(reported - t, 6)
        if alias == 'east':
            item['v'], item['epoch'] = index.add(x)
        yield item


def open_snapshot(path):
    p = path.resolve(strict=True)
    if not p.is_file() or any(Path(str(p) + suffix).is_symlink() or Path(str(p) + suffix).exists()
                              for suffix in ('-wal', '-shm', '-journal')):
        raise ValueError('expected a standalone, consistent SQLite snapshot without sidecars')
    return sqlite3.connect(p.as_uri() + '?mode=ro&immutable=1', uri=True, timeout=1)


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--start', type=int, required=True, help='UTC Unix seconds, inclusive')
    p.add_argument('--end', type=int, required=True, help='UTC Unix seconds, exclusive')
    p.add_argument('--snapshot', type=Path, required=True,
                   help='standalone consistent offline copy; never use the live Recorder file')
    args = p.parse_args()
    if not 0 < args.end - args.start <= 7 * 86400:
        p.error('provide a window of at most 7 days')
    try:
        db = open_snapshot(args.snapshot)
    except (OSError, ValueError, sqlite3.Error) as err:
        p.error(str(err))
    from contextlib import closing
    with closing(db):
        for item in records(db, args.start, args.end):
            sys.stdout.write(json.dumps(item, allow_nan=False, separators=(',', ':')) + '\n')


if __name__ == '__main__':
    main()
