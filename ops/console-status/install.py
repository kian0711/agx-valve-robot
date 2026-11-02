#!/usr/bin/env python3
"""Install presentation-only status; no change to control routes or scripts."""
from pathlib import Path
import os,shutil,subprocess,tempfile
root=Path(__file__).resolve().parent;live=Path('/etc/nginx/sites-available/agx-studio');asset=Path('/var/lib/agx-web-assets/console-status.js')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
base=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=base:raise SystemExit('Live configuration changed; abort without overwriting.')
text=base.decode('utf-8-sig');needle='</script></head>';anchor='    location / {\n'
assert text.count(needle)==1 and text.count(anchor)==1
text=text.replace(needle,'</script><script defer src="/agx-console-status.js"></script></head>',1)
text=text.replace(anchor,'''    location = /agx-console-status.js {
        auth_request /_login_check;
        error_page 401 = @login_redirect;
        alias /var/lib/agx-web-assets/console-status.js;
        default_type application/javascript;
        add_header Cache-Control "no-store" always;
        add_header X-Content-Type-Options "nosniff" always;
    }
'''+anchor,1)
backup=Path(tempfile.mkdtemp(prefix='agx-console-status-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
if asset.exists():shutil.copy2(asset,backup/'console-status.js')
try:
 asset.parent.mkdir(parents=True,exist_ok=True);asset.write_text((root/'status.js').read_text(encoding='utf-8-sig'));asset.chmod(0o644)
 live.write_text(text);subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live)
 if (backup/'console-status.js').exists():shutil.copy2(backup/'console-status.js',asset)
 subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True);raise
print('Presentation-only status installed. Refresh page. Backup:',backup)
print('Existing controls, safety interlocks and robot services unchanged.')
