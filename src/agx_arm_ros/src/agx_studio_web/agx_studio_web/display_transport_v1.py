"""Web v1 read-only ASGI adapter. Importing this module opens no listeners.

The host supplies synchronous, local, read-only policy lookups. Never renew a
session in these callbacks. StateAdapter and this transport share one loop.
"""
import asyncio
from dataclasses import dataclass
import json
import math
import time
from urllib.parse import parse_qs, urlsplit

from .state_v1 import CONFIG, IDENT, MODULES, SOCKET, STATE, StateAdapter

NO_STORE = (b"cache-control", b"no-store")
MAX_REQUEST = 4096
MAX_PACKET = 256 * 1024


@dataclass(frozen=True)
class Grant:
    """Host authorization for whole display modules on this robot, monotonic seconds."""
    session: str
    modules: frozenset[str]
    expires_at: float


class _Reject(Exception):
    def __init__(self, status):
        self.status = status


def _origin_matches(scope, expected):
    """Expected origin comes from host configuration, never from the request."""
    url = urlsplit(expected)
    if (url.scheme not in ("http", "https") or not url.hostname or url.username is not None
            or expected != f"{url.scheme}://{url.netloc}"):
        return False
    scheme = scope.get("scheme", "")
    if scope["type"] == "websocket":
        scheme = {"ws": "http", "wss": "https"}.get(scheme)
    if scheme != url.scheme:
        return False
    headers = {}
    for name, value in scope["headers"]:
        key = name.lower()
        if key in (b"host", b"origin", b"sec-fetch-site"):
            if key in headers:
                return False
            headers[key] = value.decode("ascii")
    if headers.get(b"host", "").lower() != url.netloc.lower():
        return False
    site = headers.get(b"sec-fetch-site")
    if site is not None and site != "same-origin":
        return False
    # Browsers may omit Origin on a same-origin GET. No exception for WS.
    if b"origin" not in headers:
        return scope["type"] == "http" and site == "same-origin"
    return headers[b"origin"] == expected


def _selection(names, grant):
    if (not isinstance(names, list) or not names or len(names) > len(MODULES)
            or any(m not in MODULES for m in names) or len(set(names)) != len(names)):
        raise _Reject(400)
    if not grant.modules.issuperset(names):
        raise _Reject(403)
    return names


def _unique(pairs):
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("duplicate key")
    return obj


def _subscription(message, grant):
    raw = message.get("text")
    if message["type"] != "websocket.receive" or not isinstance(raw, str):
        raise _Reject(400)
    if len(raw) > MAX_REQUEST or len(raw.encode()) > MAX_REQUEST:
        raise _Reject(413)
    try:
        request = json.loads(raw, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise _Reject(400) from None
    if (not isinstance(request, dict) or set(request) != {"type", "modules"}
            or request["type"] != "subscribe"):
        raise _Reject(400)
    _selection(request["modules"], grant)
    return request


def _encode(body):
    data = json.dumps(body, allow_nan=False, separators=(",", ":")).encode()
    if len(data) > MAX_PACKET:
        raise _Reject(413)
    return data


class DisplayTransport:
    """Inject into an ASGI host only after its authentication and audit wiring."""

    def __init__(self, state: StateAdapter, *, authenticate=None, origin_for=None,
                 clock=time.monotonic, interval=0.05, timeout=2.0):
        if not all(math.isfinite(x) and x > 0 for x in (interval, timeout)):
            raise ValueError("positive, finite transport budgets required")
        self.state = state
        self.authenticate = authenticate
        self.origin_for = origin_for
        self.clock = clock
        self.interval = interval
        self.timeout = timeout

    def _authorize(self, scope, previous=None, modules=()):
        try:
            trusted = self.origin_for and _origin_matches(scope, self.origin_for(scope))
        except Exception:
            trusted = False
        if not trusted:
            raise _Reject(403)
        try:
            grant = self.authenticate and self.authenticate(scope)
            valid = (isinstance(grant, Grant) and isinstance(grant.session, str)
                     and bool(grant.session) and isinstance(grant.modules, frozenset)
                     and grant.modules.issubset(MODULES) and math.isfinite(grant.expires_at)
                     and self.clock() < grant.expires_at
                     and (previous is None or previous.session == grant.session))
        except Exception:
            valid = False
        if not valid:
            raise _Reject(401)
        if not grant.modules or not grant.modules.issuperset(modules):
            raise _Reject(403)
        return grant

    def _get(self, scope):
        grant = self._authorize(scope)
        if scope.get("method") != "GET":
            raise _Reject(405)
        path = scope["path"]
        raw = scope.get("query_string", b"")
        if len(raw) > MAX_REQUEST:
            raise _Reject(413)
        if path == CONFIG and not raw:
            status, body = self.state.http("GET", CONFIG)
            body["modules"] = sorted(grant.modules)
            return status, body
        if path != STATE:
            raise _Reject(404)
        try:
            q = parse_qs(raw.decode("ascii"), keep_blank_values=True,
                         strict_parsing=True, max_num_fields=2) if raw else {}
        except ValueError:
            raise _Reject(400) from None
        if set(q) - {"modules", "task_id"} or any(len(v) != 1 for v in q.values()):
            raise _Reject(400)
        names = _selection(q["modules"][0].split(",") if "modules" in q
                           else sorted(grant.modules), grant)
        target = STATE + "?modules=" + ",".join(names)
        if "task_id" in q:
            task = q["task_id"][0]
            if names != ["task"] or not IDENT.fullmatch(task):
                raise _Reject(400)
            target += "&task_id=" + task
        result = self.state.http("GET", target)
        self._authorize(scope, grant, names)
        return result

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            try:
                status, body = self._get(scope)
                data = _encode(body)
            except _Reject as error:
                status, data = error.status, b'{"ok":false}'
            headers = [NO_STORE, (b"content-type", b"application/json"),
                       (b"content-length", str(len(data)).encode())]
            if status == 405:
                headers.append((b"allow", b"GET"))
            await send(dict(type="http.response.start", status=status, headers=headers))
            await send(dict(type="http.response.body", body=data))
        elif scope["type"] == "websocket":
            try:
                await self._websocket(scope, receive, send)
                return
            except _Reject as error:
                code = {401: 4401, 403: 4403, 413: 1009}.get(error.status, 1008)
            except asyncio.TimeoutError:
                code = 1013
            except OSError:
                return  # Peer already gone.
            try:
                await asyncio.wait_for(send(dict(type="websocket.close", code=code)), self.timeout)
            except (asyncio.TimeoutError, OSError):
                pass
        else:
            raise ValueError("HTTP or websocket scope required")

    async def _websocket(self, scope, receive, send):
        if (await receive())["type"] != "websocket.connect":
            return
        if scope["path"] != SOCKET or scope.get("query_string"):
            raise _Reject(404)
        grant = self._authorize(scope)
        await asyncio.wait_for(send(dict(type="websocket.accept")), self.timeout)
        message = await asyncio.wait_for(receive(), self.timeout)
        if message["type"] == "websocket.disconnect":
            return
        grant = self._authorize(scope, grant)
        request = _subscription(message, grant)
        subscription = self.state.subscribe(SOCKET, request)
        peer = asyncio.create_task(receive())
        pending = None
        deadline = 0.0
        try:
            loop = asyncio.get_running_loop()
            while True:
                grant = self._authorize(scope, grant, request["modules"])
                if pending is None:
                    packet = subscription.pull()
                    if packet["type"] == "snapshot" or packet["items"]:
                        text = _encode(packet).decode("ascii")
                        pending = asyncio.create_task(send(dict(type="websocket.send", text=text)))
                        deadline = loop.time() + self.timeout
                # Exactly one in-flight send. Do not advance the cursor until writable.
                delay = min(self.interval, max(0, grant.expires_at - self.clock()))
                if pending is not None:
                    delay = min(delay, max(0, deadline - loop.time()))
                await asyncio.wait({peer}, timeout=delay)
                if peer.done():
                    if peer.result()["type"] == "websocket.disconnect":
                        return
                    raise _Reject(400)  # No second subscription, commands or keepalives.
                if pending is not None:
                    if pending.done():
                        pending.result()
                        pending = None
                    elif loop.time() >= deadline:
                        raise asyncio.TimeoutError
        finally:
            tasks = [peer] if pending is None else [peer, pending]
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
