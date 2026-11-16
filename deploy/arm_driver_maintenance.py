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
        self.stale_payload=None
        self.stale_mode=None
        self.stale_backup=None

    def begin(self, joints, *, preserve_stale=False):
        if len(joints)!=7 or any(type(v) not in (float,int) or not math.isfinite(v) for v in joints.values()):
            raise ValueError('Maintenance requires seven finite measured joints')
        original=self.state.read_bytes()
        state=json.loads(original)
        if state.get('boot_id')!=self.boot_id or state.get('phase')!='ready':
            raise ValueError('Maintenance requires completed homing in this boot')
        payload=json.dumps(dict(boot_id=self.boot_id,owner=self.owner)).encode()
        # An incomplete file is also a hold in the existing boot monitor.
        if self.hold.exists() and preserve_stale:
            stale=self.hold.read_bytes();metadata=json.loads(stale)
            if not isinstance(metadata.get('boot_id'),str) or not metadata['boot_id'] or metadata['boot_id']==self.boot_id:
                raise FileExistsError('Existing maintenance is not a verified older-boot marker')
            mode=self.hold.stat().st_mode & 0o777
            backup=self.hold.with_name(self.hold.name+'.'+self.owner+'.saved')
            with backup.open('xb') as stream:
                stream.write(stale);stream.flush();os.fsync(stream.fileno())
            backup.chmod(0o600)
            payload=json.dumps(dict(boot_id=self.boot_id,owner=self.owner,
                                    restore_marker=backup.name,restore_mode=mode)).encode()
            temporary=self.hold.with_name(self.hold.name+'.'+self.owner+'.new')
            with temporary.open('xb') as stream:
                stream.write(payload);stream.flush();os.fsync(stream.fileno())
            temporary.chmod(0o600)
            if self.hold.read_bytes()!=stale:
                temporary.unlink()
                raise ValueError('Concurrent maintenance edit; do not replace it')
            temporary.replace(self.hold)
            self.stale_payload,self.stale_mode,self.stale_backup=stale,mode,backup
        else:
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
        if self.stale_payload is None:
            self.hold.unlink()
        else:
            if self.stale_backup.read_bytes()!=self.stale_payload:
                raise ValueError('Original maintenance backup changed; retain current pause')
            temporary=self.hold.with_name(self.hold.name+'.'+self.owner+'.restore')
            with temporary.open('xb') as stream:
                stream.write(self.stale_payload);stream.flush();os.fsync(stream.fileno())
            temporary.chmod(self.stale_mode)
            if self.hold.read_bytes()!=self.payload:
                temporary.unlink()
                raise ValueError('Concurrent maintenance edit; retain original backup')
            temporary.replace(self.hold)
            self.stale_backup.unlink()
        self.payload=None
        return restored
