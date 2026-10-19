import urllib.request,json,time
for attempt in range(12):
 try:
  s=urllib.request.urlopen('http://127.0.0.1:8082/studio',timeout=2).read().decode()
  a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=2))
  if a.get('telemetry',{}).get('fresh'):break
 except Exception:pass
 time.sleep(1)
assert "当前已是正常控制模式，保留现有对齐状态" in s
assert "if(s.execution_ready){note('准备完成 · 当前已就绪');return;}" in s
print('Live UI verified')
print(json.dumps({k:a.get(k) for k in ['execution_ready','control_mode','control_mode_fresh','reseed_required','jog_reason']},ensure_ascii=False))
print('Feedback fresh:',a.get('telemetry',{}).get('fresh'))
