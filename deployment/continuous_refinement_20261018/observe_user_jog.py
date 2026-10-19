import json,time,urllib.request
from pathlib import Path
url='http://127.0.0.1:8082/api/arm/status'
def read():return json.load(urllib.request.urlopen(url,timeout=3))
a=read();previous=json.dumps(a.get('continuous_report',{}),sort_keys=True);rows=[];seen=False;start=time.monotonic()
for _ in range(90):
 a=read();report=a.get('continuous_report',{});current=json.dumps(report,sort_keys=True)
 if current!=previous and report:
  seen=True
  rows.append({'elapsed':round(time.monotonic()-start,3),'continuous':report,'driver':a.get('driver_report'),'position':a['telemetry'].get('p'),'event':a.get('event')})
  if report.get('stop_reason'):
   print(json.dumps(rows[-1],ensure_ascii=False),flush=True);break
  previous=current
 time.sleep(.3)
Path('/home/dog/agx_arm_ws/records/continuous_refinement_observation.json').write_text(json.dumps({'seen_new_operation':seen,'samples':rows},ensure_ascii=False,indent=2))
if not seen:print('No new jog observed during 27-second read-only observation',flush=True)
