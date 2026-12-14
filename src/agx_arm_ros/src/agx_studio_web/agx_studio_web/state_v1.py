"""Offline Web v1 adapter. No listener, robot imports, auth or command handling.

The eventual host must authenticate and authorize each request/subscription first.
Call from one event loop. Producers supply trusted per-source observation times
in the current Jetson boot. Consumers pull changes at their own display rate.
"""
from collections import deque
from contextlib import contextmanager
from copy import deepcopy
import json
import re
import time
from urllib.parse import parse_qs, urlsplit

CONFIG = "/api/v1/config"
STATE = "/api/v1/state"
SOCKET = "/ws/v1/state"
PREFIX = "/robot/v1/"
# Only display topics. In particular, latest also exists on some *input* topics.
FIELDS = {
    "arm/state": "ready reason stop_pending mode mode_fresh session_state boot_ready fault",
    "arm/feedback": "tcp joint_names position_rad velocity_rad_s",
    "arm/events": "event",
    "gripper/state": "width_mm busy event",
    "chassis/state": "active nav_state localized fault",
    "vision/valves": "camera_frame image_stamp_ns detections",
    "task/state": "task_id phase step reason",
    "media/status": "stream fps dropped viewers",
    "diagnostics": "module revision metric value unit",
}
EVENTS = {"arm/events", "task/state"}
MODULES = sorted({path.split("/")[0] for path in FIELDS})
IDENT = re.compile(r"[A-Za-z0-9_.-]{1,100}")
MAX_AGE = 2**32 - 1
NS_PER_MS = 1_000_000


def _id(value):
    if not isinstance(value, str) or not IDENT.fullmatch(value):
        raise ValueError("invalid identifier")
    return value


def _u64(value):
    if type(value) is not int or not 0 <= value < 2**64:
        raise ValueError("expected uint64")
    return str(value)


def _modules(names):
    if not isinstance(names, list) or not names or any(x not in MODULES for x in names):
        raise ValueError("unknown display module")
    return frozenset(names)


def _project(topic, data):
    """Project trusted v1 payloads; never pass through arbitrary host attributes."""
    out = {k: deepcopy(data[k]) for k in FIELDS[topic].split()}
    if "event" in out:
        event = out["event"]
        out["event"] = {k: event[k] for k in ("session", "client", "phase", "reason")}
        out["event"]["seq"] = _u64(event["seq"])
    for k in ("image_stamp_ns", "dropped"):
        if k in out:
            out[k] = _u64(out[k])
    if topic == "task/state":
        _id(out["task_id"])
    if topic == "arm/feedback":
        pose = out["tcp"]
        out["tcp"] = {k: pose[k] for k in ("position_m", "orientation_xyzw", "frame_id")}
    if topic == "vision/valves":
        out["detections"] = [
            {k: valve[k] for k in ("bbox_xywh_px", "score", "has_depth", "center_m")}
            for valve in out["detections"]
        ]
    json.dumps(out, allow_nan=False)
    return out


def _series(topic, data):
    if topic == "media/status":
        return _id(data["stream"])
    if topic == "diagnostics":
        return _id(data["module"]) + "/" + _id(data["metric"])
    return ""


def _header(header, now):
    stamp = header["observed_ns"]
    observed = _u64(stamp)
    age = header["age_ms"]
    known = type(age) is int and 0 <= age < MAX_AGE and 0 < stamp <= now
    age = max(age, (now - stamp) // NS_PER_MS) if known else MAX_AGE
    return dict(source=_id(header["source"]), instance=_id(header["instance"]),
                seq=_u64(header["seq"]), observed_ns=observed,
                valid=header["valid"] is True and age < MAX_AGE, age_ms=min(age, MAX_AGE))


class StateAdapter:
    """One shared cache, no per-viewer sampling or task progression."""

    def __init__(self, clock=time.monotonic_ns, *, task_status=None):
        self.clock = clock
        # Optional bounded pure Task.status lookup, never DogOps.poll.
        self.task_status = task_status
        self._streams = {}
        self._retired = set()

    def publish(self, topic, header, data):
        if topic not in FIELDS:
            raise ValueError("not a display topic")
        now = self.clock()
        h = _header(header, now)
        instance = h["instance"]
        key = (topic, h["source"], _series(topic, data))
        if (key, instance) in self._retired:
            return False
        history = self._streams.get(key)
        if history:
            previous = history[-1][1]["header"]
            if instance == previous["instance"] and int(h["seq"]) <= int(previous["seq"]):
                return False
        entry = {
            "path": PREFIX + topic, "series": key[2], "header": h,
            "data": _project(topic, data),
        }
        if history and previous["instance"] != instance:
            self._retired.add((key, previous["instance"]))
            history.clear()
        if history is None:
            history = self._streams[key] = deque(maxlen=16 if topic in EVENTS else 1)
        history.append((now, entry))
        return True

    def _read(self, modules, cursors=None):
        now = self.clock()
        for key, history in self._streams.items():
            topic = key[0]
            if topic.split("/")[0] not in modules:
                continue
            cursor = cursors.get(key) if cursors is not None else None
            # Snapshots give the current value, not a replay of past events.
            for received, item in (history if cursor else [history[-1]]):
                h = item["header"]
                if cursor and cursor[0] == h["instance"] and int(h["seq"]) <= cursor[1]:
                    continue
                age = h["age_ms"] + max(0, now - received) // NS_PER_MS
                kind = "snapshot" if not cursor else "event" if topic in EVENTS else "update"
                yield dict(item, type=kind, data=deepcopy(item["data"]),
                           header=dict(h, age_ms=min(MAX_AGE, age), valid=h["valid"] and age < MAX_AGE))

    def http(self, method, target):
        """Return (status, JSON body). Host adds existing auth, audit and no-store."""
        if method != "GET":
            return 405, {"ok": False}
        url = urlsplit(target)
        if url.netloc or url.scheme or url.fragment:
            return 400, {"ok": False}
        if url.path == CONFIG and not url.query:
            return 200, dict(version="1.0.0", modules=list(MODULES), state_ws=SOCKET)
        if url.path != STATE:
            return 404, {"ok": False}
        try:
            q = parse_qs(url.query, keep_blank_values=True, strict_parsing=True,
                         max_num_fields=2) if url.query else {}
            if q.keys() - {"modules", "task_id"} or any(len(v) != 1 for v in q.values()):
                raise ValueError
            selected = _modules(q["modules"][0].split(",") if "modules" in q else MODULES)
            task_id = _id(q["task_id"][0]) if "task_id" in q else None
            if task_id and selected != {"task"}:
                raise ValueError
        except ValueError:
            return 400, {"ok": False}
        body = dict(version="1.0.0")
        if task_id:
            if not self.task_status:
                return 503, {"ok": False}
            try:
                result = self.task_status(task_id)
                h = _header(result["header"], self.clock())
                if not h["valid"] or result["task_id"] != task_id:
                    return 502, {"ok": False}
                body["task"] = dict(header=h, task_id=task_id, phase=result["phase"],
                                    reason=result["reason"])
            except (LookupError, OSError, ValueError, TypeError):
                return 503, {"ok": False}
        body["items"] = list(self._read(selected))
        return 200, body

    def subscribe(self, path, request):
        if (path != SOCKET or not isinstance(request, dict)
                or set(request) != {"type", "modules"} or request["type"] != "subscribe"):
            raise ValueError("read-only subscription required")
        return Subscription(self, _modules(request["modules"]))


class Subscription:
    def __init__(self, adapter, modules):
        self._adapter = adapter
        self._modules = modules
        self._cursors = {}
        self._initial = True

    def pull(self):
        """Call once after subscribe, then only when writable. Drop on disconnect."""
        items = list(self._adapter._read(self._modules, self._cursors))
        for item in items:
            h = item["header"]
            key = item["path"][len(PREFIX):], h["source"], item["series"]
            self._cursors[key] = h["instance"], int(h["seq"])
        kind = "snapshot" if self._initial else "update"
        self._initial = False
        return dict(version="1.0.0", type=kind, items=items)


class MediaView:
    """Web demand only. CameraMedia.get runs on the HTTP worker, never on the state loop."""

    def __init__(self, camera, stream_status):
        self._camera = camera
        self.stream_status = stream_status
        self._views = {}

    @contextmanager
    def subscribe(self, stream, *, live=False):
        if stream not in ("color", "valve", "panel"):
            raise ValueError("unknown camera")
        handle = object()
        self._views[handle] = (stream, live)
        try:
            yield handle
        finally:
            self.unsubscribe(handle)

    def unsubscribe(self, handle):
        self._views.pop(handle, None)

    def latest_frame(self, handle):
        stream, live = self._views[handle]
        return self._camera.get(stream, live=live)

    def photo_frame(self, stream):
        if stream not in ("color", "valve"):
            raise ValueError("unknown photo source")
        return self._camera.get(stream)
