#!/usr/bin/env python3
"""Install a UI-only battery alert into the existing authenticated Nginx entry."""
from pathlib import Path
import os,shutil,subprocess,tempfile,time
root=Path(__file__).resolve().parent
live=Path('/etc/nginx/sites-available/agx-studio')
asset=Path('/var/lib/agx-web-assets/battery-alert.js')
if os.geteuid()!=0:raise SystemExit('Please run with sudo.')
baseline=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=baseline:raise SystemExit('Nginx configuration changed; abort for review.')
text=baseline.decode('utf-8-sig')
anchor='    location / {\n'
if text.count(anchor)!=1:raise SystemExit('Unexpected proxy layout')
location='''    location = /agx-battery-alert.js {
        auth_request /_login_check;
        error_page 401 = @login_redirect;
        alias /var/lib/agx-web-assets/battery-alert.js;
        default_type application/javascript;
        add_header Cache-Control "no-store" always;
        add_header X-Content-Type-Options "nosniff" always;
    }
'''
injection='''        sub_filter '</head>' '<script defer src="/agx-battery-alert.js"></script></head>';
'''
text=text.replace(anchor,location+anchor+injection,1)
backup=Path(tempfile.mkdtemp(prefix='agx-battery-alert-',dir='/var/backups'))
shutil.copy2(live,backup/'nginx.conf')
had_asset=asset.exists()
if had_asset:shutil.copy2(asset,backup/'battery-alert.js')
try:
    asset.parent.mkdir(parents=True,exist_ok=True)
    asset.write_text((root/'battery-alert.js').read_text(encoding='utf-8-sig'));asset.chmod(0o644)
    live.write_text(text)
    subprocess.run(['/usr/sbin/nginx','-t'],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
    shutil.copy2(backup/'nginx.conf',live)
    if had_asset:shutil.copy2(backup/'battery-alert.js',asset)
    subprocess.run(['/usr/sbin/nginx','-t'],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
    raise
print('Battery alert installed for all authenticated HTML control pages. Refresh browser.')
print('Backup:',backup,'No robot services restarted; no movement commands sent.')
