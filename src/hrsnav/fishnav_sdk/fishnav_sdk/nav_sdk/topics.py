from __future__ import annotations

import json
import ssl
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable, Iterator
from urllib.parse import urlsplit, urlunsplit

from .client import TransportError


class TopicTimeout(TransportError):
    """Raised when no matching topic data arrives before the deadline."""


def rosbridge_url_from_base_url(base_url: str, *, path: str = "/api/rt") -> str:
    parts = urlsplit(base_url)
    scheme = "wss" if parts.scheme == "https" else "ws"
    clean_path = "/" + path.lstrip("/")
    return urlunsplit((scheme, parts.netloc, clean_path, "", ""))


@dataclass(slots=True)
class RosbridgeClient:
    """Small rosbridge client for topic subscription.

    This class speaks the rosbridge JSON protocol over WebSocket.  The actual
    WebSocket package is imported lazily so the base SDK can stay dependency-free.
    """

    url: str = "ws://127.0.0.1:8888/api/rt"
    connect_timeout: float = 30.0
    verify_tls: bool = True
    headers: dict[str, str] = field(default_factory=dict)

    @classmethod
    def from_base_url(
        cls,
        base_url: str,
        *,
        path: str = "/api/rt",
        connect_timeout: float = 30.0,
        verify_tls: bool = True,
        headers: dict[str, str] | None = None,
    ) -> "RosbridgeClient":
        return cls(
            url=rosbridge_url_from_base_url(base_url, path=path),
            connect_timeout=connect_timeout,
            verify_tls=verify_tls,
            headers={} if headers is None else dict(headers),
        )

    def get_message(
        self,
        topic: str,
        message_type: str | None = None,
        *,
        timeout: float | None = 5.0,
        raw: bool = False,
        throttle_rate: int | None = None,
        queue_length: int | None = None,
        compression: str | None = None,
        fragment_size: int | None = None,
    ) -> Any:
        for message in self.messages(
            topic,
            message_type,
            count=1,
            timeout=timeout,
            raw=raw,
            throttle_rate=throttle_rate,
            queue_length=queue_length,
            compression=compression,
            fragment_size=fragment_size,
        ):
            return message
        raise TopicTimeout(f"no message received for topic {topic!r}")

    def get_messages(
        self,
        topic: str,
        message_type: str | None = None,
        *,
        count: int = 1,
        timeout: float | None = 5.0,
        raw: bool = False,
        throttle_rate: int | None = None,
        queue_length: int | None = None,
        compression: str | None = None,
        fragment_size: int | None = None,
    ) -> list[Any]:
        return list(
            self.messages(
                topic,
                message_type,
                count=count,
                timeout=timeout,
                raw=raw,
                throttle_rate=throttle_rate,
                queue_length=queue_length,
                compression=compression,
                fragment_size=fragment_size,
            )
        )

    def forward_topic(
        self,
        topic: str,
        callback: Callable[[Any], Any],
        message_type: str | None = None,
        *,
        count: int | None = None,
        timeout: float | None = None,
        raw: bool = False,
        throttle_rate: int | None = None,
        queue_length: int | None = None,
        compression: str | None = None,
        fragment_size: int | None = None,
    ) -> int:
        seen = 0
        for message in self.messages(
            topic,
            message_type,
            count=count,
            timeout=timeout,
            raw=raw,
            throttle_rate=throttle_rate,
            queue_length=queue_length,
            compression=compression,
            fragment_size=fragment_size,
        ):
            callback(message)
            seen += 1
        return seen

    def messages(
        self,
        topic: str,
        message_type: str | None = None,
        *,
        count: int | None = None,
        timeout: float | None = None,
        raw: bool = False,
        throttle_rate: int | None = None,
        queue_length: int | None = None,
        compression: str | None = None,
        fragment_size: int | None = None,
    ) -> Iterator[Any]:
        topic = _topic(topic)
        if count is not None and count < 1:
            raise ValueError("count must be >= 1")
        if timeout is not None and timeout < 0:
            raise ValueError("timeout must be >= 0")
        _check_non_negative("throttle_rate", throttle_rate)
        _check_non_negative("queue_length", queue_length)
        _check_non_negative("fragment_size", fragment_size)

        websocket = _load_websocket()
        timeout_error = getattr(websocket, "WebSocketTimeoutException", TimeoutError)
        ws = self._connect(websocket)
        sub_id = "navsdk:" + uuid.uuid4().hex
        request: dict[str, Any] = {"op": "subscribe", "id": sub_id, "topic": topic}
        if message_type:
            request["type"] = message_type
        if throttle_rate is not None:
            request["throttle_rate"] = int(throttle_rate)
        if queue_length is not None:
            request["queue_length"] = int(queue_length)
        if compression:
            request["compression"] = compression
        if fragment_size is not None:
            request["fragment_size"] = int(fragment_size)

        deadline = None if timeout is None else time.monotonic() + timeout
        seen = 0
        try:
            ws.send(json.dumps(request, separators=(",", ":")))
            while count is None or seen < count:
                self._set_receive_timeout(ws, deadline)
                try:
                    frame = _json_frame(ws.recv())
                except timeout_error as exc:
                    raise TopicTimeout(f"timed out waiting for topic {topic!r}") from exc
                except Exception as exc:
                    raise TransportError(f"rosbridge receive failed: {self.url}: {exc}") from exc
                op = frame.get("op")
                if op == "status" and frame.get("level") == "error":
                    raise TransportError(str(frame.get("msg") or frame))
                if op != "publish" or frame.get("topic") != topic:
                    continue
                seen += 1
                yield frame if raw else frame.get("msg")
        finally:
            try:
                ws.send(json.dumps({"op": "unsubscribe", "id": sub_id, "topic": topic}, separators=(",", ":")))
            except Exception:
                pass
            try:
                ws.close()
            except Exception:
                pass

    def _connect(self, websocket: Any) -> Any:
        options: dict[str, Any] = {"timeout": self.connect_timeout}
        if self.headers:
            options["header"] = [f"{name}: {value}" for name, value in self.headers.items()]
        if self.url.startswith("wss://") and not self.verify_tls:
            options["sslopt"] = {"cert_reqs": ssl.CERT_NONE}
        try:
            return websocket.create_connection(self.url, **options)
        except OSError as exc:
            raise TransportError(f"rosbridge connection failed: {self.url}: {exc}") from exc
        except Exception as exc:
            raise TransportError(f"rosbridge connection failed: {self.url}: {exc}") from exc

    @staticmethod
    def _set_receive_timeout(ws: Any, deadline: float | None) -> None:
        if deadline is None:
            ws.settimeout(None)
            return
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TopicTimeout("timed out waiting for topic data")
        ws.settimeout(max(remaining, 0.001))


def _load_websocket() -> Any:
    try:
        import websocket
    except ImportError as exc:
        raise TransportError(
            "topic subscription requires websocket-client; install it with "
            "python3 -m pip install -e '.[topics]'"
        ) from exc
    return websocket


def _json_frame(data: str | bytes) -> dict[str, Any]:
    if isinstance(data, bytes):
        data = data.decode("utf-8", errors="replace")
    try:
        frame = json.loads(data)
    except json.JSONDecodeError as exc:
        raise TransportError("rosbridge frame is not JSON") from exc
    if not isinstance(frame, dict):
        raise TransportError("rosbridge frame is not a JSON object")
    return frame


def _topic(topic: str) -> str:
    topic = str(topic).strip()
    if not topic:
        raise ValueError("topic must not be empty")
    return topic


def _check_non_negative(name: str, value: int | None) -> None:
    if value is not None and value < 0:
        raise ValueError(f"{name} must be >= 0")
