#!/usr/bin/env python3
from pathlib import Path
import os,shutil,subprocess,tempfile
root=Path(__file__).resolve().parent
live=Path('/etc/nginx/sites-available/agx-studio')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
baseline=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=baseline:raise SystemExit('Proxy changed; abort for review.')
old="const opsReturnClient='return-'+crypto.randomUUID();"
new=next(x for x in (root/'dog_ops_ui-1.html').read_text(encoding='utf-8-sig').splitlines() if x.startswith('const opsReturnClient='))
quote=lambda s:'"'+s.replace('\\','\\\\').replace('"','\\"').replace('$','\\$')+'"'
config=baseline.decode('utf-8-sig');anchor='    location / {\n';assert config.count(anchor)==1
config=config.replace(anchor,anchor+'        sub_filter '+quote(old)+' '+quote(new)+';\n',1)
base=Path('/home/dog/agx_arm_accept_20261020')
paths=[base/'src/agx_arm_ros/src/agx_studio_web/static/dog_ops_ui-1.html',base/'install/agx_studio_web/share/agx_studio_web/static/dog_ops_ui-1.html']
backup=Path(tempfile.mkdtemp(prefix='agx-dog-http-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
try:
 for i,path in enumerate(paths):
  text=path.read_text();assert old in text or new in text
  shutil.copy2(path,backup/('resource-'+str(i)+'.html'));path.write_text(text.replace(old,new))
 live.write_text(config)
 subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live)
 for i,path in enumerate(paths):
  saved=backup/('resource-'+str(i)+'.html')
  if saved.exists():shutil.copy2(saved,path)
 subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
 raise
print('HTTP page initialization fixed. Refresh dog-ops. Backup:',backup)
print('No robot service restart or motion commands.')
