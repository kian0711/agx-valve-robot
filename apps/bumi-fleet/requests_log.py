"""Durable request receipts: duplicates never cause a second dispatch."""
import hashlib
import json
import re
from datetime import datetime, timezone


class RequestError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class RequestLog:
    def __init__(self, fleet):
        self.fleet = fleet
        with fleet.lock, fleet.db:
            fleet.db.execute('''CREATE TABLE IF NOT EXISTS requests (
                actor TEXT, request_id TEXT, fingerprint TEXT, route TEXT, status TEXT,
                http_status INTEGER, response TEXT, created_at TEXT,
                PRIMARY KEY(actor, request_id))''')
            fleet.db.execute("UPDATE requests SET status='uncertain',http_status=409 WHERE status='pending'")

    @staticmethod
    def validate_id(request_id):
        if not isinstance(request_id, str) or not re.fullmatch(r'[A-Za-z0-9_-]{16,80}', request_id):
            raise RequestError('缺少有效请求编号，请刷新控制台后重试')

    def find(self, actor, request_id):
        self.validate_id(request_id)
        with self.fleet.lock:
            row = self.fleet.db.execute('SELECT route,status,http_status,response,created_at FROM requests WHERE actor=? AND request_id=?', (actor, request_id)).fetchone()
            if not row:
                raise RequestError('未找到该请求记录。尚不能据此确认动作是否执行，请核对运行记录。', 404)
            return {'request_id': request_id, 'route': row[0], 'status': row[1], 'http_status': row[2],
                    'response': json.loads(row[3]) if row[3] else None, 'created_at': row[4]}

    def execute(self, actor, request_id, route, data, operation, expected_errors):
        self.validate_id(request_id)
        fingerprint = hashlib.sha256(json.dumps([route, data], ensure_ascii=False, sort_keys=True, allow_nan=False).encode()).hexdigest()
        with self.fleet.lock:
            row = self.fleet.db.execute('SELECT fingerprint,status,http_status,response FROM requests WHERE actor=? AND request_id=?', (actor, request_id)).fetchone()
            if row:
                if fingerprint != row[0]:
                    raise RequestError('该请求编号已用于不同操作，请勿重复使用', 409)
                if row[1] in ('pending', 'uncertain'):
                    raise RequestError('该请求的执行结果尚未确认，不会再次下发。请核对运行记录。', 409)
                return row[2], {**json.loads(row[3]), 'request_id': request_id, 'replayed': True}
            with self.fleet.db:
                self.fleet.db.execute('INSERT INTO requests VALUES(?,?,?,?,?,?,?,?)', (
                    actor, request_id, fingerprint, route, 'pending', None, None, datetime.now(timezone.utc).isoformat()))
            try:
                result, code, status = operation(), 200, 'succeeded'
            except expected_errors as exc:
                result, code, status = {'error': str(exc)}, exc.status, 'rejected'
            except Exception:
                # The operation may already have affected runtime state. Never blindly retry it.
                self.fleet.db.rollback()
                with self.fleet.db:
                    self.fleet.db.execute("UPDATE requests SET status='uncertain',http_status=409 WHERE actor=? AND request_id=?", (actor, request_id))
                raise
            with self.fleet.db:
                self.fleet.db.execute('UPDATE requests SET status=?,http_status=?,response=? WHERE actor=? AND request_id=?', (
                    status, code, json.dumps(result, ensure_ascii=False), actor, request_id))
            return code, {**result, 'request_id': request_id, 'replayed': False}
