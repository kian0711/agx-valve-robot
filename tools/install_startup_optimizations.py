#!/usr/bin/env python3
"""Install boot-only ordering changes under the canonical project write lease.

Run as dog; sudo authenticates within this process before installing units. This never restarts robot services or
sends a CAN/motion command. Changes take effect at the next service start.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import project_entry

ROOT=Path('/home/dog/agx_arm')


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--apply',action='store_true')
    parser.add_argument('--sudo-stdin',action='store_true',help='Read sudo authentication from stdin; never store it')
    args=parser.parse_args()
    project_entry.assert_lease()
    subprocess.run(['python3',str(ROOT/'tools/check_workspace.py')],cwd=ROOT,check=True)
    unit=ROOT/'deploy/systemd/system/hm-can1.service'
    subprocess.run(['systemd-analyze','verify',str(unit)],check=True)
    if not args.apply:
        print('Configuration checked; no services or files changed')
        return
    subprocess.run(['sudo','-S','-p','','-v'] if args.sudo_stdin else ['sudo','-v'],check=True)
    backup=ROOT/'runtime-private/boot-startup-speed/system-unit-before.service'
    if not backup.exists():
        backup.parent.mkdir(parents=True,exist_ok=True)
        shutil.copy2('/etc/systemd/system/hm-can1.service',backup)
    subprocess.run(['sudo','-n','install','-m','644',str(unit),'/etc/systemd/system/hm-can1.service'],check=True)
    for name in ('g11-osd.service','g11-network.service','g11-gripper-knob.service'):
        relative=Path(name+'.d')/'30-local-address.conf'
        source=ROOT/'deploy/systemd/user'/relative
        target=Path.home()/'.config/systemd/user'/relative
        target.parent.mkdir(parents=True,exist_ok=True)
        if target.exists() and target.read_bytes()!=source.read_bytes():
            saved=backup.parent/(name+'.dropin-before')
            if not saved.exists():shutil.copy2(target,saved)
        shutil.copy2(source,target)
    subprocess.run(['sudo','-n','systemctl','daemon-reload'],check=True)
    subprocess.run(['systemctl','--user','daemon-reload'],check=True)
    print('Boot optimization installed; running robot services were not restarted')


if __name__=='__main__':
    main()
