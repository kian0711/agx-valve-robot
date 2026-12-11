"""HTTP/WS startup authentication, redacted audit and read-only diagnostics."""
from agx_studio_common import paths as _paths
from datetime import datetime
import hashlib
import hmac
import html
from http.cookies import SimpleCookie, CookieError
from http import HTTPStatus
import json
import logging
import math
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import threading
import time
from urllib.parse import parse_qs, urlsplit
from agx_studio_common.web_auth_ui import AUTH_SCRIPT

SENSITIVE = re.compile(r'password|passwd|token|secret|credential|authorization|cookie|密码|口令', re.I)
UNITS = ('agx-arm-driver.service', 'agx-arm-planning.service', 'agx-arm-servo.service',
         'agx-camera.service', 'agx-valve-detector.service', 'agx-web.service',
         'agx-studio.target', 'hm-motor.service')
COMMANDS = frozenset(('jog_start joint_start jog_heartbeat jog_stop stop disable enable '
    'driver moveit capture delete restore start pause resume goto posture relocalize '
    'stop_nav connect scan login recover_arm return_initial return_pose save_pose '
    'zero clear_error status joint_move cartesian_move teach_start teach_stop '
    'prepare execute cancel confirm run retract saved_pose_move saved_pose_heartbeat '
    'xyz_move xyz_preview xyz_heartbeat teach_on teach_off preview joint_preview '
    'workflow_plan workflow_execute workflow_gripper workflow_gripper_preview '
    'gripper_velocity gripper_command gripper_preview gripper_max gripper_max_preview plan check_execute').split())
PARAMETERS = frozenset(('seq', 'axis', 'direction', 'speed', 'speed_deg_s', 'speed_mm_s',
    'speed_percent', 'velocity', 'position', 'angle', 'joint', 'map_id', 'waypoint_id',
    'confirmed', 'all', 'enabled', 'paired_pose', 'joints', 'tcp'))


def private_text(path, limit=4096):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'r', encoding='utf-8') as stream:
        metadata = os.fstat(stream.fileno())
        if (not stat.S_ISREG(metadata.st_mode) or metadata.st_uid != os.getuid() or
                stat.S_IMODE(metadata.st_mode) != 0o600):
            raise ValueError('private file requires current owner and permissions 0600')
        value = stream.read(limit + 1)
        if len(value) > limit:
            raise ValueError('private file too large')
        return value


def read_web_token(path=None):
    """Read a private token without exposing its contents in failures."""
    path = Path(path) if path is not None else _paths.config_file('web-token')
    try:
        token = private_text(path).strip()
        if not re.fullmatch(r'[A-Za-z0-9_-]{32,256}', token):
            raise ValueError('invalid format')
        return token
    except (OSError, ValueError, UnicodeError):
        raise ValueError('Web token unavailable, invalid or not private') from None


def redact(value):
    if isinstance(value, dict):
        return {str(k): '[redacted]' if SENSITIVE.search(str(k)) else redact(v)
                for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [redact(v) for v in value]
    if isinstance(value, str) and SENSITIVE.search(value):
        return '[redacted sensitive entry]'
    return value


def _audit_value(value):
    if isinstance(value, (int, float)):
        try:
            return value if math.isfinite(value) else None
        except OverflowError:
            return None
    if isinstance(value, str) and value in ('x', 'y', 'z', 'rx', 'ry', 'rz', '+', '-',
                                            'joint1', 'joint2', 'joint3', 'joint4', 'joint5', 'joint6', 'joint7'):
        return value
    if isinstance(value, (list, tuple)) and len(value) <= 7 and all(
            isinstance(v, (int, float)) and _audit_value(v) is not None for v in value):
        return list(value)
    return None


_POST_INTERFACES = frozenset(('/auth/login', '/control', '/api/arm', '/api/hm-motor/command',
    '/api/chassis/command', '/api/chassis/login', '/api/chassis/direction',
    '/api/valve/workflow', '/api/valve/calibration', '/api/panorama',
    '/api/photos/capture', '/api/photos/delete', '/api/photos/restore',
    '/api/jetson-network/scan', '/api/jetson-network/connect', '/api/ui-error'))


def _audit_interface(path):
    if path in _POST_INTERFACES:
        return path
    if path in ('/api/dog-ops/login', '/api/dog-ops/profiles', '/api/dog-ops/jobs'):
        return path
    match = re.fullmatch(r'/api/dog-ops/(jobs|profiles)/[^/]+/(update|delete|move|start|confirm|cancel)', path)
    if match:
        return '/api/dog-ops/' + match[1] + '/:id/' + match[2]
    match = re.fullmatch(r'/api/dog-ops/(queue|recovery|localization)/(start|stop|heartbeat|reseed)', path)
    if match:
        return '/api/dog-ops/' + match[1] + '/' + match[2]
    return '/api/unknown'


class _PrivateRotatingHandler(RotatingFileHandler):
    def _open(self):
        fd = os.open(self.baseFilename, os.O_WRONLY | os.O_APPEND | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        os.fchmod(fd, 0o600)
        return os.fdopen(fd, 'a', encoding=self.encoding)

    def doRollover(self):
        # Archive by rename only. Never remove older audit files or backups.
        if self.stream:
            self.stream.close()
            self.stream = None
        archive = Path(self.baseFilename).parent / 'audit-archive'
        archive.mkdir(mode=0o700, exist_ok=True)
        while True:
            target = archive / (Path(self.baseFilename).name + '.' +
                                str(time.time_ns()) + '.' + secrets.token_hex(8))
            if not target.exists():
                break
        os.rename(self.baseFilename, target)
        self.stream = self._open()

    def handleError(self, record):
        raise OSError('audit log write failed')


class AuditLog:
    def __init__(self, path, mode):
        path = Path(path).expanduser()
        path.parent.mkdir(parents=True, exist_ok=True)
        self.mode = mode
        self.lock = threading.Lock()
        self.handler = _PrivateRotatingHandler(path, maxBytes=5*1024*1024, backupCount=0,
                                           encoding='utf-8', delay=False)
        os.chmod(path, 0o600)
        self.handler.setFormatter(logging.Formatter('%(message)s'))

    def record(self, ip, session, interface, data, result):
        interface = _audit_interface(interface)
        command = data.get('cmd', data.get('action', interface.rsplit('/', 1)[-1])) if isinstance(data, dict) else 'request'
        if command == 'jog_heartbeat':
            return
        command = command if isinstance(command, str) and command in COMMANDS else 'request'
        params = {k: _audit_value(v) for k, v in (data.items() if isinstance(data, dict) else [])
                  if k in PARAMETERS and _audit_value(v) is not None}
        entry = {'time': datetime.now().astimezone().isoformat(), 'mode': self.mode,
                 'source_ip': ip, 'session_id': session or 'unauthenticated',
                 'interface': interface, 'cmd': command, 'parameters': params,
                 'result': result}
        record = logging.LogRecord('agx.audit', logging.INFO, '', 0,
                                   json.dumps(entry, ensure_ascii=False, allow_nan=False), (), None)
        with self.lock:
            self.handler.handle(record)

    def close(self):
        self.handler.close()


class WebSecurity:
    def __init__(self, mode, port, control_port, token_file, audit, logger, *, require_login=False):
        self.mode, self.port, self.control_port = mode, port, control_port
        # The device console is permanently passwordless by default. Legacy
        # authenticated integrations must explicitly opt in at construction.
        self.require_login = require_login
        self.allowed_origins = (tuple(mode.allowed_origins) if mode.mode == 'debug' else
            (f'http://127.0.0.1:{port}', f'http://localhost:{port}'))
        # A fixed, administrator-configured reverse-proxy origin. Never trust
        # Host/X-Forwarded-* headers to grant an origin access.
        self.public_control_port = self.control_port
        configured = os.environ.get('AGX_PUBLIC_WEB_ORIGINS', '')
        public_origins = tuple(dict.fromkeys(x.strip() for x in configured.split(',') if x.strip()))
        if not public_origins:
            legacy = os.environ.get('AGX_PUBLIC_WEB_ORIGIN', '')
            public_origins = (legacy,) if legacy else ()
        self.public_origins = public_origins
        parsed_origins = []
        for public_origin in public_origins:
            parsed = urlsplit(public_origin)
            if (parsed.scheme not in ('http', 'https') or not parsed.hostname
                    or parsed.username or parsed.password or parsed.path
                    or parsed.query or parsed.fragment or '*' in public_origin):
                raise ValueError('AGX_PUBLIC_WEB_ORIGINS must contain explicit HTTP(S) origins')
            parsed_origins.append(parsed)
        if parsed_origins:
            parsed = parsed_origins[0]
            self.public_control_port = parsed.port or (443 if parsed.scheme == 'https' else 80)
            self.allowed_origins = tuple(dict.fromkeys((*self.allowed_origins, *public_origins)))
        self.audit = audit
        self.lock = threading.Lock()
        self.sessions = {}
        self.login_failures = {}
        self.session_idle_seconds = 5 * 24 * 60 * 60
        self.session_absolute_seconds = 5 * 24 * 60 * 60
        self.login_failure_limit = 5
        self.login_window_seconds = 60
        self.token = None
        if not self.require_login:
            return
        try:
            self.token = read_web_token(token_file)
        except (OSError, ValueError, UnicodeError):
            logger.error('Web token missing, invalid or not private; authenticated requests denied')

    def origin_allowed(self, headers, *, required=False):
        origin = headers.get('Origin')
        return origin in self.allowed_origins if origin is not None else not required

    def authenticate(self, headers, *, method='GET', websocket=False):
        if not self.origin_allowed(headers, required=websocket):
            return None
        if not self.require_login:
            return 'local-console'
        if self.token is None:
            return None
        auth = headers.get('Authorization', '')
        if auth:
            if not auth.startswith('Bearer ') or not hmac.compare_digest(auth[7:].encode('utf-8'), self.token.encode('utf-8')):
                return None
            return 'bearer-' + hashlib.sha256(self.token.encode()).hexdigest()[:16]
        if method == 'POST' and not headers.get('Origin'):
            return None
        try:
            cookie = SimpleCookie(); cookie.load(headers.get('Cookie', ''))
            item = cookie.get('AGXStudioSession')
            session = item.value if item else ''
        except CookieError:
            return None
        now = time.monotonic()
        with self.lock:
            entry = self.sessions.get(session)
            if entry is None or min(entry['idle'], entry['absolute']) <= now:
                self.sessions.pop(session, None)
                return None
            entry['idle'] = min(now + self.session_idle_seconds, entry['absolute'])
        return 'session-' + hashlib.sha256(session.encode()).hexdigest()[:16]

    def session_headers(self, headers):
        """Report expiry without renewing or disclosing the session identifier."""
        if not self.require_login:
            return []
        try:
            cookie = SimpleCookie(); cookie.load(headers.get('Cookie', ''))
            session = cookie['AGXStudioSession'].value
        except (CookieError, KeyError):
            return []
        now = time.monotonic()
        with self.lock:
            entry = self.sessions.get(session)
            if entry is None:
                return []
            remaining = max(0, int(min(entry['idle'], entry['absolute']) - now))
            absolute = max(0, int(entry['absolute'] - now))
        return [('X-AGX-Session-Expires-In', str(remaining)),
                ('X-AGX-Session-Absolute-In', str(absolute))]

    def login_cookie(self, headers):
        if not self.require_login:
            return None
        if not headers.get('Authorization', '').startswith('Bearer '):
            return None
        if not self.authenticate(headers, method='POST'):
            return None
        now = time.monotonic()
        with self.lock:
            self.sessions = {key: entry for key, entry in self.sessions.items()
                             if min(entry['idle'], entry['absolute']) > now}
            if len(self.sessions) >= 128:
                del self.sessions[next(iter(self.sessions))]
            session = secrets.token_urlsafe(32)
            self.sessions[session] = {'idle': now + self.session_idle_seconds,
                                     'absolute': now + self.session_absolute_seconds}
        return ('AGXStudioSession=' + session + '; Path=/; HttpOnly; SameSite=Strict; Max-Age='
                + str(self.session_absolute_seconds))

    def attempt_login(self, headers, peer):
        """Bound failed attempts per peer; do not throttle authenticated control."""
        if not self.require_login:
            status = 200 if self.origin_allowed(headers) else 403
            self.audit.record(peer, 'local-console', '/auth/login', {'cmd':'login'},
                              {'ok':status == 200, 'status':status})
            return None, status, 0
        now = time.monotonic()
        with self.lock:
            self.login_failures = {ip: entry for ip, entry in self.login_failures.items()
                                   if entry['until'] > now}
            entry = self.login_failures.get(peer)
            limited = entry is not None and entry['count'] >= self.login_failure_limit
            retry = max(1, math.ceil(entry['until']-now)) if limited else 0
            cookie = None
            status = 429 if limited else 401
            if not limited:
                # Bearer authentication does not acquire the session lock.
                valid = (headers.get('Authorization', '').startswith('Bearer ') and
                         self.authenticate(headers, method='POST'))
                if valid:
                    self.login_failures.pop(peer, None)
                else:
                    if peer not in self.login_failures and len(self.login_failures) >= 1024:
                        del self.login_failures[next(iter(self.login_failures))]
                    if entry is None:
                        entry = {'count':0, 'until':now+self.login_window_seconds}
                        self.login_failures[peer] = entry
                    entry['count'] += 1
        if not limited and valid:
            cookie = self.login_cookie(headers)
            status = 200 if cookie else 401
        self.audit.record(peer, None, '/auth/login', {'cmd':'login'},
                          {'ok':status==200, 'status':status})
        return cookie, status, retry

    async def websocket_request(self, connection, request):
        if request.path != '/control':
            return connection.respond(HTTPStatus.NOT_FOUND, 'Not found\n')
        if not self.authenticate(request.headers, websocket=True):
            return connection.respond(HTTPStatus.UNAUTHORIZED, 'Authentication required\n')
        return None

    def render_html(self, raw):
        """Inject public connection metadata; never embed the Web token."""
        page = raw.decode('utf-8') if isinstance(raw, bytes) else raw
        config = json.dumps({'control_port': self.control_port,
                             'public_origins': list(self.public_origins),
                             'authentication_required': self.require_login}).replace('<', '\\u003c')
        script = '<script>window.AGX_CONFIG=' + config + ';\n' + AUTH_SCRIPT + '</script>'
        page = page.replace('</head>', script + '</head>', 1)
        if self.mode.mode == 'debug':
            summary = html.escape(json.dumps(self.mode.differences(), ensure_ascii=False))
            banner = '<aside class="agx-debug-banner" role="status"><strong>调试模式</strong> ' + summary + '</aside>'
            style = ('<style>.agx-debug-banner{position:fixed;top:0;left:0;right:0;z-index:2147483000;'
                     'background:#a80f16;color:white;padding:10px 16px;font:14px/1.4 sans-serif;'
                     'max-height:96px;overflow:auto}body{padding-top:48px!important}'
                     'body>header{top:48px}#agx-web-login{z-index:2147483647;max-width:420px;'
                     'padding:24px;border:1px solid #aaa}#agx-web-login input{width:100%;margin:12px 0}</style>')
            page = page.replace('</head>', style + '</head>', 1)
            page = re.sub(r'(<body\b[^>]*>)', lambda m: m.group(1)+banner, page, count=1, flags=re.I)
        return page.encode('utf-8')


class Diagnostics:
    """Only fixed read-only systemctl/journalctl operations; injectable test runner."""
    def __init__(self, security, parameters, runner=None):
        self.security, self.parameters = security, parameters
        self.runner = runner if runner is not None else subprocess.run

    def get(self, path, query):
        if path == '/api/diag/status':
            states = {}
            for unit in UNITS:
                try:
                    result = self.runner(['systemctl', '--user', 'is-active', unit],
                                         capture_output=True, text=True, timeout=2)
                    value = result.stdout.strip()
                    states[unit] = value if value in ('active', 'inactive', 'failed',
                        'activating', 'deactivating', 'reloading') else 'unknown'
                except (OSError, subprocess.TimeoutExpired):
                    states[unit] = 'unavailable'
            return {'mode': self.security.mode.mode,
                    'differences': self.security.mode.differences(), 'services': states}
        if path == '/api/diag/params':
            return redact(self.parameters())
        if path == '/api/diag/logs':
            values = parse_qs(query)
            if set(values) - {'unit', 'lines'} or len(values.get('unit', [])) != 1:
                raise ValueError('invalid diagnostic arguments')
            unit = values['unit'][0]
            if unit not in UNITS or len(values.get('lines', ['100'])) != 1:
                raise ValueError('unit not allowed')
            try:
                lines = int(values.get('lines', ['100'])[0])
            except ValueError:
                raise ValueError('invalid line count') from None
            if not 1 <= lines <= 500:
                raise ValueError('line count must be 1..500')
            result = self.runner(['journalctl', '--user', '--unit='+unit, '--lines='+str(lines),
                '--output=json', '--no-pager'], capture_output=True, text=True, timeout=5)
            if result.returncode:
                raise ValueError('journal unavailable')
            messages = []
            for line in result.stdout.splitlines()[-lines:]:
                try:
                    message = json.loads(line).get('MESSAGE', '')
                except (ValueError, AttributeError):
                    continue
                message = str(redact(str(message)))[:4000]
                if self.security.token:
                    message = message.replace(self.security.token, '[redacted]')
                messages.append(message)
            return {'unit': unit, 'logs': messages}
        raise KeyError('unknown diagnostic route')


def binding_from_mode(mode, requested, port, control_port):
    """ROS overrides cannot widen the startup mode's binding policy."""
    if requested != mode.bind_address:
        raise ValueError('bind_address must match the startup mode policy')
    if not 1 <= port <= 65535 or not 1 <= control_port <= 65535 or port == control_port:
        raise ValueError('invalid HTTP/control ports')
    return mode.bind_address
