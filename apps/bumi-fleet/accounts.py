"""Local account authentication. Passwords are never stored or logged."""
import hashlib
import hmac
import re
import secrets
import sqlite3
import threading
import time


class AuthError(Exception):
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


class Accounts:
    def __init__(self, path):
        self.lock = threading.RLock()
        self.db = sqlite3.connect(str(path), check_same_thread=False)
        self.db.execute('CREATE TABLE IF NOT EXISTS users (name TEXT PRIMARY KEY, salt TEXT, digest TEXT, role TEXT, enabled INTEGER)')
        self.db.commit()
        self.sessions = {}
        self.failures = []
        self.dummy_salt = secrets.token_hex(16)

    def close(self):
        self.db.close()

    def has_users(self):
        return bool(self.db.execute('SELECT 1 FROM users LIMIT 1').fetchone())

    @staticmethod
    def password_digest(password, salt):
        return hashlib.pbkdf2_hmac('sha256', password.encode('utf-8'), bytes.fromhex(salt), 600000).hex()

    @staticmethod
    def validate(name, password):
        if not isinstance(name, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{3,40}', name):
            raise AuthError('账号需为 3～40 位英文字母、数字、下划线、点或短横线')
        if not isinstance(password, str) or not 12 <= len(password) <= 128:
            raise AuthError('密码需为 12～128 个字符，请使用独立的长密码')

    def create(self, name, password, role='operator', initial=False):
        with self.lock:
            if initial and self.has_users():
                raise AuthError('管理员已初始化')
            self.validate(name, password)
            if role not in ('admin', 'operator', 'viewer'):
                raise AuthError('角色无效')
            salt = secrets.token_hex(16)
            try:
                self.db.execute('INSERT INTO users VALUES(?,?,?,?,1)', (name, salt, self.password_digest(password, salt), role))
                self.db.commit()
            except sqlite3.IntegrityError:
                self.db.rollback()
                raise AuthError('账号已存在', 409)

    def login(self, name, password):
        with self.lock:
            now = time.monotonic()
            self.failures = [t for t in self.failures if now - t < 60]
            if len(self.failures) >= 5:
                raise AuthError('尝试过于频繁，请一分钟后重试', 429)
            if not isinstance(name, str) or not isinstance(password, str) or len(name) > 40 or len(password) > 128:
                raise AuthError('账号或密码不正确', 401)
            row = self.db.execute('SELECT salt,digest,role,enabled FROM users WHERE name=?', (name,)).fetchone()
            digest = self.password_digest(password, row[0] if row else self.dummy_salt)
            if not row or not hmac.compare_digest(digest, row[1]) or not row[3]:
                self.failures.append(now)
                raise AuthError('账号或密码不正确', 401)
            self.sessions = {k: v for k, v in self.sessions.items() if now - v['last'] < 1800 and now - v['created'] < 28800}
            sid = secrets.token_urlsafe(32)
            self.sessions[sid] = {'name': name, 'role': row[2], 'token': secrets.token_urlsafe(32), 'control_id': secrets.token_hex(16), 'last': now, 'created': now}
            return sid

    def session(self, sid, touch=False):
        with self.lock:
            s = self.sessions.get(sid)
            now = time.monotonic()
            if not s or now - s['last'] >= 1800 or now - s['created'] >= 28800:
                self.sessions.pop(sid, None)
                raise AuthError('请登录后继续', 401)
            # Polling does not extend the idle timeout; user mutations do.
            if touch:
                s['last'] = now
            return dict(s)

    def control_active(self, control_id):
        with self.lock:
            now = time.monotonic()
            return any(s['control_id']==control_id and now-s['created']<28800 and now-s['last']<1800
                       for s in self.sessions.values())

    def logout(self, sid):
        with self.lock:
            self.sessions.pop(sid, None)

    def users(self):
        with self.lock:
            return [dict(zip(('name', 'role', 'enabled'), r)) for r in self.db.execute('SELECT name,role,enabled FROM users ORDER BY name')]

    def set_enabled(self, name, enabled, actor):
        with self.lock:
            if type(enabled) is not bool or not isinstance(name, str):
                raise AuthError('账号状态格式无效')
            if name == actor and not enabled:
                raise AuthError('不能停用自己的账号')
            row = self.db.execute('SELECT role,enabled FROM users WHERE name=?', (name,)).fetchone()
            if not row:
                raise AuthError('账号不存在', 404)
            if not enabled and row[0] == 'admin' and row[1] and self.db.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND enabled=1").fetchone()[0] <= 1:
                raise AuthError('至少保留一个启用的管理员')
            self.db.execute('UPDATE users SET enabled=? WHERE name=?', (int(enabled), name))
            self.db.commit()
            self.sessions = {k: v for k, v in self.sessions.items() if v['name'] != name}

    def change_password(self, name, old, new):
        with self.lock:
            self.validate(name, new)
            row = self.db.execute('SELECT salt,digest FROM users WHERE name=?', (name,)).fetchone()
            if not isinstance(old, str) or len(old) > 128 or not row or not hmac.compare_digest(self.password_digest(old, row[0]), row[1]):
                raise AuthError('原密码不正确')
            salt = secrets.token_hex(16)
            self.db.execute('UPDATE users SET salt=?,digest=? WHERE name=?', (salt, self.password_digest(new, salt), name))
            self.db.commit()
            self.sessions = {k: v for k, v in self.sessions.items() if v['name'] != name}
