"""Optional, independently supervised read-only SSH/DDS streams."""
from collections import deque
from datetime import datetime, timezone
import ipaddress
from sdk_catalog import MODES, MOTOR_ERRORS
import json
import math
import os
import queue
import secrets
import subprocess
import threading
import time


def hardware_summary(sample):
    """Validate the SDK fields used by the console, without inferring fault meanings."""
    bms, motors = sample['bms'], sample['motors']
    if not isinstance(bms, dict) or not isinstance(motors, list) or len(motors)>21:
        raise ValueError('hardware data')
    for value in (sample['workmode'], bms['battery_soc'], bms.get('battery_alarm',0)):
        if type(value) is not int or not 0 <= value <= 65535:
            raise ValueError('hardware code')
    faults, temperatures = [], []
    if sample['workmode']==26:
        faults.append('保护模式 26')
    if bms.get('battery_alarm'):
        faults.append(f"BMS={bms['battery_alarm']}")
    for m in motors:
        if not isinstance(m,dict) or any(type(m[k]) is not int or not 0<=m[k]<=65535 for k in ('id','error')):
            raise ValueError('motor code')
        temperature=m['temperature']
        if type(temperature) not in (float,int) or not math.isfinite(temperature):
            raise ValueError('temperature')
        temperatures.append(temperature)
        if m['error']:
            faults.append(f"M{m['id']}={m['error']}")
    details=[f"M{m['id']} · 0x{m['error']:02X} · {MOTOR_ERRORS.get(m['error'],'未知错误')}"
             for m in motors if m['error']]
    for key in ('battery_temp','battery_soh'):
        if key in bms and type(bms[key]) is not int:
            raise ValueError('BMS data')
    return dict(mode_label=MODES.get(sample['workmode'],'未知模式'), error_details=details,
                battery_temp=bms.get('battery_temp'),battery_soh=bms.get('battery_soh'),
                battery=bms['battery_soc'],mode=sample['workmode'],
                motor_count=len(motors),peak_temperature=max(temperatures,default=None),
                faults=faults)


class Observer:
    def __init__(self, slot, code, ip, policy=None, capture=None):
        self.policy=policy or dict(interval=1,timeout=5,stale=3,retry_max=30)
        self.capture=capture
        self.slot, self.code, self.ip=slot,code,str(ipaddress.IPv4Address(ip))
        self.lock=threading.Lock()
        self.stop=threading.Event()
        self.window=deque(maxlen=30)
        self.frames=deque(maxlen=60)
        self.stats={'state':'连接中','dds':False}
        self.received=None
        self.sample_since=None
        self.last_seq=None
        self.icmp={}
        self.probe=threading.Thread(target=self.measure,daemon=True)
        self.worker=threading.Thread(target=self.run,daemon=True)

    def measure(self):
        if os.name != 'nt':
            return
        # Only probe the explicitly confirmed registered IPv4 address. No scanning.
        script = ("$probe=New-Object System.Net.NetworkInformation.Ping; "
                  "$times=@(); 1..5 | ForEach-Object { try { "
                  "$reply=$probe.Send('" + self.ip + "',800); "
                  "if($reply.Status -eq 'Success'){$times+=$reply.RoundtripTime} "
                  "} catch {} }; $probe.Dispose(); "
                  "@{received=$times.Count; ms=($times|Measure-Object -Average).Average}|ConvertTo-Json -Compress")
        while not self.stop.is_set():
            try:
                output=subprocess.check_output(['powershell.exe','-NoProfile','-NonInteractive','-Command',script],
                    timeout=10,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
                result=json.loads(output)
                sample=dict(icmp_loss=(5-result['received'])*20,icmp_ms=result['ms'],icmp_at=time.time())
            except (OSError,subprocess.SubprocessError,ValueError,KeyError,TypeError):
                sample={}
            with self.lock:
                self.icmp=sample
            self.stop.wait(15)

    def snapshot(self):
        with self.lock:
            view=dict(self.stats,**self.icmp)
            if view.get('icmp_at') and time.time()-view['icmp_at']>30:
                view.pop('icmp_loss',None)
                view.pop('icmp_ms',None)
            if view['dds'] and self.received is not None and time.monotonic()-self.received+view['age']>self.policy['stale']:
                view.update(dds=False,state='DDS 状态过期',battery=None,mode=None,
                            faults=[],peak_temperature=None,motor_count=None,mode_label=None,error_details=[],battery_temp=None,battery_soh=None)
            return view

    def record(self, raw, nonce, elapsed):
        msg=json.loads(raw)
        if msg['code']!=self.code or msg['nonce']!=nonce:
            raise ValueError('identity')
        age=msg['age']
        if age is not None and (type(age) not in (int,float) or not 0<=age<1e9):
            raise ValueError('age')
        commands=msg['commands']
        if not isinstance(commands,list) or len(commands)>128 or any(not isinstance(k,str) or len(k)>60 for k in commands):
            raise ValueError('commands')
        seq=msg['seq']
        if type(seq) is not int or not 0<=seq<=2**53-1:
            raise ValueError('sequence')
        if (seq==0) != (age is None) or (seq==0) != (msg.get('sample') is None):
            raise ValueError('inconsistent callback')
        summary=hardware_summary(msg['sample']) if seq else {}
        signal=msg.get('signal_dbm')
        if signal is not None and (type(signal) not in (int,float) or not -120<=signal<0):
            raise ValueError('signal')
        json.dumps(msg,allow_nan=False)
        with self.lock:
            if self.last_seq is not None and seq<self.last_seq:
                raise ValueError('sequence regression')
            t=time.monotonic()
            if self.last_seq!=seq:
                self.last_seq=seq
                self.sample_since=t
            effective_age=max(age+elapsed,t-self.sample_since) if seq else None
            live=bool(seq and effective_age<=self.policy['stale'])
            if not live:
                summary=dict(battery=None,mode=None,faults=[],peak_temperature=None,motor_count=None,mode_label=None,error_details=[],battery_temp=None,battery_soh=None)
            self.received=time.monotonic()
            self.window.append(1)
            stamp=datetime.now(timezone.utc).isoformat()
            frame={'at':stamp,'raw':raw}
            self.frames.append(frame)
            self.stats=dict(state='已连接' if live else ('DDS 状态过期' if seq else '等待 DDS 状态'),dds=live,at=stamp,
                            latency=round(elapsed*1000,1),age=effective_age,seq=msg['seq'],commands=commands,
                            loss=round(100*(1-sum(self.window)/len(self.window)),1),
                            signal=signal,**summary)

        if self.capture and not self.stop.is_set():
            self.capture(self.slot,frame)

    @staticmethod
    def reader(pipe, mailbox):
        try:
            while True:
                line=pipe.readline(65537)
                if not line or len(line)>65536:
                    break
                mailbox.put_nowait(line)
        except (OSError,ValueError,queue.Full):
            pass
        try:
            mailbox.put_nowait(None)
        except queue.Full:
            pass

    def ssh_command(self):
        args=['ssh','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes',
              '-oForwardAgent=no','-oClearAllForwardings=yes','-oConnectTimeout=4']
        # Empty values preserve site-specific OpenSSH configuration.
        if self.policy.get('port'):
            args.extend(['-p',str(self.policy['port'])])
        if self.policy.get('username'):
            args.extend(['-l',self.policy['username']])
        return args+[self.ip,'python3 -u ~/bumi_observer.py']

    def run(self):
        delay=1
        while not self.stop.is_set():
            proc=None
            try:
                proc=subprocess.Popen(self.ssh_command(),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                self.last_seq=None
                mailbox=queue.Queue(4)
                threading.Thread(target=self.reader,args=(proc.stdout,mailbox),daemon=True).start()
                while not self.stop.is_set():
                    nonce=secrets.token_hex(12)
                    start=time.monotonic()
                    proc.stdin.write((json.dumps(dict(code=self.code,op='sample',nonce=nonce))+chr(10)).encode())
                    proc.stdin.flush()
                    line=mailbox.get(timeout=self.policy['timeout'])
                    if not line:
                        raise OSError('closed')
                    self.record(line.decode().strip(),nonce,time.monotonic()-start)
                    delay=1
                    self.stop.wait(self.policy['interval'])
            except (OSError,ValueError,TypeError,KeyError,queue.Empty,AttributeError,RecursionError,OverflowError):
                with self.lock:
                    self.window.append(0)
                    self.stats=dict(state='连接失败，自动重试',dds=False,
                                    loss=round(100*(1-sum(self.window)/len(self.window)),1))
            finally:
                if proc:
                    proc.kill()
                    proc.wait()
                    proc.stdin.close()
                    proc.stdout.close()
            self.stop.wait(delay)
            delay=min(self.policy['retry_max'],delay*2)


class LinkPool:
    def __init__(self):
        self.links={}

    def close(self):
        for link in self.links.values():
            link.stop.set()
        self.links.clear()

    def snapshot(self,r):
        link=self.links.get(r['id'])
        if link and (link.ip,link.code)!=(r['ip'],r['code']):
            self.disconnect(r['id'])
            link=None
        return link.snapshot() if link else {'state':'未连接','dds':False}

    def disconnect(self,rid):
        link=self.links.pop(rid,None)
        if link:
            link.stop.set()

    def connect(self,r,policy=None,capture=None):
        self.snapshot(r)
        if r['id'] not in self.links:
            link=Observer(r['id'],r['code'],r['ip'],policy,capture)
            self.links[r['id']]=link
            link.worker.start()
            link.probe.start()
