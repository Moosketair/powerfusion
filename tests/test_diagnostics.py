import asyncio
import importlib
import json
from pathlib import Path
import sys
import types
import unittest

root = Path(__file__).resolve().parents[1] / 'custom_components' / 'powerfusion'
if 'powerfusion_test' not in sys.modules:
    pkg = types.ModuleType('powerfusion_test')
    pkg.__path__ = [str(root)]
    sys.modules[pkg.__name__] = pkg
Acquisition = importlib.import_module('powerfusion_test.acquisition').Acquisition
diagnostics = importlib.import_module('powerfusion_test.diagnostics')


class DiagnosticTests(unittest.TestCase):
    def test_unloaded_entry_without_runtime_data(self):
        result = asyncio.run(diagnostics.async_get_config_entry_diagnostics(None, types.SimpleNamespace()))
        self.assertEqual(result, {'format': 'powerfusion-summary-v3', 'status': 'not_loaded'})

    def test_summary_does_not_export_values_identifiers_or_times_of_receipt(self):
        engine = Acquisition(123456)
        engine.report(123456, 'energy', 49701000, 'Wh')
        engine.report(123457, 'apparent', 987654, 'VA')
        entry = types.SimpleNamespace(runtime_data=types.SimpleNamespace(engine=engine, storage_error=False),
                                      data={'energy': 'sensor.private'})
        result = asyncio.run(diagnostics.async_get_config_entry_diagnostics(None, entry))
        self.assertEqual(result['reports'], {'energy_reports': 1, 'apparent_reports': 1})
        self.assertEqual(result['session_s'], 1.)
        self.assertNotRegex(json.dumps(result), '49701000|987654|123456|sensor.private|samples')

    def test_storage_and_reset_diagnostics_do_not_export_old_index(self):
        engine = Acquisition(0, total_wh=12345678.)
        engine.report(1, 'energy', 49701000, 'Wh')
        engine.report(2, 'energy', 0, 'Wh')
        entry = types.SimpleNamespace(runtime_data=types.SimpleNamespace(engine=engine, storage_error=True))
        result = asyncio.run(diagnostics.async_get_config_entry_diagnostics(None, entry))
        self.assertEqual(result['status'], 'counter_reset')
        self.assertTrue(result['storage_error'])
        self.assertNotRegex(json.dumps(result), '49701000|12345678')
