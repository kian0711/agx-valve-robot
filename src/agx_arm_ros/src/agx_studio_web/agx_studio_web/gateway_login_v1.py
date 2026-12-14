"""Non-renewing HRS login checks for the optional loopback display.

Use verify_login for Studio assets and wrap(DisplayTransport(...)) for ASGI.
Pass authenticate and origin_for to the same transport. Only enable with the
HRS gateway as the sole login authority. Never trust incoming proxy claims.
"""
import asyncio
from contextlib import suppress
import http.client
import math
import re
import threading
import time
import uuid
from urllib.parse import urlsplit

from .display_transport_v1 import Grant, MODULES, _origin_matches


def _cookie(values):
    if len(values) != 1 or len(values[0]) > 4096:
        return None
    raw = values[0]
    if not raw.isascii() or not raw.isprintable():
        return None
    parts = [part.strip().partition("=") for part in raw.split(";")]
    matches = [value for key, _, value in parts if key.strip() == "HRSRobotSession"]
    if len(matches) != 1 or not re.fullmatch(r"[A-Za-z0-9_-]{43}", matches[0]):
        return None
    return "HRSRobotSession=" + matches[0]


class GatewayLogin:
    """One fixed public origin. Fail closed on missing, stale or ambiguous proof."""

    def __init__(self, security, origin, modules):
        url = urlsplit(origin)
        if (security.require_login is not False or origin not in security.public_origins
                or url.scheme not in ("http", "https") or not url.hostname
                or url.username is not None or "*" in origin
                or origin != f"{url.scheme}://{url.netloc}"):
            raise ValueError("explicit HRS-only display origin required")
        self.modules = frozenset(modules)
        if not self.modules or not self.modules.issubset(MODULES):
            raise ValueError("invalid display modules")
        self.origin = origin
        self._security = security
        self._slots = threading.BoundedSemaphore(8)
        self._key = "agx.hrs.display_grant"

    def origin_for(self, scope):
        return self.origin

    def _connection(self):
        return http.client.HTTPConnection("127.0.0.1", 8098, timeout=0.2)

    def _check(self, cookie):
        if self._security.require_login is not False or self.origin not in self._security.public_origins:
            return None
        conn = None
        try:
            conn = self._connection()
            started = time.monotonic()
            conn.request("GET", "/check", headers={"Cookie": cookie, "Connection": "close"})
            with conn.getresponse() as response:
                values = response.headers.get_all("X-HRS-Expires-Monotonic", [])
                if response.status != 204 or len(values) != 1:
                    return None
                deadline = float(values[0])
                now = time.monotonic()
                if (math.isfinite(deadline) and now < deadline <= now + 43200
                        and now - started < 0.25):
                    return min(deadline, started + 1.0)
        except (OSError, http.client.HTTPException, ValueError, OverflowError):
            pass
        finally:
            if conn is not None:
                conn.close()
        return None

    def verify_login(self, headers):
        """Static asset handler, already gated by StudioDisplay._allowed."""
        cookie = _cookie(headers.get_all("Cookie", []))
        if not cookie or not self._slots.acquire(False):
            return False
        try:
            return self._check(cookie) is not None
        finally:
            self._slots.release()

    async def _lookup(self, cookie):
        # Bound submissions before touching the executor, even on cancellation.
        if not self._slots.acquire(False):
            return None
        try:
            job = asyncio.get_running_loop().run_in_executor(None, self._check, cookie)
        except Exception:
            self._slots.release()
            return None
        job.add_done_callback(lambda _: self._slots.release())
        try:
            return await asyncio.wait_for(asyncio.shield(job), 0.25)
        except asyncio.TimeoutError:
            return None

    def authenticate(self, scope):
        grant = scope.get(self._key)
        if grant and time.monotonic() < grant.expires_at:
            return grant
        return None

    async def _refresh(self, scope, cookie):
        while True:
            await asyncio.sleep(0.5)
            previous = self.authenticate(scope)
            if not previous:
                return
            deadline = await self._lookup(cookie)
            if not deadline or not self.authenticate(scope):
                scope.pop(self._key, None)
                return
            scope[self._key] = Grant(previous.session, self.modules, deadline)

    def wrap(self, app):
        async def checked(scope, receive, send):
            request = dict(scope)
            request.pop(self._key, None)
            refresh = None
            try:
                allowed = _origin_matches(request, self.origin)
                cookie = _cookie([v.decode("ascii") for k, v in request["headers"]
                                  if k.lower() == b"cookie"]) if allowed else None
            except (ValueError, KeyError, TypeError):
                cookie = None
            deadline = await self._lookup(cookie) if cookie else None
            if deadline:
                request[self._key] = Grant(uuid.uuid4().hex, self.modules, deadline)
                if request["type"] == "websocket":
                    refresh = asyncio.create_task(self._refresh(request, cookie))
            try:
                await app(request, receive, send)
            finally:
                request.pop(self._key, None)
                if refresh:
                    refresh.cancel()
                    with suppress(asyncio.CancelledError):
                        await refresh
        return checked
