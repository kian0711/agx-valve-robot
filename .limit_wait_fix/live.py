import time,json,subprocess,urllib.request
from pathlib import Path
def unit():return subprocess.check_output(['systemctl','--user','show','agx-arm-planning.service','-p','MainPID','-p','NRestarts']).decode().strip()
first=unit()
for _ in range(22):time.sleep(1)
last=unit();assert first==last,(first,last)
s=json.loads(Path('/tmp/agx_planning_seed_status.json').read_text());assert s['phase']=='blocked',s
print('PASS: planning PID/restart count unchanged across 22 seconds; reason:',s['message'])
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=5));print('execution_ready:',a['execution_ready']);print('reason:',a['jog_reason'])
