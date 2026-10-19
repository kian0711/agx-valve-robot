import urllib.request,json,time,subprocess
base='http://127.0.0.1:8082'
for _ in range(25):
 try:
  a=json.load(urllib.request.urlopen(base+'/api/arm/status',timeout=2))
  if a['telemetry'].get('fresh') and a.get('enable_service'):break
 except Exception:pass
 time.sleep(.5)
for _ in range(40):
 a=json.load(urllib.request.urlopen(base+'/api/arm/status',timeout=2))
 if a['telemetry'].get('fresh') and a.get('enabled_result') is True:break
 time.sleep(.2)
else:raise RuntimeError('Enable/fresh feedback did not settle')
pid=subprocess.check_output(['systemctl','--user','show','agx-web.service','-p','MainPID','--value']).decode().strip()
for _ in range(30):
 a=json.load(urllib.request.urlopen(base+'/api/arm/status',timeout=2));assert a['telemetry'].get('fresh');time.sleep(.2)
assert subprocess.check_output(['systemctl','--user','show','agx-web.service','-p','MainPID','--value']).decode().strip()==pid
print('30 fresh status responses; Web PID stable',pid)
print(json.dumps({k:a.get(k) for k in ['jog_ready','jog_reason','execution_ready','enabled_result']},ensure_ascii=False))
