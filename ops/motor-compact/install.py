#!/usr/bin/env python3
"""CSS-only compact motor page; preserve every control and warning."""
from pathlib import Path
import os,shutil,subprocess,tempfile
root=Path(__file__).resolve().parent;live=Path('/etc/nginx/sites-available/agx-studio')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
base=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=base:raise SystemExit('Live proxy changed; abort for review.')
css=(root/'motor-compact.css').read_text(encoding='utf-8-sig')
assert "'" not in css and '</style>' not in css
text=base.decode('utf-8-sig');needle='</script></head>';assert text.count(needle)==1
text=text.replace(needle,'</script><style id="agx-motor-compact">'+css+'</style></head>',1)
backup=Path(tempfile.mkdtemp(prefix='agx-motor-compact-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
try:
 live.write_text(text);subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live);subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True);raise
print('Motor page compact CSS installed. Refresh hm-motor. Backup:',backup)
print('No scripts, inputs, controls, safety gates or robot services changed.')
