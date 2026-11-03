#!/usr/bin/env python3
from pathlib import Path
import os,pwd,shutil,subprocess,tempfile,sys
root=Path(__file__).resolve().parent;live=Path('/etc/nginx/sites-available/agx-studio');workspace=Path('/home/dog/agx_arm_accept_20261020')
check_only='--check' in sys.argv
if os.geteuid()!=0 and not check_only:raise SystemExit('Run with sudo.')
base=(root/'nginx.before.conf').read_bytes()
if live.read_bytes()!=base:raise SystemExit('Proxy changed; abort without overwriting.')
original=(root/'dog_ops_ui.before.html').read_text(encoding='utf-8-sig')
a=original.index('async function api(path, data)');b=original.index('function message(',a);old_api=original[a:b];new_api=(root/'api.js').read_text(encoding='utf-8-sig')+'\n'
old_poll='setInterval(()=>run(async()=>{await pollJob();await refreshRecovery();}),2500);';new_poll=(root/'poll.js').read_text(encoding='utf-8-sig').strip()
assert old_poll in original
pairs=[(old_api,new_api),(old_poll,new_poll)]
quote=lambda s:'"'+s.replace('\\','\\\\').replace('"','\\"').replace('$','\\$')+'"'
assert all(chr(36) not in text for pair in pairs for text in pair), 'JS dollar signs are not safe inside nginx replacement values'
config=base.decode('utf-8-sig');anchor='    location / {\n';assert config.count(anchor)==1
config=config.replace(anchor,anchor+''.join('        sub_filter '+quote(a)+' '+quote(b)+';\n' for a,b in pairs),1)
paths=[workspace/'src/agx_arm_ros/src/agx_studio_web/static/dog_ops_ui-1.html',workspace/'install/agx_studio_web/share/agx_studio_web/static/dog_ops_ui-1.html']
unit=Path('/home/dog/.config/systemd/user/agx-web.service.d/50-lifecycle-log.conf');rotation=Path('/etc/logrotate.d/agx-web-service')
if unit.exists() or rotation.exists():raise SystemExit('Existing logging config requires review; abort.')
def update_page(text):
 if old_api in text:
  text=text.replace(old_api,new_api,1)
 else:
  start=text.find('// Same API and POST semantics; only readonly GETs are bounded and coalesced.')
  end=text.find('function message(',start)
  if start<0 or end<0:raise ValueError('Unknown API variant; review before updating')
  block=text[start:end]
  canonical=block.replace(chr(36)+"('chassisState')","document.getElementById('chassisState')").replace(chr(36)+"('localizationAlarm')","document.getElementById('localizationAlarm')")
  if canonical.strip()!=new_api.strip():raise ValueError('Existing API has other changes; preserve for review')
  text=text[:start]+new_api+text[end:]
 if old_poll in text:text=text.replace(old_poll,new_poll,1)
 elif new_poll not in text:raise ValueError('Unknown polling variant; review before updating')
 return text
updated={path:update_page(path.read_text()) for path in paths}
if check_only:
 print('CHECK PASS: source/install API and polling variants accepted; no files changed.')
 raise SystemExit(0)
backup=Path(tempfile.mkdtemp(prefix='agx-web-resilience-',dir='/var/backups'));shutil.copy2(live,backup/'nginx.conf');user=pwd.getpwnam('dog')
def reload_user():
 subprocess.run(['runuser','-u','dog','--','env','XDG_RUNTIME_DIR=/run/user/'+str(user.pw_uid),'DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/'+str(user.pw_uid)+'/bus','systemctl','--user','daemon-reload'],check=True)
try:
 for i,path in enumerate(paths):
  shutil.copy2(path,backup/('resource-'+str(i)+'.html'));path.write_text(updated[path])
 log=Path('/home/dog/logs/agx-web-service.log');log.parent.mkdir(parents=True,exist_ok=True);log.touch(exist_ok=True);os.chown(log,user.pw_uid,user.pw_gid);log.chmod(0o600)
 unit.parent.mkdir(parents=True,exist_ok=True);unit.write_text((root/'50-lifecycle-log.conf').read_text(encoding='utf-8-sig'));os.chown(unit,user.pw_uid,user.pw_gid)
 rotation.write_text((root/'logrotate.conf').read_text(encoding='utf-8-sig'))
 live.write_text(config);subprocess.run(['/usr/sbin/nginx','-t'],check=True);reload_user();subprocess.run(['systemctl','reload','nginx'],check=True)
except BaseException:
 shutil.copy2(backup/'nginx.conf',live)
 for i,path in enumerate(paths):
  p=backup/('resource-'+str(i)+'.html')
  if p.exists():shutil.copy2(p,path)
 for p in (unit,rotation):
  if p.exists():shutil.move(p,backup/p.name)
 reload_user();subprocess.run(['/usr/sbin/nginx','-t'],check=True);subprocess.run(['systemctl','reload','nginx'],check=True);raise
print('Readonly request resilience installed. Refresh dog-ops. Backup:',backup)
print('Lifecycle logging activates on next normal web start. No robot service started/restarted.')
