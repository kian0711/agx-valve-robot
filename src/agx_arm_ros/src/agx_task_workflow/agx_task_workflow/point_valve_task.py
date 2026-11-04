"""Point-local calibrated valve sequence. No motion on construction/import."""
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.point_valve_task')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
from contextlib import contextmanager
import copy
import math
from agx_studio_common.speed_limits import web_speed
from agx_studio_common.site_config import load_site
import threading
import time
import uuid
import json
import urllib.request


def validate_valve(raw):
    if raw is None:return {'enabled':False}
    if not isinstance(raw,dict) or set(raw)-{'enabled','rpm','direction','torque_stop_nm','duration_s','turns','speed_mm_s'}:
        raise ValueError('阀门作业配置格式错误')
    if not isinstance(raw.get('enabled',False),bool):raise ValueError('阀门作业开关必须为布尔值')
    if not raw.get('enabled'):return {'enabled':False}
    result={'enabled':True,'direction':raw.get('direction','positive'),
            'speed_mm_s':web_speed(raw.get('speed_mm_s',5), 'linear')}
    if result['direction'] not in ('positive','negative'):raise ValueError('电机方向无效')
    for key,default,lo,hi in [('rpm',2,.1,74.6),('torque_stop_nm',None,.001,54),('duration_s',120,.1,600),('turns',5,.001,1000)]:
        value=raw.get(key,default)
        if isinstance(value,bool) or not isinstance(value,(int,float)) or not math.isfinite(value) or not lo<=value<=hi:
            raise ValueError(f'{key} 须在 {lo}–{hi} 内；停止扭矩必须明确填写')
        result[key]=float(value)
    return result


class PointValveTask:
    def __init__(self,bridge):
        self.bridge=bridge;self.node=bridge.node
        self.lock=threading.RLock();self.cancel=threading.Event();self.worker=None
        self.state={'phase':'idle','message':'尚未执行阀门作业'}
        self.client=None;self.motor_owned=False;self.arm_owned=False;self.base_pose=None
        self.command_lock=threading.RLock()
        self.guard_valid_until=0.0
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def snapshot(self):
        with self.lock:return copy.deepcopy(self.state)

    def update(self,phase,message,**data):
        with self.lock:self.state.update(phase=phase,message=message,**data)

    def motor(self,cmd=None,**data):
        url='http://127.0.0.1:8094/'+('command' if cmd else 'status')
        request=urllib.request.Request(url)
        if cmd:
            request=urllib.request.Request(url,data=json.dumps(dict(cmd=cmd,client=self.client,site_safe=True,**data)).encode(),headers={'Content-Type':'application/json'})
        with self.command_lock:
            if cmd and cmd not in ('stop','heartbeat') and self.cancel.is_set():raise ValueError('阀门作业已取消')
            result=json.load(self.opener.open(request,timeout=2))
        if not result.get('ok'):raise ValueError(result.get('message') or '电机接口失败')
        return result.get('data',result)

    def guard(self):
        if self.cancel.is_set():raise ValueError('阀门作业已取消')
        s=self.bridge.chassis_state(include_battery=False);estop=s.get('estop') or {}
        if not s.get('connected') or not estop.get('available') or estop.get('active') or (s.get('nav_serial') or {}).get('active'):
            raise ValueError('底盘连接、急停或移动状态变化')
        pose=s.get('pose') or {}
        if not all(isinstance(pose.get(k),(float,int)) and math.isfinite(pose[k]) for k in ('x','y','yaw','time')) or abs(time.time()-pose['time'])>5:
            raise ValueError('底盘定位反馈不新鲜，停止阀门作业')
        if self.base_pose is None:self.base_pose=dict(pose)
        else:
            b=self.base_pose
            if math.hypot(pose['x']-b['x'],pose['y']-b['y'])>.03 or abs(math.atan2(math.sin(pose['yaw']-b['yaw']),math.cos(pose['yaw']-b['yaw'])))>.05:
                raise ValueError('阀门作业期间底盘位姿发生变化')
        a=self.node.arm.workflow_sample()
        if not a.get('fresh') or a.get('error'):raise ValueError('机械臂反馈失效或故障')
        if self.motor_owned:self.motor('heartbeat')
        # Bounded lease: never renew motion beyond the last verified base pose.
        self.guard_valid_until=time.monotonic()+min(3.0,max(0.0,5.0-abs(time.time()-pose['time'])))
        return a

    def start(self,config):
        config=validate_valve(config)
        if not config['enabled']:raise ValueError('未启用阀门作业')
        with self.lock:
            if self.worker and self.worker.is_alive():raise ValueError('阀门作业仍在执行')
            self.cancel.clear();self.base_pose=None;self.client='dog-valve-'+uuid.uuid4().hex
            self.motor_owned=False;self.arm_owned=False
            self.state={'phase':'starting','message':'识别位已到达，准备阀门作业'}
            self.worker=threading.Thread(target=self.run,args=(config,),daemon=True)
            self.worker.start()
        return self.snapshot()

    def stop(self):
        self.cancel.set()
        errors=[]
        # Attempt both stops independently; cease heartbeats if either link fails.
        with self.command_lock:
            if self.arm_owned:
                try:self.node.arm.submit({'cmd':'stop','client':self.client})
                except Exception as exc:
                    _safety_logger.error('point_valve_task.PointValveTask.stop: exception handled (details omitted)')
                    errors.append('arm: '+str(exc))
        if self.motor_owned:
            try:self.motor('stop')
            except Exception as exc:
                _safety_logger.error('point_valve_task.PointValveTask.stop: exception handled (details omitted)')
                errors.append('motor: '+str(exc))
            finally:self.motor_owned=False
        if errors:
            with self.lock:self.state['stop_errors']=errors

    @contextmanager
    def xyz_keepalive(self,seq):
        """Server-owned heartbeat, bounded by independently verified state.

        Network polling must not starve the arm watchdog. A stalled task cannot
        keep a motion alive indefinitely: cancellation, stale feedback and the
        last successful guard's lease are checked without network I/O.
        """
        ended=threading.Event()
        errors=[]
        def pump():
            while not ended.is_set():
                try:
                    if self.cancel.is_set():raise ValueError('阀门作业已取消')
                    if time.monotonic()>=self.guard_valid_until:
                        raise ValueError('自动作业底盘状态超过有效期，已请求停止')
                    a=self.node.arm.workflow_sample()
                    if not a.get('fresh') or a.get('error'):
                        raise ValueError('自动作业机械臂反馈失效，已请求停止')
                    self.node.arm.submit({'cmd':'xyz_heartbeat','client':self.client,'seq':seq})
                except Exception as exc:
                    _safety_logger.error('point_valve_task.PointValveTask.xyz_keepalive.pump: exception handled (details omitted)')
                    errors.append(str(exc));self.cancel.set()
                    try:self.node.arm.submit({'cmd':'stop','client':self.client})
                    except Exception:
                        _safety_logger.error('point_valve_task.PointValveTask.xyz_keepalive.pump: exception handled (details omitted)')
                        pass  # Existing arm watchdog also expires.
                    break
                ended.wait(.2)
        worker=threading.Thread(target=pump,name='point-valve-xyz-heartbeat',daemon=True)
        worker.start()
        try:
            yield
            if errors:raise ValueError(errors[0])
        except Exception:
            _exception_logger.warning('point_valve_task.PointValveTask.xyz_keepalive: exception handled (details omitted)')
            if errors:raise ValueError(errors[0])
            raise
        finally:
            ended.set();worker.join(timeout=1)

    def move(self,target_mm,speed):
        self.guard();sample=self.node.arm.workflow_sample()
        current=sample.get('p')
        if not current or len(current)!=3:raise ValueError('缺少当前末端位置')
        distance=math.dist([v/1000 for v in target_mm],current)
        if distance<.0002:return
        seq=time.monotonic_ns();self.arm_owned=True
        with self.command_lock:
            if self.cancel.is_set():raise ValueError('阀门作业已取消')
            self.node.arm.submit({'cmd':'xyz_move','client':self.client,'seq':seq,'coordinate_mode':'absolute','target_mm':target_mm,'speed_mm_s':speed})
        deadline=time.monotonic()+distance*1000/speed+45
        with self.xyz_keepalive(seq):
            while time.monotonic()<deadline:
                self.guard()
                op=self.node.arm.snapshot().get('xyz_operation') or {}
                if op.get('seq')==seq:
                    if op.get('phase')=='done':
                        actual=self.node.arm.workflow_sample()
                        if not actual.get('fresh') or math.dist(actual.get('p',[]),[v/1000 for v in target_mm])>.003:
                            raise ValueError('机械臂报告完成但真实末端未到目标')
                        self.arm_owned=False;return
                    if op.get('phase') in ('failed','stopped'):raise ValueError(op.get('message','末端移动失败'))
                if self.cancel.wait(.15):raise ValueError('阀门作业已取消')
            raise ValueError('末端直线移动超时')

    def run(self,c):
        try:
            self.guard()
            m=self.motor()
            if m.get('active') or m.get('enable_requested'):raise ValueError('电机被其他操作占用，请先停止')
            self.bridge.camera_action('start_camera');self.bridge.camera_action('start_detector')
            self.update('detecting','识别位停稳，等待新鲜稳定取值和已有标定转换')
            start=time.monotonic();converted=None
            while time.monotonic()-start<35:
                self.guard()
                if time.monotonic()-start>=4:
                    result=self.node.xyz_3s();xyz=result.get('xyz') or {};arm=result.get('arm_xyz') or {}
                    if result.get('ok') and arm.get('ok') and arm.get('frame_id')=='base_link' and xyz.get('latest_age_s',99)<.5:
                        converted=arm;break
                if self.cancel.wait(.25):raise ValueError('阀门作业已取消')
            if converted is None:raise ValueError('35 秒内未取得稳定且可转换的阀门坐标')
            target=[converted[k]*1000 for k in ('x','y','z')]
            if not all(math.isfinite(v) for v in target):raise ValueError('标定坐标无效')
            self.update('approaching','移动至标定后的基座坐标，保持当前姿态',target_mm=target,calibration=converted)
            self.move(target,c['speed_mm_s'])
            self.guard()
            if not m.get('connected'):self.motor('connect',channel=load_site().hm_channel,motor_id=1,master_id=0)
            self.motor('read_parameters');deadline=time.monotonic()+15
            while time.monotonic()<deadline:
                self.guard();m=self.motor()
                if m.get('mapping_ready') and not m.get('parameters_reading') and m.get('feedback_age_s',99)<.8:break
                time.sleep(.15)
            else:raise ValueError('电机参数或反馈未就绪')
            if m.get('motor_id')!=1 or m.get('master_id')!=0:raise ValueError('电机 ID 与已核对配置不一致')
            self.update('rotating','电机旋转，等待达到停止扭矩')
            # Mark ownership before enable, so a lost reply still triggers cleanup.
            self.motor_owned=True;self.guard();self.motor('enable')
            deadline=time.monotonic()+3
            while time.monotonic()<deadline:
                self.guard();m=self.motor()
                if (m.get('feedback') or {}).get('enabled'):break
                time.sleep(.1)
            else:raise ValueError('电机未反馈使能成功')
            self.guard();self.motor('run_operation',finish_mode='valve',direction=c['direction'],rpm=c['rpm'],duration_s=c['duration_s'],turns=c['turns'],torque_stop_nm=c['torque_stop_nm'],kd=2)
            deadline=time.monotonic()+c['duration_s']+5
            while time.monotonic()<deadline:
                self.guard();m=self.motor();op=m.get('operation') or {}
                if m.get('control_owner')!=self.client:raise ValueError('电机控制会话变化')
                if not op.get('running'):
                    self.update('motor_stopped','电机已停止',motor_result=op)
                    if op.get('stop_reason')!='达到设定扭矩阈值':raise ValueError('电机未达到目标扭矩：'+str(op.get('stop_reason')))
                    break
                time.sleep(.15)
            else:raise ValueError('电机作业等待超时')
            self.motor('stop');self.motor_owned=False
            stopped_at=None;deadline=time.monotonic()+4
            while time.monotonic()<deadline:
                self.guard();m=self.motor();f=m.get('feedback') or {}
                if not m.get('active') and not m.get('enable_requested') and m.get('feedback_age_s',99)<.8 and f.get('enabled') is False and abs(f.get('velocity_rad_s',99))<.05:
                    if stopped_at is None:stopped_at=time.monotonic()
                    if time.monotonic()-stopped_at>=.3:break
                else:stopped_at=None
                time.sleep(.1)
            else:raise ValueError('电机未反馈停止并保持待机，禁止抬升')
            sample=self.guard();p=sample.get('p')
            if not p or len(p)!=3:raise ValueError('缺少抬升起点真实 TCP')
            target=[v*1000 for v in p];target[2]+=200
            self.update('lifting','电机达到扭矩并停止，沿基座 Z 正向抬升 200 mm',lift_target_mm=target)
            self.move(target,c['speed_mm_s']);self.guard()
            self.update('done','阀门扭矩作业及 Z 正向抬升 200 mm 已完成')
        except Exception as exc:
            _safety_logger.error('point_valve_task.PointValveTask.run: exception handled (details omitted)')
            try:self.stop()
            except Exception:
                _safety_logger.error('point_valve_task.PointValveTask.run: exception handled (details omitted)')
                pass
            self.update('failed',str(exc))
