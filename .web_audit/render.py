from pathlib import Path
from html.parser import HTMLParser
import re
from valve_detector import web_camera_valve as web
from valve_detector.photo_ui import PHOTO_HTML
from valve_detector.xyz_ui import XYZ_HTML
from valve_detector.chassis_ui import CHASSIS_HTML
from valve_detector.workflow_ui import WORKFLOW_HTML
pages={'studio':web.INDEX_HTML.replace('<!-- PHOTO_PANEL -->',PHOTO_HTML).replace('<!-- ARM_PANEL -->',web.ARM_HTML).replace('<!-- XYZ_PANEL -->',XYZ_HTML),'dog_ops':web.DOG_OPS_HTML,'chassis':CHASSIS_HTML,'workflow':WORKFLOW_HTML}
class IDs(HTMLParser):
 def __init__(self):super().__init__();self.ids=[]
 def handle_starttag(self,tag,attrs):
  a=dict(attrs)
  if a.get('id'):self.ids.append(a['id'])
out=Path('/tmp/web_audit_js');out.mkdir(exist_ok=True)
for name,html in pages.items():
 parser=IDs();parser.feed(html)
 duplicates={i for i in parser.ids if parser.ids.count(i)>1}
 assert not duplicates,(name,duplicates)
 for i,script in enumerate(re.findall(r'<script[^>]*>(.*?)</script>',html,re.S)):
  if script.strip().startswith('{'):continue
  (out/f'{name}_{i}.js').write_text(script)
 print(name,':',len(parser.ids),'unique IDs')
