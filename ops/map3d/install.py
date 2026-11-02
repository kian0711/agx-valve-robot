#!/usr/bin/env python3
from pathlib import Path
import os,shutil,subprocess,tempfile
root=Path(__file__).resolve().parent;live=Path('/etc/nginx/sites-available/agx-studio')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
base=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=base:raise SystemExit('Proxy changed; abort for review.')
text=base.decode('utf-8-sig');assert text.count('</script></head>')==1
text=text.replace('</script></head>','</script><script defer src="/map3d/embed.js"></script></head>',1)
text=text.replace('    location / {\n','''    location /map3d/ {
        auth_request /_login_check;
        error_page 401 = @login_redirect;
        proxy_pass http://127.0.0.1:8099;
        proxy_read_timeout 45s;
        proxy_buffering off;
    }
    location / {
''',1)
unit=Path('/etc/systemd/system/agx-map3d-viewer.service')
if unit.exists():raise SystemExit('Viewer service already exists; review update separately.')
backup=Path(tempfile.mkdtemp(prefix='agx-map3d-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
try:
 live.write_text(text);subprocess.run(['/usr/sbin/nginx','-t'],check=True)
 unit.write_text('[Unit]\nDescription=Read-only SDK 3D point cloud viewer\nAfter=network.target\n[Service]\nUser=dog\nWorkingDirectory='+str(root)+'\nExecStart=/usr/bin/python3 '+str(root/'server.py')+'\nRestart=on-failure\nRestartSec=5\n[Install]\nWantedBy=multi-user.target\n')
 subprocess.run(['systemctl','daemon-reload'],check=True);subprocess.run(['systemctl','enable','--now',unit.name],check=True)
 subprocess.run(['systemctl','is-active','--quiet',unit.name],check=True)
 subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live)
 if unit.exists():
  subprocess.run(['systemctl','disable','--now',unit.name]);shutil.move(unit,backup/'viewer.service');subprocess.run(['systemctl','daemon-reload'])
 subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True);raise
print('3D viewer installed. Refresh dog-ops and select a map. Backup:',backup)
print('No arm/chassis restart or motion commands.')
