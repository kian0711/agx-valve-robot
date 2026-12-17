"""A single demand-driven PointCloud2 subscription per gateway."""
import asyncio
import logging
import time

LOG = logging.getLogger("live-cloud")


class LiveCloud:
    def __init__(self, stream, *, fresh=1.5, idle=8):
        self.stream, self.fresh, self.idle = stream, fresh, idle
        self.frame = self.stamp = self.worker = None
        self.at = self.demand = 0
        self.changed = asyncio.Event()

    async def get(self, timeout=6):
        self.demand = time.monotonic()
        if self.worker is None or self.worker.done():
            self.worker = asyncio.create_task(self._run())
        deadline = self.demand + timeout
        while True:
            now = time.monotonic()
            if self.frame is not None and now - self.at < self.fresh:
                return self.frame, self.at
            self.changed.clear()
            await asyncio.wait_for(self.changed.wait(), deadline - now)

    async def _run(self):
        while time.monotonic() - self.demand < self.idle:
            source = self.stream()
            try:
                while True:
                    remaining = self.demand + self.idle - time.monotonic()
                    if remaining <= 0:
                        return
                    msg = await asyncio.wait_for(source.__anext__(), remaining)
                    stamp = msg["header"]["stamp"]
                    key = (int(stamp["sec"] if "sec" in stamp else stamp["secs"]),
                           int(stamp.get("nanosec", stamp.get("nsecs", 0))))
                    if key <= (0, 0) or (self.stamp is not None and key <= self.stamp):
                        continue
                    self.stamp, self.frame, self.at = key, msg, time.monotonic()
                    self.changed.set()
            except asyncio.TimeoutError:
                if time.monotonic() - self.demand >= self.idle:
                    return
            except Exception as exc:
                LOG.warning("Point cloud subscription interrupted (%s)", type(exc).__name__)
            finally:
                await source.aclose()
                self.frame = None
            await asyncio.sleep(.5)

    async def close(self):
        if self.worker:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
