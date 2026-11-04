"""Bounded gimbal adjustments; video reads never take the motion lock."""
import http.client
import json
import math
import threading
import os
from pathlib import Path


class GimbalWeb:
    def __init__(self, host, config_path=None, boot_id=None, start_worker=True):
        self.host = host
        self._motion = threading.Lock()
        self._state = threading.Lock()
        self._stops = 0
        self._config = Path(config_path) if config_path else Path(os.environ.get(
            'AGX_STUDIO_CONFIG_DIR', '/home/dog/.config/agx-studio')) / 'gimbal-home.json'
        self._boot_id = boot_id or Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        self._cancel_boot = threading.Event()
        self.home_message = '尚未设置开机位'
        if start_worker:
            threading.Thread(target=self._restore_on_boot, name='gimbal-home', daemon=True).start()

    def _request(self, method, path, data=None):
        conn = http.client.HTTPConnection(self.host, 9014, timeout=1.5)
        try:
            conn.request(method, path, None if data is None else json.dumps(data),
                         {'Content-Type': 'application/json'})
            response = conn.getresponse()
            raw = response.read(4 * 1024 * 1024 + 1)
            if response.status != 200 or len(raw) > 4 * 1024 * 1024:
                raise ValueError('云台服务返回异常')
            if path == '/snapshot':
                if not raw.startswith(b'\xff\xd8'):
                    raise ValueError('云台没有返回有效 JPEG 画面')
                return raw
            result = json.loads(raw)
            if result.get('code') != 0:
                raise ValueError('云台拒绝请求')
            return result.get('data')
        finally:
            conn.close()

    def pose(self):
        return self._request('GET', '/gimbal/pose')

    def frame(self):
        return self._request('GET', '/snapshot')

    def command(self, data):
        action = data.get('action')
        self._cancel_boot.set()
        if action not in ('left', 'right', 'up', 'down', 'stop', 'save_home', 'restore_home', 'disable_home'):
            raise ValueError('未知云台方向')
        # Never queue movement behind a pending command or stop.
        with self._state:
            if action == 'stop':
                self._stops += 1
            elif self._stops:
                raise ValueError('正在停止云台')
        if not self._motion.acquire(blocking=action == 'stop'):
            raise ValueError('云台正在处理请求，请稍后再试')
        try:
            if action == 'stop':
                return self._request('POST', '/gimbal/stop', {})
            with self._state:
                if self._stops:
                    raise ValueError('正在停止云台')
            if action == 'disable_home':
                saved = self._read_home()
                saved['enabled'] = False
                self._write_home(saved)
                self.home_message = '已关闭开机回位'
                return self.home_status()
            if action == 'save_home':
                yaw, pitch = self._angles(self.pose())
                self._write_home({'yaw': yaw, 'pitch': pitch, 'enabled': True,
                                  'last_boot_id': self._boot_id})
                self.home_message = '已保存实际角度，下次 AGX 开机恢复一次'
                return self.home_status()
            if action == 'restore_home':
                saved = self._read_home()
                yaw, pitch = self._angles(dict(saved, valid=True))
                self._angles(self.pose())
                return self._move(yaw, pitch)
            pose = self.pose()
            if not isinstance(pose, dict) or pose.get('valid') is not True:
                raise ValueError('云台姿态无效，禁止微调')
            yaw, pitch = pose.get('yaw'), pose.get('pitch')
            if any(type(v) not in (int, float) or not math.isfinite(v) for v in (yaw, pitch)):
                raise ValueError('云台姿态数值无效')
            yaw += {'left': -2, 'right': 2}.get(action, 0)
            pitch += {'up': 2, 'down': -2}.get(action, 0)
            if not -90 <= yaw <= 90 or not -30 <= pitch <= 30:
                raise ValueError('超出网页云台微调范围')
            try:
                return self._request('POST', '/gimbal/move_to_angle',
                                     {'yaw': yaw, 'pitch': pitch, 'speed': 10})
            except Exception:
                # A timeout may occur after acceptance: best-effort stop, no retry of motion.
                try:
                    self._request('POST', '/gimbal/stop', {})
                except Exception:
                    pass
                raise
        finally:
            self._motion.release()
            if action == 'stop':
                with self._state:
                    self._stops -= 1

    @staticmethod
    def _angles(pose):
        if not isinstance(pose, dict) or pose.get('valid') is not True:
            raise ValueError('云台姿态无效')
        yaw, pitch = pose.get('yaw'), pose.get('pitch')
        if any(type(v) not in (int, float) or not math.isfinite(v) for v in (yaw, pitch)):
            raise ValueError('云台角度无效')
        if not -90 <= yaw <= 90 or not -30 <= pitch <= 30:
            raise ValueError('云台角度超出网页范围')
        return yaw, pitch

    def _read_home(self):
        if not self._config.exists():
            return {}
        data = json.loads(self._config.read_text())
        if not isinstance(data, dict):
            raise ValueError('开机位文件无效')
        return data

    def _write_home(self, data):
        self._config.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._config.with_suffix('.new')
        with tmp.open('w', encoding='utf-8') as f:
            json.dump(data, f)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, self._config)

    def home_status(self):
        saved = self._read_home()
        return {'saved': 'yaw' in saved and 'pitch' in saved,
                'yaw': saved.get('yaw'), 'pitch': saved.get('pitch'),
                'enabled': saved.get('enabled') is True, 'message': self.home_message}

    def _move(self, yaw, pitch):
        try:
            return self._request('POST', '/gimbal/move_to_angle',
                                 {'yaw': yaw, 'pitch': pitch, 'speed': 10})
        except Exception:
            try:
                self._request('POST', '/gimbal/stop', {})
            except Exception:
                pass
            raise

    def _restore_on_boot(self):
        try:
            saved = self._read_home()
            if saved.get('enabled') is not True:
                return
            yaw, pitch = self._angles(dict(saved, valid=True))
            if saved.get('last_boot_id') == self._boot_id:
                self.home_message = '开机位已记录；本次启动不重复回位'
                return
            saved['last_boot_id'] = self._boot_id
            self._write_home(saved)
            self.home_message = '等待云台上线后恢复开机位'
            for _ in range(90):
                if self._cancel_boot.wait(1):
                    self.home_message = '人工操作已取消本次自动回位'
                    return
                try:
                    self._angles(self.pose())
                except Exception:
                    continue
                with self._motion:
                    if self._cancel_boot.is_set():
                        return
                    # Persist attempt before sending: Web restarts cannot repeat a move.
                    saved['last_boot_id'] = self._boot_id
                    self._write_home(saved)
                    self._move(yaw, pitch)
                    self.home_message = '开机回位请求已接受，等待实际姿态核对'
                return
            self.home_message = '云台未就绪，本次开机回位未执行'
        except Exception:
            self.home_message = '开机回位失败，请检查云台；不会自动重发运动'

