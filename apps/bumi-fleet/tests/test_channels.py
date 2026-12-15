import sys
import time
import threading
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from server import Fleet
from links import Observer


class ChannelTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.f = Fleet(Path(self.tmp.name)/'test.sqlite3')
        self.f.shutdown.set()
        self.f.worker.join()
        self.user = dict(name='operator',role='operator',control_id='session-a')

    def tearDown(self):
        self.f.close()
        self.tmp.cleanup()

    def test_slow_normal_log_and_full_mailbox_do_not_block_stop(self):
        started, release = threading.Event(), threading.Event()
        original = self.f.events._write
        def slow(db, item):
            started.set()
            release.wait(3)
            original(db,item)
        with patch.object(self.f.events,'_write',side_effect=slow):
            self.f.log('system','slow')
            self.assertTrue(started.wait(1))
            try:
                for i in range(1030):
                    self.f.log('system',str(i))
                self.assertGreater(self.f.events.health()['dropped'],0)
                before=time.monotonic()
                self.f.control(dict(op='estop',targets=['bumi-01']),self.user)
                self.assertLess(time.monotonic()-before,1)
                self.assertTrue(self.f.robots['bumi-01']['estop'])
                self.assertEqual(self.f.logs_page({'kind':['audit']})['total'],1)
            finally:
                release.set()
        self.f.events.mailbox.join()
        self.assertEqual(self.f.logs_page({'q':['slow']})['total'],1)

    def test_log_search_does_not_wait_for_control_mutex(self):
        complete=threading.Event()
        def search():
            self.f.logs_page({})
            complete.set()
        with self.f.lock:
            thread=threading.Thread(target=search)
            thread.start()
            self.assertTrue(complete.wait(1))
        thread.join()

    def test_queued_work_is_removed_before_due_after_revocation(self):
        self.f.enqueue(dict(action='DANCE',targets=['bumi-02'],due=time.time()+100),self.user)
        self.f.session_valid=lambda _:False
        self.f._advance()
        self.assertFalse(self.f.queue)
        self.assertEqual(self.f.robots['bumi-02']['mode'],'待机')

    def test_link_transitions_recorded_once_and_stale_metrics_removed(self):
        r=self.f.robots['bumi-01']
        r['ip']='192.0.2.1'
        link=Observer(r['id'],r['code'],r['ip'])
        link.icmp={'icmp_loss':0,'icmp_ms':1,'icmp_at':time.time()-40}
        self.f.links.links[r['id']]=link
        self.f._advance()
        self.f._advance()
        self.f.events.mailbox.join()
        self.assertNotIn('icmp_ms',link.snapshot())
        self.assertEqual(self.f.logs_page({'q':['只读链路']})['total'],1)
