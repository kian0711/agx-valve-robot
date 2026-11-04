#!/usr/bin/env python3
from pathlib import Path
import os,shutil,subprocess,tempfile
root=Path(__file__).resolve().parent;live=Path('/etc/nginx/sites-available/agx-studio');asset=Path('/var/lib/agx-web-assets/arm-camera-float.js')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
base=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=base:raise SystemExit('Proxy changed; abort for review.')
text=base.decode('utf-8-sig');at=text.rfind('</head>');assert at>=0 and text[at+7:].lstrip().startswith("';")
text=text[:at]+'<script defer src="/agx-arm-camera-float.js"></script>'+text[at:]
anchor='    location / {\n';assert text.count(anchor)==1
text=text.replace(anchor,'''    location = /agx-arm-camera-float.js {
        auth_request /_login_check;
        error_page 401 = @login_redirect;
        alias /var/lib/agx-web-assets/arm-camera-float.js;
        default_type application/javascript;
        add_header Cache-Control "no-store" always;
    }
'''+anchor,1)
backup=Path(tempfile.mkdtemp(prefix='agx-camera-float-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
if asset.exists():shutil.copy2(asset,backup/'float.js')
try:
 asset.parent.mkdir(parents=True,exist_ok=True);asset.write_text((root/'float.js').read_text(encoding='utf-8-sig'));asset.chmod(0o644)
 live.write_text(text);subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live)
 if (backup/'float.js').exists():shutil.copy2(backup/'float.js',asset)
 subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True);raise
print('Floating arm camera installed. Refresh studio. Backup:',backup)
print('No robot restart, motion commands, or new camera stream.')
