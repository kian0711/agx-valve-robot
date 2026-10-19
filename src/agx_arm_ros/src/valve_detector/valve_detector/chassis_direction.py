"""HRSNAV cmd-joy relay. No chassis connection or commands until a press."""
import json
import math
import threading
import time

DIRECTIONS={'forward':(1,0,0),'back':(-1,0,0),'left':(0,1,0),'right':(0,-1,0),'turn_left':(0,0,1),'turn_right':(0,0,-1)}

def velocity(data):
    if data.get('direction') not in DIRECTIONS:raise ValueError('方向无效')
    linear=data.get('linear',.2);angular=data.get('angular',.2)
    if isinstance(linear,bool) or isinstance(angular,bool):raise ValueError('速度无效')
    linear=float(linear);angular=float(angular)
    if not math.isfinite(linear) or not .2<=linear<=.8:raise ValueError('平移速度范围 0.20–0.80 m/s')
    if not math.isfinite(angular) or not .05<=angular<=.4:raise ValueError('转向速度范围 0.05–0.40 rad/s')
    x,y,z=DIRECTIONS[data['direction']]
    return {'linear':{'x':x*linear,'y':y*linear},'angular':{'z':z*angular}}

def velocity_frame(value):
    return {'op':'publish','topic':'/cmd_vel','msg':{
        'linear':{'x':value['linear']['x'],'y':value['linear']['y'],'z':0.},
        'angular':{'x':0.,'y':0.,'z':value['angular']['z']}}}

ZERO=velocity_frame({'linear':{'x':0.,'y':0.},'angular':{'z':0.}})

class ChassisDirection:
    def __init__(self,node):
        self.node=node;self.lock=threading.RLock();self.job=None;self.worker=None;self.cancelled={}
        self.message='按住方向键移动，松开停止';self.phase='idle'
        self.report={}

    def snapshot(self):
        with self.lock:
            connected=bool(getattr(self.node.chassis.client,'token',None))
            return {'ok':True,'connected':connected,'active':bool(self.worker and self.worker.is_alive()),
                    'phase':self.phase,'message':self.message if connected else '请先在机器狗移动操作页连接底盘',
                    'client':self.job['client'] if self.job else None,'seq':self.job['seq'] if self.job else None,
                    'report':dict(self.report)}

    def command(self,data):
        client=data.get('client');seq=data.get('seq');action=data.get('action')
        if not isinstance(client,str) or not 1<=len(client)<=100 or isinstance(seq,bool) or not isinstance(seq,int) or not 0<=seq<2**53:
            raise ValueError('遥控会话无效')
        with self.lock:
            if action=='stop':
                self.cancelled[client]=max(seq,self.cancelled.get(client,-1))
                if len(self.cancelled)>256:self.cancelled.pop(next(iter(self.cancelled)))
                if self.job and self.worker and self.worker.is_alive() and (data.get('all') is True or (client==self.job['client'] and seq>=self.job['seq'])):
                    self.job['cancel'].set();self.phase='stopping';self.message='正在发送零速度停止请求'
                return self.snapshot()
            if action=='pulse':
                if self.job and not self.job['cancel'].is_set() and client==self.job['client'] and seq==self.job['seq']:
                    self.job['seen']=time.monotonic()
                return self.snapshot()
            if action!='start':raise ValueError('不支持的遥控操作')
            command=velocity(data)
            if seq<=self.cancelled.get(client,-1):raise ValueError('按键已松开，本次操作已取消')
            if self.worker and self.worker.is_alive():raise ValueError('已有遥控操作，请先松开并等待停止')
            if not getattr(self.node.chassis.client,'token',None):raise ValueError('请先连接底盘')
            now=time.monotonic()
            job={'client':client,'seq':seq,'seen':now,'started':now,'safe_at':0.,'cancel':threading.Event(),'ready':threading.Event(),
                 'error':None,'command':velocity_frame(command),'chassis_client':self.node.chassis.client}
            self.report={'seq':seq,'requested':command,'sent_frames':0,'output_frames':0,'nonzero_output_frames':0}
            self.job=job;self.phase='checking';self.message='正在检查底盘连接和操作状态'
            self.worker=threading.Thread(target=self._run,args=(job,),daemon=True,name='chassis-direction')
            self.worker.start();return self.snapshot()

    def _guard(self,job):
        self.node.arm.assert_limits_ready()
        from .chassis_web import business
        from .boot_home import require_boot_home
        require_boot_home()
        self.node.dog_ops.manual_chassis_guard({'cmd':'teleop'})
        self.node.workflow.navigation_guard({'cmd':'teleop'})
        arm=self.node.arm.workflow_sample()
        if (not arm.get('fresh') or arm.get('error')!=0 or arm.get('busy') or arm.get('holding') or arm.get('controller_active')
                or getattr(self.node.arm,'teach_active',False) or getattr(self.node.arm,'teach_pending',False)
                or getattr(self.node.arm,'saved_pose_active',False) or getattr(self.node.arm,'xyz_active',False)):
            raise ValueError('请先停稳机械臂并退出示教，再移动底盘')
        c=job['chassis_client']
        if c is not self.node.chassis.client:raise ValueError('底盘登录已变化，请重新按键')
        state=business(c.nav_state()) or {};estop=state.get('estop') or {}
        if not estop.get('available') or estop.get('active'):raise ValueError('急停状态不可用或已触发')
        if state.get('running') or (state.get('nav_serial') or {}).get('active'):raise ValueError('请先关闭底盘导航，再使用方向控制')
        run=business(c.tasks_current_run())
        if run and run.get('active'):raise ValueError('底盘任务正在执行，请先结束任务')

    def close(self):
        with self.lock:
            if self.job:self.job['cancel'].set()
            worker=self.worker
        if worker and worker is not threading.current_thread():worker.join(timeout=1.2)

    def _guard_loop(self,job):
        while not job['cancel'].is_set():
            try:
                self._guard(job)
                job['safe_at']=time.monotonic();job['ready'].set()
            except Exception as exc:
                job['error']=str(exc);job['cancel'].set();job['ready'].set();return
            job['cancel'].wait(.4)

    @staticmethod
    def alive(job,now):
        return not job['cancel'].is_set() and now-job['seen']<=.6 and now-job['started']<=15

    def _run(self,job):
        socket=None;sent=False;zero_sent=False;error=None
        threading.Thread(target=self._guard_loop,args=(job,),daemon=True,name='chassis-direction-check').start()
        try:
            while not job['ready'].wait(.05):
                if not self.alive(job,time.monotonic()):return
            if job['error']:raise ValueError(job['error'])
            if not self.alive(job,time.monotonic()):return
            import websocket
            socket=websocket.create_connection('ws://'+self.node.chassis.HOST+':8888/api/rt',
                header={'Authorization':'Bearer '+job['chassis_client'].token},timeout=.08,
                http_no_proxy=[self.node.chassis.HOST],enable_multithread=True)
            socket.send(json.dumps({'op':'subscribe','topic':'/cmd_vel_raw','type':'geometry_msgs/msg/Twist','queue_length':1}))
            first_sent=time.monotonic()
            while True:
                with self.lock:
                    now=time.monotonic()
                    if not self.alive(job,now):break
                    if now-job['safe_at']>1.5:raise ValueError('底盘检查超时，已请求停止')
                    socket.send(json.dumps(job['command']));sent=True
                    self.report['sent_frames']+=1
                    self.phase='holding';self.message='速度指令已发送，等待底盘输出 · 松开停止'
                try:
                    reply=json.loads(socket.recv())
                    if reply.get('op')=='status' and reply.get('level')=='error':
                        raise ValueError(reply.get('msg','底盘速度接口拒绝请求'))
                    if reply.get('topic')=='/cmd_vel_raw':
                        output=reply.get('msg',{})
                        values=[output.get('linear',{}).get('x',0.),output.get('linear',{}).get('y',0.),output.get('angular',{}).get('z',0.)]
                        with self.lock:
                            self.report['output_frames']+=1;self.report['last_output']=values
                            if any(abs(v)>.001 for v in values):self.report['nonzero_output_frames']+=1
                            self.message=f'底盘输出：前后 {values[0]:.2f}、左右 {values[1]:.2f} m/s，转向 {values[2]:.2f} rad/s · 松开停止'
                except websocket.WebSocketTimeoutException:
                    pass
                if time.monotonic()-first_sent>1.2 and not self.report['nonzero_output_frames']:
                    raise ValueError('底盘未输出移动速度，请检查控制模式及站立状态')
                job['cancel'].wait(.04)
            if job['error']:raise ValueError(job['error'])
        except Exception as exc:error=str(exc)
        finally:
            job['cancel'].set()
            if socket is not None:
                try:
                    socket.send(json.dumps(ZERO));socket.send(json.dumps(ZERO));zero_sent=True
                except Exception:pass
                try:socket.close(timeout=.2)
                except Exception:pass
            with self.lock:
                if self.job is job:
                    self.report['stop_reason']=error or '按键松开或会话结束'
                    self.report['zero_sent']=zero_sent
                    self.phase='error' if error or (sent and not zero_sent) else 'stopped'
                    self.message=(error+'；' if error else '')+('停止请求未发送成功，请现场确认并急停' if sent and not zero_sent
                        else '已发送零速度停止请求' if sent else '未启动底盘移动')


DIRECTION_HTML = r'''
<section id="chassisDirection" style="margin:12px 0;padding:16px;border:1px solid #dedfe4;border-radius:12px;background:#fbfbfd">
<div style="display:flex;justify-content:space-between;gap:12px;align-items:center"><strong>底盘方向控制</strong><a href="/dog-ops" target="_blank" rel="noopener" style="font-size:12px">连接底盘 / 关闭导航 ↗</a></div>
<style>#chassisDirection .drive-layout{display:flex;gap:20px;flex-wrap:wrap;margin-top:12px;align-items:center}#chassisDirection .drive-pad{display:grid;grid-template-columns:repeat(3,90px);gap:8px}#chassisDirection button{padding:12px 6px;border-radius:8px;touch-action:none;user-select:none}#chassisDirection .drive-held{background:#0758a4!important;color:white!important}#chassisDirection label{display:block;font-size:13px;margin:8px 0}#chassisDirection input{width:85px;padding:7px;border:1px solid #ccc;border-radius:6px;margin-left:6px}#chassisDirectionStatus{font-size:13px;margin:12px 0 0;color:#60656c}@media(max-width:480px){#chassisDirection .drive-pad{grid-template-columns:repeat(3,minmax(65px,1fr));width:100%}}</style>
<div class="drive-layout"><div class="drive-pad">
<button data-drive="turn_left" disabled>↶ 左转</button><button data-drive="forward" disabled>↑ 前进</button><button data-drive="turn_right" disabled>右转 ↷</button>
<button data-drive="left" disabled>← 左移</button><button id="chassisDirectionStop" class="stop">■ 停止</button><button data-drive="right" disabled>右移 →</button>
<span></span><button data-drive="back" disabled>↓ 后退</button><span></span></div>
<div><label>平移速度 <input id="chassisDirectionLinear" type="number" min="0.2" max="0.8" step="0.01" value="0.2"> m/s</label><label>转向速度 <input id="chassisDirectionAngular" type="number" min="0.05" max="0.4" step="0.05" value="0.2"> rad/s</label><div class="hint">方向以底盘朝向为准。按住移动，松开、移出或切换窗口停止。<br>平移速度范围 0.2–0.8 m/s。单次最长 15 秒；请先站立并关闭导航。</div></div></div>
<div style="display:flex;gap:8px;margin-top:14px"><button id="chassisDirectionStand" disabled style="min-width:90px">站立</button><button id="chassisDirectionSit" disabled style="min-width:90px">坐下</button></div>
<p id="chassisDirectionPostureStatus" class="hint" role="status">站立／坐下前请先松开方向键并停止导航任务。</p>
<p id="chassisDirectionStatus" role="status">正在读取底盘连接状态…</p></section>
<script>
(()=>{
const buttons=[...document.querySelectorAll('[data-drive]')],el=id=>document.getElementById('chassisDirection'+id);
const client=crypto.randomUUID?crypto.randomUUID():String(Date.now())+'-'+Math.random();let seq=0,held=null,connected=false,polling=false;
let posturePending=false,driveActive=false;
function postureButtons(){el('Stand').disabled=el('Sit').disabled=!connected||posturePending||!!held||driveActive;}
async function posture(value){
 if(!connected||posturePending||held||driveActive)return;
 posturePending=true;postureButtons();buttons.forEach(b=>b.disabled=true);
 el('PostureStatus').textContent=value==='stand'?'正在请求站立…':'正在请求坐下…';
 try{const r=await fetch('/api/chassis/command',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'posture',posture:value}),signal:AbortSignal.timeout(10000)});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.message||'姿态请求失败');el('PostureStatus').textContent=(value==='stand'?'站立':'坐下')+'：'+(d.message||'底盘已接受请求，请核对现场动作');}
 catch(e){el('PostureStatus').textContent=e.name==='TimeoutError'?'请求超时，结果尚未确认，请核对底盘状态后再操作。':e.message;}
 finally{posturePending=false;postureButtons();poll();}
}
el('Stand').onclick=()=>posture('stand');el('Sit').onclick=()=>posture('sit');
async function api(data){const r=await fetch('/api/chassis/direction',data?{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({...data,client}),keepalive:data.action==='stop',signal:AbortSignal.timeout(2000)}:{cache:'no-store',signal:AbortSignal.timeout(2000)});const d=await r.json();if(!r.ok||!d.ok)throw Error(d.message||'底盘遥控接口不可用');return d;}
function release(all=false){const old=held;held=null;buttons.forEach(b=>b.classList.remove('drive-held'));if(old||all){const stop={action:'stop',seq:old?old.seq:++seq,all};api(stop).catch(e=>el('Status').textContent='停止请求未确认：'+e.message);setTimeout(()=>api(stop).catch(()=>{}),120);}el('Linear').disabled=el('Angular').disabled=false;}
function press(button,event){if(button.disabled||held||!connected||posturePending)return;if(!el('Linear').reportValidity()||!el('Angular').reportValidity())return;const id=++seq;held={seq:id,button};postureButtons();button.classList.add('drive-held');el('Linear').disabled=el('Angular').disabled=true;el('Status').textContent='正在请求底盘移动…';api({action:'start',seq:id,direction:button.dataset.drive,linear:Number(el('Linear').value),angular:Number(el('Angular').value)}).catch(e=>{if(held?.seq===id)release();el('Status').textContent=e.message;});if(event?.pointerId!==undefined)button.setPointerCapture(event.pointerId);}
buttons.forEach(b=>{b.onpointerdown=e=>{if(e.button!==0)return;e.preventDefault();press(b,e);};for(const name of ['pointerup','pointercancel','pointerleave','lostpointercapture'])b.addEventListener(name,()=>{if(held?.button===b)release();});b.onpointermove=e=>{if(held?.button!==b)return;const r=b.getBoundingClientRect();if(e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom)release();};b.onkeydown=e=>{if([' ','Enter'].includes(e.key)){e.preventDefault();if(!e.repeat)press(b);}};b.onkeyup=e=>{if([' ','Enter'].includes(e.key)&&held?.button===b)release();};});
el('Stop').onclick=()=>release(true);window.addEventListener('blur',()=>release());window.addEventListener('pagehide',()=>release());document.addEventListener('visibilitychange',()=>{if(document.hidden)release();});window.addEventListener('keydown',e=>{if(e.key==='Escape')release(true);});
let pulsing=false;setInterval(async()=>{if(!held||pulsing)return;pulsing=true;try{await api({action:'pulse',seq:held.seq});}catch(e){release();el('Status').textContent=e.message;}finally{pulsing=false;}},150);
async function poll(){if(polling)return;polling=true;try{const d=await api();connected=d.connected;driveActive=!!d.active;el('Status').textContent=d.message;buttons.forEach(b=>b.disabled=!connected||posturePending||(d.active&&d.client!==client));if(held&&d.client===client&&d.seq===held.seq&&!d.active)release();}catch(e){connected=false;buttons.forEach(b=>b.disabled=true);release();el('Status').textContent=e.message;}finally{postureButtons();polling=false;}}
setInterval(poll,600);poll();
})();
</script>
'''
