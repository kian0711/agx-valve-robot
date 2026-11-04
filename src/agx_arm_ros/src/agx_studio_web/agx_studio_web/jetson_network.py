"""Wi-Fi web adapter; connection work runs independently of HTTP clients."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.jetson_network')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import json,secrets,subprocess,threading,time
class JetsonNetwork:
    def __init__(self):
        self.token=secrets.token_urlsafe(24);self.lock=threading.Lock();self.job={'phase':'idle'}
    def helper(self,data,timeout=70):
        p=subprocess.run(['sudo','-n','/usr/local/sbin/agx-jetson-wifi'],input=json.dumps(data),text=True,capture_output=True,timeout=timeout)
        if p.returncode:raise ValueError('网络配置服务不可用')
        result=json.loads(p.stdout)
        if not result.get('ok'):raise ValueError(result.get('message','网络操作失败'))
        return result['data']
    def status(self):
        data=self.helper({'action':'status'},timeout=8)
        # AP strength is not the client's received signal strength.
        for interface in data.get('interfaces', []):
            if interface.get('type') != 'wifi' or not interface.get('connected'):
                continue
            interface['wifi_mode'] = 'unknown'
            connection = interface.get('connection')
            if not connection:
                continue
            try:
                result = subprocess.run(['nmcli', '-g', '802-11-wireless.mode',
                    'connection', 'show', connection], capture_output=True,
                    text=True, timeout=2)
                modes = {line.strip() for line in result.stdout.splitlines() if line.strip()}
                if result.returncode == 0 and len(modes) == 1:
                    mode = modes.pop()
                    if mode in ('ap', 'infrastructure', 'adhoc'):
                        interface['wifi_mode'] = mode
            except (OSError, subprocess.TimeoutExpired):
                pass  # Unknown mode must not be presented as measured signal.
        with self.lock:data['job']=dict(self.job)
        return {'ok':True,'data':data}
    def scan(self,interface):return {'ok':True,'data':self.helper({'action':'scan','interface':interface},timeout=30)}
    def connect(self,data):
        if set(data)-{'interface','ssid','password','remember'}:raise ValueError('请求字段无效')
        if not isinstance(data.get('ssid'),str) or not isinstance(data.get('password',''),str):raise ValueError('热点或密码无效')
        with self.lock:
            if self.job['phase']=='connecting':raise ValueError('正在连接 Wi-Fi，请等待')
            self.job={'phase':'connecting','ssid':data['ssid'],'message':'正在连接；网页可能暂时断开','started_at':time.time()}
        def work():
            try:
                result=self.helper(dict(action='connect',**data))
                with self.lock:self.job.update(phase='done',message='Wi-Fi 已连接',interfaces=result['interfaces'])
            except Exception as e:
                _exception_logger.warning('jetson_network.JetsonNetwork.connect.work: exception handled (details omitted)')
                with self.lock:self.job.update(phase='failed',message=str(e))
        threading.Thread(target=work,name='jetson-wifi-connect',daemon=True).start()
        return {'ok':True,'message':'连接请求已提交，网页可能暂时断开'}
