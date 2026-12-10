import importlib,math,sys,types,unittest
from pathlib import Path
root=Path(__file__).resolve().parents[1]/'custom_components'/'powerfusion'
pkg=types.ModuleType('powerfusion_test');pkg.__path__=[str(root)];sys.modules[pkg.__name__]=pkg
Estimator=importlib.import_module('powerfusion_test.estimator').Estimator
sampling=importlib.import_module('powerfusion_test.sampling')
Sampler,Reading=sampling.Sampler,sampling.Reading

class EstimatorTests(unittest.TestCase):
    def test_constant_pf(self):
        for mode in ('fixed','regime','adaptive','multiscale'):
            with self.subTest(mode=mode):
                est=Estimator(mode)
                for t in range(0,601,5): r=est.add(t,math.floor(t*720/3600),1000)
                self.assertAlmostEqual(r.watts,720,delta=20)
    def test_no_future_or_out_of_order(self):
        e=Estimator();self.assertIsNone(e.add(1,100,1000));r=e.add(6,101,1000)
        self.assertEqual(e.add(5,10000,5000),r);self.assertEqual(len(e.points),2)
    def test_gap_resets(self):
        e=Estimator();e.add(0,100,1000);e.add(5,101,1000)
        self.assertIsNone(e.add(40,200,1000));self.assertEqual(len(e.points),1)
    def test_counter_reset(self):
        e=Estimator();e.add(0,100,1000);e.add(5,101,1000)
        self.assertIsNone(e.add(10,0,1000));self.assertEqual(len(e.points),1)
    def test_invalid(self):
        e=Estimator();e.add(0,100,1000);self.assertIsNone(e.add(5,float('nan'),1000));self.assertEqual(len(e.points),0)
    def test_bounds(self):
        for mode in ('fixed','regime','adaptive','multiscale','derivative'):
            e=Estimator(mode);e.add(0,100,100);r=e.add(5,200,100)
            self.assertTrue(0<=r.watts<=100)
            self.assertTrue(0<=r.pf<=1)
    def test_zero(self):
        e=Estimator('regime');e.add(0,10,50);r=e.add(5,10,0);self.assertEqual(r.watts,0)
    def test_bounded_history(self):
        e=Estimator('regime')
        for t in range(0,10000,5): e.add(t,t/5,800)
        self.assertLessEqual(len(e.points),123)

class SamplingTests(unittest.TestCase):
    def test_units(self):
        self.assertEqual(sampling.normalize('49.123','kWh',sampling.ENERGY_UNITS),49123)
        self.assertIsNone(sampling.normalize('12','W',sampling.APPARENT_UNITS))
        self.assertIsNone(sampling.normalize('unknown','VA',sampling.APPARENT_UNITS))
    def test_pair_only_new(self):
        s=Sampler();s.ingest(1,Reading(0,100,'Wh'),Reading(1,1000,'VA'))
        self.assertEqual(s.last_pair,.5)
        s.ingest(6,Reading(5,101,'Wh'),Reading(1,1000,'VA'))
        self.assertEqual(s.last_pair,.5)
        s.ingest(6,Reading(5,101,'Wh'),Reading(6,1000,'VA'))
        self.assertIsNotNone(s.last_result['fixed'])
    def test_stale(self):
        s=Sampler();s.ingest(1,Reading(1,100,'Wh'),Reading(1,1000,'VA'));s.ingest(6,Reading(6,101,'Wh'),Reading(6,1000,'VA'))
        s.ingest(40,Reading(6,101,'Wh'),Reading(6,1000,'VA'))
        self.assertEqual(s.status,'stale');self.assertEqual(s.last_result,{})
    def test_invalid_pair(self):
        s=Sampler();s.ingest(10,Reading(0,100,'Wh'),Reading(10,1000,'VA'));self.assertEqual(s.status,'waiting_sync');self.assertIsNone(s.last_pair)
    def test_missing_source(self):
        s=Sampler();s.ingest(1,None,Reading(1,1000,'VA'));self.assertEqual(s.status,'source_unavailable')
    def test_recovery_requires_new_data(self):
        s=Sampler();s.ingest(1,Reading(1,100,'Wh'),Reading(1,1000,'VA'));s.ingest(2,None,None)
        s.ingest(3,Reading(1,100,'Wh'),Reading(1,1000,'VA'));self.assertIsNone(s.last_pair)
        s.ingest(6,Reading(6,101,'Wh'),Reading(6,1000,'VA'));self.assertEqual(s.status,'waiting_evidence')

if __name__=='__main__': unittest.main()
