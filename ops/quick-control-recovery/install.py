from pathlib import Path
import os,shutil,subprocess,tempfile
root=Path('/home/dog/wifi-stage-20261103')
live=Path('/etc/nginx/sites-available/agx-studio')
baseline=(root/'quick-nginx.before.conf').read_bytes()
if live.read_bytes()!=baseline:raise SystemExit('Nginx changed; review before installing')
asset=Path('/var/www/agx-ui/quick-control-recovery.js');asset.parent.mkdir(parents=True,exist_ok=True)
shutil.copy2(root/'quick-control-recovery.js',asset);asset.chmod(0o644)
text=baseline.decode();anchor='    location / {\n'
assert text.count(anchor)==1
location='''    location = /quick-control-recovery.js {
        auth_request /_login_check;
        error_page 401 = @login_redirect;
        default_type application/javascript;
        alias /var/www/agx-ui/quick-control-recovery.js;
    }
'''
# Serve JS separately: nginx limits the length of a single quoted parameter.
text=text.replace(anchor,location+anchor+'''        sub_filter '</body>' '<script src="/quick-control-recovery.js"></script></body>';
''',1)
b=Path(tempfile.mkdtemp(prefix='quick-control-',dir='/var/backups'));shutil.copy2(live,b/'nginx.conf')
paths=[Path('/home/dog/agx_arm_accept_20261020')/p for p in ['src/agx_arm_ros/src/agx_studio_web/static/arm_ui-1.html','install/agx_studio_web/share/agx_studio_web/static/arm_ui-1.html']]
try:
 for i,p in enumerate(paths):shutil.copy2(p,b/(str(i)+'.html'));shutil.copy2(root/'arm_ui-1.html',p)
 live.write_text(text);subprocess.run(['nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(b/'nginx.conf',live)
 for i,p in enumerate(paths):
  if (b/(str(i)+'.html')).exists():shutil.copy2(b/(str(i)+'.html'),p)
 raise
print('Installed quick recovery UI without robot service restart. Backup:',b)
