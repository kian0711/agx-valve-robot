"""Local management functions. Capture is isolated from simulated control."""
from contextlib import closing
from datetime import datetime, timezone
import json
import re
import sqlite3
import threading
from pathlib import Path

import inventory


DEFAULTS = dict(interval=1, timeout=5, stale=3, retry_max=30, record=False, port=0, username="")


class Operations:
    def __init__(self, fleet, path):
        self.fleet = fleet
        self.archive = Path(path).with_suffix('.samples.sqlite3')
        self.archive_lock = threading.Lock()
        self.capture_errors = set()
        with fleet.db:
            fleet.db.execute('CREATE TABLE IF NOT EXISTS link_settings (slot TEXT PRIMARY KEY, payload TEXT)')
            fleet.db.execute('CREATE TABLE IF NOT EXISTS acknowledgements (event INTEGER PRIMARY KEY, actor TEXT, at TEXT, note TEXT)')
        self.policies = {k: DEFAULTS.copy() for k in fleet.robots}
        for k, raw in fleet.db.execute('SELECT slot,payload FROM link_settings'):
            self.policies[k] = self.validate(json.loads(raw))

    @staticmethod
    def validate(params):
        if isinstance(params,dict):
            params={'port':0,'username':'',**params}
        if not isinstance(params,dict) or set(params)!=set(DEFAULTS):
            raise ValueError('采集参数不完整')
        for key,low,high in [('interval',1,10),('timeout',1,15),('stale',2,60),('retry_max',2,120)]:
            if type(params[key]) is not int or not low<=params[key]<=high:
                raise ValueError(f'{key} 应为 {low} 到 {high} 的整数')
        if type(params['record']) is not bool or params['stale']<=params['interval']:
            raise ValueError('过期阈值必须大于采样间隔')
        if type(params['port']) is not int or not 0<=params['port']<=65535:
            raise ValueError('SSH 端口无效')
        if not isinstance(params['username'],str) or (params['username'] and not re.fullmatch(r'[a-zA-Z_][a-zA-Z0-9_.-]{0,31}',params['username'])):
            raise ValueError('SSH 用户名无效')
        return dict(params)

    def settings(self, data, actor):
        with self.fleet.lock:
            slot=self.fleet.targets([data.get('id')])[0]
            params=self.validate(data.get('policy'))
            if slot in self.fleet.links.links:
                raise self.fleet.error('请先断开该设备的只读连接再修改参数',409)
            with self.fleet.db:
                self.fleet.db.execute('INSERT OR REPLACE INTO link_settings VALUES(?,?)',(slot,json.dumps(params)))
            self.policies[slot]=params
            self.fleet.log('audit',f'{actor} · 变更通信参数 · {slot} · 记录={params["record"]}')
            return {'ok':True}

    def capture(self, slot, frame):
        # Called on the observer thread only. No control or session lock taken.
        with self.archive_lock:
            try:
                with closing(sqlite3.connect(self.archive,timeout=.5)) as db, db:
                    db.execute('CREATE TABLE IF NOT EXISTS frames (id INTEGER PRIMARY KEY,slot TEXT,at TEXT,raw TEXT)')
                    db.execute('CREATE INDEX IF NOT EXISTS frame_slot ON frames(slot,id)')
                    db.execute('INSERT INTO frames(slot,at,raw) VALUES(?,?,?)',(slot,frame['at'],frame['raw']))
                    db.execute('DELETE FROM frames WHERE slot=? AND id <= (SELECT id FROM frames WHERE slot=? ORDER BY id DESC LIMIT 1 OFFSET 3600)',(slot,slot))
                self.capture_errors.discard(slot)
            except sqlite3.Error:
                self.capture_errors.add(slot)

    def recordings(self, slot, before):
        self.fleet.targets([slot])
        if not self.archive.exists():
            return {'items':[], 'next':None}
        with closing(sqlite3.connect(self.archive.resolve().as_uri()+'?mode=ro',uri=True)) as db:
            rows=db.execute('SELECT id,at,raw FROM frames WHERE slot=? AND id<? ORDER BY id DESC LIMIT 101',
                            (slot,before)).fetchall()
        return {'items':[dict(id=i,at=t,raw=r) for i,t,r in rows[:100]],
                'next':rows[99][0] if len(rows)>100 else None}

    def group(self, data, actor):
        with self.fleet.lock:
            targets=self.fleet.targets(data.get('targets'))
            name=data.get('group')
            if not isinstance(name,str) or len(name)>40 or not name.isprintable() and name:
                raise ValueError('分组名称无效')
            changes={k:{**inventory.profile(self.fleet.robots[k]),'group':name.strip()} for k in targets}
            if any(set(targets).intersection(j['targets']) for j in self.fleet.queue):
                raise self.fleet.error('请先取消关联排队任务',409)
            inventory.apply(self.fleet,changes,actor)
            self.fleet.log('audit',f"{actor} · 分组变更 · {name.strip() or '未分组'} · {', '.join(targets)}")
            return {'ok':True}

    def acknowledge(self,data,actor):
        event,note=data.get('event'),data.get('note')
        if type(event) is not int or not isinstance(note,str) or not 1<=len(note.strip())<=200:
            raise ValueError('请填写 1 至 200 字的处理记录')
        with self.fleet.lock, self.fleet.db:
            db=self.fleet.db
            if not db.execute("SELECT 1 FROM logs WHERE kind='error' AND id=?",(event,)).fetchone():
                raise ValueError('异常记录不存在')
            if not db.execute('INSERT OR IGNORE INTO acknowledgements VALUES(?,?,?,?)',
                              (event,actor,datetime.now(timezone.utc).isoformat(),note.strip())).rowcount:
                raise self.fleet.error('此记录已确认，请刷新',409)
            self.fleet.log('audit',f'{actor} · 确认异常记录 #{event}')
            return {'ok':True}

    def faults(self,query):
        q=query.get('q',[''])[0][:120]
        offset=max(0,min(int(query.get('page',['1'])[0])-1,1000000))*20
        where=" WHERE l.kind='error' AND instr(l.message,?)>0"
        if query.get('open')==['1']:
            where+=' AND a.event IS NULL'
        source=' FROM logs l LEFT JOIN acknowledgements a ON l.id=a.event'+where
        with self.fleet.events.reader() as reader:
            total=reader.execute('SELECT count(*)'+source,(q,)).fetchone()[0]
            offset=min(offset,max(0,(total-1)//20*20))
            rows=reader.execute('SELECT l.id,l.at,l.message,a.actor,a.at,a.note'+source+' ORDER BY l.id DESC LIMIT 20 OFFSET ?', (q,offset))
            return {'total':total,'page':offset//20+1,'items':[dict(zip(('id','at','message','actor','handled','note'),r)) for r in rows]}
