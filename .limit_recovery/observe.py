import json,time,urllib.request
base='http://127.0.0.1:8082'
def get():return json.load(urllib.request.urlopen(base+'/api/arm/status',timeout=4))
for _ in range(20):
 try:
  a=get()
  if a['telemetry']['fresh'] and a['enable_service']:break
 except Exception:pass
 time.sleep(.5)
assert not a['telemetry'].get('busy') and not a['telemetry'].get('holding')
request=urllib.request.Request(base+'/api/arm',data=json.dumps({'cmd':'enable','client':'limit-recovery-supervisor'}).encode(),headers={'Content-Type':'application/json'})
print('Enable result:',json.load(urllib.request.urlopen(request,timeout=5)),flush=True)
last=None
for _ in range(45):
 a=get();r=a.get('limit_recovery',{});key=(r.get('phase'),r.get('message'),a.get('saved_pose',{}).get('phase'))
 if key!=last:print(json.dumps({'recovery':r,'saved_pose':a.get('saved_pose',{}),'event':a.get('event')},ensure_ascii=False),flush=True);last=key
 if r.get('phase')=='failed' or (r.get('phase') in ('done','idle') and a.get('saved_pose',{}).get('pose_id')=='limit_retreat' and not a.get('saved_pose',{}).get('active')):break
 time.sleep(.5)
print('Final joints:',a['telemetry']['joints'],flush=True)
