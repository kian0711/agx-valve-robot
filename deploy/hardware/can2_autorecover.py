#!/usr/bin/env python3
"""Restore a DOWN verified PCAN B only; never send CAN or motor commands."""
import json
from pathlib import Path
import subprocess

def recover(root=Path('/sys/class/net/can2'), run=subprocess.run):
    if not root.exists():
        return 'absent'
    device=(root/'device').resolve()
    if (int((root/'dev_id').read_text().strip(),0)!=1 or
        (device.parent/'idVendor').read_text().strip()!='0c72' or
        (device.parent/'idProduct').read_text().strip()!='0011'):
        raise RuntimeError('can2 hardware identity mismatch; untouched')
    result=run(['ip','-j','-details','link','show','can2'],check=True,capture_output=True,text=True)
    state=json.loads(result.stdout)[0]
    if 'UP' in state['flags']:
        return 'already-up'
    run(['ip','link','set','can2','type','can','bitrate','1000000','restart-ms','100'],check=True)
    run(['ip','link','set','can2','up'],check=True)
    return 'restored'

if __name__=='__main__':
    result=recover()
    if result=='restored':
        print('Verified PCAN B restored at 1 Mbps; no motor command sent')
