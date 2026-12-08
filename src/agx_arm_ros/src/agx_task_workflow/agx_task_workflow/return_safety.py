"""Read-only safety refresh independent of planning/controller waits."""
import copy
import threading
import time


class ReturnSafetyWatch:
    def __init__(self, reader, initial, *, max_age=.8, period=.1, clock=time.monotonic):
        self.reader = reader
        self.max_age, self.period, self.clock = max_age, period, clock
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._sample = (initial[0], copy.deepcopy(initial[1]), None)
        self._thread = None

    def start(self):
        if self._thread is not None or self._stop.is_set():
            raise RuntimeError('Safety watcher already started or closed')
        self._thread = threading.Thread(target=self._run, daemon=True,
                                        name='arm-return-safety')
        self._thread.start()

    def _refresh(self):
        # Age includes the HTTP request, so a slow reply cannot become fresh.
        started = self.clock()
        try:
            state = self.reader()
            if not isinstance(state, dict):
                raise ValueError('Invalid safety state')
            sample = (started, copy.deepcopy(state), None)
        except Exception:
            sample = (started, None, '底盘安全接口读取失败，对齐已取消')
        with self._lock:
            if not self._stop.is_set():
                self._sample = sample

    def _run(self):
        while not self._stop.is_set():
            self._refresh()
            if self._stop.wait(self.period):
                return

    def snapshot(self):
        with self._lock:
            if self._stop.is_set():
                raise ValueError('回位安全监视已结束')
            started, state, error = self._sample
            age = self.clock()-started
            if error:
                raise ValueError(error)
            if not 0 <= age <= self.max_age:
                raise ValueError('底盘安全反馈过期，对齐已取消')
            return copy.deepcopy(state)

    def close(self):
        self._stop.set()
        # An HTTP request may still be completing. It cannot publish after close.
        # Do not block the recovery worker or a ROS callback on that request.
