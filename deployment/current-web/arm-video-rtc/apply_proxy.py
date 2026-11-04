from pathlib import Path
import subprocess,shutil
p=Path('/etc/nginx/sites-available/agx-studio');old=p.read_bytes()
assert old==Path('/home/dog/arm-video-rtc/nginx-before-rtc.conf').read_bytes()
shutil.copy2(p,'/home/dog/ui-backups/nginx-before-webrtc-20261104.conf')
try:
 p.write_bytes(Path('/home/dog/arm-video-rtc/nginx-rtc.conf').read_bytes())
 subprocess.run(['nginx','-t'],check=True)
 subprocess.run(['systemctl','reload','nginx'],check=True)
except Exception:
 p.write_bytes(old)
 raise
print('RTC_INTERFACE_DEPLOYED')
