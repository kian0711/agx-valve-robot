"""Wi-Fi web adapter; connection work runs independently of HTTP clients."""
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
        with self.lock:data['job']=dict(self.job)
        return {'ok':True,'data':data}
    def scan(self,interface):return {'ok':True,'data':self.helper({'action':'scan','interface':interface},timeout=10)}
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
                with self.lock:self.job.update(phase='failed',message=str(e))
        threading.Thread(target=work,name='jetson-wifi-connect',daemon=True).start()
        return {'ok':True,'message':'连接请求已提交，网页可能暂时断开'}
