import importlib,json,hashlib,sys
from pathlib import Path
base=Path(sys.argv[1]); result={}
initial=importlib.import_module('valve_detector.initial_pose')
saved_initial=initial.load_initial_target
initial.load_initial_target=lambda **kwargs: {'joint'+str(i):i/100 for i in range(1,8)}
for file in sorted(base.glob('*.py')):
 if file.stem.endswith('_ui') or file.stem in ('console_theme','web_camera_valve','chassis_direction'):
  m=importlib.reload(importlib.import_module('valve_detector.'+file.stem))
  for key,value in vars(m).items():
   if isinstance(value,str) and (key.endswith('_HTML') or key in ('APP_STYLE','AUTH_SCRIPT')):
    raw=value.encode();result[file.stem+'.'+key]={'sha256':hashlib.sha256(raw).hexdigest(),'size':len(raw)}
  if file.stem=='console_theme':
   for key in ('dog','studio','motor','network'):
    raw=m.app_header(key).encode();result['header.'+key]={'sha256':hashlib.sha256(raw).hexdigest(),'size':len(raw)}
   raw=m.style_motor_page(b'<html><head></head><body></body></html>');result['motor']={'sha256':hashlib.sha256(raw).hexdigest(),'size':len(raw)}
Path(sys.argv[2]).write_text(json.dumps(result,sort_keys=True,indent=2))
print('rendered',len(result),'snapshots')

initial.load_initial_target=saved_initial
