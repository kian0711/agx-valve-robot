"""HRSNAV HTTP adapter. Navigation runs on the chassis, never through a BPX SDK."""
import http.client
import importlib
import io
import json
import math
import sys
import threading
import time
from pathlib import Path
from .chassis_localization import LocalizationFeed
from .boot_home import require_boot_home


def business(result):
    if not isinstance(result, dict) or result.get('code') not in (0, 200):
        raise ValueError(str(result.get('msg', '底盘接口返回异常')) if isinstance(result, dict) else '底盘接口返回异常')
    return result.get('data')


def project_pcd(raw):
    """Render documented 3d_map PCD in its own XY coordinates."""
    import cv2
    import numpy as np
    offset = 0
    header = {}
    stream = io.BytesIO(raw)
    for _ in range(100):
        line = stream.readline()
        if not line: break
        offset += len(line)
        parts = line.decode('ascii', errors='strict').strip().split()
        if not parts or parts[0].startswith('#'):
            continue
        header[parts[0].upper()] = parts[1:]
        if parts[0].upper() == 'DATA':
            break
    if 'DATA' not in header:
        raise ValueError('3D 地图不是支持的 PCD 文件')
    fields = header['FIELDS']; sizes = list(map(int, header['SIZE']))
    counts = list(map(int, header.get('COUNT', ['1'] * len(fields))))
    types = header['TYPE']
    mode = header['DATA'][0]
    if mode == 'binary':
        dtype = np.dtype([(name, '<' + {'F': 'f', 'I': 'i', 'U': 'u'}[kind] + str(size), (count,))
                          for name, kind, size, count in zip(fields, types, sizes, counts)])
        count = int(header['POINTS'][0])
        if count < 1 or len(raw) - offset < count * dtype.itemsize:
            raise ValueError('PCD 地图数据不完整')
        points = np.frombuffer(raw, dtype=dtype, count=count, offset=offset)
        xyz = np.column_stack([points[name][:, 0] for name in ('x', 'y', 'z')])
    elif mode == 'ascii':
        points = np.atleast_2d(np.loadtxt(raw[offset:].splitlines()))
        columns = {name: sum(counts[:index]) for index, name in enumerate(fields)}
        xyz = points[:, [columns[name] for name in ('x', 'y', 'z')]]
    else:
        raise ValueError('当前地图使用压缩 PCD；暂不支持俯视图转换')
    xyz = xyz[np.isfinite(xyz).all(axis=1)]
    if not len(xyz):
        raise ValueError('地图中没有有效点云')
    low = xyz[:, :2].min(axis=0); high = xyz[:, :2].max(axis=0)
    width = height = 1000; pad = 24
    scale = min((width-2*pad)/max(float(high[0]-low[0]), .01),
                (height-2*pad)/max(float(high[1]-low[1]), .01))
    left = (width - float(high[0]-low[0])*scale)/2
    top = (height - float(high[1]-low[1])*scale)/2
    px = np.rint(left + (xyz[:, 0]-low[0])*scale).astype(int)
    py = np.rint(top + (high[1]-xyz[:, 1])*scale).astype(int)
    image = np.full((height, width, 3), 248, dtype=np.uint8)
    image[py.clip(0,height-1), px.clip(0,width-1)] = (105, 91, 72)
    ok, encoded = cv2.imencode('.png', image)
    if not ok:
        raise ValueError('地图图像编码失败')
    return encoded.tobytes(), {'width': width, 'height': height, 'min_x': float(low[0]),
                              'max_y': float(high[1]), 'left': left, 'top': top, 'scale': scale,
                              'points': len(xyz), 'source': '3D 点云俯视图'}


class ChassisWeb:
    HOST = '192.168.123.100'

    def __init__(self, factory=None):
        self.lock = threading.RLock()
        self.client = None
        self.factory = factory
        self.images = {}
        self.map_locks = {}
        self.localization = LocalizationFeed('ws://'+self.HOST+':8888/api/rt') if factory is None else None

    def login(self, username, password):
        with self.lock:
            if not username or not password:
                raise ValueError('请输入底盘账号和密码')
            factory = self.factory
            if factory is None:
                path = Path('/home/dog/agx_arm_ws/src/hrsnav/fishnav_sdk/fishnav_sdk')
                if str(path) not in sys.path:
                    sys.path.insert(0, str(path))
                factory = importlib.import_module('nav_sdk').NavClient
            client = factory('http://' + self.HOST + ':8888/api/nav', timeout=6)
            client.login(username, password)
            if not client.token:
                raise ValueError('底盘登录失败')
            self.client = client
            if self.localization:
                self.localization.start()
            self.images.clear()
            return {'ok': True, 'message': '底盘已连接'}

    def _client(self):
        if self.client is None:
            raise ValueError('请先连接底盘')
        return self.client

    def maps(self):
        with self.lock:
            data = business(self._client().maps_list(summary=True))
            return {'ok': True, 'maps': data.get('maps', []) if isinstance(data, dict) else data}

    def state(self):
        if self.client is None:
            return {'ok': False, 'connected': False, 'message': '请先连接底盘'}
        state = business(self.client.nav_state()) or {}
        pose = business(self.client.status_current_pose())
        localization = self.localization.snapshot() if self.localization else None
        if localization:
            if not localization['valid']:
                pose = None
            elif isinstance(pose, dict):
                pose = {**pose, 'time': localization['source_time']}
        return {'ok': True, 'connected': True, 'state': state, 'pose': pose,
                'localization': localization,
                'received_at': time.time()}

    def map(self, map_id):
        map_id = int(map_id)
        with self.map_locks.setdefault(map_id, threading.Lock()):
            c = self._client()
            info = business(c.maps_get(map_id))
            points = business(c.waypoints(map_id))
            if isinstance(points, dict):
                points = points.get('waypoints', [])
            if map_id not in self.images:
                image = None; view = None
                try:
                    raw = c.maps_2d_map(map_id)
                    if raw.startswith(b'\x89PNG\r\n\x1a\n'):
                        image = raw
                except Exception:
                    pass
                if image is None:
                    # Bounded download: do not load an arbitrarily large cloud into the Web node.
                    h = http.client.HTTPConnection(self.HOST, 8888, timeout=20)
                    try:
                        h.request('GET', f'/api/nav/maps/{map_id}/3d_map',
                                  headers={'Authorization': 'Bearer ' + c.token})
                        response = h.getresponse()
                        if response.status != 200:
                            raise ValueError('底盘 3D 地图读取失败')
                        limit = 96 * 1024 * 1024
                        if int(response.getheader('Content-Length', '0')) > limit:
                            raise ValueError('地图超过 96 MiB，暂无法生成俯视图')
                        raw = response.read(limit + 1)
                        if len(raw) > limit:
                            raise ValueError('地图超过 96 MiB')
                    finally:
                        h.close()
                    image, view = project_pcd(raw)
                self.images[map_id] = image, view
            return {'ok': True, 'map': info, 'waypoints': points,
                    'view': self.images[map_id][1], 'image': f'/api/chassis/image/{map_id}'}

    def image(self, map_id):
        with self.lock:
            return self.images[int(map_id)][0]

    def command(self, data):
        if data.get('cmd') not in ('stop','stop_nav'):
            guard=getattr(self,'limit_guard',None)
            if guard:guard()
        if data.get('cmd') in ('start','goto','resume','posture'):
            require_boot_home()
        # Independent HTTP calls let stop bypass a slow map download/status read.
        if data.get('cmd') in ('stop', 'stop_nav'):
            c = self._client()
            result = c.nav_stop_goto_waypoint() if data['cmd'] == 'stop' else c.nav_stop()
            business(result)
            return {'ok': True, 'result': result, 'message': '底盘已接受停止请求'}
        with self.lock:
            c = self._client(); cmd = data.get('cmd')
            state = business(c.nav_state()) or {}
            if cmd in ('start', 'goto', 'resume', 'posture'):
                estop = state.get('estop', {})
                if not estop.get('available') or estop.get('active'):
                    raise ValueError('急停状态不可用或已触发')
            if cmd == 'relocalize':
                if data.get('pose_confirmed') is not True:
                    raise ValueError('必须现场确认当前点位和朝向一致')
                estop = state.get('estop') or {}
                if not estop.get('available') or estop.get('active') or (state.get('nav_serial') or {}).get('active'):
                    raise ValueError('请先停止路点导航并确认急停可用')
                map_id = int(data['map_id']); point_id = int(data['waypoint_id'])
                points = business(c.waypoints(map_id))
                if isinstance(points, dict): points = points.get('waypoints', [])
                point = next((p for p in points if p.get('id') == point_id and p.get('is_active', True)), None)
                pose = (point or {}).get('point') or {}
                keys = ('x','y','z','roll','pitch','yaw')
                if not all(isinstance(pose.get(k), (int,float)) and not isinstance(pose[k],bool) and math.isfinite(pose[k]) for k in keys):
                    raise ValueError('当前参考点缺少有效位置或朝向')
                info = business(c.maps_get(map_id))
                original = info.get('preset_start_point')
                if isinstance(original, str): original = json.loads(original)
                if not isinstance(original, dict):
                    raise ValueError('无法备份地图原始定位起点')
                if state.get('running'):
                    business(c.nav_stop())
                try:
                    business(c.maps_update(map_id, preset_start_point=json.dumps(pose)))
                    saved = business(c.maps_get(map_id)).get('preset_start_point')
                    if isinstance(saved,str): saved = json.loads(saved)
                    if saved != pose: raise ValueError('定位参考点保存核验失败')
                    if self.localization: self.localization.reset()
                    result = c.nav_start(map_id)
                    business(result)
                finally:
                    business(c.maps_update(map_id, preset_start_point=json.dumps(original)))
                    restored = business(c.maps_get(map_id)).get('preset_start_point')
                    if isinstance(restored,str): restored = json.loads(restored)
                    if restored != original: raise ValueError('地图起点恢复核验失败，请停止并检查地图配置')
                return {'ok':True,'result':result,'message':'已按现场确认点启动定位，请核对实时位置和朝向；未下发导航'}
            if cmd == 'start':
                if self.localization:
                    self.localization.reset()
                result = c.nav_start(int(data['map_id']))
            elif cmd == 'goto':
                map_id = int(data['map_id']); target = int(data['waypoint_id'])
                if not state.get('running') or state.get('map_id') != map_id:
                    raise ValueError('请先启动所选地图的导航并确认定位')
                if self.localization:
                    localization = self.localization.snapshot()
                    if not localization['valid']:
                        raise ValueError(localization['reason'])
                pose = business(c.status_current_pose())
                if not isinstance(pose, dict) or not all(math.isfinite(float(pose.get(k, float('nan')))) for k in ('x', 'y')):
                    raise ValueError('底盘暂无有效位置反馈，请先完成定位')
                points = business(c.waypoints(map_id))
                if isinstance(points, dict): points = points.get('waypoints', [])
                if not any(p.get('id') == target and p.get('is_active', True) for p in points):
                    raise ValueError('目标点位不属于所选地图或已停用')
                result = c.nav_goto_waypoint(target)
            elif cmd == 'pause': result = c.nav_pause_goto_waypoint()
            elif cmd == 'resume':
                if self.localization:
                    localization = self.localization.snapshot()
                    if not localization['valid']:
                        raise ValueError(localization['reason'])
                result = c.nav_resume_goto_waypoint()
            elif cmd == 'posture':
                desired = {'stand': 'robot_stand', 'sit': 'robot_crouch'}.get(data.get('posture'))
                if not desired: raise ValueError('姿态指令无效')
                run = business(c.tasks_current_run())
                if state.get('running') or (run and run.get('active')):
                    raise ValueError('请先停止导航及运行中的任务')
                tasks = business(c.tasks())
                candidates = tasks.get('tasks', []) if isinstance(tasks, dict) else tasks
                task_id = None
                for task in candidates:
                    blocks = (task.get('program') or {}).get('blocks', {}).get('blocks', [])
                    if len(blocks) == 1 and blocks[0].get('type') == desired and not blocks[0].get('next') and not blocks[0].get('inputs'):
                        task_id = task['id']; break
                if task_id is None:
                    raise ValueError('底盘未保存对应的单次姿态任务')
                result = c.task_run(task_id, dry_run=False, mock_ai='yes')
            else: raise ValueError('不支持的底盘操作')
            business(result)
            return {'ok': True, 'result': result, 'message': '底盘已接受请求，请核对状态及现场动作'}
