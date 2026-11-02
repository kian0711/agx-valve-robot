#!/usr/bin/env python3
from pathlib import Path
import os,shutil,subprocess,tempfile,urllib.request
root=Path(__file__).resolve().parent
live=Path('/etc/nginx/sites-available/agx-studio')
if os.geteuid()!=0:raise SystemExit('Run with sudo.')
baseline=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=baseline:raise SystemExit('Proxy changed; abort for review.')
pairs=[('机械狗实时画面','底盘云台实时画面'),('正在读取机器狗相机…','正在读取底盘云台画面…'),('机械狗相机实时画面','底盘云台相机实时画面'),("fetch('/api/chassis/camera.jpg'","fetch('/api/gimbal/frame'"),('setTimeout(()=>cameraRequest.abort(),3000)','setTimeout(()=>cameraRequest.abort(),4500)')]
quote=lambda s:'"'+s.replace('\\','\\\\').replace('"','\\"').replace('$','\\$')+'"'
config=baseline.decode('utf-8-sig');anchor='    location / {\n'
assert config.count(anchor)==1
config=config.replace(anchor,anchor+''.join('        sub_filter '+quote(a)+' '+quote(b)+';\n' for a,b in pairs),1)
base=Path('/home/dog/agx_arm_accept_20261020')
paths=[base/'src/agx_arm_ros/src/agx_chassis_bridge/static/chassis_direction-1.html',base/'install/agx_chassis_bridge/share/agx_chassis_bridge/static/chassis_direction-1.html']
backup=Path(tempfile.mkdtemp(prefix='agx-chassis-gimbal-panel-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf')
try:
 for i,path in enumerate(paths):
  text=path.read_text();assert 'chassisDirectionDogCamera' in text
  shutil.copy2(path,backup/('resource-'+str(i)+'.html'))
  for a,b in pairs:text=text.replace(a,b)
  path.write_text(text)
 live.write_text(config)
 subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live)
 for i,path in enumerate(paths):
  saved=backup/('resource-'+str(i)+'.html')
  if saved.exists():shutil.copy2(saved,path)
 subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True)
 raise
print('Chassis gimbal panel updated. Refresh studio. Backup:',backup)
print('No robot restart, motion or saved-pose changes.')
