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
    @staticmethod
    def pair(s, t, e=100, va=1000):
        s.report(t,'energy',Reading(t,e,'Wh'))
        s.report(t,'apparent',Reading(t,va,'VA'))

    def test_units(self):
        self.assertEqual(sampling.normalize('49.123','kWh',sampling.ENERGY_UNITS),49123)
        self.assertIsNone(sampling.normalize('12','W',sampling.APPARENT_UNITS))
        self.assertIsNone(sampling.normalize('unknown','VA',sampling.APPARENT_UNITS))
    def test_pair_only_new(self):
        s=Sampler()
        s.report(0,'energy',Reading(0,100,'Wh'))
        s.report(1,'apparent',Reading(1,1000,'VA'))
        self.assertEqual(s.last_pair,.5)
        s.report(5,'energy',Reading(5,101,'Wh'))
        s.report(6,'apparent',Reading(1,1000,'VA'))
        self.assertEqual(s.last_pair,.5)
        s.report(6,'apparent',Reading(6,1000,'VA'))
        self.assertIsNotNone(s.last_result['fixed'])
    def test_stale(self):
        s=Sampler();self.pair(s,1);self.pair(s,6,101)
        s.expire(40)
        self.assertEqual(s.status,'stale');self.assertEqual(s.last_result,{})
    def test_invalid_pair(self):
        s=Sampler()
        s.report(0,'energy',Reading(0,100,'Wh'))
        s.report(10,'apparent',Reading(10,1000,'VA'))
        self.assertEqual(s.status,'waiting_sync')
        self.assertIsNone(s.last_pair)
    def test_missing_source(self):
        s=Sampler();s.report(1,'energy',None);self.assertEqual(s.status,'source_unavailable')
    def test_recovery_requires_new_data(self):
        s=Sampler();self.pair(s,1);s.report(2,'energy',None)
        s.report(3,'energy',Reading(1,100,'Wh'))
        s.report(3,'apparent',Reading(1,1000,'VA'))
        self.assertIsNone(s.last_pair)
        self.pair(s,6,101);self.assertEqual(s.status,'waiting_evidence')

    def test_async_interleaved_and_identical_values(self):
        s=Sampler()
        for t in (0,5,10,15):
            s.report(t,'energy',Reading(t,100,'Wh'))
            s.report(t+2.4,'apparent',Reading(t+2.4,75,'VA'))
        self.assertEqual(len(s.capture),4)
        self.assertEqual(s.last_result['fixed'].mean_w,0)
        self.assertEqual(s.last_result['fixed'].status,'warming_up')

    def test_each_report_is_consumed_at_most_once(self):
        s=Sampler()
        s.report(0,'energy',Reading(0,100,'Wh'))
        s.report(1,'apparent',Reading(1,900,'VA'))
        for t in (1.5,2,2.5):
            s.report(t,'apparent',Reading(t,900,'VA'))
        self.assertEqual(len(s.capture),1)
        s.report(2.6,'energy',Reading(2.6,100,'Wh'))
        self.assertEqual(len(s.capture),2)
        self.assertAlmostEqual(s.last_pair,2.55)

    def test_delayed_report_does_not_consume_newer_pending_report(self):
        s=Sampler()
        s.report(0,'energy',Reading(0,100,'Wh'))
        s.report(5,'apparent',Reading(5,900,'VA'))
        self.assertIsNone(s.last_pair)
        s.report(6,'energy',Reading(6,101,'Wh'))
        self.assertEqual(s.last_pair,5.5)
        s.report(7,'energy',Reading(4,98,'Wh'))
        self.assertEqual(len(s.capture),1)

    def test_expiry_counts_from_oldest_and_preserves_fresh_unmatched(self):
        s=Sampler()
        s.report(0,'energy',Reading(0,100,'Wh'))
        s.report(2,'apparent',Reading(2,900,'VA'))
        s.report(29,'energy',Reading(29,105,'Wh'))
        s.expire(30.1)
        self.assertEqual(s.status,'stale')
        s.report(31,'apparent',Reading(31,950,'VA'))
        self.assertEqual(s.last_pair,30)
        self.assertEqual(s.segment,1)
        self.assertIsNone(s.last_result['fixed'])

    def test_after_invalid_report_previous_unmatched_is_not_reused(self):
        s=Sampler()
        s.report(0,'energy',Reading(0,100,'Wh'))
        s.report(1,'apparent',Reading(1,'unavailable','VA'))
        s.report(1.5,'apparent',Reading(1.5,1000,'VA'))
        self.assertIsNone(s.last_pair)
        s.report(2,'energy',Reading(2,101,'Wh'))
        self.assertEqual(s.last_pair,1.75)

    def test_counter_reset_detected_before_next_pair(self):
        s=Sampler();self.pair(s,1,10000);self.pair(s,6,10001)
        s.report(8,'energy',Reading(8,3,'Wh'))
        self.assertEqual(s.status,'counter_reset')
        self.assertEqual(s.last_result,{})
        s.report(9,'apparent',Reading(9,1000,'VA'))
        self.assertIsNone(s.last_result['fixed'])
        self.assertEqual([row[-1] for row in s.capture],[0,0,1])

    def test_bad_timestamps_and_clock_recovery(self):
        for invalid in (float('nan'),float('inf'),13.,-23.):
            with self.subTest(invalid=invalid):
                s=Sampler();self.pair(s,1);self.pair(s,6,101)
                s.report(12,'energy',Reading(invalid,102,'Wh'))
                if invalid==-23.:
                    self.assertIsNotNone(s.last_pair)  # older than its watermark
                else:
                    self.assertEqual(s.status,'stale')
        s=Sampler();self.pair(s,100);self.pair(s,105,101)
        s.expire(10)
        self.assertEqual(s.status,'clock_changed')
        self.assertFalse(s.capture)
        self.pair(s,11,101)
        self.assertEqual(s.last_pair,11)

    def test_causality_prefix_and_zero_information(self):
        for mode in ('fixed','regime','adaptive','multiscale','derivative'):
            with self.subTest(mode=mode):
                a,b=Estimator(mode),Estimator(mode)
                prefix=[(0,100,75),(5,100,75),(10,100,75)]
                ra=[a.add(*p) for p in prefix]
                rb=[b.add(*p) for p in prefix]
                b.add(15,102,1000)
                self.assertEqual(ra,rb)
                self.assertEqual(ra[-1].watts,0)

if __name__=='__main__': unittest.main()
