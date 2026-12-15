"""Linux SDK observer for an isolated Bumi. No motion publishing interface."""
import json
import os
import sys
import time
import threading
from pathlib import Path


def capture(status):
    return dict(workmode=int(status.workmode),
                bms={k:int(getattr(status.bms_data,k)) for k in
                     ('battery_soc','battery_temp','battery_soh','battery_alarm')},
                motors=[dict(id=int(m.motor_id),error=int(m.error),temperature=float(m.temperature),
                             pos=float(m.pos),vel=float(m.vel),tau=float(m.tau)) for m in status.motor_data],
                imu={k:list(map(float,getattr(status.imu_data,k))) for k in ('ori','angular_vel','linear_acc')})


def signal_dbm():
    try:
        rows=Path('/proc/net/wireless').read_text().splitlines()[2:]
        if len(rows)==1:
            value=float(rows[0].split()[3])
            if -120 <= value < 0:
                return value
    except (OSError,ValueError,IndexError):
        pass
    return None


def serve(sdk, code, source, sink):
    ctrl=sdk.HighController.instance()
    if ctrl.init() is False:
        raise RuntimeError('SDK initialization failed')
    latest = {}
    lock=threading.Lock()

    def receive(status):
        sample=capture(status)
        with lock:
            latest.update(sample=sample, at=time.monotonic(), seq=latest.get('seq',0)+1)

    ctrl.subscribe_robot_hardware_status(receive)
    commands=sorted(sdk.ControlCmd.__members__)
    for line in source:
        request=json.loads(line)
        if request.get('op')!='sample' or request.get('code')!=code:
            return
        with lock:
            packet=dict(code=code, nonce=request['nonce'], commands=commands,
                        age=time.monotonic()-latest['at'] if latest else None,
                        seq=latest.get('seq',0), sample=latest.get('sample'))
        packet['signal_dbm']=signal_dbm()
        print(json.dumps(packet,allow_nan=False,separators=(',',':')),file=sink,flush=True)


if __name__=='__main__':
    config=json.loads(Path.home().joinpath('.hrs-observer.json').read_text(encoding='utf8'))
    os.environ['CYCLONEDDS_URI']=Path(config['dds_xml']).resolve(strict=True).as_uri()
    sys.path.insert(0,str(Path(config['sdk_build']).resolve(strict=True)))
    import highcontrol_py
    serve(highcontrol_py,config['code'],sys.stdin,sys.stdout)
