"""Offline safety freshness/concurrency checks; no robot communication."""
import importlib.util
from pathlib import Path
import threading
import time
import unittest

path=Path(__file__).resolve().parents[1]/'src/agx_arm_ros/src/agx_task_workflow/agx_task_workflow/return_safety.py'
spec=importlib.util.spec_from_file_location('return_safety_tested',path)
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
Watch=module.ReturnSafetyWatch

class SafetyWatchTests(unittest.TestCase):
    def test_alignment_wait_does_not_expire_healthy_reader(self):
        enough=threading.Event();count=[0]
        def read():
            count[0]+=1
            if count[0]>=20:enough.set()
            return {'connected':True,'estop':{'active':False}}
        watch=Watch(read,(time.monotonic(),{}),max_age=.05,period=.005)
        self.addCleanup(watch.close);watch.start()
        # Simulates a blocked arm/planning worker, while the reader keeps running.
        self.assertTrue(enough.wait(2))
        self.assertTrue(watch.snapshot()['connected'])

    def test_stalled_reader_does_not_refresh_old_sample(self):
        entered=threading.Event();release=threading.Event()
        def read():entered.set();release.wait(2);return {'connected':True}
        clock=[0.]
        watch=Watch(read,(0.,{'connected':True}),clock=lambda:clock[0])
        self.addCleanup(release.set);self.addCleanup(watch.close);watch.start()
        self.assertTrue(entered.wait(1));clock[0]=.801
        with self.assertRaisesRegex(ValueError,'过期'):watch.snapshot()

    def test_slow_success_counts_time_spent_in_http(self):
        clock=[0.]
        def read():clock[0]=1.;return {'connected':True}
        watch=Watch(read,(0.,{}),clock=lambda:clock[0])
        watch._refresh()
        with self.assertRaisesRegex(ValueError,'过期'):watch.snapshot()

    def test_failure_invalidates_previously_valid_sample(self):
        def read():raise TimeoutError('unavailable')
        watch=Watch(read,(0.,{'connected':True}),clock=lambda:0.)
        watch._refresh()
        with self.assertRaisesRegex(ValueError,'读取失败'):watch.snapshot()

    def test_changed_estop_is_visible_without_arm_worker_poll(self):
        watch=Watch(lambda:{'connected':True,'estop':{'active':True}},
                    (0.,{'connected':True,'estop':{'active':False}}),clock=lambda:0.)
        watch._refresh()
        self.assertTrue(watch.snapshot()['estop']['active'])

    def test_closed_watch_rejects_late_completion(self):
        entered=threading.Event();release=threading.Event()
        def read():entered.set();release.wait(2);return {'connected':True}
        watch=Watch(read,(time.monotonic(),{}));watch.start()
        self.addCleanup(release.set);self.addCleanup(watch.close)
        self.assertTrue(entered.wait(1));watch.close();release.set();watch._thread.join(1)
        self.assertFalse(watch._thread.is_alive())
        with self.assertRaisesRegex(ValueError,'结束'):watch.snapshot()

    def test_snapshot_cannot_mutate_monitor(self):
        watch=Watch(lambda:{},(0.,{'estop':{'active':True}}),clock=lambda:0.)
        watch.snapshot()['estop']['active']=False
        self.assertTrue(watch.snapshot()['estop']['active'])

    def test_invalid_response_fails_closed(self):
        watch=Watch(lambda:None,(0.,{}),clock=lambda:0.)
        watch._refresh()
        with self.assertRaisesRegex(ValueError,'读取失败'):watch.snapshot()

if __name__=='__main__':unittest.main()
