"""Hold automatic homing during a stationary, same-boot driver reload.

This helper never commands motion. Callers must independently verify closed
controls and idle, fault-free feedback before begin and before finish.
"""
import json
import math
import os
from pathlib import Path
import secrets


class DriverMaintenanceHold:
    def __init__(self, config_dir, boot_id):
        self.directory=Path(config_dir)
        self.hold=self.directory/'can-maintenance.json'
        self.state=self.directory/'boot-home-state.json'
        self.boot_id=boot_id
        self.owner='driver-maintenance-'+secrets.token_hex(12)
        self.original=None
        self.before=None
        self.payload=None

    def begin(self, joints):
        if len(joints)!=7 or any(type(v) not in (float,int) or not math.isfinite(v) for v in joints.values()):
            raise ValueError('Maintenance requires seven finite measured joints')
        original=self.state.read_bytes()
        state=json.loads(original)
        if state.get('boot_id')!=self.boot_id or state.get('phase')!='ready':
            raise ValueError('Maintenance requires completed homing in this boot')
        payload=json.dumps(dict(boot_id=self.boot_id,owner=self.owner)).encode()
        # An incomplete file is also a hold in the existing boot monitor.
        fd=os.open(self.hold,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
        with os.fdopen(fd,'wb') as stream:
            stream.write(payload);stream.flush();os.fsync(stream.fileno())
        self.original,self.before,self.payload=original,dict(joints),payload

    def finish(self, joints, boot_id, *, fresh, error, idle):
        if self.payload is None or self.hold.read_bytes()!=self.payload:
            raise ValueError('Maintenance hold changed; leave it intact')
        if boot_id!=self.boot_id or fresh is not True or error!=0 or idle is not True:
            raise ValueError('Maintenance verification failed; leave automatic homing paused')
        if (set(joints)!=set(self.before) or any(type(v) not in (int,float) or not math.isfinite(v)
                or abs(v-self.before[n])>.001 for n,v in joints.items())):
            raise ValueError('Measured pose changed; explicit recovery is required')
        current=self.state.read_bytes();state=json.loads(current)
        if state.get('boot_id')!=self.boot_id:
            raise ValueError('Boot gate changed; leave maintenance paused')
        restored=False
        if state.get('phase')!='ready':
            if state.get('phase')!='waiting' or state.get('message')!='机械臂离线，等待重新上电后回位核验':
                raise ValueError('Boot gate is not the expected offline state; do not overwrite it')
            if self.state.read_bytes()!=current or self.hold.read_bytes()!=self.payload:
                raise ValueError('Concurrent gate edit; leave maintenance paused')
            temporary=self.state.with_name(self.state.name+'.'+self.owner)
            with temporary.open('wb') as stream:
                stream.write(self.original);stream.flush();os.fsync(stream.fileno())
            temporary.chmod(0o600)
            if self.state.read_bytes()!=current:
                temporary.unlink()
                raise ValueError('Concurrent gate edit; leave maintenance paused')
            temporary.replace(self.state);restored=True
        if self.hold.read_bytes()!=self.payload:
            raise ValueError('Maintenance owner changed; do not remove its hold')
        self.hold.unlink()
        self.payload=None
        return restored
