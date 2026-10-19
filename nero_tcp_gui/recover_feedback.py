"""Recover SDK feedback with public enable API, no position commands."""
import json
import sys
import time

def remote():
    from pyAgxArm import create_agx_arm_config,AgxArmFactory
    arm=AgxArmFactory.create_arm(create_agx_arm_config(robot='nero',comm='can',channel='can0',firmeware_version='v120'))
    try:
        arm.connect()
        # v120 enable() first requests CAN feedback and CAN control mode.
        enabled=arm.enable()
        until=time.monotonic()+5
        while time.monotonic()<until:
            q=arm.get_joint_angles();status=arm.get_arm_status()
            if q is not None and q.hz>=10 and status is not None and status.hz>=10:
                print(json.dumps({'type':'recovery','ok':True,'enabled':bool(enabled),'feedback_hz':q.hz,'ctrl_mode':int(status.msg.ctrl_mode),'joints':list(q.msg)}),flush=True)
                return
            time.sleep(.05)
        print(json.dumps({'type':'recovery','ok':False,'enabled':bool(enabled),'error':'No SDK feedback after public enable request'}),flush=True)
    finally:arm.disconnect()

def local():
    import queue
    from pathlib import Path
    from app import SSHBridge
    events=queue.Queue();bridge=SSHBridge(events,source_path=Path(__file__))
    bridge.start('192.168.10.45','dog','/home/dog/agx_arm_ws')
    try:
        until=time.monotonic()+20
        while time.monotonic()<until:
            try:event=events.get(timeout=2)
            except queue.Empty:continue
            print(json.dumps(event),flush=True)
            if event.get('type')=='recovery':return 0 if event.get('ok') else 1
            if event.get('type')=='disconnected':return 1
        return 1
    finally:bridge.close()

if __name__=='__main__':
    if sys.platform=='win32':sys.exit(local())
    else:remote()
