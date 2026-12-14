"""Exercise the existing auto-job loop with in-memory jobs and no robot host."""
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from agx_task_workflow.dog_ops_web import DogOpsWeb


class WorkerSelectionTest(unittest.TestCase):
    def make_web(self, jobs):
        web = DogOpsWeb.__new__(DogOpsWeb)
        web.ops = SimpleNamespace(jobs=jobs, _lock=threading.RLock(), advance_queue=Mock())
        web._worker_stop = threading.Event()
        web._worker_stop.wait = Mock(side_effect=[False, True])
        web._advance_auto_job = Mock()
        return web

    def test_concurrent_create_cannot_interrupt_selection(self):
        entered, tried = threading.Event(), threading.Event()
        acquired = []

        class PausedJob(dict):
            def get(self, key, default=None):
                if key == "phase":
                    entered.set()
                    if not tried.wait(2):
                        raise AssertionError("writer did not reach the lock")
                return super().get(key, default)

        web = self.make_web({"first": PausedJob(phase="ready")})

        def insert():
            if not entered.wait(2):
                return
            lock = web.ops._lock
            acquired.append(lock.acquire(blocking=False))
            if acquired[-1]:
                try:
                    web.ops.jobs["extra"] = dict(phase="ready")
                finally:
                    lock.release()
            tried.set()
            if not acquired[-1]:
                with lock:
                    web.ops.jobs["extra"] = dict(phase="ready")

        writer = threading.Thread(target=insert)
        writer.start()
        try:
            web._run_auto_jobs()
        finally:
            writer.join(3)
        self.assertFalse(writer.is_alive())
        self.assertEqual(acquired, [False])
        self.assertIn("extra", web.ops.jobs)
        web._advance_auto_job.assert_not_called()
        web.ops.advance_queue.assert_called_once_with()

    def test_stop_during_selection_skips_the_tick(self):
        web = self.make_web({})
        web.active_job = Mock(side_effect=web._worker_stop.set)
        web._run_auto_jobs()
        web.ops.advance_queue.assert_not_called()
        web._advance_auto_job.assert_not_called()

    def test_selection_lock_released_before_advancing(self):
        job = dict(id="fixture", phase="confirm_arm", auto_mode=True)
        web = self.make_web({"fixture": job})
        web.ops._lock = threading.Lock()
        checks = []
        web._advance_auto_job.side_effect = lambda job: checks.append(web.ops._lock.locked())
        web.ops.advance_queue.side_effect = lambda: checks.append(web.ops._lock.locked())
        web._run_auto_jobs()
        self.assertEqual(checks, [False, False])
        web._advance_auto_job.assert_called_once_with(job)
        web.ops.advance_queue.assert_called_once_with()

    def test_shutdown_during_job_skips_queue_advance(self):
        job = dict(id="fixture", phase="confirm_arm", auto_mode=True)
        web = self.make_web({"fixture": job})
        web._advance_auto_job.side_effect = lambda job: web.request_worker_stop()
        web._run_auto_jobs()
        web._advance_auto_job.assert_called_once_with(job)
        web.ops.advance_queue.assert_not_called()

    def test_manual_job_stays_manual(self):
        web = self.make_web({"fixture": dict(phase="confirm_arrival", auto_mode=False)})
        web._run_auto_jobs()
        web._advance_auto_job.assert_not_called()
        web.ops.advance_queue.assert_called_once_with()


if __name__ == "__main__":
    unittest.main()
