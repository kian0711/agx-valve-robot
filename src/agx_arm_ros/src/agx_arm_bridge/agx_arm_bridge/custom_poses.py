"""Persistent operator-taught joint poses. Never issues motion commands."""
import json
import math
import os
import re
import tempfile
import threading
import time
import uuid
from pathlib import Path
import fcntl

NAMES=tuple('joint'+str(i) for i in range(1,8))
DEFAULT_PATH=Path.home()/'.local/state/agx-studio/custom-poses.json'
_LOCK=threading.RLock()

class CustomPoses:
    def __init__(self,path=DEFAULT_PATH):self.path=Path(path)
    def records(self):
        if not self.path.exists():return []
        if self.path.stat().st_size>524288:raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        data=json.loads(self.path.read_text())
        if data.get('version')!=1 or not isinstance(data.get('poses'),list):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        return data['poses']
    @staticmethod
    def validate(joints,limits):
        if set(joints)!=set(NAMES) or set(limits)!=set(NAMES):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        result={}
        for n in NAMES:
            q=joints[n];lo,hi=limits[n]
            if isinstance(q,bool) or not isinstance(q,(float,int)) or not math.isfinite(q):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits'+n)
            if not lo<=q<=hi:raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits'+n)
            result[n]=float(q)
        return result
    def get(self,key,limits):
        if not re.fullmatch(r'custom-[a-f0-9]{32}',str(key)):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        for row in self.records():
            if row.get('id')==key:
                if row.get('joint_names')!=list(NAMES) or not isinstance(row.get('joint_rad'),list) or len(row['joint_rad'])!=7:raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
                target=self.validate(dict(zip(NAMES,row.get('joint_rad',[]))),limits)
                return row['id'],row['name'],target
        raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
    def _change(self,fn):
        with _LOCK:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            with self.path.with_suffix('.lock').open('a') as lock:
                fcntl.flock(lock,fcntl.LOCK_EX)
                rows=self.records();result=fn(rows)
                fd,tmp=tempfile.mkstemp(dir=self.path.parent,prefix='.poses-',suffix='.tmp')
                try:
                    with os.fdopen(fd,'w') as f:
                        json.dump({'version':1,'poses':rows},f,ensure_ascii=False,allow_nan=False,indent=2);f.flush();os.fsync(f.fileno())
                    os.replace(tmp,self.path)
                finally:
                    if os.path.exists(tmp):os.unlink(tmp)
                return result
    def save(self,name,joints,limits):
        if not isinstance(name,str):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        name=name.strip()
        if not 1<=len(name)<=40 or any(ord(c)<32 for c in name):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        target=self.validate(joints,limits)
        def add(rows):
            if len(rows)>=100:raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
            if any(r.get('name','').casefold()==name.casefold() for r in rows):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
            row={'id':'custom-'+uuid.uuid4().hex,'name':name,'joint_names':list(NAMES),'joint_rad':[target[n] for n in NAMES],'saved_at':time.time()}
            rows.append(row);return row
        return self._change(add)
    def delete(self,key):
        def remove(rows):
            old=len(rows);rows[:]=[r for r in rows if r.get('id')!=key]
            if len(rows)==old:raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        self._change(remove)
