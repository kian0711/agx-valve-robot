from __future__ import annotations

import json
import mimetypes
import os
import ssl
import time
import uuid
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPSConnection, HTTPResponse as RawHTTPResponse
from typing import Any, BinaryIO, Callable, Iterator
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit, urlunsplit


Json = dict[str, Any] | list[Any] | str | int | float | bool | None


class TransportError(RuntimeError):
    """Raised when the server cannot be reached or the response is invalid."""


class ApiError(RuntimeError):
    """Raised for non-2xx HTTP responses when raise_for_status is enabled."""

    def __init__(self, status: int, message: str, response: "HttpResponse"):
        super().__init__(message)
        self.status = status
        self.response = response


@dataclass(slots=True)
class HttpResponse:
    status: int
    headers: dict[str, str]
    body: bytes
    url: str

    @property
    def text(self) -> str:
        content_type = self.headers.get("content-type", "")
        charset = "utf-8"
        for part in content_type.split(";"):
            part = part.strip()
            if part.lower().startswith("charset="):
                charset = part.split("=", 1)[1].strip() or "utf-8"
        return self.body.decode(charset, errors="replace")

    def json(self) -> Any:
        if not self.body:
            return None
        try:
            return json.loads(self.text)
        except json.JSONDecodeError as exc:
            raise TransportError(f"response is not JSON: {self.url}") from exc

    def ok(self) -> bool:
        return 200 <= self.status < 300


class NavClient:
    """Client for the FISHNAV navigation controller."""

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        verify_tls: bool = True,
    ):
        base_url = base_url or os.environ.get("NAV_URL") or "http://127.0.0.1:8888/api/nav"
        timeout = timeout if timeout is not None else float(os.environ.get("NAV_TIMEOUT", "30"))
        self.base_url = base_url.rstrip("/") + "/"
        self.token: str | None = None
        self.timeout = timeout
        self.verify_tls = verify_tls
        self.max_redirects = 5

    @classmethod
    def login_with_password(
        cls,
        username: str,
        password: str,
        *,
        base_url: str | None = None,
        timeout: float | None = None,
        verify_tls: bool = True,
    ) -> "NavClient":
        client = cls(base_url=base_url, timeout=timeout, verify_tls=verify_tls)
        client.login(username, password)
        return client

    def request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        data: Json = None,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        files: dict[str, str | os.PathLike[str] | BinaryIO] | None = None,
        timeout: float | None = None,
        raw: bool = False,
        raise_for_status: bool = True,
    ) -> HttpResponse | Any:
        method = method.upper()
        url = self._url(path, query=query)
        req_headers = self._headers(headers)
        req_body = body

        if files:
            req_body, content_type = self._encode_multipart(files, data if isinstance(data, dict) else None)
            req_headers["Content-Type"] = content_type
        elif data is not None:
            req_body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            req_headers.setdefault("Content-Type", "application/json")

        response = self._send(method, url, req_headers, req_body, timeout or self.timeout)
        if raise_for_status and not response.ok():
            raise ApiError(response.status, self._error_message(response), response)
        if raw:
            return response
        return response.json()

    def json(self, method: str, path: str, **kwargs: Any) -> Any:
        kwargs["raw"] = False
        return self.request(method, path, **kwargs)

    def bytes(self, method: str, path: str, **kwargs: Any) -> bytes:
        kwargs["raw"] = True
        return self.request(method, path, **kwargs).body

    def download(self, path: str, target: str | os.PathLike[str], *, query: dict[str, Any] | None = None) -> str:
        body = self.bytes("GET", path, query=query)
        with open(target, "wb") as file_obj:
            file_obj.write(body)
        return os.fspath(target)

    def sse(
        self,
        path: str,
        *,
        data: Json = None,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Iterator[dict[str, Any] | str]:
        response = self.request("POST", path, data=data, query=query, timeout=timeout, raw=True)
        text = response.text
        event_lines: list[str] = []
        for line in text.splitlines():
            if line == "":
                item = self._parse_sse_event(event_lines)
                event_lines = []
                if item is not None:
                    yield item
                continue
            event_lines.append(line)
        item = self._parse_sse_event(event_lines)
        if item is not None:
            yield item

    def sse_get(
        self,
        path: str,
        *,
        query: dict[str, Any] | None = None,
        timeout: float | None = None,
    ) -> Iterator[dict[str, Any] | str]:
        response = self.request("GET", path, query=query, timeout=timeout, raw=True)
        text = response.text
        event_lines: list[str] = []
        for line in text.splitlines():
            if line == "":
                item = self._parse_sse_event(event_lines)
                event_lines = []
                if item is not None:
                    yield item
                continue
            event_lines.append(line)
        item = self._parse_sse_event(event_lines)
        if item is not None:
            yield item

    def login(self, username: str, password: str) -> Any:
        result = self.json("POST", "/login", data={"username": username, "password": password})
        if isinstance(result, dict) and result.get("token"):
            self.token = str(result["token"])
        return result

    def login_as(self, username: str, password: str) -> "NavClient":
        self.login(username, password)
        return self

    def user_info(self) -> Any:
        return self.json("GET", "/user_info")

    def users_limited(self) -> Any:
        return self.json("GET", "/users/limited")

    def user_limited_create(self, username: str, password: str) -> Any:
        return self.json("POST", "/users/limited", data={"username": username, "password": password})

    def register_limited_user(self, username: str, password: str) -> Any:
        return self.user_limited_create(username, password)

    def register_user(self, username: str, password: str) -> Any:
        return self.register_limited_user(username, password)

    def user_limited_delete(self, user_id: int) -> Any:
        return self.json("DELETE", f"/users/limited/{user_id}")

    def websocket_url(self, name: str, *, token: str | None = None) -> str:
        name = name.strip("/")
        if not name.startswith("ws/"):
            name = "ws/" + name
        base = self._url("/" + name)
        parts = urlsplit(base)
        scheme = "wss" if parts.scheme == "https" else "ws"
        query = dict(parse_qsl(parts.query, keep_blank_values=True))
        auth_token = token if token is not None else self.token
        if auth_token:
            query["token"] = auth_token
        return urlunsplit((scheme, parts.netloc, parts.path, urlencode(query), ""))

    def rosbridge_url(self, *, path: str = "/api/rt") -> str:
        from .topics import rosbridge_url_from_base_url

        return rosbridge_url_from_base_url(self.base_url, path=path)

    def rosbridge(self, *, rosbridge_url: str | None = None):
        from .topics import RosbridgeClient

        url = (
            rosbridge_url
            or os.environ.get("ROSBRIDGE_URL")
            or os.environ.get("ROSBRIDGE_WS_URL")
            or self.rosbridge_url()
        )
        return RosbridgeClient(
            url=url,
            connect_timeout=self.timeout,
            verify_tls=self.verify_tls,
        )

    def get_topic_message(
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
        rosbridge_url: str | None = None,
    ) -> Any:
        return self.rosbridge(rosbridge_url=rosbridge_url).get_message(
            topic,
            message_type,
            timeout=timeout,
            raw=raw,
            throttle_rate=throttle_rate,
            queue_length=queue_length,
            compression=compression,
            fragment_size=fragment_size,
        )

    def get_topic_messages(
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
        rosbridge_url: str | None = None,
    ) -> list[Any]:
        return self.rosbridge(rosbridge_url=rosbridge_url).get_messages(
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

    def topic_messages(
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
        rosbridge_url: str | None = None,
    ) -> Iterator[Any]:
        return self.rosbridge(rosbridge_url=rosbridge_url).messages(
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

    def subscribe_topic(
        self,
        topic: str,
        message_type: str | None = None,
        *,
        callback: Callable[[Any], Any] | None = None,
        count: int | None = None,
        timeout: float | None = None,
        raw: bool = False,
        throttle_rate: int | None = None,
        queue_length: int | None = None,
        compression: str | None = None,
        fragment_size: int | None = None,
        rosbridge_url: str | None = None,
    ) -> Iterator[Any] | int:
        stream = self.topic_messages(
            topic,
            message_type,
            count=count,
            timeout=timeout,
            raw=raw,
            throttle_rate=throttle_rate,
            queue_length=queue_length,
            compression=compression,
            fragment_size=fragment_size,
            rosbridge_url=rosbridge_url,
        )
        if callback is None:
            return stream
        seen = 0
        for message in stream:
            callback(message)
            seen += 1
        return seen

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
        rosbridge_url: str | None = None,
    ) -> int:
        stream = self.topic_messages(
            topic,
            message_type,
            count=count,
            timeout=timeout,
            raw=raw,
            throttle_rate=throttle_rate,
            queue_length=queue_length,
            compression=compression,
            fragment_size=fragment_size,
            rosbridge_url=rosbridge_url,
        )
        seen = 0
        for message in stream:
            callback(message)
            seen += 1
        return seen

    # Maps

    def maps_create(self, name: str, env_type: str | None = None, **extra: Any) -> Any:
        data = {"name": name, **extra}
        if env_type is not None:
            data["env_type"] = env_type
        return self.json("POST", "/maps/create", data=data)

    def maps_create_cancel(self, map_id: int | None = None) -> Any:
        data = {} if map_id is None else {"map_id": map_id}
        return self.json("POST", "/maps/create/cancel", data=data)

    def maps_lidar_cover_calibrate(self, **data: Any) -> Any:
        return self.json("POST", "/maps/lidar_cover/calibrate", data=data)

    def maps_create_finish(self, map_id: int) -> Any:
        return self.json("POST", "/maps/create/finish", data={"map_id": map_id})

    def maps_continue_start(self, map_id: int) -> Any:
        return self.json("POST", f"/maps/{map_id}/continue_start", data={})

    def maps_continue_save(self, map_id: int) -> Any:
        return self.json("POST", f"/maps/{map_id}/continue_save", data={})

    def maps_list(self, *, summary: bool | int | None = None, map_id: int | None = None) -> Any:
        query: dict[str, Any] = {}
        if summary is not None:
            query["summary"] = int(bool(summary)) if isinstance(summary, bool) else summary
        if map_id is not None:
            query["id"] = map_id
        return self.json("GET", "/maps/list", query=query)

    def maps_get(self, map_id: int) -> Any:
        return self.json("GET", f"/maps/{map_id}")

    def maps_update(self, map_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/maps/{map_id}", data=data)

    def maps_delete(self, map_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}")

    def maps_2d_map(self, map_id: int) -> bytes:
        return self.bytes("GET", f"/maps/{map_id}/2d_map")

    def maps_3d_map(self, map_id: int) -> bytes:
        return self.bytes("GET", f"/maps/{map_id}/3d_map")

    def maps_show_3d(self, map_id: int) -> Any:
        return self.json("POST", f"/maps/{map_id}/show_3d", data={})

    def maps_show_3d_get(self, map_id: int) -> Any:
        return self.json("GET", f"/maps/{map_id}/show_3d")

    def maps_relocalization_status(self, map_id: int) -> Any:
        return self.json("GET", f"/maps/{map_id}/relocalization_status")

    def maps_relocalization_rebuild(self, map_id: int) -> Any:
        return self.json("POST", f"/maps/{map_id}/relocalization/rebuild", data={})

    def maps_export(self, map_id: int, target: str | os.PathLike[str]) -> str:
        return self.download(f"/maps/{map_id}/export", target)

    def maps_import(self, filename: str | os.PathLike[str]) -> Any:
        return self.json("POST", "/maps/import", files={"file": filename}, timeout=300)

    def maps_trash(self) -> Any:
        return self.json("GET", "/maps/trash")

    def maps_trash_restore(self, trash_id: int) -> Any:
        return self.json("POST", f"/maps/trash/{trash_id}/restore", data={})

    def maps_trash_delete(self, trash_id: int) -> Any:
        return self.json("DELETE", f"/maps/trash/{trash_id}")

    # Navigation

    def nav_start(self, map_id: int, waypoint_ids: list[int] | None = None, **extra: Any) -> Any:
        data = {"map_id": map_id, **extra}
        if waypoint_ids is not None:
            data["waypoint_ids"] = waypoint_ids
        return self.json("POST", "/nav/start", data=data)

    def nav_stop(self) -> Any:
        return self.json("POST", "/nav/stop", data={})

    def nav_goto_waypoint(self, waypoint_id: int, **extra: Any) -> Any:
        return self.json("POST", "/nav/goto_waypoint", data={"waypoint_id": waypoint_id, **extra})

    def nav_goto_point(self, **point: Any) -> Any:
        return self.json("POST", "/nav/goto_point", data=point)

    def nav_dock_to_waypoint(self, waypoint_id: int, **extra: Any) -> Any:
        return self.json("POST", "/nav/dock_to_waypoint", data={"waypoint_id": waypoint_id, **extra})

    def nav_stop_goto_waypoint(self) -> Any:
        return self.json("POST", "/nav/stop_goto_waypoint", data={})

    def nav_pause_goto_waypoint(self) -> Any:
        return self.json("POST", "/nav/pause_goto_waypoint", data={})

    def nav_resume_goto_waypoint(self) -> Any:
        return self.json("POST", "/nav/resume_goto_waypoint", data={})

    def nav_current_position(self) -> Any:
        return self.json("GET", "/nav/current_position")

    def nav_state(self) -> Any:
        return self.json("GET", "/nav/state")

    def nav_estop_state(self) -> Any:
        return self.json("GET", "/nav/estop_state")

    def nav_follow_recorded_route(self, route_id: int, **extra: Any) -> Any:
        return self.json("POST", "/nav/follow_recorded_route", data={"route_id": route_id, **extra})

    def nav_set_start_point(self, map_id: int, **pose: Any) -> Any:
        return self.json("POST", "/nav/set_start_point", data={"map_id": map_id, **pose})

    # Tasks

    def tasks(self, map_id: int | None = None) -> Any:
        query = {} if map_id is None else {"map_id": map_id}
        return self.json("GET", "/tasks", query=query)

    def task_create(self, name: str, description: str = "") -> Any:
        return self.json("POST", "/tasks", data={"name": name, "description": description})

    def task_get(self, task_id: int) -> Any:
        return self.json("GET", f"/tasks/{task_id}")

    def task_update(self, task_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/tasks/{task_id}", data=data)

    def task_delete(self, task_id: int) -> Any:
        return self.json("DELETE", f"/tasks/{task_id}")

    def task_program(self, task_id: int, program: Any) -> Any:
        return self.json("PUT", f"/tasks/{task_id}/program", data={"program": program})

    def task_export(self, task_id: int, target: str | os.PathLike[str]) -> str:
        return self.download(f"/tasks/{task_id}/export", target)

    def task_import(self, filename: str | os.PathLike[str]) -> Any:
        return self.json("POST", "/tasks/import", files={"file": filename}, timeout=300)

    def task_run(self, task_id: int, **data: Any) -> Any:
        return self.json("POST", f"/tasks/{task_id}/run", data=data)

    def task_cancel(self, task_id: int) -> Any:
        return self.json("POST", f"/tasks/{task_id}/cancel", data={})

    def tasks_cancel_all(self) -> Any:
        return self.json("POST", "/tasks/cancel_all", data={})

    def tasks_current_run(self) -> Any:
        return self.json("GET", "/tasks/runs/current")

    def tasks_run_report_current(self) -> Any:
        return self.json("GET", "/tasks/runs/report/current")

    def tasks_run_report_stream(self) -> Iterator[dict[str, Any] | str]:
        return self.sse_get("/tasks/runs/report/stream", timeout=None)

    def tasks_run_report_media(self, run_id: int | str, filename: str, target: str | os.PathLike[str]) -> str:
        return self.download(f"/tasks/runs/report/media/{run_id}/{filename}", target)

    def tasks_alert_current(self, *, include_media: bool | int | None = None) -> Any:
        query = {} if include_media is None else {"include_media": int(bool(include_media))}
        return self.json("GET", "/tasks/runs/alert/current", query=query)

    def tasks_alert_continue(self, **data: Any) -> Any:
        return self.json("POST", "/tasks/runs/alert/continue", data=data)

    def tasks_alert_keep_paused(self, **data: Any) -> Any:
        return self.json("POST", "/tasks/runs/alert/keep_paused", data=data)

    def task_schedules(self) -> Any:
        return self.json("GET", "/task_schedules")

    def task_schedule_create(
        self,
        task_id: int,
        time_of_day: str,
        *,
        schedule_group_id: int | None = None,
        schedule_type: str = "daily",
        start_date: str | None = None,
        enabled: bool = True,
        name: str | None = None,
        remark: str | None = None,
    ) -> Any:
        data: dict[str, Any] = {
            "task_id": task_id,
            "time_of_day": time_of_day,
            "schedule_type": schedule_type,
            "enabled": enabled,
        }
        if schedule_group_id is not None:
            data["schedule_group_id"] = schedule_group_id
        if start_date is not None:
            data["start_date"] = start_date
        if name is not None:
            data["name"] = name
        if remark is not None:
            data["remark"] = remark
        return self.json("POST", "/task_schedules", data=data)

    def task_schedule_update(self, schedule_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/task_schedules/{schedule_id}", data=data)

    def task_schedule_delete(self, schedule_id: int) -> Any:
        return self.json("DELETE", f"/task_schedules/{schedule_id}")

    def task_schedule_run_now(self, schedule_id: int) -> Any:
        return self.json("POST", f"/task_schedules/{schedule_id}/run_now", data={})

    def task_schedule_groups(self) -> Any:
        return self.json("GET", "/task_schedule_groups")

    def task_schedule_group_create(
        self,
        name: str,
        *,
        enabled: bool = True,
        is_current: bool = False,
        remark: str | None = None,
    ) -> Any:
        data: dict[str, Any] = {"name": name, "enabled": enabled, "is_current": is_current}
        if remark is not None:
            data["remark"] = remark
        return self.json("POST", "/task_schedule_groups", data=data)

    def task_schedule_group_update(self, group_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/task_schedule_groups/{group_id}", data=data)

    def task_schedule_group_delete(self, group_id: int) -> Any:
        return self.json("DELETE", f"/task_schedule_groups/{group_id}")

    def task_schedule_group_run_now(self, group_id: int) -> Any:
        return self.json("POST", f"/task_schedule_groups/{group_id}/run_now", data={})

    # Audio tasks

    def audio_tasks(self) -> Any:
        return self.json("GET", "/audio_tasks")

    def audio_task_create(self, **data: Any) -> Any:
        return self.json("POST", "/audio_tasks", data=data)

    def audio_task_get(self, task_id: int) -> Any:
        return self.json("GET", f"/audio_tasks/{task_id}")

    def audio_task_update(self, task_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/audio_tasks/{task_id}", data=data)

    def audio_task_delete(self, task_id: int) -> Any:
        return self.json("DELETE", f"/audio_tasks/{task_id}")

    def audio_task_program(self, task_id: int, program: Any) -> Any:
        return self.json("PUT", f"/audio_tasks/{task_id}/program", data={"program": program})

    def audio_task_trigger(self, key: str, text: str = "") -> Any:
        return self.json("POST", "/audio_tasks/trigger", data={"key": key, "text": text})

    def audio_task_run_stream(self, key: str, text: str = "") -> Iterator[dict[str, Any] | str]:
        return self.sse("/audio_tasks/run_stream", data={"key": key, "text": text}, timeout=self.timeout)

    def audio_task_run_stream_cancel(self) -> Any:
        return self.json("POST", "/audio_tasks/run_stream/cancel", data={})

    # Waypoints and routes

    def waypoints(self, map_id: int, *, summary: bool | int | None = None) -> Any:
        query = {} if summary is None else {"summary": int(bool(summary)) if isinstance(summary, bool) else summary}
        return self.json("GET", f"/maps/{map_id}/waypoints", query=query)

    def waypoint_create(self, map_id: int, **data: Any) -> Any:
        return self.json("POST", f"/maps/{map_id}/waypoints", data=data)

    def waypoint_current_position(self, map_id: int, **data: Any) -> Any:
        return self.json("POST", f"/maps/{map_id}/waypoints/current_position", data=data)

    def waypoint_get(self, map_id: int, waypoint_id: int) -> Any:
        return self.json("GET", f"/maps/{map_id}/waypoints/{waypoint_id}")

    def waypoint_update(self, map_id: int, waypoint_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/maps/{map_id}/waypoints/{waypoint_id}", data=data)

    def waypoint_delete(self, map_id: int, waypoint_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}/waypoints/{waypoint_id}")

    def waypoints_clear(self, map_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}/waypoints/clear")

    def waypoints_copy_from(self, map_id: int, from_map_id: int) -> Any:
        return self.json("POST", f"/maps/{map_id}/waypoints/copy_from/{from_map_id}", data={})

    def dock_waypoint(self, map_id: int) -> Any:
        return self.json("GET", f"/maps/{map_id}/dock_waypoint")

    def dock_waypoint_set(self, map_id: int, waypoint_id: int) -> Any:
        return self.json("PUT", f"/maps/{map_id}/dock_waypoint", data={"waypoint_id": waypoint_id})

    def dock_waypoint_clear(self, map_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}/dock_waypoint")

    def recorded_route_recording_start(self, map_id: int) -> Any:
        return self.json("POST", f"/maps/{map_id}/recorded_routes/recording/start", data={})

    def recorded_route_recording_status(self, map_id: int) -> Any:
        return self.json("GET", f"/maps/{map_id}/recorded_routes/recording")

    def recorded_route_recording_cancel(self, map_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}/recorded_routes/recording")

    def recorded_route_recording_save(self, map_id: int, **data: Any) -> Any:
        return self.json("POST", f"/maps/{map_id}/recorded_routes/recording/save", data=data)

    def recorded_routes(self, map_id: int) -> Any:
        return self.json("GET", f"/maps/{map_id}/recorded_routes")

    def recorded_route_get(self, map_id: int, route_id: int) -> Any:
        return self.json("GET", f"/maps/{map_id}/recorded_routes/{route_id}")

    def recorded_route_update(self, map_id: int, route_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/maps/{map_id}/recorded_routes/{route_id}", data=data)

    def recorded_route_delete(self, map_id: int, route_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}/recorded_routes/{route_id}")

    # Zones

    def forbidden_zones(self, map_id: int, **query: Any) -> Any:
        return self.json("GET", f"/maps/{map_id}/forbidden_zones", query=query)

    def forbidden_zone_create(self, map_id: int, **data: Any) -> Any:
        return self.json("POST", f"/maps/{map_id}/forbidden_zones", data=data)

    def forbidden_zone_update(self, map_id: int, zone_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/maps/{map_id}/forbidden_zones/{zone_id}", data=data)

    def forbidden_zone_delete(self, map_id: int, zone_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}/forbidden_zones/{zone_id}")

    def slow_zones(self, map_id: int, **query: Any) -> Any:
        return self.json("GET", f"/maps/{map_id}/slow_zones", query=query)

    def slow_zone_create(self, map_id: int, **data: Any) -> Any:
        return self.json("POST", f"/maps/{map_id}/slow_zones", data=data)

    def slow_zone_update(self, map_id: int, zone_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/maps/{map_id}/slow_zones/{zone_id}", data=data)

    def slow_zone_delete(self, map_id: int, zone_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}/slow_zones/{zone_id}")

    def stop_zones(self, map_id: int, **query: Any) -> Any:
        return self.json("GET", f"/maps/{map_id}/stop_zones", query=query)

    def stop_zone_create(self, map_id: int, **data: Any) -> Any:
        return self.json("POST", f"/maps/{map_id}/stop_zones", data=data)

    def stop_zone_update(self, map_id: int, zone_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/maps/{map_id}/stop_zones/{zone_id}", data=data)

    def stop_zone_delete(self, map_id: int, zone_id: int) -> Any:
        return self.json("DELETE", f"/maps/{map_id}/stop_zones/{zone_id}")

    # Knowledge, templates, and functions

    def kb(self) -> Any:
        return self.json("GET", "/kb")

    def kb_create(self, **data: Any) -> Any:
        return self.json("POST", "/kb", data=data)

    def kb_get(self, kb_id: int) -> Any:
        return self.json("GET", f"/kb/{kb_id}")

    def kb_update(self, kb_id: int, **data: Any) -> Any:
        return self.json("PUT", f"/kb/{kb_id}", data=data)

    def kb_delete(self, kb_id: int) -> Any:
        return self.json("DELETE", f"/kb/{kb_id}")

    def templates(self) -> Any:
        return self.json("GET", "/templates")

    def template_create(self, **data: Any) -> Any:
        return self.json("POST", "/templates", data=data)

    def template_get(self, template_id: int) -> Any:
        return self.json("GET", f"/templates/{template_id}")

    def template_delete(self, template_id: int) -> Any:
        return self.json("DELETE", f"/templates/{template_id}")

    def template_program(self, template_id: int, program: Any) -> Any:
        return self.json("PUT", f"/templates/{template_id}/program", data={"program": program})

    def template_generate(self, template_id: int, task_name: str, task_description: str = "") -> Any:
        return self.json(
            "POST",
            "/templates/generate",
            data={"template_id": template_id, "task_name": task_name, "task_description": task_description},
        )

    def functions(self) -> Any:
        return self.json("GET", "/functions")

    def function_create(self, **data: Any) -> Any:
        return self.json("POST", "/functions", data=data)

    def function_get(self, function_id: int) -> Any:
        return self.json("GET", f"/functions/{function_id}")

    def function_delete(self, function_id: int) -> Any:
        return self.json("DELETE", f"/functions/{function_id}")

    def function_program(self, function_id: int, program: Any) -> Any:
        return self.json("PUT", f"/functions/{function_id}/program", data={"program": program})

    def inspection_points(self) -> Any:
        return self.json("GET", "/inspection_points")

    def inspection_point_create(self, **data: Any) -> Any:
        return self.json("POST", "/inspection_points", data=data)

    def inspection_point_get(self, function_id: int) -> Any:
        return self.json("GET", f"/inspection_points/{function_id}")

    def inspection_point_delete(self, function_id: int) -> Any:
        return self.json("DELETE", f"/inspection_points/{function_id}")

    def inspection_point_program(self, function_id: int, program: Any) -> Any:
        return self.json("PUT", f"/inspection_points/{function_id}/program", data={"program": program})

    # Events, status, settings

    def events_poll(self, timeout: float = 5, since: float | None = None) -> Any:
        query: dict[str, Any] = {"timeout": timeout}
        if since is not None:
            query["since"] = since
        return self.json("GET", "/events/poll", query=query, timeout=timeout + 5)

    def events_history(self, limit: int = 20, since: float | None = None) -> Any:
        query: dict[str, Any] = {"limit": limit}
        if since is not None:
            query["since"] = since
        return self.json("GET", "/events/history", query=query)

    def events_state(self) -> Any:
        return self.json("GET", "/events/state")

    def events_wait_arrival(self, waypoint_id: int, timeout: float = 120) -> Any:
        return self.json("POST", "/events/wait_arrival", data={"waypoint_id": waypoint_id, "timeout": timeout}, timeout=timeout + 5)

    def events_wait_nav_started(self, timeout: float = 60) -> Any:
        return self.json("POST", "/events/wait_nav_started", data={"timeout": timeout}, timeout=timeout + 5)

    def events_wait_dock_complete(self, timeout: float = 300) -> Any:
        return self.json("POST", "/events/wait_dock_complete", data={"timeout": timeout}, timeout=timeout + 5)

    def status(self) -> Any:
        return self.json("GET", "/status")

    def status_health(self) -> Any:
        return self.json("GET", "/status/health")

    def status_current_pose(self) -> Any:
        return self.json("GET", "/status/current_pose")

    def status_arrived(self, target_id: int) -> Any:
        return self.json("GET", "/status/arrived", query={"target_id": target_id})

    def status_nav_serial(self) -> Any:
        return self.json("GET", "/status/nav_serial")

    def battery_low_threshold(self) -> Any:
        return self.json("GET", "/battery/low_threshold")

    def battery_low_threshold_set(self, threshold: int | float) -> Any:
        return self.json("PUT", "/battery/low_threshold", data={"threshold": threshold})

    def core_settings(self) -> Any:
        return self.json("GET", "/core_settings")

    def core_setting_get(self, name: str) -> Any:
        return self.json("GET", f"/core_settings/{name}")

    def core_setting_update(self, name: str, value: Any) -> Any:
        return self.json("PUT", f"/core_settings/{name}", data={"value": value})

    def settings(self) -> Any:
        return self.json("GET", "/settings")

    def setting_get(self, name: str) -> Any:
        return self.json("GET", f"/setting/{name}")

    def setting_create(self, name: str, value: Any, **extra: Any) -> Any:
        return self.json("POST", "/setting", data={"name": name, "value": value, **extra})

    def setting_update(self, name: str, value: Any) -> Any:
        return self.json("PUT", f"/setting/{name}", data={"value": value})

    def setting_delete(self, name: str) -> Any:
        return self.json("DELETE", f"/setting/{name}")

    def device_id(self) -> Any:
        return self.json("GET", "/device_id")

    def system_info(self) -> Any:
        return self.json("GET", "/system/info")

    def branding(self) -> Any:
        return self.json("GET", "/branding", raise_for_status=True)

    def branding_logo(self, version: str | None = None) -> bytes:
        path = "/branding/logo" if version is None else f"/branding/logo/{version}"
        return self.bytes("GET", path)

    def admin_branding_title(self, title: str, **extra: Any) -> Any:
        return self.json("PUT", "/admin/branding/title", data={"title": title, **extra})

    def admin_branding_logo(self, filename: str | os.PathLike[str]) -> Any:
        return self.json("POST", "/admin/branding/logo", files={"file": filename}, timeout=300)

    def admin_planner_config(self) -> Any:
        return self.json("GET", "/admin/planner-config")

    def admin_planner_config_update(self, content: str) -> Any:
        return self.json("PUT", "/admin/planner-config", data={"content": content})

    # Media, devices, network, and videos

    def bgm_list(self) -> Any:
        return self.json("GET", "/bgm/list")

    def bgm_upload(self, filename: str | os.PathLike[str]) -> Any:
        return self.json("POST", "/bgm/upload", files={"file": filename}, timeout=300)

    def bgm_delete(self, name: str) -> Any:
        return self.json("POST", "/bgm/delete", data={"name": name})

    def bgm_play(self, name: str, **data: Any) -> Any:
        return self.json("POST", "/bgm/play", data={"name": name, **data})

    def bgm_stop(self) -> Any:
        return self.json("POST", "/bgm/stop", data={})

    def bgm_status(self) -> Any:
        return self.json("GET", "/bgm/status")

    def audio_volume(self) -> Any:
        return self.json("GET", "/audio/volume")

    def audio_volume_set(self, volume: int | float, muted: bool | None = None) -> Any:
        data: dict[str, Any] = {"volume": volume}
        if muted is not None:
            data["muted"] = muted
        return self.json("POST", "/audio/volume", data=data)

    def tts_synthesize(self, text: str, filename: str | None = None) -> Any:
        data = {"text": text}
        if filename is not None:
            data["filename"] = filename
        return self.json("POST", "/tts/synthesize", data=data)

    def tts_play(self, text: str, **extra: Any) -> Any:
        return self.json("POST", "/tts/play", data={"text": text, **extra})

    def audio_status(self) -> Any:
        return self.json("GET", "/audio/status")

    def audio_state(self) -> Any:
        return self.json("GET", "/audio/state")

    def light_list(self) -> Any:
        return self.json("GET", "/light/list")

    def light_state(self) -> Any:
        return self.json("GET", "/light/state")

    def light_set(self, **data: Any) -> Any:
        return self.json("POST", "/light/set", data=data)

    def h1_motions(self) -> Any:
        return self.json("GET", "/h1/motions")

    def h1_play(self, filename: str) -> Any:
        return self.json("POST", "/h1/play", data={"filename": filename})

    def reports(self) -> Any:
        return self.json("GET", "/reports/list")

    def report_delete(self, report_id: str) -> Any:
        return self.json("DELETE", f"/reports/{report_id}")

    def report_view(self, report_id: str) -> bytes:
        return self.bytes("GET", f"/reports/view/{report_id}")

    def report_file(self, report_id: str, filename: str, target: str | os.PathLike[str] | None = None) -> bytes | str:
        path = f"/reports/file/{report_id}/{filename}"
        if target is not None:
            return self.download(path, target)
        return self.bytes("GET", path)

    def report_detail_visibility(self, visible: bool) -> Any:
        return self.json("PUT", "/reports/preferences/detail-visibility", data={"visible": visible})

    def report_pdf(self, report_id: str, target: str | os.PathLike[str], *, engine: str | None = None) -> str:
        query = {} if engine is None else {"engine": engine}
        return self.download(f"/reports/pdf/{report_id}", target, query=query)

    def wifi_status(self) -> Any:
        return self.json("GET", "/network/wifi/status")

    def wifi_scan(self) -> Any:
        return self.json("GET", "/network/wifi/scan")

    def wifi_saved(self) -> Any:
        return self.json("GET", "/network/wifi/saved")

    def wifi_connect(self, ssid: str, password: str = "") -> Any:
        return self.json("POST", "/network/wifi/connect", data={"ssid": ssid, "password": password})

    def wifi_disconnect(self) -> Any:
        return self.json("POST", "/network/wifi/disconnect", data={})

    def wifi_saved_delete(self, uuid_value: str) -> Any:
        return self.json("DELETE", f"/network/wifi/saved/{uuid_value}")

    def video_recording_start(self, selection: str) -> Any:
        return self.json("POST", "/videos/recordings/start", data={"selection": selection})

    def video_recording_stop(self) -> Any:
        return self.json("POST", "/videos/recordings/stop", data={})

    def video_recording_status(self) -> Any:
        return self.json("GET", "/videos/recordings/status")

    def video_sessions(self) -> Any:
        return self.json("GET", "/videos/sessions")

    def video_session(self, session_id: str) -> Any:
        return self.json("GET", f"/videos/sessions/{session_id}")

    def video_session_delete(self, session_id: str) -> Any:
        return self.json("DELETE", f"/videos/sessions/{session_id}")

    def video_asset_download(self, asset_id: str, target: str | os.PathLike[str]) -> str:
        return self.download(f"/videos/assets/{asset_id}/download", target)

    def video_playback_offer(self, **data: Any) -> Any:
        return self.json("POST", "/videos/playback/offer", data=data)

    def video_playback_control(self, **data: Any) -> Any:
        return self.json("POST", "/videos/playback/control", data=data)

    def video_playback_state(self, playback_id: str | None = None) -> Any:
        query = {} if playback_id is None else {"playback_id": playback_id}
        return self.json("GET", "/videos/playback/state", query=query)

    def camera_stream(self) -> bytes:
        return self.bytes("GET", "/camera/stream")

    def camera_snapshot(self) -> bytes:
        return self.bytes("GET", "/camera/snapshot")

    # Internals

    def _url(self, path: str, *, query: dict[str, Any] | None = None) -> str:
        path = path.lstrip("/")
        url = urljoin(self.base_url, path)
        if not query:
            return url
        clean = {k: v for k, v in query.items() if v is not None}
        if not clean:
            return url
        parts = urlsplit(url)
        existing = dict(parse_qsl(parts.query, keep_blank_values=True))
        existing.update({str(k): str(v) for k, v in clean.items()})
        return urlunsplit((parts.scheme, parts.netloc, parts.path, urlencode(existing), parts.fragment))

    def _headers(self, headers: dict[str, str] | None) -> dict[str, str]:
        result = {"Accept": "application/json"}
        if headers:
            result.update(headers)
        if self.token and not any(k.lower() == "authorization" for k in result):
            result["Authorization"] = f"Bearer {self.token}"
        return result

    def _send(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> HttpResponse:
        redirects = 0
        current_url = url
        current_method = method
        current_body = body
        current_headers = dict(headers)

        while True:
            response = self._send_once(current_method, current_url, current_headers, current_body, timeout)
            if response.status not in {301, 302, 303, 307, 308}:
                return response

            location = response.headers.get("location")
            if not location:
                return response
            redirects += 1
            if redirects > self.max_redirects:
                raise TransportError(f"too many redirects: {method} {url}")

            next_url = urljoin(current_url, location)
            if not self._same_origin(current_url, next_url):
                current_headers = {
                    key: value for key, value in current_headers.items() if key.lower() != "authorization"
                }
            if response.status == 303 or (response.status in {301, 302} and current_method not in {"GET", "HEAD"}):
                current_method = "GET"
                current_body = None
                current_headers = {
                    key: value for key, value in current_headers.items() if key.lower() not in {"content-type", "content-length"}
                }
            current_url = next_url

    def _send_once(
        self,
        method: str,
        url: str,
        headers: dict[str, str],
        body: bytes | None,
        timeout: float,
    ) -> HttpResponse:
        parts = urlsplit(url)
        conn_cls = HTTPSConnection if parts.scheme == "https" else HTTPConnection
        path = urlunsplit(("", "", parts.path or "/", parts.query, ""))
        conn_kwargs: dict[str, Any] = {"timeout": timeout}
        if conn_cls is HTTPSConnection and not self.verify_tls:
            conn_kwargs["context"] = ssl._create_unverified_context()
        conn = conn_cls(parts.netloc, **conn_kwargs)
        try:
            conn.request(method, path, body=body, headers=headers)
            raw = conn.getresponse()
            response = self._read_response(raw, url)
        except OSError as exc:
            raise TransportError(f"request failed: {method} {url}: {exc}") from exc
        finally:
            conn.close()
        return response

    def _same_origin(self, left: str, right: str) -> bool:
        left_parts = urlsplit(left)
        right_parts = urlsplit(right)
        return left_parts.scheme == right_parts.scheme and left_parts.netloc == right_parts.netloc

    def _read_response(self, raw: RawHTTPResponse, url: str) -> HttpResponse:
        headers = {k.lower(): v for k, v in raw.getheaders()}
        body = raw.read()
        return HttpResponse(status=raw.status, headers=headers, body=body, url=url)

    def _error_message(self, response: HttpResponse) -> str:
        try:
            payload = response.json()
        except TransportError:
            payload = None
        if isinstance(payload, dict):
            for key in ("msg", "message", "error", "detail"):
                value = payload.get(key)
                if value:
                    return f"HTTP {response.status}: {value}"
        return f"HTTP {response.status}: {response.text[:200]}"

    def _encode_multipart(
        self,
        files: dict[str, str | os.PathLike[str] | BinaryIO],
        fields: dict[str, Any] | None,
    ) -> tuple[bytes, str]:
        boundary = "navsdk-" + uuid.uuid4().hex
        chunks: list[bytes] = []
        if fields:
            for name, value in fields.items():
                chunks.extend(
                    [
                        f"--{boundary}\r\n".encode(),
                        f'Content-Disposition: form-data; name="{name}"\r\n\r\n'.encode(),
                        str(value).encode("utf-8"),
                        b"\r\n",
                    ]
                )
        for field, source in files.items():
            filename, content = self._read_file_part(source)
            content_type = mimetypes.guess_type(filename)[0] or "application/octet-stream"
            chunks.extend(
                [
                    f"--{boundary}\r\n".encode(),
                    f'Content-Disposition: form-data; name="{field}"; filename="{os.path.basename(filename)}"\r\n'.encode(),
                    f"Content-Type: {content_type}\r\n\r\n".encode(),
                    content,
                    b"\r\n",
                ]
            )
        chunks.append(f"--{boundary}--\r\n".encode())
        return b"".join(chunks), f"multipart/form-data; boundary={boundary}"

    def _read_file_part(self, source: str | os.PathLike[str] | BinaryIO) -> tuple[str, bytes]:
        if isinstance(source, (str, os.PathLike)):
            filename = os.fspath(source)
            with open(filename, "rb") as file_obj:
                return filename, file_obj.read()
        filename = getattr(source, "name", f"upload-{int(time.time())}")
        return str(filename), source.read()

    def _parse_sse_event(self, lines: list[str]) -> dict[str, Any] | str | None:
        if not lines:
            return None
        data_lines = []
        for line in lines:
            if line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if not data_lines:
            return None
        data = "\n".join(data_lines)
        try:
            return json.loads(data)
        except json.JSONDecodeError:
            return data
