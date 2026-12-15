"""Business-data maintenance. Account credentials and runtime state are never imported."""
import hashlib
import inventory
import json
import os
from pathlib import Path
import platform
import secrets
import shutil
import time
from datetime import datetime, timezone

from product import PRODUCT_NAME, PRODUCT_VERSION, BACKUP_FORMAT, BACKUP_VERSION


class MaintenanceError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def stamp():
    return datetime.now(timezone.utc).isoformat()


class Maintenance:
    def __init__(self, fleet, db_path):
        self.fleet = fleet
        self.db_path = Path(db_path)
        self.backup_dir = self.db_path.parent / 'business-backups'
        self.started = time.monotonic()
        self.started_at = stamp()
        self.plans = {}
        with fleet.lock:
            fleet.db.execute('CREATE TABLE IF NOT EXISTS workspace_meta (key TEXT PRIMARY KEY, payload TEXT)')
            fleet.db.commit()

    @staticmethod
    def validate_site(data):
        if not isinstance(data, dict):
            raise MaintenanceError('现场配置格式无效')
        result = {}
        for field, default, limit in (('customer', '', 80), ('site_name', '本地工作空间', 60), ('notes', '', 300)):
            value = data.get(field, default)
            if not isinstance(value, str) or len(value) > limit or any(ord(c) < 32 and c not in '\n\t' for c in value):
                raise MaintenanceError(f'现场配置 {field} 长度或内容无效')
            result[field] = value.strip()
        if not result['site_name']:
            raise MaintenanceError('现场名称不能为空')
        return result

    def site(self):
        with self.fleet.lock:
            row = self.fleet.db.execute("SELECT payload FROM workspace_meta WHERE key='site'").fetchone()
            return json.loads(row[0]) if row else self.validate_site({})

    def save_site(self, data, actor):
        value = self.validate_site(data)
        with self.fleet.lock, self.fleet.db:
            self.fleet.db.execute("INSERT OR REPLACE INTO workspace_meta VALUES('site',?)", (json.dumps(value, ensure_ascii=False),))
        self.fleet.log('config', f'{actor} 更新现场配置')
        return {'ok': True, 'site': value}

    def _content(self):
        # Caller holds fleet.lock. Deliberately enumerate allowed business fields.
        devices = [{'id': r['id'], **inventory.profile(r)} for r in self.fleet.robots.values()]
        programs = [json.loads(r[0]) for r in self.fleet.db.execute('SELECT payload FROM programs ORDER BY id')]
        return {'site': self.site(), 'devices': devices, 'programs': programs}

    @staticmethod
    def digest(content):
        return hashlib.sha256(json.dumps(content, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()).hexdigest()

    def export(self):
        with self.fleet.lock:
            return {'format': BACKUP_FORMAT, 'schema_version': BACKUP_VERSION, 'product_version': PRODUCT_VERSION,
                    'exported_at': stamp(), **self._content()}

    def validate_backup(self, data):
        if not isinstance(data, dict) or data.get('format') != BACKUP_FORMAT or type(data.get('schema_version')) is not int or data['schema_version'] != BACKUP_VERSION:
            raise MaintenanceError('不是受支持的涵锐杉业务备份文件')
        if set(data) - {'format', 'schema_version', 'product_version', 'exported_at', 'site', 'devices', 'programs'}:
            raise MaintenanceError('备份含有不支持的字段；不能导入账号或运行状态')
        site = self.validate_site(data.get('site'))
        devices = data.get('devices')
        if not isinstance(devices, list) or len(devices) != 5:
            raise MaintenanceError('备份必须包含五台设备配置')
        normalized_devices, seen = [], set()
        for r in devices:
            if not isinstance(r, dict) or set(r) not in ({'id', 'name', 'ip'}, {'id', *inventory.FIELDS}):
                raise MaintenanceError('设备字段无效')
            rid, name, ip = r['id'], r['name'], r['ip']
            if not isinstance(rid, str) or rid not in self.fleet.robots or rid in seen:
                raise MaintenanceError('设备编号未知或重复')
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30 or not isinstance(ip, str) or len(ip) > 100:
                raise MaintenanceError('设备名称或地址无效')
            seen.add(rid)
            normalized_devices.append({'id':rid, **inventory.profile(r)})
        try:
            inventory.validate(normalized_devices)
        except ValueError as exc:
            raise MaintenanceError(str(exc)) from None
        programs = data.get('programs')
        if not isinstance(programs, list) or len(programs) > 1000:
            raise MaintenanceError('备份编排数量不能超过 1000')
        normalized_programs, seen = [], set()
        for p in programs:
            if not isinstance(p, dict) or set(p) - {'id', 'name', 'steps', 'created_at', 'updated_at', 'revision', 'archived'}:
                raise MaintenanceError('编排字段无效')
            pid, name, steps = p.get('id'), p.get('name'), p.get('steps')
            if not isinstance(pid, str) or len(pid) != 32 or any(c not in '0123456789abcdef' for c in pid) or pid in seen:
                raise MaintenanceError('编排编号无效或重复')
            if not isinstance(name, str) or not 1 <= len(name.strip()) <= 60:
                raise MaintenanceError('编排名称无效')
            if not isinstance(steps, list) or not 1 <= len(steps) <= 30:
                raise MaintenanceError('每个编排需要 1～30 个步骤')
            for step in steps:
                if not isinstance(step, dict) or set(step) - {'targets', 'action', 'duration', 'index', 'direction'}:
                    raise MaintenanceError('步骤含有未知字段')
            steps = [self.fleet.action(s, program=True) for s in steps]
            revision, archived = p.get('revision', 1), p.get('archived', False)
            if type(revision) is not int or not 1 <= revision <= 2147483647 or type(archived) is not bool:
                raise MaintenanceError('编排版本或归档状态无效')
            created = p.get('created_at', stamp())
            if not isinstance(created, str) or len(created) > 40:
                raise MaintenanceError('编排时间格式无效')
            try:
                datetime.fromisoformat(created)
            except ValueError:
                raise MaintenanceError('编排时间格式无效')
            seen.add(pid)
            normalized_programs.append({'id': pid, 'name': name.strip(), 'steps': steps, 'created_at': created,
                                        'updated_at': stamp(), 'revision': revision, 'archived': archived})
        return {'site': site, 'devices': normalized_devices, 'programs': normalized_programs}

    def _require_idle(self):
        if self.fleet.queue or self.fleet.active_run() or any(r['owner'] or r['until'] for r in self.fleet.robots.values()):
            raise MaintenanceError('请先结束全部模拟动作和编排，再恢复数据', 409)

    def preview_restore(self, data, actor):
        with self.fleet.lock:
            self._require_idle()
            normalized = self.validate_backup(data)
            current = self._content()
            token = secrets.token_urlsafe(24)
            self.plans = {k: v for k, v in self.plans.items() if v['expires'] > time.monotonic()}
            if len(self.plans) >= 20:
                raise MaintenanceError('待确认恢复过多，请稍后重试', 429)
            self.plans[token] = {'data': normalized, 'base': self.digest(current), 'actor': actor, 'expires': time.monotonic() + 300}
            existing = {p['id'] for p in current['programs']}
            incoming = {p['id'] for p in normalized['programs']}
            return {'token': token, 'expires_in': 300, 'devices': 5, 'programs': len(incoming),
                    'added': len(incoming - existing), 'replaced': len(incoming & existing), 'removed': len(existing - incoming),
                    'site_name': normalized['site']['site_name'],
                    'message': '恢复会替换设备配置、现场信息和整个编排库；账号、日志和任务历史保持不变。'}

    def restore(self, token, actor):
        with self.fleet.lock:
            plan = self.plans.get(token) if isinstance(token, str) else None
            if not plan or plan['actor'] != actor or plan['expires'] < time.monotonic():
                raise MaintenanceError('恢复确认已失效，请重新选择文件并检查', 409)
            self._require_idle()
            current = self._content()
            if self.digest(current) != plan['base']:
                self.plans.pop(token, None)
                raise MaintenanceError('检查后配置已有变化，请重新检查备份', 409)
            self.backup_dir.mkdir(parents=True, exist_ok=True)
            name = 'before-restore-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + secrets.token_hex(4) + '.json'
            target = self.backup_dir / name
            # Exclusive creation; any backup failure prevents all database changes.
            with target.open('x', encoding='utf-8') as f:
                json.dump(self.export(), f, ensure_ascii=False, indent=2)
                f.flush()
                os.fsync(f.fileno())
            data = plan['data']
            revisions = {p['id']: p.get('revision', 1) for p in current['programs']}
            with self.fleet.db:
                self.fleet.db.execute('DELETE FROM programs')
                for p in data['programs']:
                    p = {**p, 'revision': max(p['revision'], revisions.get(p['id'], 0)) + 1}
                    self.fleet.db.execute('INSERT INTO programs VALUES(?,?)', (p['id'], json.dumps(p, ensure_ascii=False)))
                for r in data['devices']:
                    self.fleet.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (r['id'], json.dumps(inventory.profile(r), ensure_ascii=False)))
                self.fleet.db.execute("INSERT OR REPLACE INTO workspace_meta VALUES('site',?)", (json.dumps(data['site'], ensure_ascii=False),))
            self.fleet.links.close()
            for r in data['devices']:
                self.fleet.robots[r['id']].update(inventory.profile(r))
            self.plans.clear()
            self.fleet.log('config', f'{actor} 恢复业务备份；原配置已另存 {name}')
            return {'ok': True, 'safety_backup': name, 'programs': len(data['programs'])}

    def info(self):
        with self.fleet.lock:
            return {'product': PRODUCT_NAME, 'version': PRODUCT_VERSION, 'mode': 'simulation', 'live_enabled': False,
                    'event_channel': self.fleet.events.health(), 'runtime_fault': self.fleet.runtime_fault, 'worker_alive': self.fleet.worker.is_alive(),
                    'started_at': self.started_at, 'uptime_seconds': int(time.monotonic() - self.started),
                    'site': self.site(), 'database_bytes': self.db_path.stat().st_size,
                    'free_disk_bytes': shutil.disk_usage(self.db_path.parent).free,
                    'program_count': self.fleet.db.execute('SELECT COUNT(*) FROM programs').fetchone()[0],
                    'history_count': self.fleet.db.execute('SELECT COUNT(*) FROM runs').fetchone()[0],
                    'log_count': self.fleet.db.execute('SELECT COUNT(*) FROM logs').fetchone()[0],
                    'backup_files': sorted(p.name for p in self.backup_dir.glob('before-restore-*.json'))[-20:]}

    def diagnostics(self):
        with self.fleet.lock:
            integrity = self.fleet.db.execute('PRAGMA quick_check').fetchone()[0] == 'ok'
            return {'format': 'hanruishan-diagnostics-v1', 'created_at': stamp(), 'product_version': PRODUCT_VERSION,
                    'platform': platform.system(), 'platform_release': platform.release(), 'python_version': platform.python_version(),
                    'mode': 'simulation', 'database_ok': integrity, 'worker_alive': self.fleet.worker.is_alive(),
                    'event_channel': self.fleet.events.health(), 'runtime_fault': self.fleet.runtime_fault, 'uptime_seconds': int(time.monotonic() - self.started),
                    'device_count': len(self.fleet.robots), 'online_count': sum(r['online'] for r in self.fleet.robots.values()),
                    'run_status': self.fleet.run['status'] if self.fleet.run else 'idle',
                    'log_counts': dict(self.fleet.db.execute('SELECT kind,COUNT(*) FROM logs GROUP BY kind')),
                    'excluded': ['账号与密码哈希', '会话令牌', '客户名称', '设备名称与地址', '原始日志', '文件路径', '编排内容']}
