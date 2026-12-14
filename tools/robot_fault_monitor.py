#!/usr/bin/env python3
"""Read-only chassis fault recorder. Never publishes ROS or retries motion."""
import argparse
from contextlib import closing
import asyncio
import hmac
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
import time
import uuid

from aiohttp import ClientSession, ClientTimeout, WSMsgType, web

TOPICS = ("/bms_soc", "/bms_state", "/joy_cmd_mux/estop_status",
          "/nav_serial_status", "/nav_event", "/rosout", "/cmd_vel",
          "/cmd_vel_raw", "/joy", "/bluetooth_remote_controller/joy")
SECRET = re.compile(r"password|passwd|token|secret|authorization|cookie|credential|密码|口令", re.I)
GUIDES = {
    "audit_unavailable": "部分操作审计日志无法读取。请核对来源和文件权限，期间的姿态请求记录可能不完整。",
    "collector_link": "监测连接中断。正在自动重连；保持停止操作，确认底盘供电与网络。连接恢复不代表可以运动。",
    "telemetry_stale": "电池遥测中断。检查底盘驱动与通信；不要根据旧电量判断设备正常。",
    "nav_unavailable": "厂家状态接口不可用。检查底盘服务；恢复后先核对急停与实物姿态。",
    "driver_unavailable": "底盘驱动未运行或状态不可读。现场确认停稳后再人工处理，监测器不会重启驱动。",
    "estop": "急停反馈已触发。先排除现场风险，再由现场人员解除；本系统不自动解除急停。",
    "battery_low": "电量低于预警阈值。先停稳并检查充电；该阈值不是厂家保护阈值。",
    "battery_critical": "电量低于严重预警阈值。停止继续作业，现场检查供电；不会自动站立或趴卧。",
    "recorder_stale": "底盘记录器未及时更新。监测进程会自动重连或重启自身；不重启底盘控制程序。",
}
CAPABILITIES = {
    "physical_posture": False,
    "leg_motor_fault_codes": False,
    "note": "当前 SDK 未提供可靠的站立/趴卧实物反馈及腿部故障码。任务完成不等于实物动作完成；不能保证识别每一次突然趴卧。",
}
def clean(value, depth=0):
    if depth > 12:
        return "[depth limit]"
    if isinstance(value, dict):
        return {str(k)[:80]: ("[redacted]" if SECRET.search(str(k)) else clean(v, depth+1))
                for k, v in list(value.items())[:48]}
    if isinstance(value, (list, tuple)):
        return [clean(v, depth+1) for v in value[:100]]
    if isinstance(value, str):
        return "[redacted sensitive entry]" if SECRET.search(value) else value[:1200]
    if isinstance(value, float) and not math.isfinite(value):
        return None
    return value if value is None or isinstance(value, (int, float, bool)) else str(type(value).__name__)

def compact(value):
    return json.dumps(clean(value), ensure_ascii=False, allow_nan=False)

class Store:
    def __init__(self, path, source, boot_id, event_limit=10000, sample_limit=17280):
        self.db = sqlite3.connect(path)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY, wall REAL, mono REAL, kind TEXT, body TEXT);
            CREATE TABLE IF NOT EXISTS samples(id INTEGER PRIMARY KEY, wall REAL, body TEXT);
            CREATE TABLE IF NOT EXISTS meta(key TEXT PRIMARY KEY, value TEXT);
        """)
        self.event_limit, self.sample_limit = event_limit, sample_limit
        self.source, self.boot_id = source, boot_id
        self.store_id = self.get("store_id") or uuid.uuid4().hex
        self.put("store_id", self.store_id)
        previous = self.get("boot_id")
        self.event("host_boot" if previous != boot_id else "recorder_restart",
                   {"previous_boot_id": previous, "boot_id": boot_id,
                    "message": "首次记录" if previous is None else "主机启动标识变化" if previous != boot_id else "记录器重新启动"})
        self.put("boot_id", boot_id)

    def get(self, key):
        r = self.db.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(r[0]) if r else None

    def put(self, key, value):
        self.db.execute("INSERT OR REPLACE INTO meta VALUES (?,?)", (key, compact(value)))
        self.db.commit()

    def event(self, kind, body):
        self.db.execute("INSERT INTO events(wall,mono,kind,body) VALUES (?,?,?,?)",
                        (time.time(), time.monotonic(), kind, compact({**body, "recorder_source": self.source, "recorder_boot_id": self.boot_id})))
        self.db.execute("DELETE FROM events WHERE id <= COALESCE((SELECT id FROM events ORDER BY id DESC LIMIT 1 OFFSET ?),0)", (self.event_limit,))
        self.db.commit()

    def sample(self, body):
        self.db.execute("INSERT INTO samples(wall,body) VALUES (?,?)", (time.time(), compact(body)))
        self.db.execute("DELETE FROM samples WHERE id <= COALESCE((SELECT id FROM samples ORDER BY id DESC LIMIT 1 OFFSET ?),0)", (self.sample_limit,))
        self.db.commit()

    def recent(self, limit=100):
        return [dict(id=r[0], time=r[1], monotonic=r[2], kind=r[3], data=json.loads(r[4]))
                for r in self.db.execute("SELECT id,wall,mono,kind,body FROM events ORDER BY id DESC LIMIT ?", (limit,))]

class Health:
    def __init__(self, store):
        self.store = store
        self.active = store.get("active_faults") or {}
        self.streak = {}

    def observe(self, code, bad, evidence=None, count=3):
        if bad is None:
            self.streak.pop(code, None)
            return  # Unknown never clears an existing fault.
        old, n = self.streak.get(code, (None, 0))
        n = n+1 if old == bad else 1
        self.streak[code] = bad, n
        if n < count:
            return
        if bad and code not in self.active:
            item = dict(code=code, since=time.time(), guidance=GUIDES[code], evidence=clean(evidence))
            self.active[code] = item
            self.store.event("fault", item)
            self.store.put("active_faults", self.active)
        elif not bad and code in self.active:
            self.active.pop(code)
            self.store.event("recovered", dict(code=code, message="该监测信号已恢复；未执行任何运动或清错", evidence=clean(evidence)))
            self.store.put("active_faults", self.active)

def previous_web_audit(marker):
    """Check the retained inode by metadata only, never replay its records."""
    try:
        info = marker.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_size > 4096:
            return "UnverifiedPreviousWebLog"
        old = Path(marker.read_text(encoding="utf-8").strip())
        if (not old.is_absolute() or old.name != "web-posture.pre-reopen"
                or not old.parent.name.startswith("health-repair.")
                or old.parent.parent != marker.parent.parent.resolve()
                or not stat.S_ISDIR(old.parent.lstat().st_mode)):
            return "UnverifiedPreviousWebLog"
        previous = old.lstat()
        if not stat.S_ISREG(previous.st_mode):
            return "UnverifiedPreviousWebLog"
        if previous.st_size:
            return "PendingPreviousWebLog"
    except (OSError, ValueError, RuntimeError):
        return "UnverifiedPreviousWebLog"
    return None


class JsonTail:
    """Persist offsets, handle truncation/rotation, never import old logs as new commands."""
    def __init__(self, store, path, name):
        self.store, self.path, self.name = store, Path(path), name
    def poll(self):
        key = "tail_"+self.name
        saved = self.store.get(key)
        problem = None
        # Pin the same inode for the cursor and read, including during rotation.
        # Only isolate failures of the input file. Store failures must propagate.
        try:
            with self.path.open("rb") as f:
                st = os.fstat(f.fileno())
                # A pre-created log isn't live until nginx has reopened it.
                marker = self.path.with_suffix(".reopen")
                if self.name == "web" and (marker.exists() or marker.is_symlink()):
                    import pwd
                    if st.st_uid != pwd.getpwnam("www-data").pw_uid:
                        return "AwaitingNginxReopen"
                    # Keep reading the new stream even if the old one needs review.
                    problem = previous_web_audit(marker)
                if saved is not None:
                    offset = saved[1] if saved[0] == st.st_ino and saved[1] <= st.st_size else 0
                    f.seek(offset)
                    raw = f.read(65536)
        except (PermissionError, FileNotFoundError) as exc:
            return type(exc).__name__
        if saved is None:
            self.store.put(key, [st.st_ino, st.st_size])
            return problem
        complete = raw.rfind(b"\n")+1
        if not complete:
            if len(raw) == 65536:
                self.store.event("log_gap", {"source": self.name, "message": "跳过超长日志行"})
                self.store.put(key, [st.st_ino, offset+len(raw)])
            elif saved != [st.st_ino, offset]:
                # Commit rotation/truncation without consuming an incomplete line.
                self.store.put(key, [st.st_ino, offset])
            return problem
        for line in raw[:complete].replace(b"\x00", b"").splitlines():
            try:
                r = json.loads(line)
                if not isinstance(r, dict):
                    continue
            except (ValueError, UnicodeError):
                continue
            if r.get("cmd") == "posture" or (r.get("event") == "chassis_http_request" and r.get("posture") in ("stand","sit")) or r.get("event") in ("trigger", "accepted", "unconfirmed_or_rejected"):
                self.store.event("posture_request", {"source": self.name, "record": r, "physical_verified": False})
        self.store.put(key, [st.st_ino, offset+complete])
        return problem

class Monitor:
    def __init__(self, config):
        self.c = config
        self.directory = Path(config["directory"])
        self.directory.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.store = Store(str(self.directory/"evidence.sqlite"), config["role"],
                           Path("/proc/sys/kernel/random/boot_id").read_text().strip())
        self.health = Health(self.store)
        self.latest = {}
        self.ws_up = False
        self.nav_ok = None
        self.driver_ok = None
        self.nav_token = None
        self.current = {"initializing": True}
        self.updated_mono = None
        self.last_report = None
        self.tasks = []
        self.tails = [JsonTail(self.store, p, name) for name,p in config.get("tails", {}).items()]
        self.last_log = {}
        self.nav_errors = 0

    async def request_json(self, session, method, url, **kw):
        # All callers use constant read endpoints, except authentication.
        if method != "GET" and not (method == "POST" and url.endswith("/api/nav/login")):
            raise ValueError("Monitor is read-only")
        async with session.request(method, url, allow_redirects=False, **kw) as r:
            if r.status == 401:
                self.nav_token = None
            r.raise_for_status()
            raw = bytearray()
            async for chunk in r.content.iter_chunked(16384):
                raw.extend(chunk)
                if len(raw) > 1024*1024:
                    raise ValueError("Oversized response")
            return json.loads(raw)

    async def nav_get(self, s, path):
        base = self.c["source"]+"/api/nav"
        if not self.nav_token:
            creds = json.loads(Path(self.c["credentials"]).read_text())
            r = await self.request_json(s, "POST", base+"/login", json=creds)
            self.nav_token = r["token"]
        r = await self.request_json(s, "GET", base+path, headers={"Authorization": "Bearer "+self.nav_token})
        if r.get("code") not in (0,200):
            raise ValueError("Navigation unavailable")
        return r.get("data")

    async def websocket(self, s):
        while True:
            try:
                async with s.ws_connect(self.c["source"]+"/api/rt", heartbeat=5,
                                        receive_timeout=8, max_msg_size=65536) as ws:
                    self.ws_up = True
                    for t in TOPICS:
                        await ws.send_json(dict(op="subscribe", topic=t, throttle_rate=500, queue_length=1))
                    async for frame in ws:
                        if frame.type != WSMsgType.TEXT:
                            continue
                        d = json.loads(frame.data)
                        topic, msg = d.get("topic"), d.get("msg")
                        if d.get("op") != "publish" or topic not in TOPICS or not isinstance(msg,dict):
                            continue
                        if topic in ("/nav_serial_status", "/nav_event", "/joy_cmd_mux/estop_status"):
                            try: msg = json.loads(msg["data"])
                            except (ValueError, KeyError, TypeError): pass
                        self.latest[topic] = (time.monotonic(), clean(msg))
                        if topic == "/joy_cmd_mux/estop_status" and isinstance(msg,dict) and type(msg.get("active")) is bool:
                            self.health.observe("estop", msg["active"], msg, count=1)
                        if topic == "/rosout" and isinstance(msg.get("level"),int) and msg["level"] >= 30:
                            value = {k: msg.get(k) for k in ("stamp","level","name","msg")}
                            signature = compact(value.get("msg"))
                            if time.monotonic()-self.last_log.get(signature, -100) > 30:
                                self.store.event("driver_log", value)
                                if len(self.last_log)>256: self.last_log.clear()
                                self.last_log[signature] = time.monotonic()
                        elif topic in ("/nav_event", "/nav_serial_status", "/joy_cmd_mux/estop_status"):
                            signature = compact(msg)
                            if self.last_log.get(topic) != signature:
                                self.store.event("source_event", {"topic": topic, "message": msg})
                                self.last_log[topic] = signature
            except sqlite3.Error:
                raise
            except Exception as e:
                # Persist only error class; request URLs/credentials never enter logs.
                self.current["stream_error"] = type(e).__name__
            finally:
                self.ws_up = False
            await asyncio.sleep(2)

    async def poll_chassis(self, s):
        now = time.monotonic()
        values = {t:dict(age_s=round(now-at,2), fresh=now-at<5, data=m if now-at<5 else None)
                  for t,(at,m) in self.latest.items() if t != "/rosout"}
        battery = values.get("/bms_soc", {})
        soc = (battery.get("data") or {}).get("data")
        valid_soc = type(soc) in (int,float) and math.isfinite(soc) and 0<=soc<=100
        estop = values.get("/joy_cmd_mux/estop_status", {})
        active = (estop.get("data") or {}).get("active")
        self.health.observe("collector_link", not self.ws_up)
        self.health.observe("telemetry_stale", not valid_soc)
        self.health.observe("battery_low", soc<20 if valid_soc else None, {"percent":soc})
        self.health.observe("battery_critical", soc<10 if valid_soc else None, {"percent":soc})
        self.health.observe("estop", active if type(active) is bool else None, count=1 if active else 3)
        try:
            state = await self.nav_get(s, "/events/state")
            self.nav_ok = True
            # Keep available source timestamps; current reads must not relabel stale feedback fresh.
            self.current["nav"] = {k: state.get(k) for k in ("estop","operational_status","phase","error")}
            report = await self.nav_get(s, "/tasks/runs/report/current")
            brief = {k:report.get(k) for k in ("run_id","task_id","task_name","state","failure","cancelled_by_run_id")}
            if brief != self.last_report:
                self.store.event("task_feedback", dict(brief, physical_verified=False))
                self.last_report = brief
            self.current["task"] = brief
        except Exception as e:
            self.nav_ok = False
            self.current["nav_error"] = type(e).__name__
        try:
            state = await self.request_json(s, "GET", "http://127.0.0.1:9000/status")
            self.driver_ok = state.get("base_driver",{}).get("status") == "running"
        except Exception:
            self.driver_ok = False
        self.health.observe("nav_unavailable", not self.nav_ok)
        self.health.observe("driver_unavailable", not self.driver_ok)
        self.current.update(channels=values, nav_available=self.nav_ok, driver_running=self.driver_ok)

    async def poll_peer(self, s):
        try:
            p = await self.request_json(s, "GET", self.c["peer"]+"/status",
                         headers={"Authorization":"Bearer "+self.c["read_key"]})
            age = p.get("update_age_s")
            if type(age) not in (int,float) or not math.isfinite(age) or age > 12 or age < 0:
                raise ValueError("Peer evidence stale")
            self.current["chassis"] = p
            self.current["chassis_fresh"] = True
            self.current.pop("peer_error", None)
            self.health.observe("collector_link", False)
            self.health.observe("recorder_stale", False)
            cursor_key = "peer_"+p["store_id"]
            cursor = self.store.get(cursor_key) or 0
            events = sorted(p.get("events",[]),key=lambda e:e["id"])
            if events and cursor and events[0]["id"]>cursor+1:
                self.store.event("history_gap", {"message":"断线期间事件超过页面窗口；完整记录仍需查询底盘数据库", "after":cursor})
            for e in events:
                if e["id"]>cursor:
                    self.store.event("chassis_"+e["kind"], e)
                    cursor=e["id"]
            self.store.put(cursor_key, cursor)
        except Exception as e:
            self.current["chassis_fresh"] = False
            self.current["peer_error"] = type(e).__name__
            self.health.observe("collector_link", True)
            self.health.observe("recorder_stale", True)
        unavailable = {}
        for tail in self.tails:
            problem = tail.poll()
            if problem:
                unavailable[tail.name] = problem
        self.current["audit_unavailable"] = unavailable
        self.health.observe("audit_unavailable", bool(unavailable), unavailable, count=1)
        cloud = self.c.get("cloud_store")
        if cloud and Path(cloud).exists():
            with closing(sqlite3.connect("file:"+cloud+"?mode=ro",uri=True)) as db:
                cursor = self.store.get("cloud_cursor")
                if cursor is None:
                    cursor = db.execute("SELECT COALESCE(MAX(rowid),0) FROM posture").fetchone()[0]
                for row in db.execute("SELECT rowid,action,status,at FROM posture WHERE rowid>? ORDER BY rowid LIMIT 100", (cursor,)):
                    self.store.event("posture_request", {"source_channel":"cloud", "posture":row[1],
                                     "http_status":row[2], "request_time":row[3], "physical_verified":False})
                    cursor=row[0]
                self.store.put("cloud_cursor",cursor)

    def snapshot(self):
        age = None if self.updated_mono is None else max(0,time.monotonic()-self.updated_mono)
        return dict(source=self.c["role"], store_id=self.store.store_id, boot_id=self.store.boot_id,
                    time=time.time(), update_age_s=round(age,2) if age is not None else None,
                    active_faults=list(self.health.active.values()), capabilities=CAPABILITIES,
                    status=self.current, events=self.store.recent())

    async def run(self):
        async with ClientSession(timeout=ClientTimeout(total=2),trust_env=False) as s:
            ws = asyncio.create_task(self.websocket(s)) if self.c["role"] == "chassis" else None
            try:
                while True:
                    started=time.monotonic()
                    if self.c["role"]=="chassis": await self.poll_chassis(s)
                    else: await self.poll_peer(s)
                    self.current["initializing"]=False
                    self.updated_mono=time.monotonic()
                    if ws and ws.done():
                        ws.result()
                        raise RuntimeError("Telemetry worker stopped")
                    sample_status = dict(self.current)
                    if "chassis" in sample_status:
                        peer = dict(sample_status["chassis"])
                        peer.pop("events", None)
                        sample_status["chassis"] = peer
                    self.store.sample(dict(boot_id=self.store.boot_id, mono=self.updated_mono,
                                           active_faults=list(self.health.active), status=sample_status))
                    await asyncio.sleep(max(.1,5-(time.monotonic()-started)))
            finally:
                if ws:
                    ws.cancel()
                    await asyncio.gather(ws,return_exceptions=True)

    async def lifecycle(self, app):
        task=asyncio.create_task(self.run())
        app["monitor_task"]=task
        # Never silently serve old evidence if the recorder dies (e.g. disk full).
        async def watchdog():
            await asyncio.sleep(1)
            while not task.done():
                await asyncio.sleep(1)
            if not task.cancelled():
                os.write(2, ("Recorder stopped: "+type(task.exception()).__name__+"\n").encode())
                os._exit(1)  # Supervisor restarts only this read-only recorder.
        guard=asyncio.create_task(watchdog())
        yield
        guard.cancel();task.cancel()
        await asyncio.gather(guard,task,return_exceptions=True)
        self.store.db.close()

def make_app(monitor, start=True):
    @web.middleware
    async def access(request, handler):
        if request.method not in ("GET","HEAD"):
            raise web.HTTPMethodNotAllowed(request.method,["GET","HEAD"])
        key=monitor.c.get("server_key")
        if key and not hmac.compare_digest(request.headers.get("Authorization","").encode(),("Bearer "+key).encode()):
            raise web.HTTPUnauthorized()
        r=await handler(request)
        r.headers["Cache-Control"]="no-store"
        r.headers["X-Content-Type-Options"]="nosniff"
        return r
    app=web.Application(middlewares=[access])
    async def status(request):return web.json_response(monitor.snapshot(),dumps=compact)
    async def page(request):
        return web.FileResponse(Path(__file__).resolve().parents[1]/"deploy/robot-health/index.html")
    async def script(request):
        return web.FileResponse(Path(__file__).resolve().parents[1]/"deploy/robot-health/banner.js")
    app.router.add_get("/status",status)
    if monitor.c["role"]=="jetson":
        app.router.add_get("/",page);app.router.add_get("/banner.js",script)
    if start:app.cleanup_ctx.append(monitor.lifecycle)
    return app

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--config",required=True);a=p.parse_args()
    os.umask(0o077)
    config=json.loads(Path(a.config).read_text())
    if config["role"] not in ("jetson","chassis"):raise ValueError("Invalid role")
    if config.get("listen","127.0.0.1")!="127.0.0.1" and len(config.get("server_key",""))<32:
        raise ValueError("A strong read key is required for LAN exposure")
    web.run_app(make_app(Monitor(config)),host=config.get("listen","127.0.0.1"),port=config["port"],access_log=None)
