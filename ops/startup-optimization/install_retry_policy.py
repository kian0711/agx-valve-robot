#!/usr/bin/env python3
"""Install bounded camera/detector retries without restarting either service."""
from pathlib import Path
import shutil,subprocess,tempfile
root=Path.home()/'.config/systemd/user'
backup=Path(tempfile.mkdtemp(prefix='camera-retry-budget-',dir=Path.home()))
source=Path(__file__).parent/'50-restart-budget.conf'
for unit in ('agx-camera.service','agx-valve-detector.service'):
    target=root/(unit+'.d')/'50-restart-budget.conf'
    target.parent.mkdir(parents=True,exist_ok=True)
    if target.exists():shutil.copy2(target,backup/(unit+'.conf'))
    target.write_text(source.read_text(encoding='utf-8-sig'))
subprocess.run(['systemctl','--user','daemon-reload'],check=True)
print('Installed without restarting services. Backup:',backup)
