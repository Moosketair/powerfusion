import importlib,sys,types,unittest,asyncio
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'custom_components'/'powerfusion'
if 'powerfusion_test' not in sys.modules:
    pkg=types.ModuleType('powerfusion_test');pkg.__path__=[str(root)];sys.modules[pkg.__name__]=pkg
sampling=importlib.import_module('powerfusion_test.sampling')
diagnostics=importlib.import_module('powerfusion_test.diagnostics')
class DiagnosticTests(unittest.TestCase):
    def test_relative_capture(self):
        s=sampling.Sampler()
        for t,e in [(1000,49701000),(1005,49701001)]: s.ingest(t,sampling.Reading(t,e,'Wh'),sampling.Reading(t,900,'VA'))
        entry=types.SimpleNamespace(runtime_data=s,data={'quantum_wh':1})
        result=asyncio.run(diagnostics.async_get_config_entry_diagnostics(None,entry))
        self.assertEqual(result['samples'][0],{'timestamp':0.,'east_wh':0.,'sinsts_va':900.})
        self.assertEqual(result['samples'][1]['east_wh'],1.)
        self.assertEqual(result['sample_count'],2)
