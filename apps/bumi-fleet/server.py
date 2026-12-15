"""Local-only Bumi fleet prototype. No robot SDK or network actuator is loaded."""
import argparse
import inventory
import csv
import json
import math
import secrets
import socket
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from http.cookies import SimpleCookie
from accounts import Accounts, AuthError
from maintenance import Maintenance, MaintenanceError
from runtime import DataDirectoryLock, protect_existing_database
from product import PRODUCT_VERSION
from requests_log import RequestLog, RequestError
from links import LinkPool
from operations import Operations
from event_channel import Events
from sdk_catalog import catalog, PREVIEW

ROOT = Path(__file__).resolve().parent
ACTIONS = {**PREVIEW, 'WALK':'移动','STOP':'停止移动'}


def now():
    return datetime.now(timezone.utc).isoformat()


class FleetError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


from controls import Controls, blocked

class Fleet(Controls):
    error = FleetError
    def __init__(self, db_path):
        self.lock = threading.RLock()
        self.shutdown = threading.Event()
        self.runtime_fault = None
        self.db = sqlite3.connect(str(db_path), check_same_thread=False)
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("CREATE TABLE IF NOT EXISTS logs (id INTEGER PRIMARY KEY, at TEXT, kind TEXT, message TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS programs (id TEXT PRIMARY KEY, payload TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS settings (id TEXT PRIMARY KEY, payload TEXT)")
        self.db.execute("CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, payload TEXT)")
        # Recover records only. Never replay motion after a process restart.
        for rid, payload in self.db.execute("SELECT id,payload FROM runs").fetchall():
            record = json.loads(payload)
            if record["status"] in ("running","paused"):
                record.update(status="interrupted", finished_at=now(), message="服务重启，模拟任务已中断，未自动恢复")
                self.db.execute("UPDATE runs SET payload=? WHERE id=?", (json.dumps(record, ensure_ascii=False), rid))
        self.db.commit()
        self.robots = {}
        for i in range(1, 6):
            rid = f"bumi-{i:02}"
            saved = self.db.execute("SELECT payload FROM settings WHERE id=?", (rid,)).fetchone()
            cfg = json.loads(saved[0]) if saved else {"name": f"Bumi {i:02}", "ip": ""}
            self.robots[rid] = {"id": rid, **cfg, "online": True, "battery": 96 - i * 7,
                                "mode": "待机", "owner": None, "owner_kind": None, "owner_label": "未占用", "until": 0, "alarm": "", "source": "模拟"}
            self.robots[rid].update(inventory.profile(self.robots[rid]), charging=False, connecting=False,
                                    last_seen=now(), started=0)
        self.links=LinkPool()
        self.operations=Operations(self,db_path)
        self.initialize_controls()
        self.run = None
        self.worker = threading.Thread(target=self._tick, daemon=True)
        self.log("system", "模拟集控服务启动；未连接实机，旧任务不会恢复")
        self.events = Events(db_path)
        self.last_links = {}
        self.observed_faults = {}
        self.worker.start()

    def close(self):
        self.shutdown.set()
        self.worker.join(timeout=2)
        with self.lock:
            self.events.close()
            self.links.close()
            self.db.close()

    def log(self, kind, message):
        if kind == 'system' and hasattr(self,'events'):
            self.events.submit(now(),kind,message)
            return
        with self.lock:
            self.db.execute("INSERT INTO logs(at,kind,message) VALUES(?,?,?)", (now(), kind, message))
            self.db.commit()

    def snapshot(self):
        with self.lock:
            robots = [{k: v for k, v in r.items() if k not in ("until", "started")} for r in self.robots.values()]
            for view in robots:
                robot = self.robots[view['id']]
                view['link']=self.links.snapshot(robot)
                view['policy']=self.operations.policies[robot['id']].copy()
                view['capture_error']=robot['id'] in self.operations.capture_errors
                view['connection'] = ('连接中' if robot['connecting'] else '离线' if not robot['online']
                                      else '故障' if robot['alarm'] else '在线')
                view['error_code'] = inventory.FAULTS.get(robot['alarm'], 'SIM-LOW' if robot['battery'] < 20 else '')
                view['task'] = self.run['name'] if robot['owner_kind']=='program' else robot['mode']
                start, end = robot['started'], robot['until']
                view['progress'] = min(100,max(0,int(100*(time.monotonic()-start)/(end-start)))) if start and end>start else None
            programs = [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM programs ORDER BY rowid DESC")]
            logs = [{"id": r[0], "at": r[1], "kind": r[2], "message": r[3]}
                    for r in self.db.execute("SELECT id,at,kind,message FROM logs ORDER BY id DESC LIMIT 100")]
            run = json.loads(json.dumps(self.run))
            if run:
                remaining = max(0, run["deadline"] - time.monotonic()) if run["status"]=="running" else run.get("frozen",0)
                total = sum(s["duration"] for s in run["steps"])
                elapsed = (sum(s["duration"] for s in run["steps"][:run["step"]]) - remaining
                           if run["status"] in ("running","paused") else run.get("elapsed_seconds", 0))
                run.update(remaining_seconds=round(remaining, 1), total_seconds=total,
                           progress=round(min(100, max(0, elapsed / total * 100)), 1))
            history = [json.loads(row[0]) for row in self.db.execute("SELECT payload FROM runs ORDER BY rowid DESC LIMIT 50")]
            return {"version": "0.2", "mode": "simulation", "live_enabled": False, "robots": robots, "programs": programs,
                    "queue":[{k:j[k] for k in ('id','actor','step','due','targets')} for j in self.queue],
                    "run": run, "history": history, "logs": logs, "server_time": now(),
                    "product_version": PRODUCT_VERSION, "runtime_fault": self.runtime_fault}

    def logs_page(self, query):
        with self.events.reader() as reader:
            try:
                page = max(1, int(query.get("page", ["1"])[0]))
            except (TypeError, ValueError):
                raise FleetError("页码无效")
            kind, search = query.get("kind", ["all"])[0], query.get("q", [""])[0]
            clauses, values = [], []
            if kind != "all":
                clauses.append("kind=?")
                values.append(kind)
            if search:
                clauses.append("instr(message,?)>0")
                values.append(search[:200])
            where = " WHERE " + " AND ".join(clauses) if clauses else ""
            total = reader.execute("SELECT COUNT(*) FROM logs" + where, values).fetchone()[0]
            page = min(page, max(1, (total + 24) // 25))
            rows = reader.execute("SELECT id,at,kind,message FROM logs" + where + " ORDER BY id DESC LIMIT 25 OFFSET ?", [*values, (page - 1) * 25]).fetchall()
            return {"page": page, "total": total, "pages": max(1, (total + 24) // 25),
                    "items": [dict(zip(("id", "at", "kind", "message"), r)) for r in rows]}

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
        if isinstance(duration, bool) or not isinstance(duration, (int, float)) or not 0.1 <= duration <= 60 or not math.isfinite(duration):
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

    def _send(self, step, owner, actor=None):
        results = []
        for rid in step["targets"]:
            r = self.robots[rid]
            reason = "设备离线" if not r["online"] else ("设备被编排占用" if r["owner_kind"] == "program" else "设备正由其他操作会话控制") if r["owner"] not in (None, owner) else None
            if not reason and r['hold'] and step['action'] != 'STOP':
                reason = '请先继续或停止已暂停的动作'
            if not reason and step["action"] != "STOP":
                reason = blocked(r) or ("模拟电量低于 20%" if r["battery"] < 20 else None)
            if reason:
                results.append({"id": rid, "ok": False, "message": reason})
                self.log("error", f"{rid} · {ACTIONS[step['action']]}未下发：{reason}")
                continue
            action = step["action"]
            r["mode"] = "待机" if action == "STOP" else ACTIONS[action]
            r["started"] = time.monotonic()
            r["until"] = time.monotonic() + step["duration"] if action != "STOP" else 0
            if action=='STOP':
                r['hold']=None
            if actor is not None:
                r.update(owner=owner if action != 'STOP' else None,
                         owner_kind='manual' if action != 'STOP' else None,
                         owner_label=('手动 · ' + actor) if action != 'STOP' else '未占用')
            else:
                r.update(owner=owner, owner_kind='program', owner_label='动作编排')
            self.log("command", (f"{actor} · " if actor else "") + f"{rid} · 模拟下发 {ACTIONS[action]}" + (f" #{step['index']}" if action == "PLAYTEACH" else "") + (f" ({step['direction']})" if action == "WALK" else ""))
            results.append({"id": rid, "ok": True, "message": "模拟已下发，非实机回执"})
        return results

    def command(self, data, owner="manual-local", actor="本地操作员"):
        with self.lock:
            if self.runtime_fault:
                raise FleetError("控制服务发生异常，请导出诊断信息并重启服务", 503)
            step = self.action(data)
            return {"at": now(), "action": step["action"], "results": self._send(step, owner, actor)}

    def get_program(self, pid):
        row = self.db.execute("SELECT payload FROM programs WHERE id=?", (str(pid),)).fetchone()
        if not row:
            raise FleetError("编排不存在", 404)
        return json.loads(row[0])

    def _persist_run(self):
        self.db.execute("INSERT OR REPLACE INTO runs VALUES(?,?)", (self.run["id"], json.dumps(self.run, ensure_ascii=False)))
        self.db.commit()

    def save_program(self, data):
        with self.lock:
            name = data.get("name", "")
            if not isinstance(name, str) or not name.strip() or len(name) > 60:
                raise FleetError("请填写不超过 60 字的编排名称")
            steps = data.get("steps")
            if not isinstance(steps, list) or not 1 <= len(steps) <= 30:
                raise FleetError("编排需要 1～30 个步骤")
            steps = [self.action(s, program=True) for s in steps]
            previous = self.get_program(data["id"]) if data.get("id") else None
            if previous:
                if data.get("revision") != previous.get("revision", 1):
                    raise FleetError("编排已在其他页面更新，请重新载入后编辑", 409)
                if previous.get("archived"):
                    raise FleetError("请先恢复已归档的编排", 409)
            program = {"id": previous["id"] if previous else uuid.uuid4().hex, "name": name.strip(), "steps": steps,
                       "created_at": previous["created_at"] if previous else now(), "updated_at": now(),
                       "revision": previous.get("revision", 1) + 1 if previous else 1, "archived": False}
            self.db.execute("INSERT OR REPLACE INTO programs VALUES(?,?)", (program["id"], json.dumps(program, ensure_ascii=False)))
            self.db.commit()
            self.log("program", f"保存编排：{name}")
            return program

    def archive_program(self, data):
        with self.lock:
            program = self.get_program(data.get("id"))
            archived = data.get("archived")
            if type(archived) is not bool:
                raise FleetError("归档状态无效")
            program.update(archived=archived, revision=program.get("revision", 1) + 1, updated_at=now())
            self.db.execute("UPDATE programs SET payload=? WHERE id=?", (json.dumps(program, ensure_ascii=False), program["id"]))
            self.db.commit()
            self.log("program", f"{'归档' if archived else '恢复'}编排：{program['name']}")
            return {"ok": True}

    def preflight(self, data):
        with self.lock:
            program = self.get_program(data.get("id"))
            ids = sorted({rid for s in program["steps"] for rid in s["targets"]})
            checks = []
            for rid in ids:
                r = self.robots[rid]
                reasons = []
                if r['estop']:
                    reasons.append('模拟急停已锁定')
                if not r['space_ok']:
                    reasons.append('动作空间不足')
                if not r["online"]:
                    reasons.append("设备离线")
                if r["mode"] != "待机" or r["owner"]:
                    reasons.append("设备未就绪")
                if r["alarm"]:
                    reasons.append(r["alarm"])
                if r["battery"] < 20:
                    reasons.append("模拟电量低于 20%")
                checks.append({"id": rid, "name": r["name"], "ok": not reasons, "reasons": reasons})
            errors = []
            if program.get("archived"):
                errors.append("编排已归档")
            if self.active_run():
                errors.append("已有编排运行")
            return {"ok": not errors and all(c["ok"] for c in checks), "checks": checks, "errors": errors,
                    "program": program, "total_seconds": sum(s["duration"] for s in program["steps"])}

    def start(self, data, controller=None, actor="本地操作员"):
        with self.lock:
            if self.runtime_fault:
                raise FleetError("控制服务发生异常，请导出诊断信息并重启服务", 503)
            if self.active_run():
                raise FleetError("已有编排运行，请先取消", 409)
            report = self.preflight(data)
            if not report["ok"]:
                raise FleetError("启动检查未通过：" + "；".join(report["errors"] + [c["id"] + " " + "、".join(c["reasons"]) for c in report["checks"] if not c["ok"]]), 409)
            program = report["program"]
            if "revision" in data and data["revision"] != program.get("revision", 1):
                raise FleetError("编排已修改，请重新进行启动检查", 409)
            ids = sorted({rid for s in program["steps"] for rid in s["targets"]})
            if any(not self.robots[rid]["online"] or self.robots[rid]["mode"] != "待机" for rid in ids):
                raise FleetError("参与机器人必须全部在线且待机", 409)
            self.run = {"id": uuid.uuid4().hex, "program_id": program["id"], "revision": program.get("revision", 1),
                        "name": program["name"], "status": "running", "steps": program["steps"],
                        "controller":controller, "actor":actor, "step": 0, "deadline": time.monotonic(), "targets": ids, "started_at": now(), "message": "模拟编排准备中"}
            for rid in ids:
                self.robots[rid].update(owner=self.run["id"], owner_kind="program", owner_label="动作编排")
            self.log('audit', f"{actor} · 启动编排 {program['name']} · {', '.join(ids)} · {self.run['id']}")
            self.log("program", f"开始模拟编排：{program['name']}")
            self._persist_run()
            return {"ok": True}

    def _finish(self, status, message):
        elapsed = sum(s["duration"] for s in self.run["steps"][:self.run["step"]]) - self.run.pop("frozen",max(0, self.run["deadline"] - time.monotonic()))
        if status=='failed':
            self.remove_pending(self.run['targets'],'编排故障中止')
        self.run.update(status=status, message=message, finished_at=now(), elapsed_seconds=max(0, elapsed))
        for rid in self.run["targets"]:
            self.robots[rid].update(hold=None,owner=None, owner_kind=None, owner_label="未占用", until=0, mode="待机" if self.robots[rid]["online"] else "离线")
        self.log("program", message)
        self._persist_run()

    def cancel(self, all_devices=False, actor="本地操作员"):
        with self.lock:
            if self.active_run():
                self.remove_pending(self.run['targets'],actor+' · 取消关联编排')
                self.log('audit',f"{actor} · 取消编排 {self.run['name']} · {self.run['id']}")
                self._finish("cancelled", "已取消模拟编排；后续步骤不再下发")
            if all_devices:
                self.remove_pending(list(self.robots),'全部停止')
                for r in self.robots.values():
                    r.update(hold=None,owner=None, owner_kind=None, owner_label="未占用", until=0, mode="待机" if r["online"] else "离线")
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
            battery, alarm = data.get("battery", r["battery"]), data.get("alarm", r["alarm"])
            if type(battery) is not int or not 0 <= battery <= 100:
                raise FleetError("模拟电量必须是 0～100 的整数")
            if not isinstance(alarm,str) or alarm and alarm not in inventory.FAULTS:
                raise FleetError("不支持的模拟故障")
            space = data.get('space_ok',r['space_ok'])
            if type(space) is not bool:
                raise FleetError('空间检查状态无效')
            charging = data.get('charging', r['charging'])
            connecting = data.get('connecting', r['connecting'] if 'online' not in data else False)
            if type(charging) is not bool or type(connecting) is not bool:
                raise FleetError('连接或充电状态无效')
            if connecting:
                online = False
            cfg = {**inventory.profile(r), 'name':name.strip(), 'ip':ip.strip()}
            if cfg != inventory.profile(r):
                if r['owner']:
                    raise FleetError('设备占用中，请先结束动作再修改配置',409)
                try:
                    inventory.validate([cfg if k==rid else inventory.profile(v) for k,v in self.robots.items()])
                except ValueError as exc:
                    raise FleetError(str(exc))
            with self.db:
                self.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (rid,json.dumps(cfg,ensure_ascii=False)))
            changed_online = online != r["online"]
            r.update(space_ok=space,charging=charging, connecting=connecting)
            r.update(name=name.strip(), ip=ip.strip(), online=online, battery=battery, alarm=alarm)
            self.links.snapshot(r)
            if changed_online:
                r.update(mode="待机" if online else "离线", until=0)
                if r["owner_kind"] == "manual":
                    r.update(hold=None,owner=None, owner_kind=None, owner_label="未占用")
            if not online or alarm or battery<20:
                self.log('error', f'{rid} · {r["code"]} · ' + ('连接中' if connecting else '离线' if not online else alarm or '低电量'))
            if not online or alarm or battery < 20 or not space:
                self.remove_pending([rid],'设备状态异常')
            if (not online or alarm or battery < 20 or not space) and self.active_run() and rid in self.run["targets"]:
                self._finish("failed", f"模拟编排中止：{rid} {'离线' if not online else alarm or ('空间不足' if not space else '电量低于 20%')}")
            elif alarm or battery < 20 or not space:
                r.update(until=0, mode="待机" if online else "离线")
                if r["owner_kind"] == "manual":
                    r.update(hold=None,owner=None, owner_kind=None, owner_label="未占用")
            self.log("config", f"更新 {rid} 配置；地址仅保存，不连接实机")
            return {"ok": True}

    def register(self, data, actor, preview=False):
        with self.lock:
            try:
                changes = inventory.prepare(self, data)
                if preview:
                    return {'rows':[{'id':rid, **cfg} for rid,cfg in changes.items()]}
                return inventory.apply(self, changes, actor)
            except (ValueError,csv.Error) as exc:
                raise FleetError(str(exc)) from None

    def _advance(self):
        with self.lock:
            t = time.monotonic()
            for r in self.robots.values():
                link = self.links.snapshot(r)
                previous = self.last_links.get(r['id'], '未连接')
                if previous != link['state']:
                    kind = 'error' if '失败' in link['state'] or '过期' in link['state'] else 'system'
                    self.events.submit(now(),kind,f"{r['id']} · {r['code']} · 只读链路 {previous} → {link['state']}")
                    self.last_links[r['id']] = link['state']
                if link['dds']:
                    key=(r['id'],r['code'],r['ip'])
                    current=tuple(link.get('faults',()))
                    prior=self.observed_faults.get(key,())
                    if current != prior:
                        detail='、'.join((*current,*link.get('error_details',[]))) if current else '告警已清除'
                        self.events.submit(now(),'error' if current else 'system',
                                           f"{r['id']} · {r['code']} · DDS 只读告警 {detail}")
                        self.observed_faults[key]=current
                if r["online"]:
                    r["last_seen"] = now()
                if r["until"] and t >= r["until"]:
                    self.log("system", f"{r['id']} · {r['code']} · {r['mode']} 模拟计时结束")
                    r.update(until=0, mode="待机" if r["online"] else "离线")
                    if r["owner_kind"] == "manual":
                        r.update(hold=None,owner=None, owner_kind=None, owner_label="未占用")
            self.dispatch_due()
            t = time.monotonic()  # A due program may have just acquired its deadline.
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
            self._persist_run()

    def _tick(self):
        while not self.shutdown.wait(0.05):
            try:
                self._advance()
            except Exception as exc:
                # Stop simulated outputs and latch the fault; never silently lose the worker.
                with self.lock:
                    self.runtime_fault = type(exc).__name__
                    for robot in self.robots.values():
                        robot.update(until=0, owner=None, owner_kind=None, owner_label='未占用', mode='待机' if robot['online'] else '离线')
                    if self.active_run():
                        self.run.update(status='failed', message='控制服务异常，模拟任务已中止', finished_at=now())
                    try:
                        if self.run:
                            self._persist_run()
                        self.log('error', '控制服务异常：' + self.runtime_fault)
                    except sqlite3.Error:
                        pass
                return


def create_server(port, db_path):
    data_lock = DataDirectoryLock(db_path)
    fleet = accounts = None
    try:
        protect_existing_database(db_path)
        fleet = Fleet(db_path)
        accounts = Accounts(db_path)
        maintenance = Maintenance(fleet, db_path)
        request_log = RequestLog(fleet)
        fleet.session_valid = accounts.control_active
    except Exception:
        if fleet:
            fleet.close()
        if accounts:
            accounts.close()
        data_lock.close()
        raise

    class Handler(BaseHTTPRequestHandler):
        def setup(self):
            self.request.settimeout(10)
            super().setup()

        def log_message(self, *_):
            pass

        def respond(self, status, data, content_type="application/json; charset=utf-8", cookie=None):
            body = data if isinstance(data, bytes) else json.dumps(data, ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            if cookie:
                self.send_header("Set-Cookie", cookie)
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)

        def allowed_host(self):
            return self.headers.get("Host") in (f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}")

        def sid(self):
            try:
                cookie = SimpleCookie(self.headers.get("Cookie", ""))
                return cookie['hrs_session'].value if 'hrs_session' in cookie else ''
            except Exception:
                return ''

        def asset(self, name, mime):
            return self.respond(200, (ROOT / 'static' / name).read_bytes(), mime)

        def fail_request(self, exc):
            reference = secrets.token_hex(4)
            try:
                fleet.log('error', '请求异常 ' + reference + ' · ' + type(exc).__name__)
            except Exception:
                pass
            self.respond(503, {'error': '服务暂时无法完成请求。请检查运行记录或导出诊断。参考号：' + reference})

        def do_GET(self):
            if not self.allowed_host():
                return self.respond(403, {"error": "仅允许本机访问"})
            path = urlsplit(self.path).path
            if path in ('/login', '/login.js', '/auth.css'):
                name, mime = {'/login': ('login.html', 'text/html'), '/login.js': ('login.js', 'text/javascript'), '/auth.css': ('auth.css', 'text/css')}[path]
                return self.asset(name, mime + '; charset=utf-8')
            try:
                user = accounts.session(self.sid())
                if path == '/api/session':
                    return self.respond(200, {k: user[k] for k in ('name', 'role', 'token')})
                if path == '/api/catalog':
                    return self.respond(200,catalog())
                if path in ('/api/faults','/api/recordings'):
                    query=parse_qs(urlsplit(self.path).query)
                    try:
                        if path=='/api/faults':
                            return self.respond(200,fleet.operations.faults(query))
                        if user['role']!='admin':
                            raise AuthError('仅管理员可查阅采样存档',403)
                        slot=query.get('id',[''])[0]
                        before=int(query.get('before',[2**63-1])[0])
                        return self.respond(200,fleet.operations.recordings(slot,before))
                    except (ValueError,OverflowError):
                        raise FleetError('分页参数无效')
                if path == '/api/frames':
                    if user['role']!='admin':
                        raise AuthError('仅管理员可读取原始采样',403)
                    rid=parse_qs(urlsplit(self.path).query).get('id',[''])[0]
                    with fleet.lock:
                        if rid not in fleet.robots:
                            raise FleetError('设备不存在',404)
                        fleet.links.snapshot(fleet.robots[rid])
                        link=fleet.links.links.get(rid)
                        if not link:
                            raise FleetError('尚未连接观察器',409)
                        with link.lock:
                            samples=list(link.frames)
                        fleet.log('audit',user['name']+' 导出只读采样 '+rid)
                    return self.respond(200,{'id':rid,'samples':samples})
                if path == '/api/requests':
                    request_id = parse_qs(urlsplit(self.path).query).get('id', [''])[0]
                    return self.respond(200, request_log.find(user['name'], request_id))
                if path == '/api/system':
                    return self.respond(200, maintenance.info())
                if path in ('/api/maintenance/backup', '/api/maintenance/diagnostics'):
                    if user['role'] != 'admin':
                        raise AuthError('仅管理员可导出维护数据', 403)
                    if path.endswith('/backup'):
                        result = maintenance.export()
                        fleet.log('audit', user['name'] + ' 导出业务备份（不含账号）')
                    else:
                        result = maintenance.diagnostics()
                        fleet.log('audit', user['name'] + ' 导出脱敏诊断')
                    return self.respond(200, result)
                if path == '/api/users':
                    if user['role'] != 'admin':
                        raise AuthError('仅管理员可管理账号', 403)
                    return self.respond(200, accounts.users())
                if path == '/api/state':
                    state=fleet.snapshot()
                    if user['role']!='admin':
                        for robot in state['robots']:
                            robot['policy'].pop('username',None)
                    return self.respond(200,state)
                if path == '/api/logs':
                    return self.respond(200, fleet.logs_page(parse_qs(urlsplit(self.path).query)))
                assets = {'/workspace.js':('workspace.js','text/javascript'),'/': ('index.html', 'text/html'), '/app.js': ('app.js', 'text/javascript'), '/style.css': ('style.css', 'text/css'), '/accounts': ('accounts.html', 'text/html'), '/accounts.js': ('accounts.js', 'text/javascript')}
                if path in assets:
                    name, mime = assets[path]
                    return self.asset(name, mime + '; charset=utf-8')
                self.respond(404, {'error': '页面不存在'})
            except (AuthError, FleetError, MaintenanceError, RequestError) as e:
                if e.status == 401 and path in ('/', '/accounts'):
                    return self.asset('login.html', 'text/html; charset=utf-8')
                self.respond(e.status, {'error': str(e)})
            except Exception as exc:
                self.fail_request(exc)

        def do_POST(self):
            if not self.allowed_host():
                return self.respond(403, {'error': '仅允许本机访问'})
            if self.headers.get('Content-Type', '').split(';')[0] != 'application/json':
                return self.respond(415, {'error': '需要 JSON 请求'})
            origin = self.headers.get('Origin')
            if origin and origin != 'http://' + self.headers.get('Host', ''):
                return self.respond(403, {'error': '请求来源不允许'})
            try:
                size = int(self.headers.get('Content-Length', '0'))
                path = urlsplit(self.path).path
                limit = 8 * 1024 * 1024 if path == '/api/maintenance/restore-preview' else 65536
                if not 0 < size <= limit:
                    raise FleetError('请求大小无效')
                data = json.loads(self.rfile.read(size))
                if not isinstance(data, dict):
                    raise FleetError('请求必须是对象')
                path = urlsplit(self.path).path
                if path == '/api/login':
                    sid = accounts.login(data.get('name'), data.get('password'))
                    fleet.log('audit', '账号登录：' + data['name'])
                    return self.respond(200, {'ok': True}, cookie=f'hrs_session={sid}; HttpOnly; SameSite=Strict; Path=/; Max-Age=28800')
                user = accounts.session(self.sid(), touch=True)
                if self.headers.get('X-Fleet-Token') != user['token']:
                    raise AuthError('会话校验失败，请重新登录', 403)
                if path == '/api/logout':
                    accounts.logout(self.sid())
                    fleet.revoke_pending(user['control_id'])
                    fleet.log('audit',user['name']+' · 退出登录')
                    return self.respond(200, {'ok': True}, cookie='hrs_session=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0')
                if path == '/api/password':
                    accounts.change_password(user['name'], data.get('old'), data.get('password'))
                    fleet.log('audit', '账号修改密码：' + user['name'])
                    return self.respond(200, {'ok': True})
                if (path in ('/api/groups','/api/policy','/api/users/create', '/api/users/status', '/api/robots', '/api/site', '/api/inventory', '/api/inventory/check') or path.startswith('/api/maintenance/')) and user['role'] != 'admin':
                    raise AuthError('仅管理员可执行此操作', 403)
                if path == '/api/observer':
                    if user['role']!='admin':
                        raise AuthError('仅管理员可管理只读连接',403)
                    rid=data.get('id')
                    with fleet.lock:
                        if not isinstance(rid,str) or rid not in fleet.robots:
                            raise FleetError('设备不存在',404)
                        r=fleet.robots[rid]
                        if data.get('operation')=='connect':
                            if data.get('confirmed') is not True or not r['ip'] or (data.get('ip'),data.get('code'))!=(r['ip'],r['code']):
                                raise FleetError('请重新核对设备编号和地址',409)
                            inventory.validate(inventory.profile(v) for v in fleet.robots.values())
                            policy=fleet.operations.policies[rid]
                            fleet.links.connect(r,policy,fleet.operations.capture if policy['record'] else None)
                            fleet.log('audit',user['name']+' 启动只读连接 '+rid)
                        elif data.get('operation')=='disconnect':
                            fleet.links.disconnect(rid)
                            fleet.log('audit',user['name']+' 关闭只读连接 '+rid)
                        else:
                            raise FleetError('未知连接操作')
                    return self.respond(200,{'ok':True})
                if path == '/api/site':
                    return self.respond(200, maintenance.save_site(data, user['name']))
                if path == '/api/maintenance/restore-preview':
                    return self.respond(200, maintenance.preview_restore(data, user['name']))
                if path == '/api/maintenance/restore':
                    return self.respond(200, maintenance.restore(data.get('token'), user['name']))
                if path == '/api/users/create':
                    accounts.create(data.get('name'), data.get('password'), data.get('role'))
                    fleet.log('audit', user['name'] + ' 创建账号：' + data['name'])
                    return self.respond(200, {'ok': True})
                if path == '/api/users/status':
                    accounts.set_enabled(data.get('name'), data.get('enabled'), user['name'])
                    fleet.log('audit', user['name'] + ' 更新账号状态：' + data['name'])
                    return self.respond(200, {'ok': True})
                if user['role'] == 'viewer':
                    raise AuthError('只读账号不能下发或修改任务', 403)
                if path in ('/api/groups','/api/policy','/api/ack'):
                    operation={'/api/groups':fleet.operations.group,'/api/policy':fleet.operations.settings,
                               '/api/ack':fleet.operations.acknowledge}[path]
                    try:
                        result=operation(data,user['name'])
                    except ValueError as exc:
                        raise FleetError(str(exc))
                    return self.respond(200,result)
                routes = {'/api/inventory': lambda payload: fleet.register(payload,user['name']),
                          '/api/inventory/check': lambda payload: fleet.register(payload,user['name'],True),
                          '/api/command': lambda payload: fleet.command(payload, 'manual-' + user['control_id'], user['name']), '/api/programs': fleet.save_program,
                          '/api/programs/archive': fleet.archive_program, '/api/preflight': fleet.preflight,
                          '/api/run': lambda d: fleet.start(d,'manual-'+user['control_id'],user['name']),
                          '/api/control': lambda d: fleet.control(d,user),
                          '/api/queue': lambda d: fleet.enqueue(d,user),
                          '/api/dequeue': lambda d: fleet.dequeue(d,user), '/api/cancel': lambda _: fleet.cancel(actor=user['name']),
                          '/api/stop-all': lambda _: fleet.cancel(True,user['name']), '/api/robots': fleet.configure}
                route = routes.get(path)
                if not route:
                    raise FleetError('接口不存在', 404)
                protected = {'/api/control','/api/queue','/api/dequeue','/api/inventory','/api/command', '/api/run', '/api/stop-all', '/api/cancel', '/api/programs', '/api/programs/archive', '/api/robots'}
                if path in protected:
                    code, result = request_log.execute(user['name'], self.headers.get('X-Request-ID'), path, data,
                                                       lambda: route(data), (FleetError, AuthError, MaintenanceError))
                    if not result['replayed']:
                        operation_name = {'/api/control':'状态控制','/api/queue':'排队','/api/dequeue':'取消排队','/api/inventory':'登记设备','/api/command':'手动控制','/api/run':'启动编排','/api/stop-all':'全部停止','/api/cancel':'取消编排','/api/programs':'保存编排','/api/programs/archive':'更新编排归档','/api/robots':'更新设备配置'}[path]
                        fleet.log('audit', '操作人：' + user['name'] + ' · ' + operation_name + ' · 请求 ' + result['request_id'])
                    return self.respond(code, result)
                self.respond(200, route(data))
            except (FleetError, AuthError, MaintenanceError, RequestError) as e:
                self.respond(e.status, {'error': str(e)})
            except (ValueError, TypeError, UnicodeDecodeError):
                self.respond(400, {'error': '请求格式无效'})
            except Exception as exc:
                self.fail_request(exc)

    class ManagedServer(ThreadingHTTPServer):
        allow_reuse_address = False
        daemon_threads = False

        def server_bind(self):
            if hasattr(socket, 'SO_EXCLUSIVEADDRUSE'):
                self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
            super().server_bind()

        def server_close(self):
            super().server_close()
            fleet.close()
            accounts.close()
            data_lock.close()

    try:
        server = ManagedServer(("127.0.0.1", port), Handler)
    except Exception:
        fleet.close()
        accounts.close()
        data_lock.close()
        raise
    server.fleet = fleet
    server.accounts = accounts
    server.maintenance = maintenance
    server.request_log = request_log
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
