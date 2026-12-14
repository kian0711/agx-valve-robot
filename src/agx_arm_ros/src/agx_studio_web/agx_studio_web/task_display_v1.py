"""Explicit, task-only display assembly. The workflow owner lives in the host."""
import asyncio
from collections import Counter
from contextlib import asynccontextmanager
import logging
from threading import Lock

from .display_host_v1 import serve_display
from .display_transport_v1 import DisplayTransport
from .state_v1 import StateAdapter

_LOG = logging.getLogger(__name__)
_ACTIVE = set()
_LOCK = Lock()
_BATCH = 64


class _Subscription:
    """Observe gaps in the actual per-client event window without decoding JSON."""

    def __init__(self, inner, counters):
        self.inner = inner
        self.counts = counters
        self.seq = None

    def pull(self):
        packet = self.inner.pull()
        for row in packet["items"]:
            seq = int(row["header"]["seq"])
            if self.seq is not None and seq > self.seq + 1:
                self.counts["client_gaps"] += 1
                self.counts["client_missed"] += seq - self.seq - 1
            self.seq = seq
        return packet


class _TaskState(StateAdapter):
    def __init__(self, feed, counts):
        self.feed = feed
        self.counts = counts
        self.last = 0
        self.source_counts = {}
        super().__init__(task_status=self._status)

    def fault(self, category):
        self.counts[category] += 1
        # Limit repeated warnings. Never log a scope, exception, job or identity.
        n = self.counts[category]
        if n & (n - 1) == 0:
            _LOG.warning("Task display %s count=%d", category, n)

    def drain(self):
        # No await between transfer and publish. Only this display loop consumes
        # the feed. take() swaps a bounded deque and releases its lock immediately.
        try:
            diag = self.feed.diagnostics()
            self.source_counts = {key: diag[key] for key in ("seq", "pending", "dropped", "errors")}
            if not diag["pending"]:
                return
            batch = self.feed.take()
            size = min(len(batch), _BATCH)
            self.counts["local_dropped"] += len(batch) - size
            # Prefer the latest records if a future owner uses a larger deque.
            rows = [batch.pop() for _ in range(size)]
            self.source_counts["pending"] = 0
        except Exception:
            self.fault("feed_errors")
            return
        for event in reversed(rows):
            try:
                topic, header, data = event
                seq = header["seq"]
                if (topic != "task/state" or header["source"] != "dog_ops"
                        or seq <= self.last or not self.publish(topic, header, data)):
                    raise ValueError("invalid task event")
                if seq > self.last + 1:
                    self.counts["source_gaps"] += 1
                    self.counts["source_missed"] += seq - self.last - 1
                self.last = seq
                self.counts["published"] += 1
            except Exception:
                self.fault("publish_errors")

    def _status(self, task_id):
        self.counts["lookups"] += 1
        try:
            result = self.feed.status(task_id)
            # A commit may race the last timer tick. The browser checks the
            # global cursor in items before applying the per-ID repair.
            if result["header"]["seq"] > self.last:
                self.drain()
            # A freshly reattached listener may have no history at all.
            # status() is authoritative; never synthesize events from it.
            return result
        except LookupError:
            self.counts["misses"] += 1
            raise
        except Exception:
            self.fault("lookup_errors")
            raise LookupError("task unavailable") from None

    def subscribe(self, path, request):
        # DisplayTransport validates login and scope before reaching this point.
        self.drain()
        return _Subscription(super().subscribe(path, request), self.counts)

    def http(self, method, target):
        self.drain()
        return super().http(method, target)


class _TaskDisplay:
    """Per-listener counters, read on the owning event loop."""

    def __init__(self, feed, authenticate, origin_for, interval, timeout, wrap):
        self.counts = Counter()
        self.state = _TaskState(feed, self.counts)
        self.port = None
        self.running = False

        def verify(scope):
            try:
                return authenticate(scope)
            except Exception:
                self.state.fault("verifier_errors")
                return None

        transport = DisplayTransport(self.state, authenticate=verify, origin_for=origin_for,
                                     interval=interval, timeout=timeout)
        self.app = transport if wrap is None else wrap(transport)
        if not callable(self.app):
            raise TypeError("expected ASGI application")

    def diagnostics(self):
        return dict(running=self.running, port=self.port, last_seq=self.state.last,
                    source=dict(self.state.source_counts), counts=dict(self.counts))

    async def __call__(self, scope, receive, send):
        subscribed = False

        async def observe(message):
            nonlocal subscribed
            kind = message["type"]
            if kind == "websocket.send":
                subscribed = True
                return await send(message)
            if kind == "websocket.close" and message.get("code") == 1013:
                self.state.fault("slow_clients" if subscribed else "subscribe_timeouts")
            if message.get("status") in (401, 403) or message.get("code") in (4401, 4403):
                self.counts["denied"] += 1
            await send(message)

        try:
            await self.app(scope, receive, observe)
        except Exception:
            self.state.fault("transport_errors")
            raise


@asynccontextmanager
async def serve_task_display(dog_ops, *, authenticate, origin_for, wrap=None, port=0, scheme="http",
                             interval=.05, timeout=2.0):
    """Bind exactly one existing DogOpsWeb.task_feed to one loopback display loop."""
    feed = getattr(dog_ops, "task_feed", None)
    if feed is None or not callable(authenticate) or not callable(origin_for):
        raise ValueError("existing task feed and read-only verification required")
    display = _TaskDisplay(feed, authenticate, origin_for, interval, timeout, wrap)
    with _LOCK:
        if id(feed) in _ACTIVE:
            raise RuntimeError("task feed already attached")
        _ACTIVE.add(id(feed))

    loop = asyncio.get_running_loop()
    timer = None

    def tick():
        nonlocal timer
        display.state.drain()
        timer = loop.call_later(interval, tick)

    try:
        async with serve_display(display, port=port, scheme=scheme) as server:
            display.port = server.sockets[0].getsockname()[1]
            tick()
            display.running = True
            _LOG.info("Task display started on loopback port %d", display.port)
            yield display
    except Exception:
        display.state.fault("context_errors")
        raise
    finally:
        if timer is not None:
            timer.cancel()
        display.running = False
        with _LOCK:
            _ACTIVE.remove(id(feed))
        _LOG.info("Task display closed counts=%s", dict(display.counts))
