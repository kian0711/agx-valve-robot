"""HRSNAV cmd-joy relay. No chassis connection or commands until a press."""
from agx_studio_common.static_resources import static_text
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.chassis_direction')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import json
import math
import threading
import time

DIRECTIONS={'forward':(1,0,0),'back':(-1,0,0),'left':(0,1,0),'right':(0,-1,0),'turn_left':(0,0,1),'turn_right':(0,0,-1)}
MAX_LINEAR_M_S = 1.5

def velocity(data):
    if data.get('direction') not in DIRECTIONS:raise ValueError('方向无效')
    linear=data.get('linear',.2);angular=data.get('angular',.2)
    if isinstance(linear,bool) or isinstance(angular,bool):raise ValueError('速度无效')
    try:
        linear=float(linear);angular=float(angular)
    except (TypeError, ValueError, OverflowError):
        raise ValueError('速度无效') from None
    if not math.isfinite(linear) or not .2<=linear<=MAX_LINEAR_M_S:raise ValueError('平移速度范围 0.20–1.50 m/s')
    if not math.isfinite(angular) or not .05<=angular<=1.0:raise ValueError('转向速度范围 0.05–1.00 rad/s')
    x,y,z=DIRECTIONS[data['direction']]
    return {'linear':{'x':x*linear,'y':y*linear},'angular':{'z':z*angular}}

def velocity_frame(value):
    return {'op':'publish','topic':'/cmd_vel','msg':{
        'linear':{'x':value['linear']['x'],'y':value['linear']['y'],'z':0.},
        'angular':{'x':0.,'y':0.,'z':value['angular']['z']}}}

ZERO=velocity_frame({'linear':{'x':0.,'y':0.},'angular':{'z':0.}})

def joystick_velocity(data):
    values = [data.get(k) for k in ('vx','vy','wz')]
    if any(isinstance(v,bool) or not isinstance(v,(int,float)) or not math.isfinite(v) for v in values):
        raise ValueError('摇杆速度无效')
    x,y,z = values
    if math.hypot(x,y) > 1.500001 or abs(z) > .5:
        raise ValueError('摇杆速度超出上限')
    return {'linear':{'x':x,'y':y},'angular':{'z':z}}
HOLD_LEASE_SECONDS=1.5
MAX_HOLD_SECONDS=300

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
                    'report':dict(self.report),
                    'posture_feedback':getattr(self.node.chassis, 'posture_feedback', None)}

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
            if action not in ('start','joystick'):raise ValueError('不支持的遥控操作')
            analog=action=='joystick'
            command=joystick_velocity(data) if analog else velocity(data)
            if seq<=self.cancelled.get(client,-1):raise ValueError('按键已松开，本次操作已取消')
            if analog and self.job and self.worker and self.worker.is_alive() and self.job.get('analog') and client==self.job['client'] and seq==self.job['seq'] and not self.job['cancel'].is_set():
                frame=data.get('frame')
                if type(frame) is not int or frame<=self.job['frame']:raise ValueError('摇杆数据已过期')
                self.job.update(command=velocity_frame(command),seen=time.monotonic(),frame=frame)
                self.report['requested']=command
                return self.snapshot()
            if analog and self.job and client==self.job['client'] and seq<=self.job['seq']:
                raise ValueError('摇杆会话已结束，请回中后重新操作')
            if self.worker and self.worker.is_alive():raise ValueError('已有遥控操作，请先松开并等待停止')
            if not getattr(self.node.chassis.client,'token',None):raise ValueError('请先连接底盘')
            if analog and (type(data.get('frame')) is not int or data['frame']<0):raise ValueError('摇杆帧序号无效')
            now=time.monotonic()
            job={'client':client,'seq':seq,'seen':now,'started':now,'safe_at':0.,'cancel':threading.Event(),'ready':threading.Event(),
                 'error':None,'command':velocity_frame(command),'chassis_client':self.node.chassis.client}
            job.update(analog=analog,lease=.6 if analog else HOLD_LEASE_SECONDS,frame=data.get('frame',0))
            self.report={'seq':seq,'requested':command,'sent_frames':0,'output_frames':0,'nonzero_output_frames':0}
            self.job=job;self.phase='checking';self.message='正在检查底盘连接和操作状态'
            self.worker=threading.Thread(target=self._run,args=(job,),daemon=True,name='chassis-direction')
            self.worker.start();return self.snapshot()

    def _guard(self,job):
        from agx_chassis_bridge.chassis_web import business
        # Manual steering still checks arm motion and chassis safety, without the arm boot-home gate.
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
                _exception_logger.warning('chassis_direction.ChassisDirection._guard_loop: exception handled (details omitted)')
                job['error']=str(exc);job['cancel'].set();job['ready'].set();return
            job['cancel'].wait(.4)

    @staticmethod
    def alive(job,now):
        return (not job['cancel'].is_set() and
                now-job['seen']<=job.get('lease',HOLD_LEASE_SECONDS) and
                now-job['started']<=MAX_HOLD_SECONDS)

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
                    if now-job['started']>MAX_HOLD_SECONDS:
                        error='单次按住达到 5 分钟上限，请松开后重新按下'
                        break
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
                    _exception_logger.warning('chassis_direction.ChassisDirection._run: exception handled (details omitted)')
                    pass
                if time.monotonic()-first_sent>1.2 and not self.report['nonzero_output_frames']:
                    raise ValueError('底盘未输出移动速度，请检查控制模式及站立状态')
                job['cancel'].wait(.04)
            if job['error']:raise ValueError(job['error'])
        except Exception as exc:
            _safety_logger.error('chassis_direction.ChassisDirection._run: exception handled (details omitted)')
            error=str(exc)
        finally:
            job['cancel'].set()
            if socket is not None:
                try:
                    socket.send(json.dumps(ZERO));socket.send(json.dumps(ZERO));zero_sent=True
                except Exception:
                    _exception_logger.warning('chassis_direction.ChassisDirection._run: exception handled (details omitted)')
                    pass
                try:socket.close(timeout=.2)
                except Exception:
                    _exception_logger.warning('chassis_direction.ChassisDirection._run: exception handled (details omitted)')
                    pass
            with self.lock:
                if self.job is job:
                    self.report['stop_reason']=error or '按键松开或会话结束'
                    self.report['zero_sent']=zero_sent
                    self.phase='error' if error or (sent and not zero_sent) else 'stopped'
                    self.message=(error+'；' if error else '')+('停止请求未发送成功，请现场确认并急停' if sent and not zero_sent
                        else '已发送零速度停止请求' if sent else '未启动底盘移动')


DIRECTION_HTML = static_text('chassis_direction-1.html', 'agx_chassis_bridge')
