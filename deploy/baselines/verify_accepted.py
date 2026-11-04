#!/usr/bin/env python3
"""Read-only verification of the operator-accepted robot/web baseline. Never sends motion."""
import hashlib,json,pathlib,subprocess,sys
root=pathlib.Path(__file__).resolve().parents[2]
manifest=json.loads((pathlib.Path(__file__).with_name('accepted-stable-20261021.json')).read_text())
failures=[]
for name,digest in manifest['sha256'].items():
 p=pathlib.Path(name)
 try:
  if hashlib.sha256(p.read_bytes()).hexdigest()!=digest:failures.append('changed: '+name)
 except OSError:failures.append('missing/unreadable: '+name)
def check(args,expected):
 result=subprocess.run(args,capture_output=True,text=True)
 if result.returncode or result.stdout.strip()!=expected:failures.append('service check: '+' '.join(args))
for unit in ['agx-web.service','agx-arm-driver.service','agx-arm-planning.service','agx-arm-servo.service']:
 check(['systemctl','--user','is-active',unit],'active')
 check(['systemctl','--user','show',unit,'-p','Restart','--value'],'always')
check(['systemctl','--user','is-enabled','agx-studio.target'],'enabled')
check(['loginctl','show-user','dog','-p','Linger','--value'],'yes')
check(['systemctl','is-active','nginx'],'active')
check(['systemctl','is-enabled','nginx'],'enabled')
print(json.dumps({'baseline':manifest['baseline'],'checked_files':len(manifest['sha256']),'ok':not failures,'failures':failures},ensure_ascii=False,indent=2))
sys.exit(bool(failures))
