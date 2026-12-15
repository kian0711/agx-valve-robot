"""Simulation-only controls. No SDK commands or hardware stop semantics."""
import time
import uuid

LABELS = dict(start='启动', pause='暂停', resume='继续', stop='停止', reset='复位', estop='模拟急停')


def blocked(r):
    if r['estop']:
        return '模拟急停已锁定'
    if not r['space_ok']:
        return '动作空间不足'
    if not r['online']:
        return '设备离线'
    return r['alarm'] or ('低电量' if r['battery'] < 20 else '')


class Controls:
    def initialize_controls(self):
        self.db.execute('CREATE TABLE IF NOT EXISTS stop_latches (id TEXT PRIMARY KEY)')
        locked = {row[0] for row in self.db.execute('SELECT id FROM stop_latches')}
        for rid, r in self.robots.items():
            r.update(estop=rid in locked, space_ok=True, hold=None)
        self.queue = []
        self.session_valid = lambda _: True

    def active_run(self):
        return self.run and self.run['status'] in ('running','paused')

    def remove_pending(self, targets, reason):
        for job in self.queue[:]:
            if set(job['targets']).intersection(targets):
                self.queue.remove(job)
                self.log('program', f"{job['actor']} · {job['id']} · 排队取消 · {reason}")

    def control(self, data, user):
        with self.lock:
            op = data.get('op')
            if not isinstance(op,str) or op not in LABELS:
                raise self.error('操作无效')
            targets = self.targets(data.get('targets'))
            actor = user['name']
            owner = 'manual-' + user['control_id']
            linked = self.active_run() and set(targets).intersection(self.run['targets'])
            if linked and op in ('pause','resume','stop','estop'):
                if op in ('pause','resume') and self.run.get('controller') != owner and user['role'] != 'admin':
                    raise self.error('仅编排发起会话或管理员可以暂停和继续',403)
                if op in ('pause','resume','stop'):
                    targets = list(dict.fromkeys(targets + self.run['targets']))
            if op in ('reset','start','resume') and data.get('confirmed') is not True:
                raise self.error('请先确认目标与操作')
            if op not in ('stop','estop') and self.runtime_fault:
                raise self.error('控制服务异常',503)
            if op in ('stop','estop'):
                self.remove_pending(targets + (self.run['targets'] if linked else []), actor+' · '+LABELS[op])
                if linked:
                    self._finish('cancelled', f'{actor} · {LABELS[op]}中止关联编排')
            if op in ('reset','estop'):
                if op=='reset' and any(self.robots[i]['owner'] or not self.robots[i]['online'] or self.robots[i]['alarm'] for i in targets):
                    raise self.error('复位要求目标在线、无故障且未被占用',409)
                with self.db:
                    sql = 'INSERT OR IGNORE INTO stop_latches VALUES(?)' if op=='estop' else 'DELETE FROM stop_latches WHERE id=?'
                    self.db.executemany(sql, [(i,) for i in targets])
            if linked and op in ('pause','resume'):
                run = self.run
                if (op=='pause') != (run['status']=='running'):
                    raise self.error('编排状态已变化',409)
                if op=='resume' and any(blocked(self.robots[i]) for i in run['targets']):
                    raise self.error('编排参与设备未就绪',409)
                if op=='pause':
                    run.update(status='paused', frozen=max(0,run['deadline']-time.monotonic()),message='模拟编排已暂停')
                else:
                    run.update(status='running',deadline=time.monotonic()+run.pop('frozen'),message='模拟编排继续')
                self._persist_run()
            results = []
            for rid in targets:
                r = self.robots[rid]
                reason = ''
                if op in ('stop','reset','estop'):
                    r.update(hold=None,until=0,owner=None,owner_kind=None,owner_label='未占用',mode='待机' if r['online'] else '离线')
                    if op!='stop':
                        r['estop'] = op=='estop'
                elif op=='start':
                    reason = blocked(r) or ('设备已占用' if r['owner'] else '')
                    if not reason:
                        r.update(mode='已启动',owner=owner,owner_kind='manual',owner_label='手动 · '+actor,until=0,started=0)
                elif r['owner'] not in (owner, self.run['id'] if linked else ''):
                    reason = '未由当前会话控制'
                elif op=='pause' and r['hold'] is None:
                    t=time.monotonic()
                    r.update(hold=(r['mode'],max(0,r['until']-t),max(0,t-r['started'])),until=0,mode='已暂停')
                elif op=='resume' and r['hold'] and not blocked(r):
                    mode, remaining, elapsed = r['hold']
                    t=time.monotonic()
                    r.update(hold=None,mode=mode,until=t+max(.001,remaining) if mode not in ('待机','已启动') else 0,started=t-elapsed)
                else:
                    reason = blocked(r) or '当前状态不支持此操作'
                results.append(dict(id=rid,ok=not reason,message=reason or LABELS[op]+'已处理'))
                self.log('error' if reason else 'audit',f"{actor} · {LABELS[op]} · {rid} / {r['code']} · {reason or '模拟已处理'}")
            return {'results':results}

    def enqueue(self, data, user):
        with self.lock:
            if self.runtime_fault:
                raise self.error('控制服务异常',503)
            if 'program_id' in data:
                program=self.get_program(data['program_id'])
                revision=program.get('revision',1)
                if program.get('archived') or data.get('revision')!=revision:
                    raise self.error('编排已变更或归档，请重新检查',409)
                if data.get('confirmed') is not True:
                    raise self.error('请确认定时编排')
                step=dict(program_id=program['id'],revision=revision,name=program['name'],
                          targets=sorted({rid for item in program['steps'] for rid in item['targets']}))
            else:
                step = self.action(data,program=True)
                step['targets'].sort()
            due = data.get('due')
            if type(due) not in (float,int) or not time.time()-5 <= due <= time.time()+86400:
                raise self.error('请选择未来 24 小时内的时间')
            if len(self.queue)>=50:
                raise self.error('最多排队 50 项',409)
            if any(blocked(self.robots[i]) for i in step['targets']):
                raise self.error('设备离线、故障、低电量、空间不足或急停锁定',409)
            if any(j['step']==step and abs(j['due']-due)<1 for j in self.queue):
                raise self.error('同一时间已有相同动作',409)
            job=dict(id=uuid.uuid4().hex,step=step,targets=step['targets'],due=due,actor=user['name'],
                     control=user['control_id'],identity=[(i,self.robots[i]['code'],self.robots[i]['ip']) for i in step['targets']])
            self.queue.append(job)
            self.queue.sort(key=lambda j:j['due'])
            label=step.get('name') or step.get('action')
            self.log('audit',f"{user['name']} · 排队 {label} · {step['targets']} · {job['id']}")
            return {'id':job['id']}

    def dequeue(self, data, user):
        with self.lock:
            for job in self.queue:
                if job['id']==data.get('id'):
                    if user['role']!='admin' and user['control_id']!=job['control']:
                        raise self.error('无权取消该任务',403)
                    self.queue.remove(job)
                    self.log('audit', user['name']+' · 取消队列任务 '+job['id'])
                    return {'ok':True}
            raise self.error('该任务已离开队列',409)

    def revoke_pending(self, control_id):
        with self.lock:
            for job in self.queue[:]:
                if job['control']==control_id:
                    self.queue.remove(job)
                    self.log('audit',job['actor']+' · 退出时取消排队 '+job['id'])

    def dispatch_due(self):
        for job in self.queue[:]:
            if not self.session_valid(job['control']):
                self.queue.remove(job)
                self.log('error',job['actor']+' · 会话失效，已取消排队 '+job['id'])
                continue
            if job['due']>time.time():
                continue
            robots=[self.robots[i] for i in job['targets']]
            reason=''
            if time.time()-job['due']>10:
                reason='超时'
            elif job['identity']!=[(r['id'],r['code'],r['ip']) for r in robots]:
                reason='设备登记已变化'
            elif any(blocked(r) for r in robots):
                reason='执行前检查未通过'
            elif any(r['owner'] for r in robots) or ('program_id' in job['step'] and self.active_run()):
                continue
            self.queue.remove(job)
            step=job['step']
            if not reason and 'program_id' in step:
                try:
                    self.start({'id':step['program_id'],'revision':step['revision']},
                               'manual-'+job['control'],job['actor'])
                except self.error as exc:
                    reason=str(exc)
            elif not reason:
                self._send(step,'manual-'+job['control'],job['actor'])
            self.log('error' if reason else 'audit',f"{job['actor']} · 队列 {job['id']} · {reason or '模拟已下发'}")
