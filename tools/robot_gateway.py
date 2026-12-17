#!/usr/bin/env python3
"""Per-device authenticated HTTP API and receive-only WebSockets."""
import asyncio
import base64
from contextlib import suppress
import hashlib
import hmac
import json
import math
from pathlib import Path
import re
import struct
import sqlite3
import time

from live_cloud import LiveCloud
from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

ID = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
MAX_CLOUD_BYTES = 16 * 1024 * 1024


def pointcloud_xyz(msg, limit=5000):
    """Decode PointCloud2 with row padding, field offsets and endianness."""
    width, height = int(msg["width"]), int(msg["height"])
    step, row = int(msg["point_step"]), int(msg["row_step"])
    if width < 0 or height < 0 or step <= 0 or row < width * step:
        raise ValueError("Invalid cloud layout")
    if row * height > MAX_CLOUD_BYTES:
        raise ValueError("Cloud too large")
    value = msg["data"]
    raw = base64.b64decode(value, validate=True) if isinstance(value, str) else bytes(value)
    if len(raw) < row * height:
        raise ValueError("Truncated cloud")
    fields = {f["name"]: f for f in msg["fields"]}
    specs = []
    for name in ("x", "y", "z"):
        f = fields[name]
        fmt = {7: "f", 8: "d"}[f["datatype"]]
        offset = int(f["offset"])
        if int(f.get("count", 1)) != 1 or offset < 0 or offset + struct.calcsize(fmt) > step:
            raise ValueError("Invalid XYZ field")
        specs.append((offset, struct.Struct((">" if msg.get("is_bigendian") else "<") + fmt)))
    total = width * height
    stride = max(1, math.ceil(total / limit))
    xyz = []
    for i in range(0, total, stride):
        start = (i // width) * row + (i % width) * step
        point = [fmt.unpack_from(raw, start + offset)[0] for offset, fmt in specs]
        if all(math.isfinite(v) for v in point):
            xyz.append(point)
    return dict(points=xyz, source_points=total, returned_points=len(xyz),
                sampled=stride > 1, frame_id=msg.get("header", {}).get("frame_id"),
                stamp=msg.get("header", {}).get("stamp"))


def fail(status, code, message):
    return web.json_response({"error": {"code": code, "message": message}}, status=status)


class LocalPose:
    """Use only a fresh odom->configured body TF, never a sensor's origin."""
    def __init__(self, child_frame="base_link"):
        self.child_frame = child_frame
        self.stamp = None

    def update(self, message, now=None):
        result = None
        for transform in message.get("transforms", []):
            try:
                header = transform["header"]
                if header["frame_id"].lstrip("/") != "odom" or transform["child_frame_id"].lstrip("/") != self.child_frame:
                    continue
                source_stamp = header["stamp"]
                stamp = (int(source_stamp["sec"]), int(source_stamp["nanosec"]))
                if stamp <= (0, 0) or not 0 <= stamp[1] < 1000000000 or (self.stamp and stamp <= self.stamp):
                    continue
                value = transform["transform"]
                pos = {k: float(value["translation"][k]) for k in ("x", "y", "z")}
                q = [float(value["rotation"][k]) for k in ("x", "y", "z", "w")]
                if not all(math.isfinite(v) for v in list(pos.values()) + q):
                    continue
                norm = math.sqrt(sum(v*v for v in q))
                if norm < 1e-12:
                    continue
                x, y, z, w = [v/norm for v in q]
                data = dict(pos, position=pos, orientation=dict(x=x,y=y,z=z,w=w),
                    roll=math.atan2(2*(w*x+y*z), 1-2*(x*x+y*y)),
                    pitch=math.asin(max(-1, min(1, 2*(w*y-z*x)))),
                    yaw=math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z)),
                    frame_id="odom", child_frame_id=self.child_frame,
                    stamp=source_stamp, source="tf", map_localized=False)
                self.stamp = stamp
                result = (time.monotonic() if now is None else now, data)
            except (KeyError, TypeError, ValueError, OverflowError):
                continue
        return result


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


def sdk_pose(value, source, state):
    """Normalize the two FISHNAV read APIs; distance counters alone are not a pose."""
    if not isinstance(value, dict):
        return None
    body = value.get("pose", value)
    if isinstance(body, dict):
        body = body.get("pose", body)
    if not isinstance(body, dict):
        return None
    pos = body.get("position", body)
    if not isinstance(pos, dict) or not all(finite(pos.get(k)) for k in ("x", "y")):
        return None
    point = {k: pos[k] for k in ("x", "y", "z") if finite(pos.get(k))}
    header = value.get("header")
    frame = value.get("frame_id") or (header.get("frame_id") if isinstance(header, dict) else None)
    map_id = value.get("map_id")
    ready = (state.get("ready") is True and state.get("map_id") is not None
             and (map_id is None or str(map_id) == str(state["map_id"])))
    if not frame:
        frame = "map" if ready else "unknown"
    frame = str(frame).lstrip("/")
    localized = ready and frame == "map" and value.get("map_localized") is not False
    result = dict(point, position=point, source=source, frame_id=frame,
                  map_localized=localized, map_id=state["map_id"] if localized else map_id)
    q = body.get("orientation") or value.get("quaternion")
    if not q and "qw" in value:
        q = {k: value.get("q"+k) for k in "xyzw"}
    if isinstance(q, dict) and all(finite(q.get(k)) for k in "xyzw"):
        norm = math.hypot(*(q[k] for k in "xyzw"))
        if norm > 1e-8:
            x, y, z, w = (q[k]/norm for k in "xyzw")
            result.update(orientation=dict(x=x,y=y,z=z,w=w),
                          roll=math.atan2(2*(w*x+y*z), 1-2*(x*x+y*y)),
                          pitch=math.asin(max(-1, min(1, 2*(w*y-z*x)))),
                          yaw=math.atan2(2*(w*z+x*y), 1-2*(y*y+z*z)), angle_unit="rad")
    if "orientation" not in result:
        unit = value.get("angle_unit") or value.get("yaw_unit") or "rad"
        if unit in ("deg", "degree", "degrees", "rad", "radian", "radians"):
            result.update({k: math.radians(body[k]) if unit.startswith("deg") else body[k]
                           for k in ("roll","pitch","yaw") if finite(body.get(k))})
            result["angle_unit"] = "rad"
    return result


class Gateway:
    def __init__(self, config, video):
        self.config, self.video = config, video
        self.device_id = config["device_id"]
        if not ID.fullmatch(self.device_id):
            raise ValueError("Invalid device_id")
        for key in ("api_read_key", "api_control_key"):
            if not isinstance(config.get(key), str) or len(config[key]) < 32:
                raise ValueError("Missing strong API key: " + key)
        if config["api_read_key"] == config["api_control_key"]:
            raise ValueError("Read and control keys must differ")
        self.source = "http://" + config.get("source_host", "127.0.0.1") + ":8888"
        self.nav = None
        self.nav_token = None
        self.pose_client = None
        self.login_lock = asyncio.Lock()
        self.control_lock = asyncio.Lock()
        self.sockets = set()
        self.pending = set()
        self.role = config.get("gateway_role", "combined")
        if self.role not in ("combined", "navigation", "spatial", "video"):
            raise ValueError("Unknown gateway role")
        self.cloud = LiveCloud(self.cloud_messages)
        self.cloud_slots = asyncio.Semaphore(2)
        self.db = None
        if self.role not in ("combined", "navigation"):
            return
        self.db = sqlite3.connect(config['action_store'])
        self.db.execute('CREATE TABLE IF NOT EXISTS actions (key TEXT PRIMARY KEY, fingerprint TEXT, status INTEGER, response TEXT, at REAL)')
        self.db.commit()

    def authorized(self, token, control=False):
        keys = [self.config["api_control_key"]]
        if not control:
            keys.append(self.config["api_read_key"])
        return isinstance(token, str) and token.isascii() and any(hmac.compare_digest(token, k) for k in keys)

    async def start(self, _):
        self.nav = ClientSession(timeout=ClientTimeout(total=8), trust_env=False)

    async def close(self, _):
        for ws in list(self.sockets):
            await ws.close(code=1001, message=b"Service shutting down")
        if self.pending:
            await asyncio.gather(*list(self.pending), return_exceptions=True)
        await self.cloud.close()
        if self.nav:
            await self.nav.close()
        if self.db is not None:
            self.db.close()

    async def login(self):
        async with self.login_lock:
            if self.nav_token:
                return
            try:
                credentials = json.loads(Path(self.config["nav_credentials_file"]).read_text())
                if not all(isinstance(credentials.get(k), str) and credentials[k].strip()
                           for k in ("username", "password")):
                    raise ValueError()
            except (OSError, KeyError, AttributeError, ValueError):
                raise web.HTTPServiceUnavailable(
                    text=json.dumps({"error": {"code": "navigation_credentials_missing"}}),
                    content_type="application/json") from None
            async with self.nav.post(self.source + "/api/nav/login", json=credentials) as r:
                data = await r.json()
                if r.status != 200 or not data.get("token"):
                    raise RuntimeError("Navigation authentication unavailable")
                self.nav_token = data["token"]

    async def nav_json(self, method, path, body=None, query=None):
        await self.login()
        async with self.nav.request(method, self.source + "/api/nav" + path,
                params=query, json=body, allow_redirects=False,
                headers={"Authorization": "Bearer " + self.nav_token}) as r:
            if r.status == 401:
                self.nav_token = None
            raw = bytearray()
            async for chunk in r.content.iter_chunked(65536):
                raw.extend(chunk)
                if len(raw) > 4 * 1024 * 1024:
                    return 502, {"error": {"code": "upstream_too_large"}}
            try:
                data = json.loads(raw)
            except (ValueError, UnicodeDecodeError):
                return 502, {"error": {"code": "invalid_upstream_response"}}
            status = r.status
            if status == 200 and isinstance(data, dict) and data.get("code", 0) not in (0, 200):
                status = 503 if method == "GET" else 409
            return status, data

    def envelope(self, data):
        return dict(device_id=self.device_id, received_at=time.time(), data=data)

    async def read_nav(self, request):
        name = request.match_info.get("resource")
        object_id = request.match_info.get("object_id")
        if name == "tasks":
            path = "/tasks" + ("/" + object_id if object_id else "")
        elif name == "runs":
            path = "/tasks/runs/" + (object_id or "current")
        else:
            path = "/maps/list"
        query = {"summary": "1"} if name == "maps" else {}
        if "map_id" in request.query:
            try:
                query["map_id"] = str(positive_int(request.query["map_id"]))
            except ValueError:
                return fail(400, "invalid_map_id", "map_id must be a positive integer")
        status, data = await self.nav_json("GET", path, query=query)
        return web.json_response(self.envelope(data), status=status)

    async def local_data(self, request):
        """Keep the original LAN HTTP routes while maintaining a single task writer."""
        name = request.match_info["kind"]
        port = self.config["spatial_port" if name == "pointcloud" else "navigation_port"]
        url = f"http://127.0.0.1:{int(port)}" + request.raw_path
        forward = ("Authorization", "Content-Type", "Idempotency-Key")
        headers = {k: request.headers[k] for k in forward if k in request.headers}
        async with self.nav.request(request.method, url, headers=headers,
                data=await request.read(), allow_redirects=False, timeout=ClientTimeout(total=125)) as source:
            allowed = ("Content-Type", "X-Device-ID", "Idempotency-Replayed")
            result = web.StreamResponse(status=source.status,
                headers={k: source.headers[k] for k in allowed if k in source.headers})
            await result.prepare(request)
            async for chunk in source.content.iter_chunked(65536):
                await result.write(chunk)
            await result.write_eof()
            return result

    async def cloud_publishers(self):
        """Only an explicit, successful empty ROS graph reply proves a missing publisher."""
        topic = self.config.get("pointcloud_topic", "/livox/lidar")
        async with self.nav.ws_connect(self.source + "/api/rt", max_msg_size=65536) as ws:
            await ws.send_json(dict(op="call_service", service="/rosapi/publishers",
                                    id="cloud-source", args={"topic": topic}))
            reply = await ws.receive_json(timeout=1)
            if reply.get("id") == "cloud-source" and reply.get("result") is True:
                return reply.get("values", {}).get("publishers")
        return None

    async def diagnostics(self, request):
        service = request.match_info["component"]
        state = "unavailable"
        if service == "video":
            if self.video.state == "idle":
                state = "idle"
            elif self.video.jpeg and time.monotonic() - self.video.at < 2:
                state = "online"
        elif service == "navigation":
            status, data = await self.nav_json("GET", "/tasks/runs/current")
            if status == 200 and isinstance(data, dict) and data.get("code") in (0, 200):
                state = "online"
        elif service == "pointcloud":
            try:
                publishers = await asyncio.wait_for(self.cloud_publishers(), 1.2)
            except Exception:
                publishers = None  # Some controllers support subscriptions only.
            if publishers == []:
                return web.json_response(self.envelope({"service": service, "state": "no_publisher"}),
                    headers={"X-Device-ID": self.device_id, "X-Service-State": "no_publisher"})
            response = await self.pointcloud(request)
            if response.status == 200:
                state = "online"
            elif response.status != 503:
                return response
        elif service == "telemetry":
            async with self.nav.ws_connect(self.source + "/api/rt", max_msg_size=65536) as src:
                await src.send_json(dict(op="subscribe", topic="/bms_soc", queue_length=1))
                deadline = time.monotonic() + 3
                try:
                    while time.monotonic() < deadline:
                        msg = await src.receive_json(timeout=max(.01, deadline-time.monotonic()))
                        if (msg.get("op") == "publish" and msg.get("topic") == "/bms_soc"
                                and msg.get("msg", {}).get("data") is not None):
                            state = "online"
                            break
                except asyncio.TimeoutError:
                    pass
        return web.json_response(self.envelope({"service": service, "state": state}),
                                 headers={"X-Device-ID": self.device_id, "X-Service-State": state})

    async def capabilities(self, request):
        return web.json_response(dict(device_id=self.device_id, api_version=1, gateway_role=self.role,
            http=["pointcloud", "maps", "tasks", "tasks/runs/current"],
            websocket=["telemetry", "video"],
            task_actions=["create", "program", "run", "pause", "resume", "cancel"],
            video_encoding="binary JPEG; one complete JPEG per WebSocket message",
            live_pointcloud_topic=self.config.get("pointcloud_topic", "/livox/lidar")))

    async def mutate(self, request):
        task = asyncio.create_task(self._mutate(request))
        self.pending.add(task)
        task.add_done_callback(self.pending.discard)
        return await asyncio.shield(task)

    async def _mutate(self, request):
        key = request.headers.get("Idempotency-Key", "")
        if not re.fullmatch(r"[A-Za-z0-9_-]{8,80}", key):
            return fail(400, "idempotency_key_required", "Supply an 8-80 character Idempotency-Key")
        try:
            body = await request.json()
        except (ValueError, UnicodeDecodeError):
            return fail(400, "invalid_json", "JSON object required")
        if not isinstance(body, dict):
            return fail(400, "invalid_json", "JSON object required")
        resource = request.match_info.get("resource", "tasks")
        object_id = request.match_info.get("object_id")
        action = request.match_info.get("action")
        if resource == "runs":
            path = "/tasks/runs/" + object_id + "/" + action
        else:
            path = "/tasks" + ("/" + object_id if object_id else "") + ("/" + action if action else "")
        if action in ("pause", "resume", "cancel") and body:
            return fail(400, "unexpected_body", "This action accepts an empty JSON object")
        fingerprint = hashlib.sha256((request.method + path + json.dumps(body, sort_keys=True)).encode()).hexdigest()
        async with self.control_lock:
            now = time.time()
            self.db.execute('DELETE FROM actions WHERE at < ?', (now - 86400,))
            previous = self.db.execute('SELECT fingerprint,status,response FROM actions WHERE key=?', (key,)).fetchone()
            if previous:
                old_fingerprint, status, response = previous
                if old_fingerprint != fingerprint:
                    return fail(409, "idempotency_conflict", "Key already used for another request")
                return web.json_response(json.loads(response), status=status, headers={"Idempotency-Replayed": "true"})
            unknown = dict(device_id=self.device_id, error=dict(code="outcome_unknown",
                message="Query current run before any new command; request may have reached device"))
            self.db.execute('INSERT INTO actions VALUES (?,?,?,?,?)',
                (key, fingerprint, 502, json.dumps(unknown), now))
            self.db.commit()
            try:
                status, raw = await self.nav_json(request.method, path, body=body)
                data = self.envelope(raw)
            except Exception:
                status = 502
                data = dict(device_id=self.device_id, error=dict(code="outcome_unknown",
                    message="Request outcome unknown; query current run before any new command"))
            self.db.execute('UPDATE actions SET status=?,response=? WHERE key=?',
                (status, json.dumps(data), key))
            self.db.commit()
            return web.json_response(data, status=status)

    async def cloud_messages(self):
        topic = self.config.get("pointcloud_topic", "/livox/lidar")
        async with self.nav.ws_connect(self.source + "/api/rt",
                max_msg_size=MAX_CLOUD_BYTES * 2, heartbeat=10) as ws:
            await ws.send_json(dict(op="subscribe", topic=topic, queue_length=1, throttle_rate=500))
            while True:
                data = await ws.receive_json(timeout=7)
                if data.get("op") == "publish" and data.get("topic") == topic:
                    yield data["msg"]

    async def pointcloud(self, request):
        try:
            limit = positive_int(request.query.get("max_points", "5000"))
            if limit > 20000:
                raise ValueError()
        except ValueError:
            return fail(400, "invalid_max_points", "max_points must be between 1 and 20000")
        if self.cloud_slots.locked():
            return fail(429, "pointcloud_busy", "At most two cloud snapshots at once")
        async with self.cloud_slots:
            try:
                msg, at = await self.cloud.get()
                data = await asyncio.to_thread(pointcloud_xyz, msg, limit)
                age = time.monotonic() - at
                if age >= self.cloud.fresh or not data["points"]:
                    raise asyncio.TimeoutError()
                data["age_s"] = round(age, 3)
                return web.json_response(self.envelope(data))
            except asyncio.TimeoutError:
                return fail(503, "pointcloud_unavailable", "No live cloud received; no sensor is started automatically")
            except (ValueError, KeyError, TypeError, struct.error):
                return fail(502, "invalid_pointcloud", "Unsupported or malformed PointCloud2")

    async def map_cloud(self, request):
        await self.login()
        path = "/api/nav/maps/" + request.match_info["object_id"] + "/3d_map"
        async with self.nav.get(self.source + path, allow_redirects=False,
                headers={"Authorization": "Bearer " + self.nav_token},
                timeout=ClientTimeout(total=120)) as r:
            if r.status != 200:
                if r.status == 401:
                    self.nav_token = None
                return fail(r.status if 400 <= r.status < 600 else 502, "map_unavailable", "Map cloud unavailable")
            response = web.StreamResponse(headers={"Content-Type": r.headers.get("Content-Type", "application/octet-stream"),
                "X-Device-ID": self.device_id, "Cache-Control": "no-store"})
            await response.prepare(request)
            async for chunk in r.content.iter_chunked(65536):
                await asyncio.wait_for(response.write(chunk), 5)
            await response.write_eof()
            return response

    async def authenticate_ws(self, request):
        ws = web.WebSocketResponse(heartbeat=15, max_msg_size=4096)
        await ws.prepare(request)
        if len(self.sockets) >= 12:
            await ws.close(code=4429, message=b"Connection limit")
            return ws, False
        self.sockets.add(ws)
        try:
            msg = await ws.receive_json(timeout=5)
            if not isinstance(msg, dict) or msg.get("type") != "auth" or not self.authorized(msg.get("token")):
                raise ValueError()
        except (ValueError, TypeError, asyncio.TimeoutError):
            await ws.close(code=4401, message=b"Authentication required")
            self.sockets.discard(ws)
            return ws, False
        await ws.send_json(dict(type="ready", device_id=self.device_id, api_version=1))
        return ws, True

    async def video_ws(self, request):
        ws, ok = await self.authenticate_ws(request)
        if not ok:
            return ws
        acquired = False
        tasks = []
        async def send():
            seq = 0
            while not ws.closed:
                seq, jpeg = await self.video.next_frame(after=seq, timeout=40 if seq == 0 else 8)
                await asyncio.wait_for(ws.send_bytes(jpeg), 3)
        try:
            await self.video.acquire()
            acquired = True
            task = asyncio.create_task(send())
            reader = asyncio.create_task(reject_ws_commands(ws))
            tasks = [task, reader]
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks:
                t.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if acquired:
                self.video.release()
            self.sockets.discard(ws)
            await ws.close()
        return ws

    async def pose_snapshot(self, latest):
        async def read(path):
            try:
                if self.pose_client is not None:
                    await self.login()
                    client = self.pose_client(base_url=self.source + "/api/nav", timeout=2)
                    client.token = self.nav_token
                    methods = {"/nav/state": client.nav_state,
                               "/status/current_pose": client.status_current_pose,
                               "/nav/current_position": client.nav_current_position}
                    response = await asyncio.to_thread(methods[path])
                    if response.get("code") == 401:
                        self.nav_token = None
                    if response.get("code") not in (0, 200):
                        return {}
                else:
                    status, response = await asyncio.wait_for(self.nav_json("GET", path), 2)
                    if status != 200:
                        return {}
                data = response.get("data") if isinstance(response, dict) else None
                return data if isinstance(data, dict) else {}
            except Exception as error:
                if getattr(error, "status", None) == 401:
                    self.nav_token = None
                return {}

        state, sdk = await asyncio.gather(read("/nav/state"), read("/status/current_pose"))
        at = time.monotonic()
        if state:
            latest["localization"] = (at, {k: state.get(k) for k in
                ("map_id", "phase", "ready", "localization", "error", "running")})
        else:
            latest.pop("localization", None)
        counters = {k: sdk[k] for k in ("boot_distance_m", "system_distance_m",
                    "distance_traveled_m", "navigation_distance_m") if finite(sdk.get(k))}
        if counters:
            latest["mileage"] = (at, counters)
        else:
            latest.pop("mileage", None)
        for name in ("map_pose", "sdk_pose"):
            latest.pop(name, None)
        for source in ("status_current_pose", "nav_current_position"):
            value = sdk if source == "status_current_pose" else await read("/nav/current_position")
            stamp = value.get("time")
            if finite(stamp) and stamp > 1e9:
                age = time.time() - stamp / (1000 if stamp > 1e12 else 1)
                if not -1 <= age < 3:
                    continue
            else:
                age = 0
            pose = sdk_pose(value, source, state)
            if pose is not None:
                key = "map_pose" if pose["map_localized"] else "sdk_pose"
                latest[key] = (time.monotonic() - max(0, age), pose)
                return

    async def telemetry_ws(self, request):
        ws, ok = await self.authenticate_ws(request)
        if not ok:
            return ws
        latest = {}
        local_pose = LocalPose(self.config.get("pose_child_frame", "base_link"))
        topics = {"/bms_soc": "battery", "/bms_charging": "charging",
                  "/tf": "transforms", "/rtk/fix": "gnss"}
        async def receive():
            while not ws.closed:
                try:
                    async with self.nav.ws_connect(self.source + "/api/rt",
                            max_msg_size=2 * 1024 * 1024, heartbeat=10) as src:
                        for topic in topics:
                            await src.send_json(dict(op="subscribe", topic=topic, queue_length=1, throttle_rate=0 if topic == "/tf" else 500))
                        async for m in src:
                            if m.type == WSMsgType.TEXT:
                                d = json.loads(m.data)
                                if d.get("op") == "publish" and d.get("topic") in topics:
                                    latest[topics[d["topic"]]] = (time.monotonic(), d.get("msg"))
                                    if d["topic"] == "/tf":
                                        pose = local_pose.update(d.get("msg", {}))
                                        if pose is not None:
                                            latest["local_pose"] = pose
                except Exception:
                    await asyncio.sleep(2)
        async def position():
            while not ws.closed:
                await self.pose_snapshot(latest)
                await asyncio.sleep(1)
        async def send():
            seq = 0
            while not ws.closed:
                latest.pop("pose", None)
                for candidate in ("map_pose", "local_pose", "sdk_pose"):
                    if candidate in latest and time.monotonic() - latest[candidate][0] < 3:
                        latest["pose"] = latest[candidate]
                        break
                channels = {}
                for name in ("battery", "charging", "pose", "map_pose", "local_pose", "sdk_pose", "mileage", "localization", "transforms", "gnss"):
                    at, data = latest.get(name, (None, None))
                    age = time.monotonic() - at if at is not None else None
                    fresh = age is not None and age < 3
                    channels[name] = dict(available=fresh, age_s=round(age, 3) if age is not None else None,
                        data=data if fresh else None)
                seq += 1
                await asyncio.wait_for(ws.send_json(dict(type="telemetry", device_id=self.device_id,
                    sequence=seq, timestamp=time.time(), channels=channels)), 3)
                await asyncio.sleep(.5)
        tasks = [asyncio.create_task(fn()) for fn in (receive, position, send)]
        reader = asyncio.create_task(reject_ws_commands(ws))
        try:
            await asyncio.wait(tasks + [reader], return_when=asyncio.FIRST_COMPLETED)
        finally:
            for t in tasks + [reader]:
                t.cancel()
            await asyncio.gather(*tasks, reader, return_exceptions=True)
            self.sockets.discard(ws)
            await ws.close()
        return ws


async def reject_ws_commands(ws):
    async for msg in ws:
        if msg.type in (WSMsgType.TEXT, WSMsgType.BINARY):
            await ws.close(code=4400, message=b"Read-only stream")


def positive_int(value):
    if not isinstance(value, str) or not re.fullmatch(r"[1-9][0-9]{0,9}", value):
        raise ValueError("positive integer required")
    return int(value)


def install(application, config, video):
    gateway = Gateway(config, video)
    prefix = "/api/dogs/" + gateway.device_id

    @web.middleware
    async def guard(request, handler):
        if not request.path.startswith("/api/"):
            return await handler(request)
        if not request.path.startswith(prefix + "/"):
            return fail(404, "unknown_device", "Unknown device")
        if request.method == "OPTIONS":
            return web.Response(status=204, headers=cors_headers())
        is_ws = request.path in (prefix + "/ws/video", prefix + "/ws/telemetry")
        if not is_ws:
            auth = request.headers.get("Authorization", "")
            token = auth[7:] if auth.startswith("Bearer ") else ""
            if not gateway.authorized(token, control=request.method not in ("GET", "HEAD")):
                return fail(401, "unauthorized", "Valid device-scoped bearer token required")
        try:
            response = await handler(request)
        except web.HTTPException as e:
            response = e
        except Exception:
            response = fail(502, "upstream_unavailable", "Device data source unavailable")
        if not response.prepared:
            response.headers.update(cors_headers())
        return response

    application.middlewares.append(guard)
    async def prepare(request, response):
        if request.path.startswith("/api/"):
            response.headers.update(cors_headers())
    application.on_response_prepare.append(prepare)
    application.on_startup.append(gateway.start)
    application.on_cleanup.append(gateway.close)
    r = application.router
    r.add_get(prefix + "/capabilities", gateway.capabilities)
    if gateway.role in ("combined", "spatial"):
        r.add_get(prefix + "/diagnostics/{component:pointcloud|telemetry}", gateway.diagnostics)
        r.add_get(prefix + "/pointcloud", gateway.pointcloud)
        r.add_get(prefix + "/ws/telemetry", gateway.telemetry_ws)
    if gateway.role in ("combined", "video"):
        r.add_get(prefix + "/diagnostics/{component:video}", gateway.diagnostics)
        r.add_get(prefix + "/ws/video", gateway.video_ws)
    if gateway.role in ("combined", "navigation"):
        r.add_get(prefix + "/diagnostics/{component:navigation}", gateway.diagnostics)
        r.add_get(prefix + "/{resource:maps}", gateway.read_nav)
        r.add_get(prefix + "/maps/{object_id:[1-9][0-9]{0,9}}/pointcloud", gateway.map_cloud)
        r.add_get(prefix + "/{resource:tasks}", gateway.read_nav)
        r.add_get(prefix + "/tasks/{resource:runs}/current", gateway.read_nav)
        r.add_get(prefix + "/tasks/{resource:runs}/{object_id:[1-9][0-9]{0,9}}", gateway.read_nav)
        r.add_get(prefix + "/{resource:tasks}/{object_id:[1-9][0-9]{0,9}}", gateway.read_nav)
        r.add_post(prefix + "/{resource:tasks}", gateway.mutate)
        r.add_put(prefix + "/{resource:tasks}/{object_id:[1-9][0-9]{0,9}}/{action:program}", gateway.mutate)
        r.add_post(prefix + "/{resource:tasks}/{object_id:[1-9][0-9]{0,9}}/{action:run|cancel}", gateway.mutate)
        r.add_post(prefix + "/tasks/{resource:runs}/{object_id:[1-9][0-9]{0,9}}/{action:pause|resume}", gateway.mutate)
    if gateway.role == "video":
        r.add_get(prefix + "/ws/telemetry", gateway.telemetry_ws)
        for suffix in ("", "/{rest:.*}"):
            r.add_route("*", prefix + "/{kind:pointcloud|maps|tasks}" + suffix, gateway.local_data)
    return gateway


def cors_headers():
    return {"Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Headers": "Authorization, Content-Type, Idempotency-Key",
            "Access-Control-Allow-Methods": "GET, POST, PUT, OPTIONS",
            "Access-Control-Expose-Headers": "X-Device-ID, Idempotency-Replayed",
            "Cache-Control": "no-store"}
