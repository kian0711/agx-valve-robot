"""Local-only Bumi fleet prototype. No robot SDK or network actuator is loaded."""
import argparse
import json
import math
import secrets
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent
ACTIONS = {"CHEER": "欢呼", "SWING": "摆动", "SHAKE": "摇摆", "DANCE": "舞蹈", "PLAYTEACH": "示教回放", "WALK": "移动", "STOP": "停止移动"}


def now():
    return datetime.now(timezone.utc).isoformat()


class FleetError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Fleet:
    def __init__(self, db_path):
        self.lock = threading.RLock()
        self.shutdown = threading.Event()
        self.db = sqlite3.connect(str(db_path), check_same_thread=False)
        self.db.execute("CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY, at TEXT, kind TEXT, message TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS programs (id TEXT PRIMARY KEY, payload TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS settings (id TEXT PRIMARY KEY, payload TEXT)")
        self.robots = {}
        for i in range(1, 6):
            rid = f"bumi-{i:02}"
            saved = self.db.execute("SELECT payload FROM settings WHERE id=?", (rid,)).fetchone()
            cfg = json.loads(saved[0]) if saved else {"name": f"Bumi {i:02}", "ip": ""}
            self.robots[rid] = {"id": rid, **cfg, "online": True, "battery": 96 - i * 7,
                                "mode": "待机", "owner": None, "until": 0, "alarm": "", "source": "模拟"}
        self.run = None
        self.worker = threading.Thread(target=self._tick, daemon=True)
        self.log("system", "模拟集控服务启动；未连接实机，旧任务不会恢复")
        self.worker.start()

    def close(self):
        self.shutdown.set()
        self.worker.join(timeout=2)
        with self.lock:
            self.db.close()

    def log(self, kind, message):
        with self.lock:
            self.db.execute("INSERT INTO logs(at,kind,message) VALUES(?,?,?)", (now(), kind, message))
            self.db.commit()

    def snapshot(self):
        with self.lock:
            robots = [{k: v for k, v in r.items() if k != "until"} for r in self.robots.values()]
            programs = [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM programs ORDER BY rowid DESC")]
            logs = [{"id": r[0], "at": r[1], "kind": r[2], "message": r[3]}
                    for r in self.db.execute("SELECT id,at,kind,message FROM logs ORDER BY id DESC LIMIT 100")]
            return {"mode": "simulation", "live_enabled": False, "robots": robots, "programs": programs,
                    "run": json.loads(json.dumps(self.run)), "logs": logs, "server_time": now()}

    def targets(self, values):
        if not isinstance(values, list) or not values or len(values) > 5:
            raise FleetError("请选择 1～5 台机器人")
        if any(not isinstance(r, str) or r not in self.robots for r in values):
            raise FleetError("机器人编号无效")
        return list(dict.fromkeys(values))

    def action(self, data, program=False):
        if not isinstance(data, dict):
            raise FleetError("指令格式无效")
        action = data.get("action")
        if not isinstance(action, str) or action not in ACTIONS:
            raise FleetError("不支持的动作")
        if program and action == "WALK":
            raise FleetError("初版编排不支持移动；请使用有时限的单台移动控制")
        duration = data.get("duration", 3)
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not math.isfinite(duration) or not 0.1 <= duration <= 60:
            raise FleetError("动作时长必须在 0.1～60 秒之间")
        if action == "WALK" and duration > 2:
            raise FleetError("模拟移动指令最多持续 2 秒")
        index = data.get("index", 1)
        if type(index) is not int or not 1 <= index <= 999:
            raise FleetError("示教编号必须为 1～999 的整数")
        direction = data.get("direction", "forward")
        if direction not in ("forward", "backward", "left", "right"):
            raise FleetError("移动方向无效")
        return {"targets": self.targets(data.get("targets")), "action": action,
                "duration": float(duration), "index": index, "direction": direction}

    def _send(self, step, owner):
        results = []
        for rid in step["targets"]:
            r = self.robots[rid]
            reason = "设备离线" if not r["online"] else "设备被编排占用" if r["owner"] not in (None, owner) else None
            if reason:
                results.append({"id": rid, "ok": False, "message": reason})
                self.log("error", f"{rid} · {ACTIONS[step['action']]}未下发：{reason}")
                continue
            action = step["action"]
            r["mode"] = "待机" if action == "STOP" else ACTIONS[action]
            r["until"] = time.monotonic() + step["duration"] if action != "STOP" else 0
            r["owner"] = owner if owner != "manual" else None
            self.log("command", f"{rid} · 模拟下发 {ACTIONS[action]}" + (f" #{step['index']}" if action == "PLAYTEACH" else "") + (f" ({step['direction']})" if action == "WALK" else ""))
            results.append({"id": rid, "ok": True, "message": "模拟已下发，非实机回执"})
        return results

    def command(self, data):
        with self.lock:
            step = self.action(data)
            return {"results": self._send(step, "manual")}

    def save_program(self, data):
        with self.lock:
            name = data.get("name", "")
            if not isinstance(name, str) or not name.strip() or len(name) > 60:
                raise FleetError("请填写不超过 60 字的编排名称")
            steps = data.get("steps")
            if not isinstance(steps, list) or not 1 <= len(steps) <= 30:
                raise FleetError("编排需要 1～30 个步骤")
            steps = [self.action(s, program=True) for s in steps]
            program = {"id": uuid.uuid4().hex, "name": name.strip(), "steps": steps, "created_at": now()}
            self.db.execute("INSERT INTO programs VALUES(?,?)", (program["id"], json.dumps(program, ensure_ascii=False)))
            self.db.commit()
            self.log("program", f"保存编排：{name}")
            return program

    def start(self, data):
        with self.lock:
            if self.run and self.run["status"] == "running":
                raise FleetError("已有编排运行，请先取消", 409)
            row = self.db.execute("SELECT payload FROM programs WHERE id=?", (str(data.get("id", "")),)).fetchone()
            if not row:
                raise FleetError("编排不存在", 404)
            program = json.loads(row[0])
            ids = sorted({rid for s in program["steps"] for rid in s["targets"]})
            if any(not self.robots[rid]["online"] or self.robots[rid]["mode"] != "待机" for rid in ids):
                raise FleetError("参与机器人必须全部在线且待机", 409)
            self.run = {"id": uuid.uuid4().hex, "name": program["name"], "status": "running", "steps": program["steps"],
                        "step": 0, "deadline": time.monotonic(), "targets": ids, "started_at": now(), "message": "模拟编排准备中"}
            for rid in ids:
                self.robots[rid]["owner"] = self.run["id"]
            self.log("program", f"开始模拟编排：{program['name']}")
            return {"ok": True}

    def _finish(self, status, message):
        self.run.update(status=status, message=message, finished_at=now())
        for rid in self.run["targets"]:
            self.robots[rid].update(owner=None, until=0, mode="待机" if self.robots[rid]["online"] else "离线")
        self.log("program", message)

    def cancel(self, all_devices=False):
        with self.lock:
            if self.run and self.run["status"] == "running":
                self._finish("cancelled", "已取消模拟编排；后续步骤不再下发")
            if all_devices:
                for r in self.robots.values():
                    r.update(owner=None, until=0, mode="待机" if r["online"] else "离线")
                self.log("command", "全部模拟设备已停止；此操作不是实机急停")
            return {"ok": True}

    def configure(self, data):
        with self.lock:
            rid = data.get("id")
            if not isinstance(rid, str) or rid not in self.robots:
                raise FleetError("机器人不存在")
            if data.get("mode", "simulation") != "simulation":
                raise FleetError("实机接入尚未启用，不能切换为实机模式", 409)
            r = self.robots[rid]
            name, ip = data.get("name", r["name"]), data.get("ip", r["ip"])
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30 or not isinstance(ip, str) or len(ip) > 100:
                raise FleetError("名称或地址格式无效")
            online = data.get("online", r["online"])
            if type(online) is not bool:
                raise FleetError("在线状态必须为布尔值")
            changed_online = online != r["online"]
            r.update(name=name.strip(), ip=ip.strip(), online=online)
            if changed_online:
                r.update(mode="待机" if online else "离线", until=0)
            self.db.execute("INSERT OR REPLACE INTO settings VALUES(?,?)", (rid, json.dumps({"name": r["name"], "ip": r["ip"]})))
            self.db.commit()
            if not online and self.run and self.run["status"] == "running" and rid in self.run["targets"]:
                self._finish("failed", f"模拟编排中止：{rid} 离线")
            self.log("config", f"更新 {rid} 配置；地址仅保存，不连接实机")
            return {"ok": True}

    def _advance(self):
        with self.lock:
            t = time.monotonic()
            for r in self.robots.values():
                if r["until"] and t >= r["until"]:
                    r.update(until=0, mode="待机" if r["online"] else "离线")
            run = self.run
            if not run or run["status"] != "running" or t < run["deadline"]:
                return
            if run["step"] >= len(run["steps"]):
                self._finish("completed", "模拟编排计时结束；未验证实机动作完成")
                return
            step = run["steps"][run["step"]]
            if not all(self.robots[r]["online"] for r in run["targets"]):
                self._finish("failed", "模拟编排中止：参与设备离线")
                return
            results = self._send(step, run["id"])
            if not all(r["ok"] for r in results):
                self._finish("failed", "模拟编排中止：步骤下发失败")
                return
            run.update(step=run["step"] + 1, deadline=t + step["duration"], message="按配置时长推进，无实机完成回执")

    def _tick(self):
        while not self.shutdown.wait(0.05):
            self._advance()


def create_server(port, db_path):
    fleet = Fleet(db_path)
    token = secrets.token_urlsafe(32)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def respond(self, status, data, content_type="application/json; charset=utf-8"):
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def allowed_host(self):
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def do_GET(self):
            if not self.allowed_host():
                return self.respond(403, {"error": "仅允许本机访问"})
            path = urlsplit(self.path).path
            if path == "/api/state":
                return self.respond(200, fleet.snapshot())
            if path == "/api/session":
                return self.respond(200, {"token": token})
            assets = {"/": ("index.html", "text/html; charset=utf-8"), "/app.js": ("app.js", "text/javascript; charset=utf-8"), "/style.css": ("style.css", "text/css; charset=utf-8")}
            if path in assets:
                name, mime = assets[path]
                return self.respond(200, (ROOT / "static" / name).read_bytes(), mime)
            self.respond(404, {"error": "页面不存在"})

        def do_POST(self):
            if not self.allowed_host() or self.headers.get("X-Fleet-Token") != token:
                return self.respond(403, {"error": "会话无效，请刷新页面"})
            try:
                size = int(self.headers.get("Content-Length", "0"))
                if not 0 < size <= 65536:
                    raise FleetError("请求大小无效")
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise FleetError("请求必须是对象")
                routes = {"/api/command": fleet.command, "/api/programs": fleet.save_program,
                          "/api/run": fleet.start, "/api/cancel": lambda _: fleet.cancel(),
                          "/api/stop-all": lambda _: fleet.cancel(True), "/api/robots": fleet.configure}
                route = routes.get(urlsplit(self.path).path)
                if not route:
                    raise FleetError("接口不存在", 404)
                self.respond(200, route(data))
            except FleetError as e:
                self.respond(e.status, {"error": str(e)})
            except (ValueError, TypeError, UnicodeDecodeError):
                self.respond(400, {"error": "请求格式无效"})

    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.fleet = fleet
    return server


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--data-dir", type=Path, default=ROOT / "data")
    args = parser.parse_args()
    args.data_dir.mkdir(parents=True, exist_ok=True)
    server = create_server(args.port, args.data_dir / "fleet.sqlite3")
    print(f"Bumi Fleet SIMULATION http://127.0.0.1:{server.server_port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        server.fleet.close()
