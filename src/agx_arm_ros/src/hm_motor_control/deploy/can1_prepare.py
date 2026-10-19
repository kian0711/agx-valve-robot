#!/usr/bin/env python3
"""Configure only the verified PCAN can1 channel; never bring an active bus down."""
import json
from pathlib import Path
import subprocess

device=(Path('/sys/class/net/can1')/'device').resolve()
if (device.parent/'idVendor').read_text().strip()!='0c72' or (device.parent/'idProduct').read_text().strip()!='0011':
    raise SystemExit('can1 is not the verified PCAN-USB Pro FD; no configuration changed')
p=subprocess.run(['ip','-j','-details','link','show','can1'],check=True,capture_output=True,text=True)
state=json.loads(p.stdout)[0]
if 'UP' in state['flags']:
    bitrate=state['linkinfo']['info_data'].get('bittiming',{}).get('bitrate')
    if bitrate!=1000000:raise SystemExit('can1 already active at another bitrate; no configuration changed')
else:
    subprocess.run(['ip','link','set','can1','type','can','bitrate','1000000'],check=True)
    subprocess.run(['ip','link','set','can1','up'],check=True)
print('PCAN can1 ready at 1 Mbps; no motor command sent')
