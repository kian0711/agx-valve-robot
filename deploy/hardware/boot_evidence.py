#!/usr/bin/env python3
"""Bounded, read-only boot/USB evidence. Never issue robot or reset commands."""
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
import time

ROOT=Path('/home/dog/agx_arm')
def text(path):
    try:return Path(path).read_text().strip()
    except OSError:return None

def sample():
    usb={}
    for d in Path('/sys/bus/usb/devices').iterdir():
        vendor=text(d/'idVendor');product=text(d/'idProduct')
        if vendor and product:usb[d.name]=vendor+':'+product
    temps={d.parent.name: text(d) for d in Path('/sys/class/thermal').glob('thermal_zone*/temp')}
    can={n:text('/sys/class/net/can0/statistics/'+n) for n in
         ('rx_packets','rx_errors','rx_dropped','tx_packets','tx_errors')}
    oc={d.name:text(d) for d in Path('/sys/devices/platform/soctherm-oc-event').glob('hwmon/*/oc*_event_cnt')}
    memory={}
    for line in (text('/proc/meminfo') or '').splitlines():
        k,_,v=line.partition(':')
        if k in ('MemAvailable','SwapFree'):memory[k]=v.strip()
    return dict(time=time.time(),monotonic=time.monotonic(),
                boot_id=text('/proc/sys/kernel/random/boot_id'),
                uptime=text('/proc/uptime'),load=text('/proc/loadavg'),
                temperature_mC=temps,memory=memory,overcurrent=oc,usb=usb,can=can)

def main():
    directory=ROOT/'runtime-private/boot-evidence'
    directory.mkdir(parents=True,exist_ok=True)
    handler=RotatingFileHandler(directory/'samples.jsonl',maxBytes=2*1024*1024,backupCount=3)
    handler.setFormatter(logging.Formatter('%(message)s'))
    logger=logging.getLogger('boot-evidence');logger.setLevel(logging.INFO);logger.addHandler(handler)
    logger.info(json.dumps(sample(),ensure_ascii=False))
    handler.flush();os.fsync(handler.stream.fileno());handler.close()
if __name__=='__main__':main()
