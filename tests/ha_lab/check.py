"""Run UI APIs against a real Core with a private Mosquitto and disposable config."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

from paho.mqtt import publish
from websockets.sync.client import connect
import yaml

URL = 'http://127.0.0.1:8123'
FLOW = '/api/config/config_entries/flow'
ENTRY = '/api/config/config_entries/entry'
ROOT = Path('/workspace')
SOURCES = {k: (f'sensor.pf_lab_{k}_east', f'sensor.pf_lab_{k}_va') for k in ('a', 'b')}


def until(action, description, timeout=15):
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        try:
            if result := action():
                return result
        except (ConnectionError, urllib.error.URLError, TimeoutError) as err:
            last = err
        time.sleep(.15)
    raise AssertionError(f'{description} not observed; last request error: {last}')


def mark(message):
    print(f'OK {message}', flush=True)


def is_value(state, value):
    return bool(state and state['state'] not in ('unknown', 'unavailable')
                and float(state['state']) == value)


class Lab:
    def __init__(self, path):
        self.path = path
        self.token = None
        self.core = None
        self.log = (path / 'core.log').open('w+')

    def configuration(self, *, install=True):
        config = {
            'frontend': {}, 'history': {}, 'recorder': {'commit_interval': 1},
            'pf_qualification': {}, 'http': {'server_host': '127.0.0.1'},
            'mqtt': {'sensor': []},
        }
        dest = self.path / 'custom_components'
        dest.mkdir()
        if install:
            shutil.copytree(ROOT / 'custom_components/powerfusion', dest / 'powerfusion')
        shutil.copytree(ROOT / 'tests/ha_lab/probe', dest / 'pf_qualification')
        for group, ids in SOURCES.items():
            for kind, entity_id, unit in zip(('east', 'va'), ids, ('Wh', 'VA')):
                name = entity_id.removeprefix('sensor.')
                config['mqtt']['sensor'].append({
                    'name': name, 'unique_id': name,
                    'state_topic': f'pf/{group}/{kind}',
                    'value_template': '{{ value_json.value }}',
                    'availability_topic': f'pf/{group}/status',
                    'unit_of_measurement': unit,
                    'device_class': 'energy' if kind == 'east' else 'apparent_power',
                    'state_class': 'total_increasing' if kind == 'east' else 'measurement',
                    # Contrast MQTT entities which emit equal messages to HA
                    # with the default ones which suppress the write entirely.
                    'force_update': group == 'a',
                })
        (self.path / 'configuration.yaml').write_text(yaml.safe_dump(config))

    def boot(self):
        self.core = subprocess.Popen(
            [sys.executable, '-m', 'homeassistant', '--skip-pip', '-c', str(self.path)],
            stdout=self.log, stderr=subprocess.STDOUT,
        )
        until(lambda: self.request('GET', '/api/onboarding'), 'Core HTTP startup', 60)

    def stop(self, *, graceful=True):
        if self.core and self.core.poll() is None:
            if graceful and self.token:
                # HTTP and entity states may exist while Core is still starting.
                # Do not race a stop request against the last startup tasks.
                until(lambda: self.request('GET', '/api/config')['state'] == 'RUNNING',
                      'Core RUNNING before stop', 60)
                self.request('POST', '/api/services/homeassistant/stop', {})
            else:
                self.core.terminate()
            try:
                status = self.core.wait(timeout=45)
            except subprocess.TimeoutExpired:
                self.core.kill()
                self.core.wait()
                raise
            if graceful:
                assert status == 0, status

    def request(self, method, path, body=None, *, status=200, form=False, auth=True):
        headers = {}
        payload = None
        if auth and self.token:
            headers['Authorization'] = f'Bearer {self.token}'
        if body is not None:
            headers['Content-Type'] = 'application/x-www-form-urlencoded' if form else 'application/json'
            payload = (urllib.parse.urlencode(body) if form else json.dumps(body)).encode()
        req = urllib.request.Request(URL + path, payload, headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=10) as response:
                data = response.read()
                code = response.status
        except urllib.error.HTTPError as err:
            code, data = err.code, err.read()
        assert code in ((status,) if isinstance(status, int) else status), (path, code, data[:400])
        return json.loads(data) if data else None

    def onboard(self):
        client = URL + '/'
        user = self.request('POST', '/api/onboarding/users', {
            'name': 'Lab', 'username': 'pf_lab', 'password': os.urandom(24).hex(),
            'client_id': client, 'language': 'en',
        })
        token = self.request('POST', '/auth/token', {
            'client_id': client, 'code': user['auth_code'], 'grant_type': 'authorization_code',
        }, form=True)
        self.token = token['access_token']

    def flow(self, domain):
        data = self.request('POST', FLOW, {'handler': domain})
        assert data['type'] == 'form', data
        return f'{FLOW}/{data["flow_id"]}'

    def add(self, group):
        east, va = SOURCES[group]
        data = self.request('POST', self.flow('powerfusion'), {
            'energy': east, 'apparent': va, 'quantum_wh': 1,
        })
        assert data['type'] == 'create_entry', data
        return data['result']['entry_id']

    def entries(self):
        return self.request('GET', ENTRY + '?domain=powerfusion')

    def ws(self, **data):
        with connect(URL.replace('http:', 'ws:') + '/api/websocket') as ws:
            assert json.loads(ws.recv(timeout=10))['type'] == 'auth_required'
            ws.send(json.dumps({'type': 'auth', 'access_token': self.token}))
            assert json.loads(ws.recv(timeout=10))['type'] == 'auth_ok'
            ws.send(json.dumps({'id': 1, **data}))
            answer = json.loads(ws.recv(timeout=10))
            assert answer['success'], answer
            return answer['result']

    def entities(self, entry):
        return {r['unique_id'].removeprefix(entry + '_'): r['entity_id']
                for r in self.ws(type='config/entity_registry/list') if r['config_entry_id'] == entry}

    def diag(self, entry, **kwargs):
        result = self.request('GET', f'/api/diagnostics/config_entry/{entry}', **kwargs)
        return result.get('data') if isinstance(result, dict) else None

    def state(self, entity):
        result = self.request('GET', '/api/states/' + entity, status=(200, 404))
        return result if 'state' in result else None

    def rewrite_state(self, entity):
        state = self.state(entity)
        self.request('POST', '/api/states/' + entity,
                     {'state': state['state'], 'attributes': state['attributes']})

    def publish(self, group, **values):
        messages = [(f'pf/{group}/{kind}', value if kind == 'status' else json.dumps({'value': value}),
                     1, False) for kind, value in values.items()]
        publish.multiple(messages, hostname='127.0.0.1')

    def collect(self, entry, count):
        return until(lambda: (data if (data := self.diag(entry))['sample_count'] == count else None),
                     f'{count} pairs on {entry}')

    def quality(self, ids, expected, timeout=15):
        return until(lambda: (s := self.state(ids['quality'])) and s['state'] == expected,
                     f'quality {expected}', timeout)

    def registrations(self, entries):
        reply = self.request('POST', '/api/services/pf_qualification/registrations?return_response', {})
        assert reply['service_response'] == {
            'changes': entries * 2, 'reports': entries * 2, 'timers': entries,
        }, reply

    def report_time(self, entity):
        reply = self.request('POST', '/api/services/pf_qualification/report_times?return_response', {})
        return reply['service_response'][entity]


def scenario(lab):
    start = time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(time.time()-600))
    lab.boot()
    lab.onboard()
    cfg = lab.request('GET', '/api/config')
    assert cfg['version'] == '2026.12.1', cfg['version']
    mark('running Core ' + cfg['version'])
    flow = lab.flow('mqtt')
    mqtt = lab.request('POST', flow, {
        'broker': '127.0.0.1', 'other_settings': {'set_client_cert': False, 'set_ca_cert': 'off'},
    })
    assert mqtt['type'] == 'create_entry', mqtt
    for group in SOURCES:
        until(lambda: lab.state(SOURCES[group][0]), f'MQTT sensor {group}')

        def have_initial():
            e, s = (lab.state(entity) for entity in SOURCES[group])
            if is_value(e, 49701000) and is_value(s, 900):
                return True
            lab.publish(group, status='online', east=49701000, va=900)
            return False

        until(have_initial, f'MQTT EAST and SINSTS {group}')

    invalid = lab.request('POST', lab.flow('powerfusion'), {
        'energy': SOURCES['a'][1], 'apparent': SOURCES['a'][1], 'quantum_wh': 1,
    })
    assert invalid['errors'] == {'energy': 'invalid_energy', 'base': 'same_source'}, invalid
    invalid_quantum = lab.request('POST', lab.flow('powerfusion'), {
        'energy': SOURCES['a'][0], 'apparent': SOURCES['a'][1], 'quantum_wh': 'nan',
    }, status=(200, 400))
    assert invalid_quantum['errors'], invalid_quantum
    a, b = lab.add('a'), lab.add('b')
    duplicate = lab.request('POST', lab.flow('powerfusion'), {
        'energy': SOURCES['a'][0], 'apparent': SOURCES['a'][1], 'quantum_wh': 1,
    })
    assert duplicate['type'] == 'abort' and duplicate['reason'] == 'already_configured', duplicate
    assert all(r['state'] == 'loaded' for r in lab.entries()), lab.entries()
    ai, bi = lab.entities(a), lab.entities(b)
    specs = {'fixed', 'regime', 'mean', 'factor', 'span', 'quality'}
    assert ai.keys() == bi.keys() == specs and not set(ai.values()) & set(bi.values())
    lab.registrations(2)
    lab.collect(a, 0)
    mark('UI config flow, invalid/duplicate inputs, two entries and 12 distinct registry entities')

    lab.publish('a', east=49701000)
    time.sleep(.7)
    lab.publish('a', va=900)
    lab.collect(a, 1)
    unchanged = lab.state(SOURCES['a'][0])
    internal_time = lab.report_time(SOURCES['a'][0])
    time.sleep(2.6)
    lab.rewrite_state(SOURCES['a'][0])
    time.sleep(.7)
    lab.rewrite_state(SOURCES['a'][1])
    data = lab.collect(a, 2)
    updated = lab.state(SOURCES['a'][0])
    assert updated['last_changed'] == unchanged['last_changed'], (unchanged, updated)
    assert lab.report_time(SOURCES['a'][0]) > internal_time
    assert updated['last_reported'] == unchanged['last_reported'], (unchanged, updated)
    assert 0. < data['samples'][1]['timestamp'] and [r['east_wh'] for r in data['samples']] == [0, 0]
    assert data['format'] == 'powerfusion-observations-v2'
    assert '49701000' not in json.dumps(data) and 'sensor.' not in json.dumps(data)
    lab.collect(b, 0)
    assert lab.state(bi['fixed'])['state'] == 'unavailable'
    for key in ('fixed', 'regime', 'mean'):
        state = lab.state(ai[key])
        assert float(state['state']) == 0.
        attrs = state['attributes']
        assert [attrs[x] for x in ('unit_of_measurement', 'device_class', 'state_class')] == [
            'W', 'power', 'measurement',
        ], attrs
        if key != 'mean':
            assert attrs['estimated'] is True
    assert lab.state(ai['factor'])['attributes']['unit_of_measurement'] == '%'
    assert lab.state(ai['span'])['attributes']['unit_of_measurement'] == 's'
    mark('asynchronous MQTT, identical HA writes despite cached REST timestamps, units and diagnostics')

    before_a = lab.state(SOURCES['a'][0])
    before_b = lab.state(SOURCES['b'][0])
    lab.publish('b', east=49701000, va=900)
    lab.publish('a', east=49701000, va=900)  # deliberately replays a cached MQTT payload
    lab.collect(a, 3)
    assert lab.state(SOURCES['a'][0])['last_reported'] > before_a['last_reported']
    assert lab.state(SOURCES['b'][0])['last_reported'] == before_b['last_reported']
    lab.collect(b, 0)
    mark('cache replay can look fresh to HA; default MQTT can also suppress equal messages before HA')

    lab.publish('a', east=49701001)
    time.sleep(.5)
    lab.publish('a', va=900)
    lab.collect(a, 4)
    assert 0 < float(lab.state(ai['fixed'])['state']) <= 900
    until(lambda: any(float(s['state']) > 0 for series in lab.request(
        'GET', '/api/history/period/' + start + '?filter_entity_id=' + ai['fixed']
    ) for s in series if s['state'] not in ('unknown', 'unavailable')), 'Recorder history')
    lab.request('POST', '/api/services/pf_qualification/compile_stats?return_response', {})
    ids = {x['statistic_id']: x for x in lab.ws(type='recorder/list_statistic_ids', statistic_type='mean')}
    power_ids = [ai[key] for key in ('fixed', 'regime', 'mean')]
    for entity in power_ids:
        assert ids[entity]['statistics_unit_of_measurement'] == 'W', ids[entity]
    stats = lab.ws(type='recorder/statistics_during_period', start_time=start,
                   statistic_ids=power_ids, period='5minute', types=['mean'])
    assert all(any(row['mean'] is not None for row in stats.get(e, [])) for e in power_ids), stats
    mark('SQLite Recorder history and 5-minute mean statistics (explicit compilation)')

    lab.publish('a', east=49701002)
    until(lambda: is_value(lab.state(SOURCES['a'][0]), 49701002), 'first unpaired EAST')
    time.sleep(2.6)
    lab.publish('a', va=950)
    lab.collect(a, 4)
    lab.publish('a', east=49701002)
    lab.collect(a, 5)
    lab.publish('a', status='offline')
    lab.quality(ai, 'source_unavailable')
    assert lab.state(ai['fixed'])['state'] == 'unavailable'
    lab.publish('a', status='online', east=49701003, va=950)
    until(lambda: lab.diag(a)['sample_count'] >= 6, 'post-outage pair')
    assert lab.diag(a)['samples'][-1]['segment'] > 0
    assert lab.diag(a)['samples'][-1]['east_wh'] in (0, 1)
    lab.publish('a', east=1)
    lab.quality(ai, 'counter_reset')
    lab.publish('a', va=900)
    lab.quality(ai, 'waiting_evidence')
    reset_sample = lab.diag(a)['samples'][-1]
    assert reset_sample['east_wh'] == 0 and reset_sample['segment'] >= 2
    mark('late/unmatched reports, unavailable and recovery, reset without joining segments')

    lab.quality(ai, 'stale', timeout=34)
    lab.publish('a', va=900)
    lab.quality(ai, 'stale')
    lab.publish('a', east=1)
    lab.quality(ai, 'waiting_evidence')
    mark('actual 30-second silence, single source insufficient, fresh pair recovery')

    for _ in range(2):
        lab.request('POST', f'{ENTRY}/{a}/reload', {})
        lab.collect(a, 0)
        lab.registrations(2)
        assert lab.entities(a) == ai and lab.entities(b) == bi
    lab.publish('a', east=2, va=900)
    lab.collect(a, 1)
    lab.collect(b, 0)
    mark('two reloads: stable entity IDs, no re-used snapshots or extra listeners/timers')

    lab.ws(type='config_entries/disable', entry_id=b, disabled_by='user')
    lab.registrations(1)
    assert lab.diag(b)['status'] == 'not_loaded'
    assert lab.diag(b)['samples'] == []
    lab.ws(type='config_entries/disable', entry_id=b, disabled_by=None)
    lab.registrations(2)
    lab.collect(b, 0)
    mark('disabled-entry diagnostics with no runtime data; re-enable restores only its subscriptions')

    lab.stop()
    lab.boot()
    until(lambda: len(lab.entries()) == 2 and all(r['state'] == 'loaded' for r in lab.entries()),
          'restored PowerFusion entries')
    lab.registrations(2)
    assert lab.entities(a) == ai and lab.entities(b) == bi
    lab.collect(a, 0)

    def receive_after_restart():
        if lab.diag(a)['sample_count'] > 0 and is_value(lab.state(SOURCES['a'][0]), 3):
            return True
        # Core can load the PowerFusion entry before MQTT subscribes again.
        lab.publish('a', status='online', east=3, va=900)
        return False

    until(receive_after_restart, 'new MQTT pair after Core restart')
    lab.request('DELETE', f'{ENTRY}/{a}')
    assert not lab.entities(a) and not any(lab.state(e) for e in ai.values())
    lab.registrations(1)
    lab.publish('a', east=4, va=901)
    until(lambda: is_value(lab.state(SOURCES['a'][0]), 4), 'source after remove')
    assert not any(lab.state(e) for e in ai.values())
    lab.collect(b, 0)
    lab.request('DELETE', f'{ENTRY}/{b}')
    lab.registrations(0)
    assert not lab.entries() and not lab.entities(b)
    lab.diag(a, status=404)
    lab.stop()
    shutil.rmtree(lab.path / 'custom_components/powerfusion')
    lab.boot()
    assert not lab.entries() and not any(lab.state(e) for e in (*ai.values(), *bi.values()))
    until(lambda: all(lab.state(e) for pair in SOURCES.values() for e in pair), 'sources without PowerFusion')
    mark('Core restart, remove both entries, zero subscriptions/timers, remove component files and boot')


def main():
    def check_broker():
        with socket.create_connection(('127.0.0.1', 1883), 1):
            return True
    until(check_broker, 'private MQTT broker', 30)
    with tempfile.TemporaryDirectory(prefix='powerfusion-lab-') as name:
        lab = Lab(Path(name))
        try:
            lab.configuration()
            scenario(lab)
        finally:
            try:
                lab.stop(graceful=sys.exc_info()[0] is None)
                lab.log.seek(0)
                log = lab.log.read()
                if 'Traceback (most recent call last)' in log or ' ERROR ' in log or sys.exc_info()[0]:
                    print(log, flush=True)
                if sys.exc_info()[0] is None:
                    assert 'Traceback (most recent call last)' not in log and ' ERROR ' not in log
            finally:
                lab.log.close()


if __name__ == '__main__':
    main()
