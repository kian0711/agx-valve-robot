"""Loopback-only Nero web console. No connection or motion at startup."""

import argparse
import copy
import json
import math
from pathlib import Path
import queue
import secrets
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT.parent / "nero_tcp_gui"))
from app import SSHBridge
from math3d import rotate_about_base_axis, rpy_degrees
from media import MediaRelay


class Rejected(Exception):
    pass


def number(value, lower, upper):
    if isinstance(value, bool):
        raise Rejected("数值格式不正确")
    try:
        value = float(value)
    except (ValueError, TypeError):
        raise Rejected("数值格式不正确")
    if not math.isfinite(value) or not lower <= value <= upper:
        raise Rejected(f"数值必须在 {lower}–{upper} 之间")
    return value


def integer(value, lower, upper):
    value = number(value, lower, upper)
    if value != int(value):
        raise Rejected("需要整数参数")
    return int(value)


class Console:
    def __init__(self, bridge_factory=SSHBridge, clock=time.monotonic, background=True):
        self.lock = threading.RLock()
        self.factory, self.clock = bridge_factory, clock
        self.events = queue.Queue()
        self.bridge = None
        self.media = MediaRelay()
        self.mode = "offline"
        self.connected = False
        self.owner = None
        self.last_pulse = 0.0
        self.last_telemetry = 0.0
        self.telemetry = {}
        self.active = None
        self.last_op = -1
        self.cooldown_until = 0.0
        self.stop_unconfirmed = False
        self.range_requested = False
        self.logs = deque(maxlen=80)
        self.log_id = 0
        self.running = True
        self.demo_gripper_target = None
        self._log("控制台已启动，尚未连接设备。")
        if background:
            threading.Thread(target=self._loop, daemon=True).start()

    def _log(self, message, level="info"):
        self.log_id += 1
        self.logs.append({"id": self.log_id, "time": time.strftime("%H:%M:%S"),
                          "message": str(message)[:500], "level": level})

    def _send(self, message):
        if self.mode == "real" and self.bridge:
            self.bridge.send(message)

    def _owned(self, client):
        if self.owner != client:
            raise Rejected("此页面没有控制权，请使用已连接的页面。")

    def _health(self, client, arm=False):
        self._owned(client)
        t = self.telemetry
        if not self.connected or self.clock() - self.last_telemetry > 0.8 or not t.get("fresh"):
            raise Rejected("设备反馈未就绪或已过期")
        if t.get("error") != 0:
            raise Rejected("机械臂故障，动作已锁定")
        if self.active or self.stop_unconfirmed or self.clock() < self.cooldown_until:
            raise Rejected("请等待当前动作或停止过程结束")
        if t.get("busy") or t.get("holding") or t.get("stop_pending") or t.get("controller_active"):
            raise Rejected("控制器正忙，请等待完成")
        if (t.get("gripper") or {}).get("busy"):
            raise Rejected("夹爪正在运动")
        if arm and (not t.get("moveit") or not t.get("arm_jog_ready")):
            raise Rejected(t.get("arm_jog_reason") or "MoveIt 点动接口未就绪")
        self.last_pulse = self.clock()

    def connect(self, client, data):
        with self.lock:
            if self.owner and self.owner != client:
                raise Rejected("另一页面持有控制权，请先在该页面断开连接。")
            if self.mode != "offline":
                raise Rejected("请先断开当前连接")
            mode = data.get("mode", "demo")
            if mode not in ("demo", "real"):
                raise Rejected("连接模式无效")
            self.events = queue.Queue()
            if mode == "real":
                if data.get("confirmed") is not True:
                    raise Rejected("请确认连接真实设备")
                bridge = self.factory(self.events)
                bridge.start(str(data.get("host", "192.168.10.45")),
                             str(data.get("user", "dog")),
                             str(data.get("workspace", "/home/dog/agx_arm_ws")))
                self.bridge = bridge
            self.mode, self.owner = mode, client
            self.last_op = -1
            self.stop_unconfirmed = False
            self.last_pulse = self.clock()
            self.telemetry = {}
            self.range_requested = False
            if mode == "demo":
                self.connected = True
                self.last_telemetry = self.clock()
                self.telemetry = {"fresh": True, "error": 0, "moveit": True,
                                  "arm_jog_ready": True, "arm_jog_reason": "",
                                  "p": [0.20, -0.15, 0.42], "q": [0, 0, 0, 1],
                                  "joints": {f"joint{i}": 0.0 for i in range(1, 8)},
                                  "velocity": [0.0] * 7, "busy": None,
                                  "controller_active": False, "stop_pending": False,
                                  "gripper": {"width_mm": 20.0, "max_mm": 100.0,
                                              "force_n": 0.0, "fresh": True, "enabled": True,
                                              "fault": False, "homed": False, "busy": False}}
            self._log("离线演示已连接，所有动作均为模拟。" if mode == "demo"
                      else "正在连接 Jetson，等待实时反馈…")
            try:
                if mode == "demo" or self.factory is SSHBridge:
                    self.media.start(mode,str(data.get("host","192.168.10.45")),
                                     str(data.get("user","dog")),str(data.get("workspace","/home/dog/agx_arm_ws")))
            except Exception as exc:
                self._log("可视化通道未连接："+str(exc),"warning")

    def stop(self, client, op=None, reason="已请求停止并保持当前位置"):
        with self.lock:
            self._owned(client)
            if op is not None:
                op = integer(op, 0, 2**31 - 1)
                self.last_op = max(self.last_op, op)
            try:
                self._send({"cmd": "stop"})
            finally:
                self.stop_unconfirmed = self.mode == "real"
                self.active = None
                self.demo_gripper_target = None
                self.cooldown_until = self.clock() + 1.0
                self._log(reason, "warning")

    def disconnect(self, client):
        with self.lock:
            self._owned(client)
            try:
                if self.active:
                    self.stop(client)
                if self.bridge:
                    self.bridge.close()
            finally:
                self.media.close()
                self.bridge = None
                self.connected = False
                self.mode = "offline"
                self.owner = None
                self.active = None
                self.telemetry = {}
                self.events = queue.Queue()
                self._log("连接已断开。")

    def command(self, client, data):
        with self.lock:
            kind = data.get("action")
            if kind == "stop":
                self.stop(client, data.get("op"))
                return
            if kind == "pulse":
                self._owned(client)
                self.last_pulse = self.clock()
                self._send({"cmd": "client_heartbeat"})
                if self.active and self.active["kind"] == "jog":
                    if data.get("hold") != self.active["op"]:
                        self.stop(client, reason="浏览器已松开按键，停止运动。")
                    else:
                        self._send({"cmd": "jog_heartbeat", "seq": self.active["op"]})
                return
            self._health(client, arm=kind == "jog")
            op = integer(data.get("op"), 0, 2**31 - 1)
            if op <= self.last_op:
                raise Rejected("已丢弃过期操作，请重新按下")
            self.last_op = op
            if kind == "jog":
                axis = integer(data.get("axis"), 0, 5)
                direction = number(data.get("direction"), -1, 1)
                if direction not in (-1, 1):
                    raise Rejected("方向必须为 + 或 −")
                speed = number(data.get("speed"), 2, 10)
                angular = number(data.get("angular"), 1, 5)
                self._send({"cmd": "jog_start", "seq": op, "axis": axis,
                            "direction": int(direction), "speed_mm_s": speed,
                            "speed_deg_s": angular})
                self.active = {"kind": "jog", "op": op, "axis": axis,
                               "direction": direction, "speed": speed, "angular": angular,
                               "travel": 0.0, "started": self.clock()}
                self._log(f"{'模拟' if self.mode == 'demo' else '请求'}点动：{('X','Y','Z','Rx','Ry','Rz')[axis]} {'+' if direction > 0 else '−'}")
            elif kind in ("gripper_step", "gripper_max"):
                g = self.telemetry.get("gripper") or {}
                if not g.get("fresh") or not g.get("enabled") or g.get("fault"):
                    raise Rejected("夹爪反馈或使能状态未就绪")
                current = number(g.get("width_mm"), 0, 100.1)
                maximum = g.get("max_mm")
                if kind == "gripper_max":
                    if maximum not in (70, 100) or data.get("confirmed") is not True:
                        raise Rejected("请确认设备最大行程和现场开口空间")
                    target = float(maximum)
                    message = {"cmd": "gripper_max", "seq": op, "clearance_confirmed": True}
                else:
                    direction = data.get("direction")
                    if direction not in (-1, 1) or isinstance(direction, bool):
                        raise Rejected("夹爪方向无效")
                    limit = float(maximum) if maximum in (70, 100) else 30.0
                    if direction > 0 and current >= limit:
                        raise Rejected("已达到当前可用开口上限")
                    target = min(limit, current + 5) if direction > 0 else max(0, current - 5)
                    message = {"cmd": "gripper_command", "seq": op,
                               "target_mm": round(target, 3), "force_n": 0.5}
                if abs(target - current) < 0.25:
                    raise Rejected("已到达开口边界")
                self._send(message)
                self.active = {"kind": "gripper", "op": op, "started": self.clock()}
                self.demo_gripper_target = target
                self._log(f"夹爪目标：{target:.1f} mm，力度 0.5 N")
            elif kind == "query_range":
                self._send({"cmd": "gripper_max_preview", "seq": "web-range"})
                self._log("已请求读取夹爪最大行程。")
            else:
                raise Rejected("不支持的操作")

    def _event(self, event):
        kind = event.get("type")
        if kind == "hello":
            self.connected = True
            self._send({"cmd": "client_watchdog"})
            self._log("SSH 桥已连接；等待 ROS 状态。")
        elif kind == "telemetry":
            self.telemetry = event
            self.last_telemetry = self.clock()
            g = event.get("gripper") or {}
            if (g.get("fresh") and g.get("max_mm") is None and not self.range_requested
                    and not self.active and not event.get("controller_active")):
                self.range_requested = True
                self._send({"cmd": "gripper_max_preview", "seq": "web-range"})
        elif kind == "disconnected":
            self.connected = False
            self.active = None
            self._log("SSH 已断开。当前数据不可用于控制，请断开后重连。", "error")
        else:
            matches = (self.active is None or event.get("seq") is None
                       or event.get("seq") == self.active["op"])
            if matches and (kind in ("stopped", "execute") or (kind == "jog" and event.get("state") in ("rejected", "stopped"))):
                self.active = None
                self.cooldown_until = self.clock() + 1.0
            if kind == "stopped" or (kind == "jog" and event.get("state") == "stopped"):
                self.stop_unconfirmed = False
            if matches and kind == "gripper" and event.get("state") in ("reached", "rejected", "failed"):
                self.active = None
            if event.get("message"):
                self._log(event["message"], "error" if kind == "error" or event.get("state") in ("failed", "rejected") else "info")

    def tick(self, dt=0.05):
        with self.lock:
            while not self.events.empty():
                self._event(self.events.get_nowait())
            try:
                self.media.drain()
            except Exception as exc:
                self.media.status = "可视化数据异常：" + str(exc)
            now = self.clock()
            if self.active and (now - self.last_pulse > 0.65
                                or now - self.last_telemetry > 0.8):
                self.stop(self.owner, reason="网页心跳或设备反馈超时，已请求停止。")
            if self.active and now - self.active["started"] > 90:
                self.stop(self.owner, reason="动作超过最大等待时间，已请求停止。")
            if self.mode != "demo":
                return
            self.last_telemetry = now
            if self.active and self.active["kind"] == "jog":
                a = self.active
                amount = (a["speed"] if a["axis"] < 3 else a["angular"]) * dt
                limit = 30 if a["axis"] < 3 else 10
                amount = min(amount, limit - a["travel"])
                a["travel"] += amount
                if a["axis"] < 3:
                    self.telemetry["p"][a["axis"]] += amount / 1000 * a["direction"]
                else:
                    self.telemetry["q"] = list(rotate_about_base_axis(
                        self.telemetry["q"], a["axis"] - 3, amount * a["direction"]))
                if a["travel"] >= limit or now - a["started"] > 25:
                    self.stop(self.owner, reason="模拟运动到达单次范围上限。")
            if self.demo_gripper_target is not None:
                g = self.telemetry["gripper"]
                diff = self.demo_gripper_target - g["width_mm"]
                g["width_mm"] += math.copysign(min(abs(diff), 12 * dt), diff)
                if abs(self.demo_gripper_target - g["width_mm"]) < 0.01:
                    self.demo_gripper_target = None
                    self.active = None
                    self._log("模拟夹爪已到位。")

    def snapshot(self, client):
        with self.lock:
            t = copy.deepcopy(self.telemetry)
            age = self.clock() - self.last_telemetry
            fresh = self.connected and age < 0.8 and bool(t.get("fresh"))
            gripper = t.get("gripper") or {}
            available = (fresh and t.get("error") == 0 and not self.active and not self.stop_unconfirmed
                         and self.clock() >= self.cooldown_until and not t.get("busy")
                         and not t.get("controller_active") and not t.get("stop_pending")
                         and not gripper.get("busy"))
            own = self.owner == client
            p = t.get("p")
            q = t.get("q")
            return {"mode": self.mode, "connected": self.connected, "owner": own,
                    "occupied": bool(self.owner), "fresh": fresh,
                    "age_ms": round(age * 1000) if self.last_telemetry else None,
                    "position_mm": [v * 1000 for v in p] if p else None,
                    "rpy_deg": list(rpy_degrees(q)) if q else None,
                    "joints": t.get("joints", {}), "gripper": gripper,
                    "error": t.get("error"), "moveit": bool(t.get("moveit")),
                    "arm_ready": own and available and bool(t.get("arm_jog_ready")) and bool(t.get("moveit")),
                    "arm_reason": t.get("arm_jog_reason", "等待实时反馈"),
                    "gripper_ready": own and available and bool(gripper.get("fresh"))
                                     and bool(gripper.get("enabled")) and not gripper.get("fault"),
                    "active": copy.deepcopy(self.active), "logs": list(self.logs)}

    def _loop(self):
        previous = self.clock()
        while self.running:
            time.sleep(0.05)
            now = self.clock()
            try:
                self.tick(min(0.1, now - previous))
            except Exception as exc:
                with self.lock:
                    self._log(f"通信异常：{exc}", "error")
                    if self.active:
                        try:
                            self.stop(self.owner)
                        except Exception:
                            pass
                    self.connected = False
            previous = now

    def close(self):
        self.running = False
        if self.owner:
            try:
                self.disconnect(self.owner)
            except Exception:
                pass


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_args):
        pass

    def _reply(self, code, content, mime="application/json; charset=utf-8"):
        if not isinstance(content, bytes):
            content = json.dumps(content, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", mime)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' blob: data:; frame-ancestors 'none'")
        self.end_headers()
        self.wfile.write(content)

    def _origin(self):
        host = self.headers.get("Host")
        allowed = {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}
        if host not in allowed:
            raise Rejected("Host 校验失败")
        origin = self.headers.get("Origin")
        if origin is not None and origin != f"http://{host}":
            raise Rejected("拒绝跨站请求")
        if self.headers.get("Sec-Fetch-Site") == "cross-site":
            raise Rejected("拒绝跨站请求")

    def _auth(self):
        self._origin()
        if not secrets.compare_digest(self.headers.get("X-Control-Token", ""), self.server.token):
            raise Rejected("控制令牌无效，请刷新页面")
        client = self.headers.get("X-Client-ID", "")
        if client not in self.server.clients:
            raise Rejected("页面会话无效")
        return client

    def do_GET(self):
        try:
            self._origin()
            if self.path == "/api/session":
                client = secrets.token_urlsafe(24)
                self.server.clients.add(client)
                self._reply(200, {"token": self.server.token, "client": client})
            elif self.path == "/api/state":
                self._reply(200, self.server.console.snapshot(self._auth()))
            elif self.path in ("/api/media", "/api/model", "/api/trajectory", "/api/camera"):
                self._auth()
                with self.server.console.lock:
                    media = self.server.console.media
                    if self.path == "/api/camera":
                        frame,mime=media.camera()
                        self._reply(200 if frame else 204, frame or b"",mime)
                    else:
                        result = media.state() if self.path == "/api/media" else media.model if self.path == "/api/model" else media.trajectory
                        self._reply(200,result)
            elif self.path.startswith("/mesh/"):
                self._auth()
                token=self.path.removeprefix("/mesh/").removesuffix(".stl")
                path=self.server.console.media.parser.assets.get(token)
                if path:
                    self._reply(200,path.read_bytes(),"application/octet-stream")
                else:
                    self._reply(404,{"error":"mesh not found"})
            elif self.path.startswith("/vendor/"):
                vendors={"three.module.js":"build/three.module.js","three.core.js":"build/three.core.js",
                         "OrbitControls.js":"examples/jsm/controls/OrbitControls.js",
                         "STLLoader.js":"examples/jsm/loaders/STLLoader.js"}
                relative=vendors.get(self.path.removeprefix("/vendor/"))
                path=ROOT/"node_modules/three"/relative if relative else None
                if path and path.is_file():
                    source=path.read_text(encoding="utf-8").replace("from 'three'", "from '/vendor/three.module.js'")
                    self._reply(200,source.encode(),"text/javascript; charset=utf-8")
                else:
                    self._reply(404,{"error":"请在 nero_web 运行 npm install"})
            elif self.path in ("/", "/app.js", "/style.css", "/visuals.js"):
                name = "index.html" if self.path == "/" else self.path[1:]
                mime = {"index.html": "text/html", "app.js": "text/javascript", "visuals.js":"text/javascript", "style.css": "text/css"}[name]
                self._reply(200, (ROOT / "static" / name).read_bytes(), mime + "; charset=utf-8")
            else:
                self._reply(404, {"error": "Not found"})
        except Rejected as exc:
            self._reply(403, {"error": str(exc)})

    def do_POST(self):
        try:
            client = self._auth()
            if self.headers.get("Content-Type", "").split(";")[0] != "application/json":
                raise Rejected("仅接受 JSON 请求")
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 4096:
                raise Rejected("请求长度无效")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise Rejected("请求格式无效")
            if self.path == "/api/connect":
                self.server.console.connect(client, data)
            elif self.path == "/api/disconnect":
                self.server.console.disconnect(client)
            elif self.path == "/api/command":
                self.server.console.command(client, data)
            elif self.path == "/api/media":
                with self.server.console.lock:
                    self.server.console._owned(client)
                    if data.get("action") == "select":
                        self.server.console.media.select(data.get("topic"))
                    elif data.get("action") == "rescan":
                        self.server.console.media.rescan()
                    else:
                        raise Rejected("不支持的可视化操作")
            else:
                self._reply(404, {"error": "Not found"})
                return
            self._reply(200, {"ok": True})
        except (Rejected, ValueError, OSError, RuntimeError) as exc:
            self._reply(409, {"error": str(exc)})


def make_server(port=8765, console=None):
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.daemon_threads = True
    server.console = console or Console()
    server.token = secrets.token_urlsafe(32)
    server.clients = set()
    return server


def main():
    parser = argparse.ArgumentParser(description="Nero local web console")
    parser.add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    server = make_server(args.port)
    print(f"Nero Web: http://127.0.0.1:{server.server_port} (未连接设备)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.console.close()
        server.server_close()


if __name__ == "__main__":
    main()
