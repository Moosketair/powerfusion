from collections import Counter
import contextlib
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sqlite3
import subprocess
import sys
import tempfile
import unittest

TOOLS = Path(__file__).resolve().parents[1] / 'tools'
sys.path.insert(0, str(TOOLS))
try:
    import pilot_analyze as analyze
    import pilot_bundle as bundle
    import pilot_mqtt_logs as mqtt
    import pilot_record as recorder
finally:
    sys.path.remove(str(TOOLS))


class RecorderTests(unittest.TestCase):
    def test_scoped_read_only_export_shifts_index_by_epoch(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'recorder.db'
            with contextlib.closing(sqlite3.connect(path)) as populate:
                populate.executescript("""
                    CREATE TABLE states_meta(metadata_id INTEGER, entity_id TEXT);
                    CREATE TABLE state_attributes(attributes_id INTEGER, shared_attrs TEXT);
                    CREATE TABLE states(state_id INTEGER, metadata_id INTEGER, attributes_id INTEGER,
                        state TEXT, last_updated_ts FLOAT, last_changed_ts FLOAT, last_reported_ts FLOAT);
                    INSERT INTO states_meta VALUES (1,'sensor.example_zlinky_east'), (2,'sensor.example_zlinky_sinsts'),
                        (3,'sensor.unrelated'), (4,'sensor.example_aux_a');
                    INSERT INTO state_attributes VALUES
                        (1,'{"unit_of_measurement":"kWh","private":"not exported"}'),
                        (2,'{"unit_of_measurement":"VA"}'), (3,'{"unit_of_measurement":"W"}'),
                        (4,'{"unit_of_measurement":"VA","restored":true}');
                    INSERT INTO states VALUES (1,1,1,'98765.999',100,NULL,100),
                        (2,1,1,'98766',105,NULL,105), (3,1,1,'1.2',110,NULL,110),
                        (4,1,1,'1.202',115,NULL,117), (5,2,2,'900',101,NULL,101),
                        (6,3,3,'99999999',101,NULL,101), (7,2,2,'unavailable',102,NULL,102),
                        (8,4,3,'-300',103,NULL,103), (9,2,3,'950',104,NULL,104),
                        (10,2,4,'960',105,NULL,105);
                """)
                populate.commit()
            with contextlib.closing(recorder.open_snapshot(path)) as db:
                rows = list(recorder.records(db, 100, 120))
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute('DELETE FROM states')
            self.assertEqual([r['t'] for r in rows], sorted(r['t'] for r in rows))
            east = [r for r in rows if r['src'] == 'east']
            self.assertEqual([(r['v'], r['epoch']) for r in east], [(0., 0), (1., 0), (0., 1), (2., 1)])
            self.assertEqual(east[-1]['reported_delta'], 2.)
            self.assertEqual([r['v'] for r in rows if r['src'] == 'va'], [900., None, None, None])
            self.assertTrue(next(r for r in rows if r['src'] == 'va' and r['t'] == 5)['restored'])
            self.assertEqual([r['v'] for r in rows if r['src'].startswith('pj_')], [-300.])
            self.assertNotRegex(json.dumps(rows), '98765|private|99999999|sensor\\.')

    def test_wal_sidecars_rejected_and_snapshot_open_creates_none(self):
        with tempfile.TemporaryDirectory() as name:
            path = Path(name) / 'recorder.db'
            with contextlib.closing(sqlite3.connect(path)) as writer:
                writer.execute('PRAGMA journal_mode=WAL')
                writer.execute('CREATE TABLE marker(id INTEGER)')
                writer.execute('INSERT INTO marker VALUES (1)')
                writer.commit()
                self.assertTrue(Path(str(path)+'-wal').is_file())
                with self.assertRaisesRegex(ValueError, 'without sidecars'):
                    recorder.open_snapshot(path)
            before = path.read_bytes()
            with contextlib.closing(recorder.open_snapshot(path)) as snapshot:
                self.assertEqual(snapshot.execute('SELECT id FROM marker').fetchone(), (1,))
                self.assertEqual(list(path.parent.iterdir()), [path])
            self.assertEqual(path.read_bytes(), before)


class BundleTests(unittest.TestCase):
    def test_unsealed_interruption_and_valid_prefix_of_sealed_export_are_rejected(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            rec = root / 'recorder.jsonl'
            pub = root / 'zigbee2mqtt.jsonl'
            pub.write_text('{"src":"publish","t":60}\n')
            raw = b'{"src":"east","t":1}\n'
            with rec.open('wb') as f:
                interrupted = subprocess.run(
                    [sys.executable, '-c', f'import sys; sys.stdout.buffer.write({raw!r}); sys.exit(7)'],
                    stdout=f, check=False,
                )
            self.assertEqual(interrupted.returncode, 7)
            with self.assertRaises(FileNotFoundError):
                bundle.open_bundle(root)
            rec.write_bytes(raw + b'{"src":"va","t":2}\n')
            manifest = bundle.make_manifest(root, 1000000000, 120, 60)
            (root / bundle.MANIFEST).write_text(json.dumps(manifest))
            self.assertEqual(len(bundle.open_bundle(root)[0]), 2)
            rec.write_bytes(raw)
            with self.assertRaisesRegex(ValueError, 'incomplete or modified'):
                bundle.open_bundle(root)

    def test_declared_window_is_used_and_checked(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / 'recorder.jsonl').write_text('{"src":"east","t":1}\n')
            (root / 'zigbee2mqtt.jsonl').write_text('{"src":"publish","t":59}\n')
            with self.assertRaisesRegex(ValueError, 'invalid source or time'):
                bundle.make_manifest(root, 1000000000, 120, 60)

    def test_reference_manifest_hash_rejects_modified_window(self):
        with tempfile.TemporaryDirectory() as name:
            root = Path(name)
            (root / 'recorder.jsonl').write_text('{"src":"east","t":1}\n')
            (root / 'zigbee2mqtt.jsonl').write_text('{"src":"publish","t":60}\n')
            manifest = bundle.make_manifest(root, 1000000000, 120, 60)
            saved = root / bundle.MANIFEST
            saved.write_text(json.dumps(manifest))
            sha = hashlib.sha256(saved.read_bytes()).hexdigest()
            self.assertEqual(bundle.open_bundle(root, sha)[2]['duration_s'], 120)
            manifest['duration_s'] = 121
            saved.write_text(json.dumps(manifest))
            with self.assertRaisesRegex(ValueError, 'does not match the reference SHA-256'):
                bundle.open_bundle(root, sha)


class LogTests(unittest.TestCase):
    def test_only_exact_topic_and_minimized_fields_without_lifetime_index(self):
        def line(t, topic, payload):
            now = datetime.fromtimestamp(t, timezone.utc).isoformat()
            return f"{now} [z2m:mqtt] MQTT publish: topic '{topic}', payload '{json.dumps(payload)}'\n"

        payload = {'current_summ_delivered': 98765.999, 'apparent_power': 900, 'active_power': 700,
                   'meter_serial_number': 'NEVER_EXPORT', 'current_date': 'not timezone qualified',
                   'last_seen': '1970-01-01T00:01:40Z'}
        next_payload = dict(payload, current_summ_delivered=98766)
        lines = [line(101, 'root/Linky/other', payload), line(101, 'root/Linky', payload),
                 line(102, 'root/Linky', next_payload), line(103, 'root/Linky', payload),
                 line(105, 'root/Linky', payload)]
        counts = Counter()
        rows = list(mqtt.extract(lines, 'root/Linky', 100, 100, 104, counts))
        self.assertEqual([(r['t'], r['east'], r['epoch']) for r in rows], [(1., 0., 0), (2., 1., 0), (3., 0., 1)])
        self.assertEqual(rows[1]['last_seen_lag'], 2.)
        self.assertEqual(counts, {'publications': 3, 'current_date_undatable': 3})
        self.assertNotRegex(json.dumps(rows), '98765|NEVER_EXPORT|root/Linky|1970')

    def test_naive_date_is_not_assumed_utc(self):
        self.assertIsNone(mqtt.timestamp('2000-01-01T00:05:07'))


class AnalysisTests(unittest.TestCase):
    def pair(self, time, east, *, skew=0, epoch=0, va=900):
        return [{'src': 'east', 'v': east, 't': time, 'epoch': epoch},
                {'src': 'va', 'v': va, 't': time + skew}]

    def test_causal_availability_starts_after_later_report_and_expires(self):
        rows = self.pair(0, 0, skew=2) + self.pair(4, 1, skew=2)
        res = analyze.evaluate(rows, 0, 100)
        self.assertEqual(res['paired_skew_s']['median'], 2)
        # Available from receipt of the second pair at 6 until oldest receipt 4 + 30.
        self.assertEqual(res['modes']['fixed']['availability_pct'], 28)
        self.assertIsNone(res['modes']['fixed']['independent_reference_mae_w'])

    def test_invalid_or_epoch_change_breaks_block(self):
        for kind in ('epoch', 'invalid', 'restored'):
            rows = []
            for t in range(0, 81, 5):
                east = t if kind == 'epoch' else (None if t == 40 else t)
                epoch = int(kind == 'epoch' and t >= 40)
                pair = self.pair(t, east, epoch=epoch)
                if kind == 'restored' and t == 40:
                    pair[0]['restored'] = True
                rows.extend(pair)
            with self.subTest(kind=kind):
                res = analyze.evaluate(rows, 0, 85)['modes']['fixed']
                self.assertEqual(res['east_coherence'][60]['absolute_wh']['n'], 0)
                self.assertLess(res['availability_pct'], 95)

    def test_block_energy_uses_release_times_not_pair_midpoint(self):
        perf = analyze.Performance('fixed')

        class FakeEstimator:
            def add(self, t, e, s):
                from types import SimpleNamespace
                return SimpleNamespace(watts=3600 if e == 0 else 0)

            def reset(self):
                pass

        perf.est = FakeEstimator()
        for t, mid, energy in ((2, 1, 0), (22, 22, 20), (42, 42, 20), (62, 62, 20)):
            perf.advance(t, analyze.Accepted(t, mid, t+30, energy, 3600, 0, mid))
        result = perf.summary(0, 63)['east_coherence'][60]
        self.assertEqual(result['absolute_wh']['n'], 1)
        self.assertEqual(result['absolute_wh']['max'], 0)

    def test_split_cannot_use_pair_from_before_start(self):
        rows = self.pair(0, 0) + self.pair(5, 1)
        res = analyze.evaluate(rows, 5, 10)
        self.assertEqual(res['pairs'], 1)
        self.assertEqual(res['modes']['fixed']['availability_pct'], 0)

    def test_restored_duplicate_timestamp_invalidates_immediately(self):
        rows = self.pair(0, 0) + self.pair(5, 1) + self.pair(10, 2)
        rows.append(dict(rows[-1], restored=True))
        result = analyze.evaluate(rows, 0, 20)['modes']['fixed']
        self.assertEqual(result['availability_pct'], 25.)

    def test_response_clock_starts_at_earlier_sinsts_not_east(self):
        rows = self.pair(0, 0) + self.pair(5, 1)
        rows += [{'src': 'va', 'v': 1800, 't': 10}, {'src': 'east', 'v': 4, 't': 12, 'epoch': 0}]
        response = analyze.evaluate(rows, 0, 20)['modes']['fixed']['va_step_responses']
        self.assertEqual(response['response_s']['min'], 2.)

    def test_one_response_cannot_satisfy_two_pending_steps(self):
        from types import SimpleNamespace

        class FakeEstimator:
            def add(self, t, e, s):
                return SimpleNamespace(watts=130 if e == 3 else 100)

            def reset(self):
                pass

        perf = analyze.Performance('fixed')
        perf.est = FakeEstimator()
        for t, va_t, e, va in ((0, 0, 0, 900), (6, 5, 1, 1500), (12, 10, 2, 2200), (15, 15, 3, 2200)):
            perf.advance(t, analyze.Accepted(t, (t + va_t) / 2, t+29, e, va, 0, va_t))
        lat = perf.summary(0, 20)['va_step_responses']
        self.assertEqual(lat['opportunities_with_baseline'], 2)
        self.assertEqual(lat['superseded_before_response'], 1)
        self.assertEqual(lat['response_s']['n'], 1)
        self.assertEqual(lat['response_s']['min'], 5)
