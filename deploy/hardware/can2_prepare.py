#!/usr/bin/env python3
"""Configure only the verified PCAN can2 channel; never bring an active bus down."""
import json
from pathlib import Path
import subprocess

assert int(Path('/sys/class/net/can2/dev_id').read_text().strip(),0)==1
device=(Path('/sys/class/net/can2')/'device').resolve()
if (device.parent/'idVendor').read_text().strip()!='0c72' or (device.parent/'idProduct').read_text().strip()!='0011':
    raise SystemExit('can2 is not the verified PCAN-USB Pro FD; no configuration changed')
p=subprocess.run(['ip','-j','-details','link','show','can2'],check=True,capture_output=True,text=True)
state=json.loads(p.stdout)[0]
if 'UP' in state['flags']:
    bitrate=state['linkinfo']['info_data'].get('bittiming',{}).get('bitrate')
    if bitrate!=1000000:raise SystemExit('can2 already active at another bitrate; no configuration changed')
    # Auto-recover the CAN interface after BUS-OFF. Motor control stays
    # software-disarmed after any communication loss and requires re-enable.
    subprocess.run(['ip','link','set','can2','type','can','restart-ms','100'],check=True)
else:
    subprocess.run(['ip','link','set','can2','type','can','bitrate','1000000','restart-ms','100'],check=True)
    subprocess.run(['ip','link','set','can2','up'],check=True)
print('PCAN can2 ready at 1 Mbps, restart-ms 100; no motor command sent')
