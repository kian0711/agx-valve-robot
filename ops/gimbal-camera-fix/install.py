#!/usr/bin/env python3
"""Correct the gimbal preview without restarting the robot web process."""
from pathlib import Path
import os,shutil,subprocess,tempfile,urllib.request,re
root=Path(__file__).resolve().parent
live=Path('/etc/nginx/sites-available/agx-studio')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
baseline=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=baseline:raise SystemExit('Nginx changed; abort for review.')
patched=(root/'chassis_direction-1.html').read_text(encoding='utf-8-sig')
new=patched[patched.index('let visionRequest='):patched.index("const camera=el('DogCamera')")]
with urllib.request.urlopen('http://127.0.0.1:8082/studio',timeout=8) as r:html=r.read().decode()
start=html.index('function startVisionCamera()')
if html[start-6:start]=='async ':start-=6
if 'let visionRequest=' in html[:start]:start=html.rindex('let visionRequest=',0,start)
end=html.index("const camera=el('DogCamera')",start)
old=html[start:end]
assert '/stream/color.mjpg' in old or '/frame/color.jpg' in old or '/api/gimbal/frame' in old
assert '/api/gimbal/frame' in new
quote=lambda s:'"'+s.replace('\\','\\\\').replace('"','\\"').replace('$','\\$')+'"'
config=baseline.decode('utf-8-sig')
anchor='    location / {\n'
assert config.count(anchor)==1
config=config.replace(anchor,anchor+'        sub_filter '+quote(old)+' '+quote(new)+';\n',1)
backup=Path(tempfile.mkdtemp(prefix='agx-gimbal-camera-',dir='/var/backups'))
shutil.copy2(live,backup/'nginx.conf')
# Apply matching source and installed resource for future normal restarts.
base=Path('/home/dog/agx_arm_accept_20261020')
paths=[base/'src/agx_arm_ros/src/agx_chassis_bridge/static/chassis_direction-1.html',base/'install/agx_chassis_bridge/share/agx_chassis_bridge/static/chassis_direction-1.html']
try:
    for i,path in enumerate(paths):
        previous=path.read_text()
        # Preserve all concurrent changes; alter only this image source and timeout.
        assert "fetch('/frame/color.jpg?live='" in previous or "fetch('/api/gimbal/frame?live='" in previous
        shutil.copy2(path,backup/('resource-'+str(i)+'.html'))
        updated=previous.replace("fetch('/frame/color.jpg?live='","fetch('/api/gimbal/frame?live='").replace('setTimeout(()=>request.abort(),2000)','setTimeout(()=>request.abort(),4500)')
        path.write_text(updated)
    live.write_text(config)
    subprocess.run(['/usr/sbin/nginx','-t'],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
    shutil.copy2(backup/'nginx.conf',live)
    for i,path in enumerate(paths):
        saved=backup/('resource-'+str(i)+'.html')
        if saved.exists():shutil.copy2(saved,path)
    subprocess.run(['/usr/sbin/nginx','-t'],check=True)
    subprocess.run(['systemctl','reload','nginx'],check=True)
    raise
print('Gimbal preview now uses /api/gimbal/frame. Refresh studio. Backup:',backup)
print('No robot restart, no motion, no saved pose changes.')
