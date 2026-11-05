"""Small web console for the agx_arm_ws camera and valve detector topics."""
from agx_studio_common.static_resources import static_text
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.web_camera_valve')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)

import json
import os
import subprocess
import threading
import time
import queue
import asyncio
from pathlib import Path
from agx_studio_common.mode import load_ros_mode
from agx_task_workflow.systemd_jobs import MotionUnits, require_managed_web
from agx_studio_common.site_config import load_site
from agx_studio_common.web_security import WebSecurity, AuditLog, Diagnostics, binding_from_mode
from websockets.asyncio.server import serve
from rclpy.executors import SingleThreadedExecutor, ExternalShutdownException
from agx_studio_web.web_arm import WebArm
from agx_studio_web.arm_ui import ARM_HTML
from agx_chassis_bridge.chassis_direction import ChassisDirection, DIRECTION_HTML
ARM_HTML = ARM_HTML.replace('<!-- CHASSIS_DIRECTION -->', DIRECTION_HTML)

def split_arm_panel(html):
    grid='<div class="grid arm-layout">'
    start=html.find(grid)
    script=html.find('<script>',start)
    close=html.find('</section>',start,script)
    end=html.rfind('</div>',start,close)+len('</div>')
    if min(start,script,close)<0 or end<=start:
        raise ValueError('cannot isolate model and end-effector control panel')
    header=html[:start]+'</section>'
    style='''<style>#arm-live-panel{margin-top:14px;padding:16px;border:1px solid #e5e5ea;border-radius:18px;background:#fff;box-shadow:0 3px 18px rgba(18,32,53,.035)}#arm-live-panel .arm-layout{display:grid;grid-template-columns:minmax(0,1.4fr) minmax(360px,1fr);align-items:start;gap:16px;margin-top:0}#arm-live-panel .arm-viewer{order:1;min-width:0}#arm-live-panel .arm-controls{order:2;display:block!important;min-width:0;padding:16px;background:#fbfbfd;border:1px solid #e5e5ea;border-radius:12px}@media(max-width:800px){#arm-live-panel .arm-layout{grid-template-columns:1fr}}</style>'''
    panel=style+'<section class="card arm-live-panel" id="arm-live-panel">'+html[start:end]+'</section>'
    return header,panel,html[script:]

ARM_HEADER_HTML, ARM_CONTROL_HTML, ARM_SCRIPT_HTML = split_arm_panel(ARM_HTML)
from agx_studio_web.photo_store import PhotoStore
from agx_studio_web.photo_ui import PHOTO_HTML
from agx_studio_web.panorama import Panorama
from agx_studio_web.panorama_ui import PANORAMA_HTML
PHOTO_HTML = PANORAMA_HTML + PHOTO_HTML
from agx_studio_web.gimbal_web import GimbalWeb
from agx_chassis_bridge.chassis_web import ChassisWeb
from agx_studio_web.jetson_network import JetsonNetwork
from agx_studio_web.jetson_network_ui import NETWORK_HTML
from agx_task_workflow.dog_ops_web import DogOpsWeb
from valve_perception.handeye_coordinates import CameraArmCoordinates
from agx_studio_web.dog_ops_ui import DOG_OPS_HTML, execution_panel_html
from agx_task_workflow.valve_workflow import ValveWorkflow
from agx_studio_web.console_theme import APP_STYLE, app_header, style_motor_page
from agx_studio_web.xyz_ui import XYZ_HTML
from agx_studio_web.hm_motor_web import motor_request
from agx_arm_bridge.saved_pose import HANDLE_HORIZONTAL_TARGET
from agx_task_workflow.handle_motor_pair import HANDLE_MOTOR_PROFILE, handle_pose_status, paired_motor_command
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import cv2
import rclpy
from cv_bridge import CvBridge, CvBridgeError
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_srvs.srv import Trigger


MANAGED_UNITS = {'camera': 'agx-camera.service', 'valve_detector': 'agx-valve-detector.service',
                 'driver': 'agx-arm-driver.service', 'moveit': 'agx-arm-planning.service'}

def managed_systemd():
    return os.environ.get('AGX_SYSTEMD_MANAGED') == '1'

def unit_action(action, name):
    if action not in ('start', 'stop', 'restart', 'is-active') or name not in MANAGED_UNITS:
        raise ValueError('service action not allowlisted')
    command = ['systemctl', '--user', '--no-block', action, MANAGED_UNITS[name]]
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(command, 1, '', '服务请求失败：'+str(exc))


INDEX_HTML = static_text('web_camera_valve-1.html', 'agx_studio_web')

HAND_EYE_CORRECTION_HTML = static_text('web_camera_valve-2.html', 'agx_studio_web')


class StudioHTTPServer(ThreadingHTTPServer):
    request_queue_size = 32


class ValveWebNode(Node):
    def __init__(self):
        require_managed_web()
        super().__init__('valve_web')
        self.mode = load_ros_mode(self.get_logger(), strict=False)
        self.declare_parameter('bind_address', self.mode.bind_address)
        self.declare_parameter('control_port', 8083)
        self.declare_parameter('web_token_file', str(_paths.config_file('web-token')))
        self.declare_parameter('audit_log_path', str(_paths.record_log('audit.log')))
        self.declare_parameter('web_port', 8082)
        self.declare_parameter('color_topic', '/camera/color/image_raw')
        self.declare_parameter('annotated_topic', '/valve_detector/image_annotated')
        self.declare_parameter('json_topic', '/valve_detector/detections_json')
        self.port = int(self.get_parameter('web_port').value)
        self.bind_address = str(self.get_parameter('bind_address').value)
        self.control_port = int(self.get_parameter('control_port').value)
        self.bind_address = binding_from_mode(self.mode, self.bind_address, self.port, self.control_port)
        audit = AuditLog(self.get_parameter('audit_log_path').value, self.mode.mode)
        self.security = WebSecurity(self.mode, self.port, self.control_port,
            self.get_parameter('web_token_file').value, audit, self.get_logger())
        self.motion_units = MotionUnits(audit=lambda data, result: self.security.audit.record(
            'local', 'systemd-backend', '/internal/systemd', data, result))
        self.diagnostics = Diagnostics(self.security, lambda: {
            name: parameter.value for name, parameter in self.get_parameters_by_prefix('').items()})
        self.bridge = CvBridge()
        self.xyz_client = self.create_client(Trigger, '/valve_detector/get_xyz_3s')
        self.arm = WebArm()
        self.arm_coordinates = CameraArmCoordinates(self, self.arm)
        site = load_site()
        self.declare_parameter('chassis_host', site.chassis_host)
        self.declare_parameter('chassis_port', site.chassis_port)
        self.chassis = ChassisWeb(host=self.get_parameter('chassis_host').value,
                                  port=self.get_parameter('chassis_port').value)
        self.gimbal = GimbalWeb(self.get_parameter('chassis_host').value)
        self.chassis.limit_guard = self.arm.assert_limits_ready
        self.jetson_network = JetsonNetwork()
        self.workflow = ValveWorkflow(self)
        self.dog_ops = DogOpsWeb(self)
        self.chassis_direction = ChassisDirection(self)
        self.chassis.start_auto_login(
            os.environ.get('AGX_CHASSIS_LOGIN_FILE'),
            lambda: not self.chassis_direction.snapshot()['active'])
        self.arm.limit_recovery_permitted = lambda: (not self.chassis_direction.snapshot()['active'] and not self.workflow.active and self.dog_ops.active_job() is None)
        self._arm_commands = queue.Queue(maxsize=30)
        self._sync_since = None
        self._sync_pending = False
        self._last_sync = 0.
        self._lock = threading.Lock()
        self._frames = {'color': None, 'valve': None}
        self._live_color = None
        self._photo_frames_at = {'color':0., 'valve':0.}
        self.photos = PhotoStore()
        self.panorama = Panorama(self.photos)
        self._result = '等待识别结果...'
        self._ui_error = {}
        self.create_subscription(Image, str(self.get_parameter('color_topic').value),
                                 lambda msg: self._image(msg, 'color'), 1)
        self.create_subscription(Image, str(self.get_parameter('annotated_topic').value),
                                 lambda msg: self._image(msg, 'valve'), 1)
        from std_msgs.msg import String
        self.create_subscription(String, str(self.get_parameter('json_topic').value),
                                 self._json, 10)
        handler = self._handler()
        self.server = StudioHTTPServer((self.bind_address, self.port), handler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self._ws_loop = None
        self._ws_server = None
        threading.Thread(target=self._control_thread,daemon=True).start()
        self.get_logger().info(f'AGX web mode={self.mode.mode} http={self.bind_address}:{self.port} control={self.bind_address}:{self.control_port}')

    def _image(self, msg, name):
        try:
            image = self.bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')
            ok, encoded = cv2.imencode('.jpg', image, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if ok:
                live = None
                if name == 'color':
                    height, width = image.shape[:2]
                    preview = cv2.resize(image, (480, max(1, round(height * 480 / width)))) if width > 480 else image
                    live_ok, live_encoded = cv2.imencode('.jpg', preview, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
                    if live_ok: live = live_encoded.tobytes()
                with self._lock:
                    if name == 'color': self._live_color = live
                    self._frames[name] = encoded.tobytes()
                    self._photo_frames_at[name] = time.monotonic()
        except CvBridgeError as exc:
            self.get_logger().warning(f'image conversion failed: {exc}')

    def _control_thread(self):
        self._ws_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._ws_loop)
        async def run():
            self._ws_server = await serve(self._control_socket,self.bind_address,self.control_port,max_size=4096,ping_interval=10,ping_timeout=10,origins=self.security.allowed_origins,process_request=self.security.websocket_request)
            await self._ws_server.wait_closed()
        self._ws_loop.run_until_complete(run())

    async def _control_socket(self, ws):
        session = self.security.authenticate(ws.request.headers, websocket=True)
        if session is None:
            await ws.close(code=4401, reason='Authentication required')
            return
        client,seq = None,None
        arm_used = False
        chassis_seq = None
        peer = ws.remote_address[0] if ws.remote_address else 'unknown'
        data, recorded = None, False
        try:
            await ws.send(json.dumps({'ok':True,'type':'control_ready'}))
            async for raw in ws:
                if self.security.authenticate(ws.request.headers, websocket=True) is None:
                    await ws.close(code=4401, reason='Authentication required')
                    break
                data, recorded = None, False
                data = json.loads(raw)
                if not isinstance(data, dict):
                    raise ValueError('invalid control message')
                cmd = data.get('cmd')
                if cmd not in ('jog_start','joint_start','jog_heartbeat','jog_stop',
                               'chassis_start','chassis_pulse','chassis_stop'):
                    raise ValueError('实时通道只接受按键控制')
                token = str(data.get('client',''))
                if not token or len(token)>100 or client is not None and token!=client:
                    raise ValueError('按键会话无效')
                client = token
                seq = max(int(data.get('seq',-1)),seq if seq is not None else -1)
                if cmd.startswith('chassis_'):
                    chassis_seq = max(seq, chassis_seq if chassis_seq is not None else -1)
                    action = cmd.removeprefix('chassis_')
                    self.chassis_direction.command({**data, 'action':action})
                    self.security.audit.record(peer, session, '/control', data, {'ok':True})
                    recorded = True
                    if action != 'pulse':
                        await ws.send(json.dumps({'ok':True,'seq':data.get('seq'),'cmd':cmd}))
                    continue
                if cmd in ('jog_start','joint_start') and self.chassis_direction.snapshot()['active']:
                    raise ValueError('底盘方向控制进行中，请先松开方向按钮')
                self.arm.submit(data)
                arm_used = True
                self.security.audit.record(peer, session, '/control', data, {'ok':True})
                recorded = True
                if cmd != 'jog_heartbeat':
                    await ws.send(json.dumps({'ok':True,'seq':data.get('seq'),'cmd':cmd}))
        except Exception as exc:
            _safety_logger.error('web_camera_valve.ValveWebNode._control_socket: exception handled (details omitted)')
            if not recorded and isinstance(data, dict):
                self.security.audit.record(peer, session, '/control', data, {'ok':False})
            try:
                await ws.send(json.dumps({'ok':False,'message':str(exc)}))
            except Exception:
                _exception_logger.warning('web_camera_valve.ValveWebNode._control_socket: exception handled (details omitted)')
                pass
        finally:
            if client and chassis_seq is not None and chassis_seq>=0:
                try:
                    self.chassis_direction.command({'action':'stop','client':client,'seq':chassis_seq})
                    self.security.audit.record(peer, session, '/control', {'cmd':'chassis_stop'}, {'ok':True,'reason':'disconnect'})
                except Exception:
                    _safety_logger.error('web_camera_valve._control_socket: disconnect chassis_stop failed (details omitted)')
            if arm_used and client and seq is not None and seq>=0:
                try:
                    self.arm.submit({'cmd':'jog_stop','client':client,'seq':seq})
                    self.security.audit.record(peer, session, '/control', {'cmd':'jog_stop'}, {'ok':True,'reason':'disconnect'})
                except Exception:
                    _safety_logger.error('web_camera_valve._control_socket: disconnect jog_stop failed (details omitted)')
                    pass

    def _json(self, msg):
        with self._lock:
            self._result = msg.data

    def _alive(self, name):
        return unit_action('is-active', name).returncode == 0

    def _start(self, name):
        result = unit_action('start', name)
        return result.returncode == 0, ('启动命令已发送' if result.returncode == 0 else result.stderr.strip())

    def _stop(self, name):
        result = unit_action('stop', name)
        return result.returncode == 0, ('停止命令已发送' if result.returncode == 0 else result.stderr.strip())

    def _status(self):
        with self._lock:
            result = self._result
        return {'camera': self._alive('camera'), 'valve_detector': self._alive('valve_detector'),
                'result': result}

    def handle_motor_pair(self):
        status = handle_pose_status(self.arm.snapshot(), HANDLE_HORIZONTAL_TARGET)
        return {'ok': True, 'pose_id': 'handle_horizontal',
                'profile': HANDLE_MOTOR_PROFILE, **status}

    def xyz_3s(self):
        if not self.xyz_client.service_is_ready():
            return {'ok': False, 'message': '阀门识别服务未就绪'}
        try:
            future = self.xyz_client.call_async(Trigger.Request())
            done = threading.Event()
            future.add_done_callback(lambda _future: done.set())
            if not done.wait(2.5):
                return {'ok': False, 'message': '查询超时，请检查检测节点'}
            response = future.result()
            payload = json.loads(response.message)
            if not response.success:
                reasons = {
                    'no_valid_xyz_in_last_3s': '最近 3 秒没有有效 XYZ',
                    'latest_xyz_is_stale': '检测或深度数据已过期',
                    'insufficient_valid_xyz_samples': '最近 3 秒有效样本不足 10 帧',
                    'target_moved_during_3s_window': '阀门仍在移动，请停稳约 3 秒再取坐标',
                }
                return {'ok': False, 'message': reasons.get(payload.get('error'), '坐标不可用'),
                        'reason': payload.get('error')}
            return {'ok': True, 'xyz': payload, 'arm_xyz': self.arm_coordinates.convert(payload)}
        except Exception as exc:
            _exception_logger.warning('web_camera_valve.ValveWebNode.xyz_3s: exception handled (details omitted)')
            return {'ok': False, 'message': f'读取 XYZ 失败：{exc}'}

    def capture_photo(self, data):
        source=data.get('source','valve')
        if source not in ('valve','color'): raise ValueError('照片来源无效')
        with self._lock:
            jpeg=self._frames[source]
            frame_at=self._photo_frames_at[source]
            result=self._result
        if not jpeg: raise ValueError('当前没有可用画面，请先启动相机和识别')
        topic=str(self.get_parameter('annotated_topic' if source=='valve' else 'color_topic').value)
        photo=self.photos.capture(jpeg,source,time.monotonic()-frame_at,
                                  {'topic':topic,'latest_detector_result':result[:12000]})
        return {'ok':True,'photo':photo,'message':'照片已保存到网页相册'}

    def _handler(self):
        node = self
        class Handler(BaseHTTPRequestHandler):
            def handle_one_request(self):
                if getattr(node,'_closing',False):
                    self.close_connection=True
                    return
                try:
                    return super().handle_one_request()
                except (BrokenPipeError,ConnectionResetError):
                    self.close_connection=True
                except Exception:
                    _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler.handle_one_request: exception handled (details omitted)')
                    if not getattr(node,'_closing',False) and rclpy.ok():
                        raise
                    self.close_connection=True

            protocol_version = 'HTTP/1.1'
            def log_message(self, *_args):
                return

            def _json(self, data, status=200):
                raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
                self._audit_ok = data.get('ok') if isinstance(data, dict) else None
                self.send_response(status)
                self.send_header('Cache-Control', 'no-store')
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                for key, value in node.security.session_headers(self.headers):
                    self.send_header(key, value)
                self.end_headers()
                self.wfile.write(raw)

            def _read_json(self, length):
                if not 0 < length <= 16384:
                    raise ValueError('invalid request length')
                data = json.loads(self.rfile.read(length))
                if not isinstance(data, dict):
                    raise ValueError('request must be an object')
                self._audit_data = data
                return data

            def _authorize(self):
                parsed = urlparse(self.path)
                path = parsed.path
                if path.startswith('/api/diag/') and not node.mode.diagnostics_api:
                    self.send_error(404); return False
                if self.command == 'GET' and not path.startswith(('/api/', '/frame/', '/stream/')):
                    return True
                identity = node.security.authenticate(self.headers, method=self.command)
                self._identity = identity
                if identity is None:
                    self.close_connection = True
                    self._json({'ok':False, 'message':'Authentication required'}, 401)
                    return False
                if path.startswith('/api/diag/'):
                    if self.command != 'GET':
                        self._json({'ok':False, 'message':'Method not allowed'}, 405); return False
                    try:
                        self._json({'ok':True, 'data':node.diagnostics.get(path, parsed.query)})
                    except KeyError:
                        self._json({'ok':False, 'message':'Not found'}, 404)
                    except (ValueError, OSError, subprocess.TimeoutExpired):
                        self._json({'ok':False, 'message':'Invalid or unavailable diagnostics'}, 400)
                    return False
                return True

            def do_POST(self):
                self._audit_data = {}
                self._audit_ok = False
                self._identity = None
                path = urlparse(self.path).path
                if path == '/auth/login':
                    cookie, status, retry = node.security.attempt_login(self.headers, self.client_address[0])
                    self.close_connection = True
                    raw = json.dumps({'ok':status==200, 'message':
                        'Authenticated' if status==200 else 'Too many failed logins' if status==429 else 'Authentication required'}).encode()
                    self.send_response(status)
                    if cookie:
                        self.send_header('Set-Cookie', cookie)
                        self.send_header('X-AGX-Session-Expires-In', str(node.security.session_idle_seconds))
                        self.send_header('X-AGX-Session-Absolute-In', str(node.security.session_absolute_seconds))
                    if retry:
                        self.send_header('Retry-After', str(retry))
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Type', 'application/json')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers(); self.wfile.write(raw)
                    return
                try:
                    if self._authorize():
                        self._post()
                finally:
                    node.security.audit.record(self.client_address[0], self._identity,
                        path, self._audit_data, {'ok':self._audit_ok})

            def do_GET(self):
                if not self._authorize(): return
                path = urlparse(self.path).path
                if path in ('/api/gimbal/pose', '/api/gimbal/frame', '/api/gimbal/home'):
                    try:
                        if path.endswith('/home'):
                            self._json({'ok': True, 'data': node.gimbal.home_status()})
                        elif path.endswith('/pose'):
                            self._json({'ok': True, 'data': node.gimbal.pose()})
                        else:
                            raw = node.gimbal.frame()
                            if 'live=' in self.path:
                                import numpy as np
                                preview = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
                                if preview is not None:
                                    height, width = preview.shape[:2]
                                    if width > 480:
                                        preview = cv2.resize(preview, (480, max(1, round(height * 480 / width))))
                                    encoded_ok, encoded = cv2.imencode('.jpg', preview, [int(cv2.IMWRITE_JPEG_QUALITY), 60])
                                    if encoded_ok: raw = encoded.tobytes()
                            self.send_response(200)
                            self.send_header('Content-Type', 'image/jpeg')
                            self.send_header('Cache-Control', 'no-store')
                            self.send_header('Content-Length', str(len(raw)))
                            self.end_headers(); self.wfile.write(raw)
                    except Exception:
                        self._json({'ok': False, 'message': '云台服务不可用'}, 503)
                    return
                if path == '/api/panorama':
                    self._json(node.panorama.snapshot()); return
                if path == '/api/chassis/direction':
                    self._json(node.chassis_direction.snapshot()); return
                if path == '/api/photos':
                    self._json({'ok':True,'photos':node.photos.list()}); return
                if path.startswith('/api/photos/file/'):
                    name=path[len('/api/photos/file/'):]
                    try: raw=node.photos.read(name)
                    except FileNotFoundError: self.send_error(404); return
                    except ValueError: self.send_error(400); return
                    self.send_response(200); self.send_header('Content-Type','image/jpeg')
                    self.send_header('Content-Length',str(len(raw)))
                    self.send_header('Cache-Control','private, max-age=3600')
                    self.send_header('X-Content-Type-Options','nosniff')
                    disposition='attachment' if parse_qs(urlparse(self.path).query).get('download')==['1'] else 'inline'
                    self.send_header('Content-Disposition',disposition+'; filename="'+name+'"')
                    self.end_headers()
                    try:self.wfile.write(raw)
                    except (BrokenPipeError,ConnectionResetError):
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler.do_GET: exception handled (details omitted)')
                        pass
                    return

                if path == '/network':
                    raw=NETWORK_HTML.replace('<!-- STYLE -->',APP_STYLE).replace('<!-- HEADER -->',app_header('network')).replace('<!-- TOKEN -->','').encode('utf-8')
                    raw = node.security.render_html(raw)
                    self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
                if path == '/api/jetson-network/status':
                    try:self._json(node.jetson_network.status())
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler.do_GET: exception handled (details omitted)')
                        self._json({'ok':False,'message':str(exc)})
                    return
                if path == '/':
                    self.send_response(302); self.send_header('Location','/dog-ops'); self.send_header('Content-Length','0')
                    self.send_header('Cache-Control','no-store'); self.end_headers(); return
                if path == '/studio':
                    raw = INDEX_HTML.replace('</head>', APP_STYLE+'</head>').replace('<!-- APP_HEADER -->', app_header('studio')).replace('<!-- HAND_EYE_CORRECTION -->', HAND_EYE_CORRECTION_HTML + ARM_CONTROL_HTML).replace('<!-- PHOTO_PANEL -->', PHOTO_HTML).replace('<!-- ARM_PANEL -->', ARM_HEADER_HTML).replace('<!-- XYZ_PANEL -->', XYZ_HTML + ARM_SCRIPT_HTML).replace('<!-- CHASSIS_PANEL -->', '').replace('<!-- WORKFLOW_PANEL -->', '').encode('utf-8')
                    raw = raw.replace(b'<img id="chassisDirectionDogCamera" alt="\xe6\x9c\xba\xe6\xa2\xb0\xe7\x8b\x97\xe7\x9b\xb8\xe6\x9c\xba\xe5\xae\x9e\xe6\x97\xb6\xe7\x94\xbb\xe9\x9d\xa2"></div></section>', b'<img id="chassisDirectionDogCamera" alt="\xe6\x9c\xba\xe6\xa2\xb0\xe7\x8b\x97\xe7\x9b\xb8\xe6\x9c\xba\xe5\xae\x9e\xe6\x97\xb6\xe7\x94\xbb\xe9\x9d\xa2"></div><div id="gimbalControls" style="padding:12px;border-top:1px solid #dedfe4">\n<strong>\xe4\xba\x91\xe5\x8f\xb0\xe6\x96\xb9\xe5\x90\x91\xe4\xb8\x8e\xe5\xbc\x80\xe6\x9c\xba\xe4\xbd\x8d\xe7\xbd\xae</strong><small style="display:block;margin:6px 0">\xe6\xaf\x8f\xe6\xac\xa1\xe7\x82\xb9\xe5\x87\xbb\xe5\xbe\xae\xe8\xb0\x83 2\xc2\xb0\xef\xbc\x9b\xe4\xbf\x9d\xe5\xad\x98\xe8\xaf\xbb\xe5\x8f\x96\xe5\xae\x9e\xe9\x99\x85\xe8\xa7\x92\xe5\xba\xa6\xef\xbc\x8c\xe4\xb8\x8d\xe7\xab\x8b\xe5\x8d\xb3\xe8\xbd\xac\xe5\x8a\xa8\xe3\x80\x82</small>\n<div style="display:grid;grid-template-columns:repeat(3,1fr);gap:6px"><span></span><button type="button" data-gimbal="up">\xe2\x86\x91 \xe4\xb8\x8a\xe4\xbb\xb0</button><span></span><button type="button" data-gimbal="left">\xe2\x86\x90 \xe5\xb7\xa6\xe8\xbd\xac</button><button type="button" data-gimbal="stop">\xe5\x81\x9c\xe6\xad\xa2\xe4\xba\x91\xe5\x8f\xb0</button><button type="button" data-gimbal="right">\xe5\x8f\xb3\xe8\xbd\xac \xe2\x86\x92</button><span></span><button type="button" data-gimbal="down">\xe2\x86\x93 \xe4\xb8\x8b\xe4\xbf\xaf</button></div>\n<div style="display:flex;flex-wrap:wrap;gap:6px;margin-top:10px"><button type="button" data-gimbal="save_home">\xe4\xbf\x9d\xe5\xad\x98\xe5\xbd\x93\xe5\x89\x8d\xe4\xbd\x8d\xe7\xbd\xae\xe5\xb9\xb6\xe8\xae\xbe\xe4\xb8\xba\xe5\xbc\x80\xe6\x9c\xba\xe4\xbd\x8d</button><button type="button" data-gimbal="restore_home">\xe5\x9b\x9e\xe5\x88\xb0\xe4\xbf\x9d\xe5\xad\x98\xe4\xbd\x8d\xe7\xbd\xae</button><button type="button" data-gimbal="disable_home">\xe5\x85\xb3\xe9\x97\xad\xe5\xbc\x80\xe6\x9c\xba\xe5\x9b\x9e\xe4\xbd\x8d</button></div>\n<p id="gimbalSavedState" role="status" style="margin:8px 0">\xe6\xad\xa3\xe5\x9c\xa8\xe8\xaf\xbb\xe5\x8f\x96\xe4\xbf\x9d\xe5\xad\x98\xe4\xbd\x8d\xe7\xbd\xae\xe2\x80\xa6</p><p id="gimbalControlState" role="status" style="margin:4px 0">\xe5\xbc\x80\xe6\x9c\xba\xe5\x9b\x9e\xe4\xbd\x8d\xe4\xbb\x85\xe5\x9c\xa8 AGX \xe6\x96\xb0\xe5\x90\xaf\xe5\x8a\xa8\xe6\x97\xb6\xe6\x89\xa7\xe8\xa1\x8c\xe4\xb8\x80\xe6\xac\xa1\xef\xbc\x9b\xe5\x88\xb7\xe6\x96\xb0\xe7\xbd\x91\xe9\xa1\xb5\xe4\xb8\x8d\xe8\xa7\xa6\xe5\x8f\x91\xe3\x80\x82</p>\n</div>\n</section>', 1)
                    raw = raw.replace(b"</body>", b'<script>\n(()=>{\nconst panel=document.getElementById(\'gimbalControls\'),status=document.getElementById(\'gimbalControlState\'),saved=document.getElementById(\'gimbalSavedState\');let pending=0;\nasync function readHome(){try{const r=await fetch(\'/api/gimbal/home\',{cache:\'no-store\'});const j=await r.json();if(!r.ok||!j.ok)throw Error(\'\xe8\xaf\xbb\xe5\x8f\x96\xe5\xa4\xb1\xe8\xb4\xa5\');const h=j.data;saved.textContent=h.saved?`\xe5\xb7\xb2\xe4\xbf\x9d\xe5\xad\x98\xef\xbc\x9a\xe6\xb0\xb4\xe5\xb9\xb3 ${h.yaw}\xc2\xb0 \xc2\xb7 \xe4\xbf\xaf\xe4\xbb\xb0 ${h.pitch}\xc2\xb0 \xc2\xb7 \xe5\xbc\x80\xe6\x9c\xba\xe5\x9b\x9e\xe4\xbd\x8d${h.enabled?\'\xe5\xbc\x80\xe5\x90\xaf\':\'\xe5\x85\xb3\xe9\x97\xad\'}`:\'\xe5\xb0\x9a\xe6\x9c\xaa\xe4\xbf\x9d\xe5\xad\x98\xe5\xbc\x80\xe6\x9c\xba\xe4\xbd\x8d\';}catch(e){saved.textContent=\'\xe4\xbf\x9d\xe5\xad\x98\xe4\xbd\x8d\xe7\xbd\xae\xe6\x9a\x82\xe4\xb8\x8d\xe5\x8f\xaf\xe8\xaf\xbb\xef\xbc\x8c\xe8\xaf\xb7\xe5\x88\xb7\xe6\x96\xb0\xe5\x90\x8e\xe9\x87\x8d\xe8\xaf\x95\';}}\npanel.querySelectorAll(\'[data-gimbal]\').forEach(b=>b.onclick=async()=>{\nconst action=b.dataset.gimbal;if(pending&&action!==\'stop\')return;pending++;panel.querySelectorAll(\'[data-gimbal]:not([data-gimbal="stop"])\').forEach(x=>x.disabled=true);status.textContent=\'\xe6\xad\xa3\xe5\x9c\xa8\xe5\xa4\x84\xe7\x90\x86\xe4\xba\x91\xe5\x8f\xb0\xe8\xaf\xb7\xe6\xb1\x82\xe2\x80\xa6\';\ntry{const r=await fetch(\'/api/gimbal/command\',{method:\'POST\',headers:{\'Content-Type\':\'application/json\'},body:JSON.stringify({action})});const j=await r.json();if(!r.ok||!j.ok)throw Error(j.message||\'\xe8\xaf\xb7\xe6\xb1\x82\xe5\xa4\xb1\xe8\xb4\xa5\');status.textContent=action===\'save_home\'?\'\xe5\xbd\x93\xe5\x89\x8d\xe4\xbd\x8d\xe7\xbd\xae\xe5\xb7\xb2\xe4\xbf\x9d\xe5\xad\x98\xef\xbc\x8c\xe4\xb8\x8b\xe6\xac\xa1 AGX \xe5\xbc\x80\xe6\x9c\xba\xe8\x87\xaa\xe5\x8a\xa8\xe6\x81\xa2\xe5\xa4\x8d\xe4\xb8\x80\xe6\xac\xa1\':action===\'disable_home\'?\'\xe5\xb7\xb2\xe5\x85\xb3\xe9\x97\xad\xe5\xbc\x80\xe6\x9c\xba\xe8\x87\xaa\xe5\x8a\xa8\xe5\x9b\x9e\xe4\xbd\x8d\':action===\'stop\'?\'\xe5\x81\x9c\xe6\xad\xa2\xe8\xaf\xb7\xe6\xb1\x82\xe5\xb7\xb2\xe6\x8e\xa5\xe5\x8f\x97\':\'\xe8\xbd\xac\xe5\x8a\xa8\xe8\xaf\xb7\xe6\xb1\x82\xe5\xb7\xb2\xe6\x8e\xa5\xe5\x8f\x97\xef\xbc\x8c\xe8\xaf\xb7\xe8\xa7\x82\xe5\xaf\x9f\xe4\xba\x91\xe5\x8f\xb0\xe5\xae\x9e\xe9\x99\x85\xe4\xbd\x8d\xe7\xbd\xae\';if(action.includes(\'home\'))await readHome();}\ncatch(e){status.textContent=\'\xe4\xba\x91\xe5\x8f\xb0\xe6\x93\x8d\xe4\xbd\x9c\xe5\xa4\xb1\xe8\xb4\xa5\xef\xbc\x9a\'+e.message;}\nfinally{pending--;if(!pending)panel.querySelectorAll(\'[data-gimbal]\').forEach(x=>x.disabled=false);}\n});readHome();\n})();\n</script>\n' + b"</body>", 1)
                    raw = raw.replace(b"function startVisionCamera(){if(visionCameraClosed||document.hidden)return;clearTimeout(visionCameraTimer);visionCameraStatus.textContent='\xe6\xad\xa3\xe5\x9c\xa8\xe8\xbf\x9e\xe6\x8e\xa5\xe7\x9b\xb8\xe6\x9c\xba\xe2\x80\xa6';visionCamera.onload=()=>{visionCameraStatus.textContent='\xe5\xae\x9e\xe6\x97\xb6\xe7\x94\xbb\xe9\x9d\xa2\xe5\xb7\xb2\xe8\xbf\x9e\xe6\x8e\xa5';};visionCamera.onerror=()=>{visionCameraStatus.textContent='\xe7\x9b\xb8\xe6\x9c\xba\xe6\x9a\x82\xe4\xb8\x8d\xe5\x8f\xaf\xe7\x94\xa8\xef\xbc\x8c\xe6\xad\xa3\xe5\x9c\xa8\xe9\x87\x8d\xe8\xbf\x9e\xe2\x80\xa6';visionCamera.removeAttribute('src');if(!visionCameraClosed&&!document.hidden)visionCameraTimer=setTimeout(startVisionCamera,1200);};visionCamera.src='/stream/color.mjpg?live='+Date.now();}\nfunction stopVisionCamera(){clearTimeout(visionCameraTimer);visionCamera.removeAttribute('src');}\n", b"let visionRequest=null,visionUrl=null,visionGeneration=0;\nasync function startVisionCamera(){\n if(visionCameraClosed||document.hidden||visionRequest)return;\n clearTimeout(visionCameraTimer);const generation=visionGeneration;\n const request=new AbortController();visionRequest=request;const timeout=setTimeout(()=>request.abort(),2500);\n try{\n  const response=await fetch('/api/gimbal/frame',{cache:'no-store',signal:request.signal});\n  if(!response.ok)throw Error(response.status===401?'\xe8\xaf\xb7\xe5\x85\x88\xe7\x99\xbb\xe5\xbd\x95\xe6\x8e\xa7\xe5\x88\xb6\xe7\xb3\xbb\xe7\xbb\x9f':'\xe4\xba\x91\xe5\x8f\xb0\xe7\x94\xbb\xe9\x9d\xa2\xe6\x9a\x82\xe4\xb8\x8d\xe5\x8f\xaf\xe7\x94\xa8');\n  const frame=await response.blob();if(frame.type!=='image/jpeg'||!frame.size)throw Error('\xe4\xba\x91\xe5\x8f\xb0\xe7\x94\xbb\xe9\x9d\xa2\xe6\xa0\xbc\xe5\xbc\x8f\xe9\x94\x99\xe8\xaf\xaf');\n  if(document.hidden||visionCameraClosed||generation!==visionGeneration)return;\n  const next=URL.createObjectURL(frame),previous=visionUrl;visionUrl=next;\n  visionCamera.onload=()=>{if(previous)URL.revokeObjectURL(previous);};visionCamera.src=next;\n  visionCameraStatus.textContent='\xe4\xba\x91\xe5\x8f\xb0\xe5\xae\x9e\xe6\x97\xb6\xe7\x94\xbb\xe9\x9d\xa2 \xc2\xb7 '+new Date().toLocaleTimeString();\n }catch(error){if(generation===visionGeneration&&!document.hidden){visionCameraStatus.textContent='\xe4\xba\x91\xe5\x8f\xb0\xe8\xbf\x9e\xe6\x8e\xa5\xe4\xb8\xad\xe6\x96\xad\xef\xbc\x8c\xe6\xad\xa3\xe5\x9c\xa8\xe9\x87\x8d\xe8\xaf\x95\xe2\x80\xa6';visionCamera.removeAttribute('src');}}\n finally{clearTimeout(timeout);visionRequest=null;if(!visionCameraClosed&&!document.hidden)visionCameraTimer=setTimeout(startVisionCamera,400);}\n}\nfunction stopVisionCamera(){visionGeneration++;clearTimeout(visionCameraTimer);visionRequest?.abort();visionCamera.removeAttribute('src');if(visionUrl){URL.revokeObjectURL(visionUrl);visionUrl=null;}}\n", 1)
                    raw = raw.replace(b'<strong>\xe7\x9b\xb8\xe6\x9c\xba\xe8\xa7\x86\xe9\x87\x8e</strong>', b'<strong>\xe4\xba\x91\xe5\x8f\xb0\xe5\xae\x9e\xe6\x97\xb6\xe7\x94\xbb\xe9\x9d\xa2</strong>', 1)
                    from agx_studio_web.arm_camera_panel import use_arm_camera
                    raw = use_arm_camera(raw)
                    raw = node.security.render_html(raw)
                    self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw); return
                if path == '/dog-ops':
                    embedded = parse_qs(urlparse(self.path).query).get('embed') == ['execution']
                    raw = (execution_panel_html() if embedded else DOG_OPS_HTML).encode('utf-8')
                    raw = node.security.render_html(raw)
                    self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw); return
                if path.startswith('/api/dog-ops/'):
                    try:
                        self._json({'ok': True, 'data': node.dog_ops.get(path[len('/api/dog-ops/') :])})
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler.do_GET: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc), 'error': str(exc)})
                    return
                if path == '/hm-motor':
                    try:
                        embedded = parse_qs(urlparse(self.path).query).get('embed') == ['arm']
                        raw = node.security.render_html(style_motor_page(motor_request('/'), embedded=embedded))
                        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                        self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler.do_GET: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if path in ('/api/hm-motor/status', '/api/hm-motor/link'):
                    try: self._json(json.loads(motor_request('/'+path.rsplit('/',1)[-1])))
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler.do_GET: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if path == '/api/hm-motor/handle-profile':
                    self._json(node.handle_motor_pair()); return
                if path == '/api/status': self._json(node._status()); return
                if path == '/api/valve/workflow': self._json(node.workflow.snapshot()); return
                if path == '/api/valve/xyz_3s': self._json(node.xyz_3s()); return
                if path == '/api/valve/calibration':
                    self._json({'ok': True, **node.arm_coordinates.correction.snapshot()}); return
                if path in ('/frame/color.jpg', '/frame/valve.jpg'):
                    name = 'color' if path == '/frame/color.jpg' else 'valve'
                    with node._lock: raw = (node._live_color if name == 'color' and 'live=' in self.path else node._frames[name])
                    if not raw:
                        self.send_error(503, 'Camera frame unavailable'); return
                    self.send_response(200); self.send_header('Content-Type', 'image/jpeg')
                    self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    try: self.wfile.write(raw)
                    except (BrokenPipeError, ConnectionResetError):
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler.do_GET: exception handled (details omitted)')
                        pass
                    return
                if path == '/api/chassis/camera.jpg':
                    try:
                        raw = node.chassis.camera_snapshot()
                    except (OSError, ValueError):
                        self.send_error(503, 'Dog camera unavailable'); return
                    self.send_response(200)
                    self.send_header('Content-Type', 'image/jpeg')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('X-Content-Type-Options', 'nosniff')
                    self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    try: self.wfile.write(raw)
                    except (BrokenPipeError, ConnectionResetError): pass
                    return
                if path.startswith('/api/chassis/'):
                    try:
                        route = path[len('/api/chassis/'):]
                        if route == 'state': self._json(node.chassis.state()); return
                        if route == 'maps': self._json(node.chassis.maps()); return
                        if route.startswith('map/'): self._json(node.chassis.map(int(route.split('/')[1]))); return
                        if route.startswith('image/'):
                            raw = node.chassis.image(int(route.split('/')[1]))
                            self.send_response(200); self.send_header('Content-Type', 'image/png')
                            self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(raw)))
                            self.end_headers(); self.wfile.write(raw); return
                        self.send_error(404)
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler.do_GET: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if path == '/api/arm/poses':
                    try:
                        from agx_studio_web.custom_pose_api import pose_request
                        self._json(pose_request(node.arm))
                    except Exception as exc:self._json({'ok':False,'message':str(exc)},400)
                    return
                if path == '/api/arm/status': self._json(node.arm.snapshot()); return
                if path == '/api/ui-error': self._json(node._ui_error); return
                if path == '/api/arm/model':
                    self._json({'source': node.arm.model_source, 'visuals': node.arm.visuals, 'error': node.arm.model_error}); return
                if path.startswith('/api/arm/mesh/'):
                    raw = node.arm.mesh_buffers.get(path.rsplit('/', 1)[-1])
                    if raw is None:
                        self.send_error(404); return
                    self.send_response(200); self.send_header('Content-Type', 'application/octet-stream')
                    self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw); return
                actions = {'/api/start/camera': ('start', 'camera'), '/api/stop/camera': ('stop', 'camera'),
                           '/api/start/valve_detector': ('start', 'valve_detector'), '/api/stop/valve_detector': ('stop', 'valve_detector')}
                if path in actions:
                    action, name = actions[path]
                    ok, message = getattr(node, '_' + action)(name)
                    self._json({'ok': ok, 'message': message}); return
                streams = {'/stream/color.mjpg': 'color', '/stream/valve.mjpg': 'valve'}
                if path in streams:
                    self.send_response(200); self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
                    self.send_header('Cache-Control', 'no-cache'); self.end_headers()
                    try:
                        while True:
                            with node._lock: frame = node._frames[streams[path]]
                            if frame:
                                self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ' + str(len(frame)).encode() + b'\r\n\r\n' + frame + b'\r\n')
                                self.wfile.flush()
                            time.sleep(0.08)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                self.send_error(404)
            def _post(self):
                if urlparse(self.path).path == '/api/arm/poses':
                    try:
                        length=int(self.headers.get('Content-Length','0'))
                        if not 0<length<=1024 or not self.headers.get('Content-Type','').startswith('application/json'):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
                        from agx_studio_web.custom_pose_api import pose_request
                        self._json(pose_request(node.arm,self._read_json(length)))
                    except Exception as exc:self._json({'ok':False,'message':str(exc)},400)
                    return
                if urlparse(self.path).path == '/api/gimbal/command':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 1024: raise ValueError('请求长度无效')
                        data = self._read_json(length)
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        self._json({'ok': True, 'data': node.gimbal.command(data)})
                    except Exception as exc:
                        self._json({'ok': False, 'message': str(exc)}, 400)
                    return
                if urlparse(self.path).path == '/api/panorama':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096 or not self.headers.get('Content-Type', '').startswith('application/json'):
                            raise ValueError('拼接请求格式无效')
                        data = self._read_json(length)
                        if not isinstance(data, dict): raise ValueError('拼接请求格式无效')
                        self._json({'ok': True, **node.panorama.start(data.get('names'))})
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if urlparse(self.path).path == '/api/chassis/direction':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096: raise ValueError('请求长度无效')
                        data = self._read_json(length)
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        self._json(node.chassis_direction.command(data))
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok':False,'message':str(exc)})
                    return
                if urlparse(self.path).path in ('/api/photos/capture','/api/photos/delete','/api/photos/restore'):
                    try:
                        length=int(self.headers.get('Content-Length','0'))
                        if not 0<length<=4096 or not self.headers.get('Content-Type','').startswith('application/json'):
                            raise ValueError('拍照请求格式无效')
                        data=self._read_json(length)
                        if not isinstance(data,dict):raise ValueError('拍照请求格式无效')
                        action=urlparse(self.path).path.rsplit('/',1)[-1]
                        if action=='capture':self._json(node.capture_photo(data))
                        else:
                            getattr(node.photos,action)(data.get('name'))
                            self._json({'ok':True,'message':'照片已删除' if action=='delete' else '照片已恢复'})
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok':False,'message':str(exc)})
                    return

                if urlparse(self.path).path in ('/api/jetson-network/scan','/api/jetson-network/connect'):
                    try:
                        length=int(self.headers.get('Content-Length','0'))
                        if not 0<length<=4096 or not self.headers.get('Content-Type','').startswith('application/json'):raise ValueError('网络请求格式无效')
                        data=self._read_json(length)
                        if not isinstance(data,dict):raise ValueError('网络请求格式无效')
                        if urlparse(self.path).path.endswith('/scan'):
                            self._json(node.jetson_network.scan(data.get('interface')))
                        else:self._json(node.jetson_network.connect(data))
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok':False,'message':str(exc)})
                    return

                if urlparse(self.path).path == '/api/hm-motor/command':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096: raise ValueError('请求大小无效')
                        data = self._read_json(length)
                        if not isinstance(data, dict): raise ValueError('请求必须是对象')
                        if data.get('paired_pose') is not None:
                            data = paired_motor_command(data, node.arm.snapshot(), HANDLE_HORIZONTAL_TARGET)
                        self._json(json.loads(motor_request('/command', data)))
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc)})
                    return

                path = urlparse(self.path).path
                if path == '/api/valve/calibration':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 1024: raise ValueError('请求长度无效')
                        data = self._read_json(length)
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        saved = node.arm_coordinates.correction.save(data.get('offset_mm'))
                        self._json({'ok': True, **saved})
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if path.startswith('/api/dog-ops/'):
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 16384: raise ValueError('请求长度无效')
                        data = self._read_json(length)
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        self._json({'ok': True, 'data': node.dog_ops.post(path[len('/api/dog-ops/') :], data)})
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc), 'error': str(exc)})
                    return
                if urlparse(self.path).path == '/api/valve/workflow':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096: raise ValueError('请求长度无效')
                        data = self._read_json(length)
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        self._json(node.workflow.command(data))
                    except Exception as exc:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok':False,'message':str(exc)})
                    return
                if urlparse(self.path).path == '/api/ui-error':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096:
                            raise ValueError('Invalid diagnostic body')
                        data = self._read_json(length)
                        node._ui_error = {'message':str(data.get('message',''))[:600], 'time':time.time()}
                        self._json({'ok':True})
                    except Exception:
                        _exception_logger.warning('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self.send_error(400)
                    return
                if urlparse(self.path).path in ('/api/chassis/login', '/api/chassis/command'):
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096: raise ValueError('请求长度无效')
                        data = self._read_json(length)
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        if self.path == '/api/chassis/login':
                            self._json(node.chassis.login(data.get('username', ''), data.get('password', '')))
                        else:
                            node.dog_ops.manual_chassis_guard(data)
                            node.workflow.navigation_guard(data)
                            if node.chassis_direction.snapshot()['active']:
                                if data.get('cmd') not in ('stop','stop_nav'):
                                    raise ValueError('底盘方向控制进行中，请先松开方向按钮')
                                node.chassis_direction.command({'action':'stop','client':'navigation-stop','seq':0,'all':True})
                            self._json(node.chassis.command(data))
                    except Exception as exc:
                        _safety_logger.error('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if urlparse(self.path).path != '/api/arm':
                    self.send_error(404); return
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 4096:
                        raise ValueError('请求长度无效')
                    data = self._read_json(length)
                    if getattr(node.arm, 'recovery_active', False) and data.get('cmd') not in ('stop', 'disable'):
                        raise ValueError('机械臂恢复中，请等待完成或先停止')
                    if node.chassis_direction.snapshot()['active'] and data.get('cmd') not in ('stop','disable'):
                        raise ValueError('底盘方向控制进行中，请先松开方向按钮')
                    if data.get('cmd') in ('stop','disable') and node.workflow.active:
                        node.workflow.stop('人工停止机械臂，阀门作业已中止')
                    if data.get('cmd') in ('jog_start','joint_start','jog_heartbeat'):
                        if (data.get('transport') != 'http_hold'
                                or data.get('release_protocol') != 3
                                or not isinstance(data.get('client'), str)
                                or not 0 < len(data['client']) <= 100
                                or isinstance(data.get('seq'), bool)
                                or not isinstance(data.get('seq'), int) or data['seq'] < 0):
                            raise ValueError('按键控制协议无效，请刷新网页')
                    if data.get('cmd') == 'sync_planning':
                        node.request_planning_sync()
                    elif data.get('cmd') in ('driver', 'moveit'):
                        node._arm_commands.put_nowait(data)
                    else:
                        node.arm.submit(data)
                    self._json({'ok': True, 'message': '操作已提交，请查看反馈'})
                except Exception as exc:
                    _safety_logger.error('web_camera_valve.ValveWebNode._handler.Handler._post: exception handled (details omitted)')
                    self._json({'ok': False, 'message': str(exc)})
        return Handler

    def process_arm_launches(self):
        self._tick_fast_sync()
        while not self._arm_commands.empty():
            command = self._arm_commands.get_nowait()
            cmd = command['cmd']
            if cmd == 'sync_planning':
                guard = command.get('return_guard')
                try:
                    if guard is not None: guard()
                    elif getattr(self.arm, 'recovery_active', False):
                        raise ValueError('回位占用控制器')
                except ValueError as exc:
                    self._sync_pending = False
                    self.arm.planning_sync_pending = False
                    self.arm.planning_sync_error = str(exc)
                    self.arm.receive({'message': str(exc)})
                    continue
                self._sync_pending = False
                if (self.arm.hold_active or self.arm.busy or self.arm.arm_action_active
                        or self.arm.gripper_action_active or self.arm.servo_driver_active
                        or getattr(self.arm, 'stop_verifying', False) or not self.arm.ready_for_reseed()):
                    self.arm.planning_sync_pending = False
                    self.arm.planning_sync_error = '机械臂状态变化，对齐未启动'
                    continue
                if guard is not None and self.arm.effector_type == 'none':
                    self._begin_fast_sync(guard)
                    continue
                self._last_sync = time.monotonic()
                self.arm.control_joints = None
                self.arm.control_joints_at = 0.
                result = unit_action('restart', 'moveit')
                if result.returncode == 0:
                    self.arm.reseed_required = False
                self.arm.planning_sync_pending = False
                self.arm.plan = self.arm.plan_seq = None
                self.arm.receive({'message': '正在按当前位置对齐微调控制器' if result.returncode == 0 else result.stderr.strip()})
                continue
            result = unit_action('start', cmd)
            self.arm.receive({'message': '服务启动命令已发送' if result.returncode == 0 else result.stderr.strip()})

    def _begin_fast_sync(self, guard):
        # Called only after control_enable(False) has acknowledged closure.
        from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
        from agx_arm_bridge.arm_bridge import JOINT_LIMITS
        import math
        try:
            guard()
            actual = self.arm._healthy()
            names = list(JOINT_LIMITS)
            if any(n not in actual or not math.isfinite(actual[n]) or not JOINT_LIMITS[n][0] <= actual[n] <= JOINT_LIMITS[n][1] for n in names):
                raise ValueError('对齐反馈关节无效')
            if not hasattr(self, '_sync_pub'):
                self._sync_pub = self.create_publisher(JointTrajectory, '/arm_controller/joint_trajectory', 1)
            self._sync_pending = True
            self._fast_sync = {'guard':guard,'target':{n:actual[n] for n in names},
                               'started':time.monotonic(),'sent':None,'stable':None}
        except Exception as exc:
            self._finish_fast_sync(str(exc))

    def _finish_fast_sync(self, error=None):
        self.arm.planning_sync_error = error
        if error is None:self._last_return_sync_wall=time.time()
        self._fast_sync = None
        self._sync_pending = False
        self.arm.planning_sync_pending = False
        self.arm.plan = self.arm.plan_seq = None
        self.arm.receive({'message':error or '轨迹状态已快速对齐到真实关节'})

    def _tick_fast_sync(self):
        state = getattr(self, '_fast_sync', None)
        if state is None:return
        try:
            from trajectory_msgs.msg import JointTrajectory, JointTrajectoryPoint
            state['guard']()
            if (self.arm.hold_active or self.arm.busy or self.arm.arm_action_active
                    or self.arm.gripper_action_active or self.arm.servo_driver_active
                    or getattr(self.arm,'stop_verifying',False)):
                raise ValueError('动作状态变化，对齐已取消')
            actual = self.arm._healthy()
            now = time.monotonic()
            if any(n not in actual or abs(actual[n]-v)>.002 for n,v in state['target'].items()):
                raise ValueError('真机关节变化，对齐已取消')
            if now-state['started']>2.:
                raise ValueError('快速对齐超时，未启动回位')
            if state['sent'] is None:
                if self._sync_pub.get_subscription_count()<1:return
                msg=JointTrajectory();msg.joint_names=list(state['target'])
                point=JointTrajectoryPoint();point.positions=list(state['target'].values())
                point.velocities=[0.]*len(msg.joint_names)
                point.time_from_start.sec=0;point.time_from_start.nanosec=100000000
                msg.points=[point]
                self._sync_pub.publish(msg)
                state['sent']=now
                return
            control=self.arm.control_joints
            q=dict(zip(control.name,control.position)) if control else {}
            aligned=(self.arm.control_joints_at>state['sent'] and now-self.arm.control_joints_at<.2
                     and all(n in q and abs(q[n]-v)<.002 for n,v in state['target'].items()))
            if not aligned:state['stable']=None;return
            if state['stable'] is None:state['stable']=now
            if now-state['stable']>=.1:self._finish_fast_sync()
        except Exception as exc:
            self._finish_fast_sync(str(exc))

    def sync_after_home(self):
        if getattr(self.arm, 'recovery_active', False):
            return
        # Direct Servo movement intentionally leaves MoveIt's trajectory state
        # behind. Only a mode change needs automatic reseeding; planned moves
        # request it explicitly from the Prepare action.
        if not managed_systemd() or self._sync_pending or not self.arm.reseed_required:
            return
        ready = (self.arm.ready_for_reseed() and self.arm.cartesian_service.service_is_ready()
                 and not self.arm.busy and not self.arm.hold_active and not self.arm.arm_action_active
                 and not self.arm.gripper_action_active)
        if not ready:
            self._sync_since = None
            return
        now = time.monotonic()
        if self._sync_since is None:
            self._sync_since = now
        if now-self._sync_since < 2:
            return
        try:
            self.request_planning_sync()
        except ValueError as exc:
            self._sync_since = None
            _exception_logger.warning('planning sync rejected or failed')
            self.arm.receive({'message': str(exc)})


    def request_planning_sync(self, *, return_guard=None):
        if not managed_systemd() or self._sync_pending:
            raise ValueError('规划控制器对齐已在进行或服务不可用')
        if return_guard is not None:
            return_guard()
        if ((getattr(self.arm, 'recovery_active', False) and return_guard is None) or getattr(self.arm, 'stop_verifying', False)
                or self.arm.hold_active or self.arm.busy or self.arm.arm_action_active
                or self.arm.gripper_action_active or self.arm.servo_driver_active
                or not self.arm.ready_for_reseed()):
            raise ValueError('机械臂尚未停稳，不能对齐规划控制器')
        if not self.arm.cartesian_service.service_is_ready() or not self.arm.gate_service.service_is_ready():
            raise ValueError('规划服务或控制门未就绪')
        from std_srvs.srv import SetBool
        self._sync_pending = True
        self.arm.planning_sync_pending = True
        self.arm.planning_sync_error = None
        future = self.arm.gate_service.call_async(SetBool.Request(data=False))
        def closed(done):
            try:
                if return_guard is not None: return_guard()
                if not done.result().success:
                    raise ValueError('关闭控制门失败')
                if (self.arm.hold_active or self.arm.busy or self.arm.servo_driver_active
                        or getattr(self.arm, 'stop_verifying', False)):
                    raise ValueError('机械臂正在运动，对齐已取消')
                self._arm_commands.put_nowait({'cmd': 'sync_planning', 'return_guard': return_guard})
            except Exception as exc:
                self._sync_pending = False
                self.arm.planning_sync_pending = False
                self.arm.planning_sync_error = str(exc)
                self._last_sync = time.monotonic()
                _exception_logger.warning('planning sync rejected or failed')
                self.arm.receive({'message': str(exc)})
        future.add_done_callback(closed)

    def close(self):
        self.chassis_direction.close()
        self.chassis.stop_auto_login()
        if self._ws_loop and self._ws_server:
            self._ws_loop.call_soon_threadsafe(self._ws_server.close)
        self.server.shutdown()
        self.server.server_close()


def main(args=None):
    require_managed_web()
    rclpy.init(args=args)
    node = ValveWebNode()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    executor.add_node(node.arm)
    try:
        while rclpy.ok():
            executor.spin_once(timeout_sec=0.02)
            if not rclpy.ok():
                break
            node.process_arm_launches()
            node.workflow.tick()
            node.arm.process()
            node.sync_after_home()
    except (KeyboardInterrupt, ExternalShutdownException):
        _exception_logger.warning('web_camera_valve.main: exception handled (details omitted)')
        pass
    except Exception:
        _exception_logger.warning('web_camera_valve.main: exception handled (details omitted)')
        if rclpy.ok():
            raise
    finally:
        node._closing=True
        node.workflow.cancel.set()
        node.arm.workflow_owner = None
        if rclpy.ok() and (node.arm.hold_active or node.arm.gripper_busy or node.arm.busy in ('executing', 'verifying')):
            node.arm._stop('Web 服务退出')
        executor.shutdown()
        node.close()
        node.arm.destroy_node()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
