"""Loopback-only bridge for DisplayTransport. No listener on import."""
import asyncio
from contextlib import asynccontextmanager
from http import HTTPStatus
import logging

from websockets.asyncio.server import serve
from websockets.datastructures import Headers
from websockets.exceptions import ConnectionClosed
from websockets.http11 import Response

from .display_transport_v1 import MAX_PACKET, MAX_REQUEST

# Protocol debug output includes raw headers. Never inherit application logging.
_quiet = logging.Logger(__name__)
_quiet.disabled = True


def _reject(status):
    return Response(status, HTTPStatus(status).phrase, Headers({
        "Cache-Control": "no-store", "Content-Length": "0", "Connection": "close"
    }))


def _scope(connection, request, scheme):
    path, _, query = request.path.partition("?")
    if not path.startswith("/") or "#" in request.path:
        raise ValueError("invalid request target")
    headers = []
    seen = set()
    for name, value in request.headers.raw_items():
        key = name.lower()
        # Preserve origin evidence, including duplicates for DisplayTransport.
        # Never pass proxy claims or synthesize a missing Host or Origin.
        if key in ("host", "origin", "cookie") or key.startswith("sec-fetch-"):
            if key in seen and key not in ("host", "origin", "sec-fetch-site"):
                raise ValueError("ambiguous metadata")
            seen.add(key)
            headers.append((key.encode("ascii"), value.encode("ascii", "surrogateescape")))
    ws = "Upgrade" in request.headers
    scope = dict(type="websocket" if ws else "http", asgi={"version": "3.0"},
                 http_version="1.1", path=path, raw_path=path.encode("ascii"),
                 query_string=query.encode("ascii"), headers=headers,
                 server=connection.local_address, client=connection.remote_address,
                 scheme={"http": "ws", "https": "wss"}[scheme] if ws else scheme)
    if ws:
        scope["subprotocols"] = []
    else:
        scope["method"] = "GET"
    return scope


async def _http(app, scope):
    # DisplayTransport sends one bounded JSON body, never a streaming response.
    start = response = None

    async def send(message):
        nonlocal start, response
        if message["type"] == "http.response.start" and start is None:
            start = message
            return
        body = message.get("body", b"")
        if (message["type"] != "http.response.body" or start is None or response is not None
                or message.get("more_body") or len(body) > MAX_PACKET):
            raise ValueError("unexpected display response")
        headers = Headers((key.decode("ascii"), value.decode("ascii"))
                          for key, value in start["headers"])
        headers["Connection"] = "close"
        code = start["status"]
        response = Response(code, HTTPStatus(code).phrase, headers, body)

    await app(scope, None, send)
    return response or _reject(500)


class _Socket:
    """One ASGI call spans the pre-upgrade decision and the entire connection."""

    def __init__(self, connection):
        self.connection = connection
        self.decision = asyncio.get_running_loop().create_future()
        self.opened = asyncio.Event()
        self.connecting = True

    async def receive(self):
        if self.connecting:
            self.connecting = False
            return {"type": "websocket.connect"}
        try:
            data = await self.connection.recv()
        except ConnectionClosed:
            return dict(type="websocket.disconnect", code=self.connection.close_code or 1006)
        key = "text" if isinstance(data, str) else "bytes"
        return {"type": "websocket.receive", key: data}

    async def send(self, message):
        kind = message["type"]
        if kind == "websocket.accept":
            self.decision.set_result(None)
            # Don't start the ASGI subscription timeout until the 101 is sent.
            await asyncio.wait_for(self.opened.wait(), 3)
        elif kind == "websocket.close":
            code = message.get("code", 1000)
            if not self.decision.done():
                self.decision.set_result(_reject({4401: 401, 4403: 403, 1009: 413}.get(code, 403)))
            else:
                await self.connection.close(code)
        elif kind == "websocket.send" and self.opened.is_set():
            # No intermediary queue. send() waits for transport flow control.
            await self.connection.send(message["text"])
        else:
            raise ValueError("unexpected ASGI event")

    async def run(self, app, scope):
        try:
            await app(scope, self.receive, self.send)
        except ConnectionClosed:
            pass
        except Exception:
            if self.opened.is_set():
                await self.connection.close(1011)
        finally:
            if not self.decision.done():
                self.decision.set_result(_reject(500))


@asynccontextmanager
async def serve_display(app, port=0, *, scheme="http"):
    """Yield a websockets Server bound to IPv4 loopback, in the caller's loop.

    scheme is the trusted external HTTP scheme, not a TLS or proxy setting.
    The caller supplies the existing DisplayTransport and owns its state.
    """
    if scheme not in ("http", "https") or type(port) is not int or not 0 <= port <= 65535:
        raise ValueError("invalid display binding")
    sessions = {}

    async def request(connection, incoming):
        try:
            scope = _scope(connection, incoming, scheme)
        except ValueError:
            return _reject(400)
        if scope["type"] == "http":
            return await _http(app, scope)
        session = _Socket(connection)
        task = asyncio.create_task(session.run(app, scope), name="web-v1-display")
        sessions[connection] = (session, task)
        task.add_done_callback(lambda _: sessions.pop(connection, None))
        return await session.decision

    async def response(connection, incoming, outgoing):
        if outgoing.status_code != 101 and connection in sessions:
            # websockets can still reject a malformed upgrade after ASGI accepts.
            _, task = sessions[connection]
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)
        if outgoing.status_code != 101 and "Cache-Control" not in outgoing.headers:
            return _reject(outgoing.status_code)
        return outgoing

    async def handle(connection):
        session, task = sessions[connection]
        session.opened.set()
        await task

    try:
        async with serve(handle, "127.0.0.1", port, process_request=request,
                         process_response=response, logger=_quiet, server_header=None,
                         max_size=MAX_REQUEST, max_queue=2, write_limit=16384,
                         open_timeout=3, close_timeout=1, ping_interval=None,
                         compression=None) as server:
            yield server
    finally:
        remaining = [task for _, task in sessions.values()]
        for task in remaining:
            task.cancel()
        if remaining:
            await asyncio.gather(*remaining, return_exceptions=True)
