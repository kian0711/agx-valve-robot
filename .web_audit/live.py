import asyncio,json,time,urllib.request,subprocess
from pathlib import Path
import websockets
base='http://127.0.0.1:8082';results=[]
for i in range(20):
 try:
  urllib.request.urlopen(base+'/api/arm/status',timeout=2).close();break
 except Exception:time.sleep(.5)
pid=subprocess.check_output(['systemctl','--user','show','agx-web.service','-p','MainPID','--value']).decode().strip()
for route in ['/studio','/dog-ops','/api/status','/api/arm/status','/api/arm/model','/api/photos','/frame/color.jpg','/frame/valve.jpg','/api/valve/xyz_3s','/api/valve/workflow','/api/chassis/direction','/api/dog-ops/queue','/api/dog-ops/jobs','/api/ui-error']:
 start=time.monotonic()
 try:
  with urllib.request.urlopen(base+route,timeout=8) as r:
   data=r.read();record={'path':route,'http':r.status,'seconds':round(time.monotonic()-start,3),'bytes':len(data)}
   if 'application/json' in r.headers.get('Content-Type',''):
    d=json.loads(data);record['ok']=d.get('ok','not-applicable')
   if route=='/studio':
    s=data.decode();assert 'armStatusAt=0' in s and 'id="savedPosePanel"' in s and '按住发送 Servo' in s
   results.append(record)
 except Exception as exc:results.append({'path':route,'error':str(exc)})
async def check_ws():
 async with websockets.connect('ws://127.0.0.1:8083/control',open_timeout=3) as ws:
  greeting=json.loads(await asyncio.wait_for(ws.recv(),3));assert greeting['type']=='control_ready'
 return {'websocket':'control_ready; no control command sent'}
results.append(asyncio.run(check_ws()))
for i in range(30):
 a=json.load(urllib.request.urlopen(base+'/api/arm/status',timeout=3));assert a['telemetry']['fresh'];time.sleep(.2)
assert subprocess.check_output(['systemctl','--user','show','agx-web.service','-p','MainPID','--value']).decode().strip()==pid
results.append({'status_samples':30,'fresh':True,'pid_unchanged':pid,'jog_ready':a.get('jog_ready'),'jog_reason':a.get('jog_reason')})
Path('/tmp/agx_web_audit/live_results.json').write_text(json.dumps(results,ensure_ascii=False,indent=2))
print(json.dumps(results,ensure_ascii=False,indent=2))
