from pathlib import Path
import re,json,hashlib
base=Path('/tmp/agx_web_audit');live=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector')
p=base/'valve_detector/arm_ui.py';s=p.read_text();current=(live/'arm_ui.py').read_text()
old=re.search(r'<p class="hint">按住后沿 base_link.*?</p>',s).group()
new=re.search(r'<p class="hint">按住发送 Servo.*?</p>',current).group()
s=s.replace(old,new);p.write_text(s)
h=json.loads((base/'baseline.json').read_text(encoding='utf-8-sig'));h['arm_ui.py']=hashlib.sha256((live/'arm_ui.py').read_bytes()).hexdigest();(base/'baseline.json').write_text(json.dumps(h))
print('Merged current Servo instructions; kept compact controls, full labels, prepare improvements and audit fixes')
