"""Optional, independently supervised read-only SSH/DDS streams."""
from collections import deque
from datetime import datetime, timezone
import ipaddress
import json
import os
import queue
import secrets
import subprocess
import threading
import time


class Observer:
    def __init__(self, slot, code, ip):
        self.slot, self.code, self.ip=slot,code,str(ipaddress.IPv4Address(ip))
        self.lock=threading.Lock()
        self.stop=threading.Event()
        self.window=deque(maxlen=30)
        self.frames=deque(maxlen=60)
        self.stats={'state':'连接中','dds':False}
        self.received=None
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
            if view['dds'] and self.received is not None and time.monotonic()-self.received+view['age']>3:
                view.update(dds=False,state='DDS 状态过期',battery=None,mode=None)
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
        live=age is not None and age+elapsed<=3 and isinstance(msg.get('sample'),dict) and msg['seq']>0
        sample=msg['sample'] if live else None
        if live and (not isinstance(sample.get('bms'),dict) or not isinstance(sample.get('motors'),list)):
            raise ValueError('missing hardware status')
        json.dumps(msg,allow_nan=False)
        with self.lock:
            self.received=time.monotonic()
            self.window.append(1)
            stamp=datetime.now(timezone.utc).isoformat()
            self.frames.append({'at':stamp,'raw':raw})
            self.stats=dict(state='已连接' if live else '等待 DDS 状态',dds=live,at=stamp,
                            latency=round(elapsed*1000,1),age=None if age is None else age+elapsed,seq=msg['seq'],commands=commands,
                            loss=round(100*(1-sum(self.window)/len(self.window)),1),
                            signal=msg.get('signal_dbm'),mode=sample['workmode'] if live else None,
                            battery=sample['bms'].get('battery_soc') if live else None)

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

    def run(self):
        delay=1
        while not self.stop.is_set():
            proc=None
            try:
                proc=subprocess.Popen(['ssh','-T','-oBatchMode=yes','-oStrictHostKeyChecking=yes',
                    '-oForwardAgent=no','-oClearAllForwardings=yes','-oConnectTimeout=4',
                    self.ip,'python3 -u ~/bumi_observer.py'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                    stderr=subprocess.DEVNULL,creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
                mailbox=queue.Queue(4)
                threading.Thread(target=self.reader,args=(proc.stdout,mailbox),daemon=True).start()
                while not self.stop.is_set():
                    nonce=secrets.token_hex(12)
                    start=time.monotonic()
                    proc.stdin.write((json.dumps(dict(code=self.code,op='sample',nonce=nonce))+chr(10)).encode())
                    proc.stdin.flush()
                    line=mailbox.get(timeout=5)
                    if not line:
                        raise OSError('closed')
                    self.record(line.decode().strip(),nonce,time.monotonic()-start)
                    delay=1
                    self.stop.wait(1)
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
            delay=min(30,delay*2)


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

    def connect(self,r):
        self.snapshot(r)
        if r['id'] not in self.links:
            link=Observer(r['id'],r['code'],r['ip'])
            self.links[r['id']]=link
            link.worker.start()
            link.probe.start()
