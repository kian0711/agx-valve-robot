#!/usr/bin/env python3
"""Bounded live GET-only backend soak; never submits control requests."""
import concurrent.futures,json,os,subprocess,sys,threading,time,urllib.request,urllib.error
from pathlib import Path
URL='http://127.0.0.1:8082'
PATHS=('/studio','/dog-ops','/hm-motor','/network','/api/arm/status','/api/dog-ops/state','/api/gimbal/frame')
PHASES=(('baseline',120,1),('two_clients',120,2),('four_clients',120,4),('short_timeout',90,4),('disconnect',60,4),('offline',30,4),('recovery',60,2))
if '--recovery-only' in sys.argv:PHASES=(('recovery',120,2),)
DURATION=sum(p[1] for p in PHASES)
stop=threading.Event();mutex=threading.Lock();samples=[];resources=[];reason=[];sequence=0;started=0.;base_pid=None;max_active=0;active=0

def phase():
 t=time.monotonic()-started
 for name,duration,n in PHASES:
  if t<duration:return name,n
  t-=duration
 return 'finished',0

def health():
 global base_pid
 result=subprocess.check_output(['systemctl','--user','show','agx-web.service','-p','MainPID','-p','NRestarts','-p','ActiveState'],text=True,timeout=5)
 fields=dict(row.split('=',1) for row in result.splitlines() if '=' in row);pid=int(fields['MainPID'])
 if base_pid is None:base_pid=pid
 memory={}
 for row in Path('/proc/meminfo').read_text().splitlines():
  name,value=row.split(':',1);memory[name]=int(value.strip().split()[0])
 proc={}
 if pid:
  for row in Path('/proc/'+str(pid)+'/status').read_text().splitlines():
   if row.startswith(('VmRSS:','Threads:')):
    name,value=row.split(':',1);proc[name]=int(value.strip().split()[0])
 temps=[]
 for path in Path('/sys/class/thermal').glob('thermal_zone*/temp'):
  try:
   value=int(path.read_text())/1000
   if 0<value<150:temps.append(value)
  except (OSError,ValueError):pass
 checks={}
 for endpoint in ('/api/arm/status','/api/dog-ops/state'):
  with urllib.request.urlopen(URL+endpoint,timeout=5) as response:d=json.load(response)
  if endpoint.endswith('arm/status'):
   t=d.get('telemetry') or {};checks['arm_motion']=bool(t.get('busy') or t.get('holding') or t.get('controller_active'))
  else:checks['navigation_running']=bool((d.get('data') or {}).get('running'))
 item={'seconds':round(time.monotonic()-started,1),'pid':pid,'restarts':int(fields['NRestarts']),'service':fields['ActiveState'],'availableMB':round(memory['MemAvailable']/1024,1),'webRSSMB':round(proc.get('VmRSS',0)/1024,1),'threads':proc.get('Threads'),'maxTemperatureC':max(temps) if temps else None,'load1':os.getloadavg()[0],**checks}
 resources.append(item);print(json.dumps({'health':item,'completed':len(samples),'phase':phase()[0]}),flush=True)
 if pid!=base_pid or fields['ActiveState']!='active':raise RuntimeError('web service changed or stopped')
 if item['availableMB']<300:raise RuntimeError('available memory below 300 MB')
 if temps and max(temps)>=80:raise RuntimeError('temperature reached 80 C')
 if checks['arm_motion'] or checks['navigation_running']:raise RuntimeError('robot task became active')


def worker(index):
 global sequence,active,max_active
 while not stop.is_set():
  name,n=phase()
  if name=='finished':return
  if index>=n:stop.wait(.25);continue
  if name=='offline':stop.wait(1);continue
  with mutex:
   endpoint=PATHS[sequence%len(PATHS)];sequence+=1;active+=1;max_active=max(max_active,active)
  begin=time.monotonic();outcome='error';size=0;code=None
  try:
   timeout=.1 if name=='short_timeout' else 4
   with urllib.request.urlopen(URL+endpoint,timeout=timeout) as response:
    code=response.status
    if name=='disconnect':outcome='injected_disconnect'
    else:
     payload=response.read(2*1024*1024+1);size=len(payload)
     if size>2*1024*1024:raise ValueError('response exceeds test bound')
     if code!=200:outcome='http_error'
     elif endpoint.startswith('/api/') and endpoint!='/api/gimbal/frame':
      parsed=json.loads(payload);outcome='ok' if isinstance(parsed,dict) else 'bad_json'
     elif endpoint=='/api/gimbal/frame':outcome='ok' if payload.startswith(b'\xff\xd8') else 'bad_image'
     else:outcome='ok' if b'<html' in payload.lower() else 'bad_html'
  except (TimeoutError,):outcome='timeout'
  except urllib.error.HTTPError as exc:code=exc.code;outcome='http_error'
  except urllib.error.URLError as exc:outcome='timeout' if isinstance(exc.reason,TimeoutError) else 'connection_error'
  except Exception as exc:outcome=type(exc).__name__
  finally:
   with mutex:active-=1;samples.append({'phase':name,'path':endpoint,'outcome':outcome,'status':code,'bytes':size,'ms':round((time.monotonic()-begin)*1000,1)})
  stop.wait(.75)


def main():
 global started
 out=Path('/home/dog/live_web_soak_20261103/'+('recovery.json' if '--recovery-only' in sys.argv else 'result.json'));out.parent.mkdir(exist_ok=True);started=time.monotonic()
 try:health()
 except Exception as exc:print('Preflight failed:',str(exc),flush=True);return 2
 with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
  futures=[pool.submit(worker,i) for i in range(4)]
  while time.monotonic()-started<DURATION and not stop.wait(30):
   try:health()
   except Exception as exc:reason.append(str(exc));stop.set()
  stop.set()
  for future in futures:
   try:future.result(timeout=10)
   except Exception as exc:reason.append(type(exc).__name__)
 try:health()
 except Exception as exc:reason.append(str(exc))
 rows=[]
 for name,duration,n in PHASES:
  subset=[s for s in samples if s['phase']==name];ok=[s for s in subset if s['outcome']=='ok'];times=sorted(s['ms'] for s in ok)
  rows.append({'phase':name,'plannedSeconds':duration,'clients':n,'requests':len(subset),'ok':len(ok),'outcomes':{key:sum(s['outcome']==key for s in subset) for key in sorted({s['outcome'] for s in subset})},'p95ms':times[min(len(times)-1,int(len(times)*.95))] if times else None})
 result={'durationSeconds':round(time.monotonic()-started,1),'stopReasons':reason,'phases':rows,'maxConcurrent':max_active,'resources':resources,'samples':samples,'controlRequests':0,'scope':'Live backend loopback GET load with client-induced short timeouts/disconnects; not actual Wi-Fi impairment or browser rendering'}
 out.write_text(json.dumps(result,ensure_ascii=False,indent=2));print(json.dumps({'finished':True,'durationSeconds':result['durationSeconds'],'stopReasons':reason,'phases':rows}),flush=True)
 return 1 if reason else 0
if __name__=='__main__':raise SystemExit(main())
