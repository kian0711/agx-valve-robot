exec(open('/tmp/agx_recovery_patch/verify.py').read())
stamp=time.strftime('%Y%m%d_%H%M%S')
for name in ('arm_ui.py','web_camera_valve.py'):
 for directory in (src,dst):shutil.copy2(directory/name,directory/(name+'.before_recovery_'+stamp))
 shutil.copy2(base/name,src/name)
 if (src/name).resolve()!=(dst/name).resolve():shutil.copy2(src/name,dst/name)
subprocess.run(['systemctl','--user','restart','agx-web.service'],check=True)
print('Deployed; web restarted; planning and driver not restarted')
