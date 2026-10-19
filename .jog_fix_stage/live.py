import urllib.request,json,time,subprocess
url='http://127.0.0.1:8082/api/arm/status'
for i in range(15):
 try:
  a=json.load(urllib.request.urlopen(url,timeout=2))
  if a.get('telemetry',{}).get('fresh'):break
 except Exception:pass
 time.sleep(1)
pid=subprocess.check_output(['systemctl','--user','show','agx-web.service','-p','MainPID','--value']).decode().strip()
for i in range(30):
 a=json.load(urllib.request.urlopen(url,timeout=2))
 assert a.get('telemetry',{}).get('fresh'),'stale feedback'
 time.sleep(.25)
assert subprocess.check_output(['systemctl','--user','show','agx-web.service','-p','MainPID','--value']).decode().strip()==pid
print('PASS: 30 consecutive status requests; fresh feedback; unchanged Web PID '+pid)
print(json.dumps({k:a.get(k) for k in ['jog_ready','jog_reason','control_mode','reseed_required']},ensure_ascii=False))
