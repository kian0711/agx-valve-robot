import tempfile
import time
import unittest
from pathlib import Path
from server import Fleet, FleetError

USER = dict(name='demo',role='operator',control_id='test')
A,B,C = 'bumi-01','bumi-02','bumi-03'


class ControlTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.path=Path(self.temp.name)/'db.sqlite3'
        self.open()

    def open(self):
        self.f=Fleet(self.path)
        self.f.shutdown.set()
        self.f.worker.join()
        self.r=self.f.robots

    def tearDown(self):
        self.f.close()
        self.temp.cleanup()

    def send(self, op, *ids):
        return self.f.control(dict(op=op, targets=list(ids),confirmed=True),USER)['results']

    def queue(self, *ids):
        return self.f.enqueue(dict(targets=list(ids),action='CHEER',duration=10,due=time.time()),USER)

    def program(self):
        p=self.f.save_program(dict(name='演示',steps=[dict(targets=[A,B],action='DANCE',duration=10)]))
        self.f.start(p,'manual-test')
        self.f._advance()

    def test_pause_resume_locks_whole_program(self):
        self.program()
        self.send('pause',A)
        self.assertEqual(self.r[B]['mode'],'已暂停')
        self.f.run['deadline']=0
        self.f._advance()
        self.assertEqual(self.f.run['status'],'paused')
        self.assertGreater(self.f.snapshot()['run']['remaining_seconds'],9)
        self.send('resume',A)
        self.assertEqual(self.r[B]['mode'],'舞蹈 1')
        self.assertGreater(self.f.run['deadline'],time.monotonic()+9)
        self.send('stop',B)
        self.assertEqual(self.f.run['status'],'cancelled')

    def test_latch_survives_restart_no_replay(self):
        self.program()
        self.send('start',C)
        self.send('estop',B)
        self.assertEqual(self.r[A]['mode'],'待机')
        self.assertEqual(self.r[C]['mode'],'已启动')
        self.f.close()
        self.open()
        self.assertFalse(self.send('start',B)[0]['ok'])
        self.assertFalse(self.f.command(dict(targets=[B],action='DANCE'))['results'][0]['ok'])
        self.send('reset',B)
        self.assertEqual(self.r[B]['mode'],'待机')
        self.assertTrue(self.send('start',B)[0]['ok'])

    def test_queue_expiry_identity_and_session(self):
        self.queue(A)
        self.f.queue[0]['due']-=11
        self.f._advance()
        self.queue(A)
        self.r[A]['code']='changed'
        self.f._advance()
        self.queue(A)
        self.f.session_valid=lambda _:False
        self.f._advance()
        self.assertFalse(self.f.queue)
        self.assertEqual(self.r[A]['mode'],'待机')
        self.assertEqual(self.f.logs_page({'kind':['error']})['total'],3)

    def test_queued_stop_and_space(self):
        self.queue(A,B)
        self.queue(C)
        self.send('estop',A)
        self.f._advance()
        self.assertEqual(self.r[B]['mode'],'待机')
        self.assertEqual(self.r[C]['mode'],'欢呼')
        self.f.configure(dict(id=B,space_ok=False))
        with self.assertRaises(FleetError):
            self.queue(B)
        self.assertFalse(self.send('start',B)[0]['ok'])

    def test_group_pause_and_audit(self):
        self.send('start',A,B)
        self.send('pause',A,B)
        self.assertEqual(self.r[B]['mode'],'已暂停')
        self.send('resume',A,B)
        self.assertEqual(self.r[A]['mode'],'已启动')
        self.send('estop',*self.r)
        self.assertTrue(all(r['estop'] for r in self.r.values()))
        self.assertEqual(self.f.logs_page({'kind':['audit'],'q':['demo · 模拟急停']})['total'],5)

    def scheduled(self):
        p=self.f.save_program(dict(name='轮播',steps=[
            dict(targets=[A],action='DANCE1',duration=2),
            dict(targets=[B],action='CHEER',duration=3)]))
        self.f.enqueue(dict(program_id=p['id'],revision=1,confirmed=True,due=time.time()+60),USER)
        return p

    def test_timed_program_has_correct_actor_and_two_steps(self):
        self.scheduled()
        self.f._advance()
        self.assertIsNone(self.f.run)
        self.f.queue[0]['due']=time.time()
        self.f._advance()
        self.assertEqual(self.f.run['actor'],'demo')
        self.assertEqual(self.r[A]['mode'],'舞蹈 2')
        self.f.run['deadline']=0
        self.f._advance()
        self.assertEqual(self.r[B]['mode'],'欢呼')
        self.assertEqual(self.f.logs_page({'q':['demo · 启动编排 轮播']})['total'],1)

    def test_edited_schedule_never_executes_new_version(self):
        p=self.scheduled()
        self.f.save_program({**p,'name':'变更'})
        self.f.queue[0]['due']=time.time()
        self.f._advance()
        self.assertIsNone(self.f.run)
        self.assertFalse(self.f.queue)
        self.assertTrue(self.f.logs_page({'kind':['error'],'q':['已修改']})['items'])

    def test_linked_estop_cancels_remaining_participants_queue_only(self):
        self.program()
        self.queue(B)
        self.queue(C)
        self.send('estop',A)
        self.f._advance()
        self.assertFalse(self.r[B]['estop'])
        self.assertEqual(self.r[B]['mode'],'待机')
        self.assertEqual(self.r[C]['mode'],'欢呼')

    def test_fault_recovery_does_not_restore_queued_program(self):
        self.scheduled()
        self.f.configure(dict(id=B,space_ok=False))
        self.f.configure(dict(id=B,space_ok=True))
        self.assertFalse(self.f.queue)
        self.assertIsNone(self.f.run)

    def test_cancelling_paused_program_removes_dependent_jobs(self):
        self.program()
        self.send('pause',A)
        self.queue(B)
        self.f.cancel(actor='supervisor')
        self.f._advance()
        self.assertFalse(self.f.queue)
        self.assertEqual(self.r[B]['mode'],'待机')
        self.assertEqual(self.f.logs_page({'q':['supervisor · 取消编排 演示']})['total'],1)
