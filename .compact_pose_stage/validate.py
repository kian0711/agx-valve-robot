import sys,re
from pathlib import Path
from html.parser import HTMLParser
sys.path.insert(0,'/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector')
p='/tmp/arm_ui_compact_candidate.py'
ns={'__name__':'valve_detector._compact_candidate','__package__':'valve_detector','__file__':p}
exec(compile(Path(p).read_text(),p,'exec'),ns)
s=ns['ARM_HTML']
class Check(HTMLParser):
 def __init__(self):super().__init__();self.ids={};self.open_cards=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if 'id' in a:self.ids[a['id']]=self.ids.get(a['id'],0)+1
  if tag=='details' and 'open' in a and a.get('id') in ['valveRecognitionPosition','valveRotationPosition','handleHorizontalPosition','handleVerticalPosition']:self.open_cards.append(a['id'])
c=Check();c.feed(s)
for ident in 'savedPosePanel goValveRecognition goValveRotation goHandleHorizontal goHandleVertical goInitial recognitionSpeedDeg initialSpeed valveRecognitionJointData valveRotationJointData handleHorizontalData handleVerticalData initialJointData'.split():assert c.ids.get(ident)==1,(ident,c.ids.get(ident))
assert not c.open_cards,c.open_cards
assert s.count("speed:'recognitionSpeedDeg'")==4
assert 'savedPoseSelected=\'recognition\'' in s
assert 'savedPoseSelected=poseId;' in s
Path('/tmp/arm_ui_compact_rendered.html').write_text(s)
for i,script in enumerate(re.findall(r'<script[^>]*>(.*?)</script>',s,re.S)):Path('/tmp/compact_script_'+str(i)+'.js').write_text(script)
print('PASS: controls unique; records preserved; detail cards folded; speed and status bindings valid')
print('Script blocks:',len(re.findall(r'<script[^>]*>(.*?)</script>',s,re.S)))
