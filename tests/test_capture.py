import csv
from datetime import datetime, timezone
import importlib.util
import io
import json
import os
from pathlib import Path
import stat
import sys
import tempfile
from threading import Thread
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from urllib.request import Request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

spec = importlib.util.spec_from_file_location(
    'powerfusion_capture_test', Path(__file__).resolve().parents[1] / 'tools/capture.py',
)
capture = importlib.util.module_from_spec(spec)
spec.loader.exec_module(capture)


class CaptureTests(unittest.TestCase):
    def assert_reset_stops_capture(self, va_times):
        readings = iter(((1000, 50000), (1005, 50100), (1010, 50050), (1015, 50101)))
        va_times = iter(va_times)
        va_reads = []

        def fake_open(req, **_kwargs):
            is_east = req.full_url.endswith('sensor.example_zlinky_east')
            if is_east:
                t, value = next(readings)
            else:
                t = next(va_times)
                va_reads.append(t)
                if t is None:
                    raise OSError('Lab: missing apparent power')
                value = 500
            payload = {
                'last_reported': datetime.fromtimestamp(t, timezone.utc).isoformat(),
                'state': str(value),
                'attributes': {'unit_of_measurement': 'Wh' if is_east else 'VA'},
            }
            return io.BytesIO(json.dumps(payload).encode())

        clock = SimpleNamespace(monotonic=lambda: 0, time=lambda: 1016, sleep=lambda _: None)
        with tempfile.TemporaryDirectory() as name:
            target = Path(name) / 'capture.csv'
            with (
                patch.object(sys, 'argv', ['capture.py', '--url', 'http://127.0.0.1', '--output', str(target)]),
                patch.object(capture, 'time', clock),
                patch.object(capture.getpass, 'getpass', return_value='lab-only'),
                patch.object(capture.urllib.request, 'build_opener', return_value=SimpleNamespace(open=fake_open)),
                patch('sys.stderr', new_callable=io.StringIO) as stderr,
                patch('sys.stdout', new_callable=io.StringIO),
            ):
                self.assertEqual(capture.main(), 1)  # shorter than the minimum meaningful capture
                self.assertIn('Index en baisse', stderr.getvalue())
            with target.open() as f:
                self.assertEqual([float(r['east_wh']) for r in csv.DictReader(f)], [0, 100])
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o600)
        self.assertEqual(va_reads, [1000, 1005])  # reset is checked before any VA request

    def test_reset_above_initial_index_still_stops_capture(self):
        self.assert_reset_stops_capture((1000, 1005, 1010, 1015))

    def test_reset_stops_before_a_missing_or_misaligned_apparent_read(self):
        for bad_va in (None, 1000):
            with self.subTest(bad_va=bad_va):
                self.assert_reset_stops_capture((1000, 1005, bad_va, 1015))

    def test_refuses_to_write_trace_if_storage_cannot_keep_it_private(self):
        with tempfile.TemporaryDirectory() as name:
            target = Path(name) / 'capture.csv'
            with (
                patch.object(sys, 'argv', ['capture.py', '--url', 'http://127.0.0.1', '--output', str(target)]),
                patch.object(capture.getpass, 'getpass', return_value='lab-only'),
                patch.object(capture.os, 'fstat', return_value=SimpleNamespace(st_mode=0o644)),
                patch.object(capture, 'direct_opener') as opener,
                patch('sys.stderr', new_callable=io.StringIO) as stderr,
            ):
                self.assertEqual(capture.main(), 1)
                self.assertIn('aucune donnée écrite', stderr.getvalue())
                opener.return_value.open.assert_not_called()
            self.assertEqual(target.read_bytes(), b'')

    def test_nonloopback_http_refused_before_token_or_request(self):
        for url in ('http://ha.example', 'http://192.0.2.10:8123', 'http://localhost',
                    'http://127.0.0.1.ha.example', 'http://[2001:db8::1]:8123'):
            with (self.subTest(url=url),
                  patch.object(sys, 'argv', ['capture.py', '--url', url]),
                  patch.object(capture.getpass, 'getpass') as prompt,
                  patch.object(capture, 'direct_opener') as opener,
                  patch('sys.stderr', new_callable=io.StringIO) as stderr,
                  self.assertRaises(SystemExit) as failure):
                capture.main()
            self.assertEqual(failure.exception.code, 2)
            self.assertIn('HTTPS required', stderr.getvalue())
            prompt.assert_not_called()
            opener.assert_not_called()

    def test_https_and_literal_loopback_forms(self):
        for url, expected in (('https://ha.example:8123/lab/', 'https://ha.example:8123/lab'),
                              ('http://127.0.0.1:8123/', 'http://127.0.0.1:8123'),
                              ('http://[::1]:8123', 'http://[::1]:8123')):
            with self.subTest(url=url):
                self.assertEqual(capture.capture_base(url), expected)

    def test_http_proxy_cannot_receive_the_bearer(self):
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                self.server.received.append(self.headers.get('Authorization'))
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b'ok')

            def log_message(self, *_):
                pass

        with (ThreadingHTTPServer(('127.0.0.1', 0), Handler) as target,
              ThreadingHTTPServer(('127.0.0.1', 0), Handler) as proxy):
            threads = []
            for server in (target, proxy):
                server.received = []
                thread = Thread(target=server.serve_forever, kwargs={'poll_interval': .02})
                thread.start()
                threads.append(thread)
            try:
                with patch.dict(os.environ, {'http_proxy': f'http://127.0.0.1:{proxy.server_port}',
                                             'no_proxy': ''}, clear=True):
                    req = Request(f'http://127.0.0.1:{target.server_port}', headers={'Authorization': 'Bearer lab-only'})
                    with capture.direct_opener().open(req, timeout=2) as response:
                        self.assertEqual(response.read(), b'ok')
                self.assertEqual(target.received, ['Bearer lab-only'])
                self.assertEqual(proxy.received, [])
            finally:
                for server, thread in zip((target, proxy), threads):
                    server.shutdown()
                    thread.join()
