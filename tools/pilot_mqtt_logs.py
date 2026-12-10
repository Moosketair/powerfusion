"""Extract minimized ZLinky publication observations from timestamped Z2M Docker logs."""
import argparse
from collections import Counter
from datetime import datetime
import json
import re
import sys

from pilot_record import Deindex, value

TOPIC = re.compile(r"MQTT publish: topic '([^']+)', payload '(.*)'\s*$")


def timestamp(text):
    if not isinstance(text, str):
        return None
    try:
        stamp = datetime.fromisoformat(text.replace('Z', '+00:00'))
        return stamp.timestamp() if stamp.utcoffset() is not None else None
    except (ValueError, OverflowError, OSError):
        return None


def extract(lines, topic, origin, start, end, counts):
    index = Deindex()
    for line in lines:
        match = TOPIC.search(line)
        if not match or match[1] != topic:
            continue
        t = timestamp(line.split(' ', 1)[0])
        if t is None:
            counts['invalid_timestamp'] += 1
            continue
        if not start <= t < end:
            continue
        try:
            payload = json.loads(match[2])
            if not isinstance(payload, dict):
                raise ValueError
        except ValueError:
            counts['invalid_payload'] += 1
            continue
        row = {'t': round(t - origin, 6), 'src': 'publish'}
        # kWh and VA confirmed by comparison with the corresponding HA sources.
        e, s = value(payload.get('current_summ_delivered'), 1000), value(payload.get('apparent_power'), 1)
        row['east'], row['epoch'] = index.add(e)
        row['va'] = float(s) if s is not None else None
        p = value(payload.get('active_power'), 1, signed=True)
        if p is not None:
            row['unverified_active'] = float(p)
        for key in ('last_seen', 'current_date'):
            seen = timestamp(payload.get(key))
            if seen is not None:
                row[key + '_lag'] = round(t - seen, 6)
            elif key in payload:
                counts[key + '_undatable'] += 1
        counts['publications'] += 1
        yield row


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--topic', required=True)
    for key in ('origin', 'start', 'end'):
        p.add_argument('--' + key, type=int, required=True)
    args = p.parse_args()
    if not args.origin <= args.start < args.end or args.end - args.start > 7200:
        p.error('invalid log window (maximum two hours)')
    counts = Counter()
    for row in extract(sys.stdin, args.topic, args.origin, args.start, args.end, counts):
        print(json.dumps(row, separators=(',', ':'), allow_nan=False))
    print(json.dumps(dict(counts), sort_keys=True), file=sys.stderr)


if __name__ == '__main__':
    main()
