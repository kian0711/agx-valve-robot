#!/usr/bin/env python3
"""Test the installer's exact generated config in an isolated loopback nginx."""
import ast,subprocess,tempfile,urllib.request
from pathlib import Path
root=Path(__file__).resolve().parent
tree=ast.parse((root/'install.py').read_text(encoding='utf-8-sig'))
selected=[]
for node in tree.body:
 if isinstance(node,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='paths' for t in node.targets):break
 if isinstance(node,(ast.Import,ast.ImportFrom,ast.Assign,ast.Assert)):selected.append(node)
env={'__file__':str(root/'install.py')};exec(compile(ast.Module(body=selected,type_ignores=[]),'generate','exec'),env)
with tempfile.TemporaryDirectory(prefix='agx-resilience-nginx-') as tmp:
 p=Path(tmp);candidate=p/'candidate.conf';config=env['config'].replace('listen 80 default_server;','listen 127.0.0.1:18094 default_server;').replace('auth_request /_login_check;','auth_request off;')
 candidate.write_text(config)
 wrapper=p/'nginx.conf';wrapper.write_text('pid '+str(p/'nginx.pid')+'; error_log stderr; events {} http { access_log off; include '+str(candidate)+'; }')
 args=['/usr/sbin/nginx','-p',tmp+'/', '-c',str(wrapper)]
 subprocess.run(args+['-t'],check=True);subprocess.run(args,check=True)
 try:
  request=urllib.request.Request('http://127.0.0.1:18094/dog-ops',headers={'Host':'127.0.0.1'})
  with urllib.request.urlopen(request,timeout=8) as response:page=response.read().decode()
  canonical=page.replace(chr(36)+"('chassisState')","document.getElementById('chassisState')").replace(chr(36)+"('localizationAlarm')","document.getElementById('localizationAlarm')")
  assert env['new_api'].strip() in canonical,'API replacement not served'
  assert env['new_poll'] in page,'Poll replacement not served'
  assert 'document.getElementById' in page
  (root/'validated-page.html').write_text(page)
  print('PASS: exact installer config syntax and real served GET/poll replacements')
 finally:subprocess.run(args+['-s','quit'],check=True)
