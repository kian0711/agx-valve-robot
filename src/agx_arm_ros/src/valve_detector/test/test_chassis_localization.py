import unittest
from unittest.mock import patch
from valve_detector.chassis_localization import LocalizationFeed


def transform(values=None, stamp=1000):
    p,q=values or ({'x':1,'y':2,'z':0},{'x':0,'y':0,'z':0,'w':1})
    return {'transforms':[{'header':{'frame_id':'map','stamp':{'sec':stamp}},'child_frame_id':'imu',
                           'transform':{'translation':p,'rotation':q}}]}


class LocalizationTests(unittest.TestCase):
    def setUp(self):
        self.feed=LocalizationFeed('ws://unused')
        self.clock=patch('valve_detector.chassis_localization.time.time',return_value=1000)
        self.clock.start()
        self.addCleanup(self.clock.stop)

    def snapshot(self, now=12.1):
        with patch('valve_detector.chassis_localization.time.monotonic',return_value=now):
            return self.feed.snapshot()

    def test_requires_continuous_finite_feedback(self):
        self.feed.ingest(transform(),now=10)
        self.assertFalse(self.snapshot(10)['valid'])
        self.feed.ingest(transform(),now=12.1)
        self.assertTrue(self.snapshot()['valid'])

    def test_null_and_nan_invalidate_previous_pose(self):
        for bad in (None,float('nan')):
            self.feed.ingest(transform(),now=10)
            self.feed.ingest(transform(),now=12.1)
            self.feed.ingest(transform(({'x':bad,'y':2,'z':0},{'x':0,'y':0,'z':0,'w':1})),now=12.2)
            self.assertFalse(self.snapshot(12.2)['valid'])
            self.assertIn('SLAM 位姿无效',self.snapshot(12.2)['reason'])

    def test_quaternion_and_source_time_must_be_valid(self):
        self.feed.ingest(transform(({'x':1,'y':2,'z':0},{'x':0,'y':0,'z':0,'w':0})),now=10)
        self.assertFalse(self.snapshot(10)['valid'])
        self.feed.ingest(transform(stamp=900),now=12)
        self.assertFalse(self.snapshot(12)['valid'])

    def test_no_messages_means_stale(self):
        self.feed.ingest(transform(),now=10)
        self.feed.ingest(transform(),now=12.1)
        self.assertFalse(self.snapshot(16)['valid'])

    def test_start_reset_rejects_old_process_tf(self):
        with patch('valve_detector.chassis_localization.time.monotonic',return_value=10):
            self.feed.reset()
        self.feed.ingest(transform(),now=12)
        self.feed.ingest(transform(),now=15)
        self.assertFalse(self.snapshot(15)['valid'])
        self.feed.ingest(transform(),now=16)
        self.feed.ingest(transform(),now=18.1)
        self.assertTrue(self.snapshot(18.1)['valid'])
