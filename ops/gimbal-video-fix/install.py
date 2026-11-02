#!/usr/bin/env python3
from pathlib import Path
import os,shutil,subprocess,tempfile,urllib.request
root=Path(__file__).resolve().parent
live=Path('/etc/nginx/sites-available/agx-studio')
asset=Path('/var/lib/agx-web-assets/gimbal-feedback.js')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
baseline=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=baseline:raise SystemExit('Live proxy changed; abort for review.')
with urllib.request.urlopen('http://127.0.0.1:8082/studio',timeout=8) as r:page=r.read().decode()
needle='cameraTimer=setTimeout(refreshDogCamera,500)'
if needle not in page or 'id="gimbalControls"' not in page:raise SystemExit('Live UI changed; abort for review.')
text=baseline.decode('utf-8-sig')
head='<script defer src="/agx-battery-alert.js"></script></head>'
if text.count(head)!=1:raise SystemExit('Unexpected shared script injection; abort.')
text=text.replace(head,'<script defer src="/agx-battery-alert.js"></script><script defer src="/agx-gimbal-feedback.js"></script></head>')
anchor='    location / {\n'
location='''    location = /agx-gimbal-feedback.js {
        auth_request /_login_check;
        error_page 401 = @login_redirect;
        alias /var/lib/agx-web-assets/gimbal-feedback.js;
        default_type application/javascript;
        add_header Cache-Control "no-store" always;
        add_header X-Content-Type-Options "nosniff" always;
    }
'''
text=text.replace(anchor,location+anchor+"        sub_filter 'cameraTimer=setTimeout(refreshDogCamera,500)' 'cameraTimer=setTimeout(refreshDogCamera,100)';\n",1)
backup=Path(tempfile.mkdtemp(prefix='agx-gimbal-video-',dir='/var/backups'))
shutil.copy2(live,backup/'nginx.conf')
if asset.exists():shutil.copy2(asset,backup/'gimbal-feedback.js')
try:
    asset.parent.mkdir(parents=True,exist_ok=True);asset.write_text((root/'gimbal-feedback.js').read_text(encoding='utf-8-sig'));asset.chmod(0o644)
    live.write_text(text)
    subprocess.run(['/usr/sbin/nginx','-t'],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
    shutil.copy2(backup/'nginx.conf',live)
    if (backup/'gimbal-feedback.js').exists():shutil.copy2(backup/'gimbal-feedback.js',asset)
    subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
    raise
print('Installed. Refresh studio. Backup:',backup)
print('No robot restart or motion commands. Actual gimbal response still requires observation.')
