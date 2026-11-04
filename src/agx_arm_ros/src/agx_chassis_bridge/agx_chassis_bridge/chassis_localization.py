"""Read actual SLAM TF validity; HTTP poll time is not a pose timestamp."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.chassis_localization')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import json
import logging
import math
import threading
import time


class LocalizationFeed:
    def __init__(self, url):
        self.url = url
        self.lock = threading.Lock()
        self.started = False
        self.at = 0.
        self.stamp = 0.
        self.valid_since = None
        self.not_before = 0.
        self.valid = False
        self.reason = '尚未收到 SLAM 实时位姿'
        self.frame = ''
        self.invalid_components = []

    def start(self):
        if not self.started:
            self.started = True
            threading.Thread(target=self._listen, daemon=True, name='chassis-localization').start()

    def reset(self):
        with self.lock:
            # nav_start launches asynchronously; don't accept the old process's TF.
            self.not_before = time.monotonic()+6
            self.valid_since = None
            self.valid = False
            self.reason = '等待新定位进程和连续有效位姿'

    def ingest(self, message, *, now=None):
        now = time.monotonic() if now is None else now
        for tf in message.get('transforms', []):
            if tf.get('header', {}).get('frame_id', '').strip('/') != 'map' or tf.get('child_frame_id', '').strip('/') not in {'imu','laser_link','base_link','base_footprint'}:
                continue
            value = tf.get('transform') or {}
            p, q = value.get('translation') or {}, value.get('rotation') or {}
            values = [p.get(k) for k in ('x','y','z')]+[q.get(k) for k in ('x','y','z','w')]
            finite = all(isinstance(v, (int,float)) and not isinstance(v,bool) and math.isfinite(v) for v in values)
            stamp = tf.get('header', {}).get('stamp') or {}
            try:
                seconds = float(stamp['sec'])+float(stamp.get('nanosec',0))/1e9
                source_fresh = math.isfinite(seconds) and abs(time.time()-seconds)<5
            except (KeyError,TypeError,ValueError):
                seconds, source_fresh = 0., False
            with self.lock:
                previous_reason = self.reason
                self.frame = tf.get('child_frame_id', '')
                self.invalid_components = [name for name,v in zip(('x','y','z','qx','qy','qz','qw'),values)
                                           if not isinstance(v,(int,float)) or isinstance(v,bool) or not math.isfinite(v)]
                if now-self.at >= 3:
                    self.valid_since = None
                self.at, self.stamp = now, seconds
                if not finite:
                    self.valid, self.valid_since = False, None
                    self.reason = 'SLAM 位姿无效（NaN/空值），旧坐标不能用于导航'
                elif not source_fresh:
                    self.valid, self.valid_since = False, None
                    self.reason = 'SLAM 位姿源时间过期或无效，旧坐标不能用于导航'
                elif abs(sum(v*v for v in values[3:])-1)>0.1:
                    self.valid, self.valid_since = False, None
                    self.reason = 'SLAM 姿态四元数无效'
                elif now < self.not_before:
                    self.valid, self.valid_since = False, None
                    self.reason = '等待新定位进程启动'
                else:
                    if self.valid_since is None:
                        self.valid_since = now
                    self.valid = now-self.valid_since >= 2
                    self.reason = '' if self.valid else '等待连续有效定位反馈'
                if not self.valid and previous_reason != self.reason:
                    logging.getLogger('valve_detector.chassis_localization').warning('%s frame=%s invalid=%s source_age=%.3f',
                        self.reason,self.frame,self.invalid_components,time.time()-seconds)

    def snapshot(self):
        with self.lock:
            receive_recent = time.monotonic()-self.at<3
            source_age = time.time()-self.stamp
            recent = receive_recent and abs(source_age)<5
            return {'valid':self.valid and recent, 'source_time':self.stamp,
                    'frame':self.frame,'invalid_components':self.invalid_components,
                    'source_age_s':round(source_age,3),'receive_age_s':round(time.monotonic()-self.at,3),
                    'reason':self.reason if receive_recent and not self.valid else
                             '' if recent and self.valid else 'SLAM 实时位姿反馈过期或未收到'}

    def _listen(self):
        import websocket
        while True:
            try:
                socket = websocket.create_connection(self.url, timeout=2)
                try:
                    socket.send(json.dumps({'op':'subscribe','topic':'/tf','throttle_rate':100}))
                    while True:
                        item = json.loads(socket.recv())
                        if item.get('topic')=='/tf':
                            self.ingest(item.get('msg') or {})
                finally:
                    socket.close()
            except Exception:
                _exception_logger.warning('chassis_localization.LocalizationFeed._listen: exception handled (details omitted)')
                with self.lock:
                    self.valid, self.valid_since = False, None
                    self.reason = 'SLAM 实时通道断开，不能使用旧位姿'
                time.sleep(1)
