from pathlib import Path
import shutil,subprocess,tempfile
stage=Path('/home/dog/wifi-stage-20261103');live=Path('/etc/nginx/sites-available/agx-studio')
baseline=(stage/'touch-nginx.before.conf').read_bytes()
if live.read_bytes()!=baseline:raise SystemExit('Nginx changed; review before deploy')
text=baseline.decode('utf-8-sig');old='<script src="/arm-recovery-help.js"></script></body>';assert text.count(old)==1
text=text.replace(old,'<script src="/arm-recovery-help.js"></script><script src="/tablet-touch-controls.js"></script></body>')
anchor='    location / {\n';assert text.count(anchor)==1
text=text.replace(anchor,'''    location = /tablet-touch-controls.js {
        auth_request /_login_check;
        error_page 401 = @login_redirect;
        default_type application/javascript;
        alias /var/www/agx-ui/tablet-touch-controls.js;
    }
'''+anchor,1)
backup=Path(tempfile.mkdtemp(prefix='tablet-touch-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
asset=Path('/var/www/agx-ui/tablet-touch-controls.js');shutil.copy2(stage/'tablet-touch-controls.js',asset);asset.chmod(0o644)
try:
 live.write_text(text);subprocess.run(['nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live);raise
print('Touch controls deployed; no robot service restart. Backup:',backup)
