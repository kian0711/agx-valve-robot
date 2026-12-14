"""One-shot lifecycle for the optional task display. No ROS or control hooks."""
import asyncio
import logging
import math
import threading
from urllib.parse import urlsplit

from .gateway_login_v1 import GatewayLogin
from .task_display_v1 import serve_task_display

_LOG = logging.getLogger(__name__)


def _timeout(value):
    if (type(value) not in (int, float) or not 0 <= value <= threading.TIMEOUT_MAX
            or not math.isfinite(value)):
        raise ValueError("finite nonnegative timeout required")
    return value


class TaskDisplayHost:
    """Own the display thread only. The host owns the workflow and login.

    start() and request_close() don't wait for network operations. Use wait_ready
    and close on a lifecycle thread, or await aready / aclose on an event loop.
    A stopped or failed instance cannot be started again.
    """

    def __init__(self, dog_ops, login: GatewayLogin, *, port=0):
        if getattr(dog_ops, "task_feed", None) is None:
            raise ValueError("existing reporting DogOpsWeb required")
        if not isinstance(login, GatewayLogin):
            raise TypeError("GatewayLogin required")
        if type(port) is not int or not 0 <= port <= 65535:
            raise ValueError("invalid loopback port")
        self._owner = dog_ops
        self._login = login
        self._port = port
        self._lock = threading.Lock()
        self._ready = threading.Event()
        self._thread = None
        self._signal = None
        self._state = "new"
        self._bound = None
        self._failure = None

    def diagnostics(self):
        with self._lock:
            return dict(state=self._state, port=self._bound, failure=self._failure,
                        alive=self._thread is not None and self._thread.is_alive())

    def start(self):
        with self._lock:
            if self._state != "new":
                raise RuntimeError("display already started or closed")
            self._state = "starting"
            try:
                thread = threading.Thread(target=self._worker, name="studio-task-display",
                                          daemon=True)
                thread.start()
            except Exception:
                self._failure = "thread_start"
                self._state = "failed"
                self._ready.set()
                raise RuntimeError("cannot start display thread") from None
            self._thread = thread
        return self

    def wait_ready(self, timeout=3.0):
        """Return the bound port. Timeout requests shutdown, never a restart."""
        timeout = _timeout(timeout)
        with self._lock:
            if self._state == "new":
                raise RuntimeError("display not started")
        if not self._ready.wait(timeout):
            self.request_close()
            raise TimeoutError("display startup deadline")
        with self._lock:
            if self._state != "running":
                raise RuntimeError("display unavailable")
            return self._bound

    async def aready(self, timeout=3.0):
        try:
            return await asyncio.to_thread(self.wait_ready, timeout)
        except asyncio.CancelledError:
            self.request_close()
            raise

    def request_close(self):
        with self._lock:
            if self._state == "new":
                self._state = "closed"
            elif self._state in ("starting", "running"):
                self._state = "stopping"
            else:
                return
            self._bound = None
            self._ready.set()
            signal = self._signal
        if signal is not None:
            loop, stop = signal
            try:
                loop.call_soon_threadsafe(stop)
            except RuntimeError:
                pass  # The worker already closed its own loop.

    def close(self, timeout=5.0):
        """True only when the worker has exited. False leaves shutdown pending."""
        timeout = _timeout(timeout)
        self.request_close()
        with self._lock:
            thread = self._thread
        if thread is None:
            return True
        if thread is threading.current_thread():
            return False
        thread.join(timeout)
        return not thread.is_alive()

    async def aclose(self, timeout=5.0):
        # Don't queue a blocking join behind unrelated work in the caller's executor.
        loop = asyncio.get_running_loop()
        deadline = loop.time() + _timeout(timeout)
        self.request_close()
        while not self.close(0):
            left = deadline - loop.time()
            if left <= 0:
                return False
            await asyncio.sleep(min(.01, left))
        return True

    def _worker(self):
        failure = None
        try:
            # asyncio.run also drains GatewayLogin's executor and async generators.
            asyncio.run(self._serve())
        except asyncio.CancelledError:
            with self._lock:
                if self._state != "stopping":
                    failure = "unexpected_cancel"
        except OSError:
            failure = "listener_io"
        except Exception:
            failure = "display_error"
        finally:
            with self._lock:
                self._signal = None
                self._bound = None
                self._failure = failure
                self._state = "failed" if failure else "closed"
                self._ready.set()
            if failure:
                _LOG.warning("Optional task display unavailable (%s)", failure)

    async def _serve(self):
        done = asyncio.Event()
        worker = asyncio.current_task()
        entered = False

        def stop():
            if entered:
                done.set()
            else:
                worker.cancel()

        with self._lock:
            if self._state != "starting":
                return
            self._signal = (asyncio.get_running_loop(), stop)
        login = self._login
        async with serve_task_display(
            self._owner, authenticate=login.authenticate, origin_for=login.origin_for,
            wrap=login.wrap, port=self._port, scheme=urlsplit(login.origin).scheme,
        ) as display:
            entered = True
            with self._lock:
                if self._state != "starting":
                    return
                self._state = "running"
                self._bound = display.port
                self._ready.set()
            await done.wait()
