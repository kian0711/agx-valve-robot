#!/usr/bin/env python3
from pathlib import Path
import os,shutil,subprocess,tempfile
root=Path(__file__).resolve().parent;live=Path('/etc/nginx/sites-available/agx-studio')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
base=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=base:raise SystemExit('Proxy changed; abort for review.')
old=(root/'old.js').read_text();new=(root/'new.js').read_text(encoding='utf-8-sig');assert chr(36) not in old+new
quote=lambda s:'"'+s.replace('\\','\\\\').replace('"','\\"')+'"'
config=base.decode();anchor='    location / {\n';assert config.count(anchor)==1
config=config.replace(anchor,anchor+'        sub_filter '+quote(old)+' '+quote(new)+';\n',1)
backup=Path(tempfile.mkdtemp(prefix='agx-arm-preview-retry-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
try:
 live.write_text(config);subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live);subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True);raise
print('Single-download camera preview installed. Refresh studio. Backup:',backup)
print('No robot restart or movement commands.')
