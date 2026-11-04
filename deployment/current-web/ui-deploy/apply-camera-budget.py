from pathlib import Path
import shutil,subprocess,time
p=Path('/etc/nginx/sites-available/agx-studio');old=p.read_bytes();new=Path('/home/dog/ui-deploy/nginx-camera-budget.conf').read_bytes()
assert old==Path('/home/dog/ui-deploy/nginx-before-camera-budget.conf').read_bytes()
shutil.copy2(p,'/home/dog/ui-backups/nginx-before-camera-budget-20261104.conf')
try:
 p.write_bytes(new)
 subprocess.run(['nginx','-t'],check=True)
 subprocess.run(['systemctl','reload','nginx'],check=True)
except Exception:
 p.write_bytes(old)
 raise
print('CAMERA_BUDGET_DEPLOYED; web backend not restarted')
