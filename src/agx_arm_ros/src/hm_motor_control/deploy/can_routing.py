#!/usr/bin/env python3
"""Normalize USB CAN names before arm startup, preserving hardware identity."""
import subprocess
import time
from pathlib import Path


def discover():
    found={}
    for p in Path('/sys/class/net').iterdir():
        if (p/'type').read_text().strip()!='280':continue
        device=(p/'device').resolve();usb=device.parent
        vendor=(usb/'idVendor').read_text().strip();product=(usb/'idProduct').read_text().strip()
        target=None
        if (vendor,product)==('1d50','606f'):target='can0'
        elif (vendor,product)==('0c72','0011'):
            channel=int((p/'dev_id').read_text().strip(),0)
            if channel in (0,1):target='can'+str(channel+1)
        if target:
            if target in found:raise RuntimeError('Multiple matching adapters; no automatic selection permitted')
            found[target]=p.name
    return found


end=time.monotonic()+10
while True:
    found=discover()
    if 'can0' in found or time.monotonic()>end:break
    time.sleep(.2)
if 'can0' not in found:raise SystemExit('candleLight arm adapter absent; no routing changes made')
changing={target:old for target,old in found.items() if target!=old}
if not changing:
    print('CAN names already match hardware identity')
    raise SystemExit(0)
for target in changing:
    if (Path('/sys/class/net')/target).exists() and target not in changing.values():
        raise SystemExit('Target name occupied by unrelated hardware; no routing changes made')
for index in range(len(changing)):
    if (Path('/sys/class/net')/f'hm_tmp{index}').exists():raise SystemExit('Temporary name occupied')
# This service is ordered before the arm startup unit. Runtime use requires
# all control services stopped; it must never rename interfaces during motion.
temporary={}
for index,(target,old) in enumerate(changing.items()):
    subprocess.run(['ip','link','set',old,'down'],check=True)
    temp=f'hm_tmp{index}';subprocess.run(['ip','link','set',old,'name',temp],check=True)
    temporary[target]=temp
for target,temp in temporary.items():
    subprocess.run(['ip','link','set',temp,'name',target],check=True)
print('Hardware routing:',discover(),'; no motor commands sent')
