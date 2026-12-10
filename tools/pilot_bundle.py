"""Seal the two completed pilot exports and verify them before analysis."""
import argparse
import hashlib
import json
import math
from pathlib import Path

NAMES = ('recorder.jsonl', 'zigbee2mqtt.jsonl')
MANIFEST = 'manifest.json'
RECORDER_SOURCES = {'east', 'va', 'pj_total', 'pj_pac_salon', 'pj_pac_chambres', 'pj_eau', 'pj_cuisson'}


def inspect(path, start, end, sources):
    rows = []
    digest = hashlib.sha256()
    length = 0
    with path.open('rb') as f:
        for n, line in enumerate(f, 1):
            digest.update(line)
            length += len(line)
            if not line.endswith(b'\n'):
                raise ValueError(f'{path.name}: incomplete line {n}')
            row = json.loads(line)
            t = row['t']
            if (not math.isfinite(t) or not start <= t < end or row['src'] not in sources
                    or (rows and t < rows[-1]['t'])):
                raise ValueError(f'{path.name}: invalid source or time at line {n}')
            rows.append(row)
    if not rows:
        raise ValueError(f'{path.name}: empty export')
    return rows, {'lines': len(rows), 'bytes': length, 'sha256': digest.hexdigest()}


def window(origin, duration, log_start):
    if (type(origin) is not int or type(duration) is not int or type(log_start) is not int
            or not 0 <= log_start < duration <= 7 * 86400 or duration - log_start > 7200):
        raise ValueError('invalid capture window')


def read_pair(directory, duration, log_start):
    rec, rec_meta = inspect(directory / NAMES[0], 0, duration, RECORDER_SOURCES)
    pubs, mqtt_meta = inspect(directory / NAMES[1], log_start, duration, {'publish'})
    return rec, pubs, {NAMES[0]: rec_meta, NAMES[1]: mqtt_meta}


def make_manifest(directory, origin, duration, log_start, *, recorder_restored_recoverable=True):
    """Call only after both export commands have exited successfully."""
    window(origin, duration, log_start)
    _, _, observed = read_pair(directory, duration, log_start)
    return {'version': 1, 'utc_unix_origin': origin, 'duration_s': duration, 'log_start_s': log_start,
            'recorder_restored_recoverable': recorder_restored_recoverable, 'files': observed}


def open_bundle(directory, expected_sha256=None):
    raw = (directory / MANIFEST).read_bytes()
    if expected_sha256 is not None and hashlib.sha256(raw).hexdigest() != expected_sha256:
        raise ValueError('capture manifest does not match the reference SHA-256')
    manifest = json.loads(raw)
    if manifest.get('version') != 1 or type(manifest.get('recorder_restored_recoverable')) is not bool:
        raise ValueError('unsupported manifest schema')
    origin, duration, log_start = (manifest[k] for k in ('utc_unix_origin', 'duration_s', 'log_start_s'))
    window(origin, duration, log_start)
    rec, pubs, observed = read_pair(directory, duration, log_start)
    if observed != manifest.get('files'):
        raise ValueError('unsealed, incomplete or modified capture')
    return rec, pubs, manifest


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--directory', type=Path, required=True)
    for key in ('origin', 'duration', 'log-start'):
        p.add_argument('--' + key, type=int, required=True)
    p.add_argument('--legacy-recorder', action='store_true',
                   help='export predates support for discarding restored states')
    args = p.parse_args()
    try:
        manifest = make_manifest(args.directory, args.origin, args.duration, args.log_start,
                                 recorder_restored_recoverable=not args.legacy_recorder)
    except (OSError, ValueError, KeyError, TypeError) as err:
        p.error(str(err))
    print(json.dumps(manifest, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
