from pathlib import Path
import shutil,subprocess,tempfile
stage=Path('/home/dog/wifi-stage-20261103')
live=Path('/etc/nginx/sites-available/agx-studio')
baseline=(stage/'help-nginx.before.conf').read_bytes()
if live.read_bytes()!=baseline:raise SystemExit('Nginx changed; do not overwrite')
text=baseline.decode('utf-8-sig')
old='<script src="/quick-control-recovery.js"></script></body>'
assert text.count(old)==1
text=text.replace(old,'<script src="/quick-control-recovery.js"></script><script src="/arm-recovery-help.js"></script></body>')
anchor='    location / {\n';assert text.count(anchor)==1
text=text.replace(anchor,'''    location = /arm-recovery-help.js {
        auth_request /_login_check;
        error_page 401 = @login_redirect;
        default_type application/javascript;
        alias /var/www/agx-ui/arm-recovery-help.js;
    }
'''+anchor,1)
backup=Path(tempfile.mkdtemp(prefix='arm-recovery-help-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
asset=Path('/var/www/agx-ui/arm-recovery-help.js');shutil.copy2(stage/'arm-recovery-help.js',asset);asset.chmod(0o644)
try:
 live.write_text(text);subprocess.run(['nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live);raise
print('Recovery guide installed without robot service restart. Backup:',backup)
