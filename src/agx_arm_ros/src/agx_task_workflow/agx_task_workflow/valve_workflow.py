"""Supervised waypoint/vision/arm workflow; never infer valve-open from a motion ACK."""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.valve_workflow')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
import copy
import json
import math
import threading
import time
from pathlib import Path
from agx_chassis_bridge.chassis_web import business


def orientation_gap(a, b):
    magnitude=math.sqrt(sum(v*v for v in a)*sum(v*v for v in b))
    if magnitude < .00001: raise ValueError('末端姿态反馈无效')
    return 2*math.acos(min(1.,abs(sum(x*y for x,y in zip(a,b)))/magnitude))


def rotation_target(pose, center, axis, degrees):
    length = math.sqrt(sum(x*x for x in axis))
    if length < .001: raise ValueError('手轮轴向无效')
    axis = [x/length for x in axis]
    a = math.radians(degrees); c, s = math.cos(a), math.sin(a)
    v = [pose['p'][i]-center[i] for i in range(3)]
    cross = [axis[1]*v[2]-axis[2]*v[1], axis[2]*v[0]-axis[0]*v[2], axis[0]*v[1]-axis[1]*v[0]]
    dot = sum(axis[i]*v[i] for i in range(3))
    p = [center[i]+v[i]*c+cross[i]*s+axis[i]*dot*(1-c) for i in range(3)]
    x,y,z,w = pose['q']; bx,by,bz = [v*math.sin(a/2) for v in axis]; bw=math.cos(a/2)
    q = [bw*x+bx*w+by*z-bz*y, bw*y-bx*z+by*w+bz*x,
         bw*z+bx*y-by*x+bz*w, bw*w-bx*x-by*y-bz*z]
    return {'p':p, 'q':q}


class ValveWorkflow:
    ACTIVE = {'preparing', 'planning', 'executing', 'continuous'}

    def __init__(self, node, storage=None):
        self.node = node
        self.storage = Path(storage or str(_paths.config_file('valve-workflows.json')))
        self.lock = threading.RLock()
        self.command_lock = threading.RLock()
        self.state = {'phase':'idle', 'message':'选择点位后准备阀门作业', 'total_degrees':0}
        self.profile = None
        self.records = {}
        try: self.records = json.loads(self.storage.read_text())
        except (OSError, ValueError):
            _exception_logger.warning('valve_workflow.ValveWorkflow.__init__: exception handled (details omitted)')
            pass
        self.cancel = threading.Event()
        self.heartbeat_at = 0.
        self.run_number = 0
        self.worker = None
        self.torque_baseline = None
        self.motion_last_progress = None
        self.motion_last_pose = None
        self.prepared = False

    @property
    def active(self): return self.state['phase'] in self.ACTIVE or bool(self.worker and self.worker.is_alive())

    def snapshot(self):
        with self.lock:
            return {'ok':True, **copy.deepcopy(self.state), 'active':self.active, 'prepared':self.prepared, 'profile':copy.deepcopy(self.profile),
                    'arm':self.node.arm.workflow_sample(), 'requires_operator':True}

    def update(self, phase, message, **fields):
        with self.lock: self.state.update(phase=phase, message=message, **fields)

    def navigation_guard(self, data):
        if self.active or self.prepared:
            if data.get('cmd') in ('stop','stop_nav'):
                self.stop('底盘停止操作，阀门作业已中止')
            else: raise ValueError('阀门作业期间禁止底盘移动；先结束作业')
        elif data.get('cmd') in ('start','goto','resume','posture'):
            arm=self.node.arm.workflow_sample()
            if arm.get('busy') or arm.get('holding') or arm.get('controller_active'):
                raise ValueError('机械臂正在运动，请先停止机械臂再移动底盘')

    def stop(self, reason='已请求停止底盘及机械臂；夹爪保持当前状态'):
        already=self.cancel.is_set()
        self.cancel.set()
        self.node.arm.workflow_stop_reason=reason
        self.node.arm.workflow_owner = None
        self.update('stopped', reason)
        if not already:
            def stop_base():
                try: self.node.chassis.command({'cmd':'stop'})
                except Exception:
                    _safety_logger.error('valve_workflow.ValveWorkflow.stop.stop_base: exception handled (details omitted)')
                    pass
            threading.Thread(target=stop_base,daemon=True).start()

    def tick(self):
        # Called on the ROS executor: network waits must never delay this monitor.
        if not self.node.arm.workflow_owner: return
        try:
            sample=self._interlock()
            if self.torque_baseline is not None:
                if not sample.get('effort_valid'): raise ValueError('关节力矩反馈失效，已停止')
                if max(abs(sample['effort_nm'][k]-v) for k,v in self.torque_baseline.items()) >= self.profile['torque_limit_nm']:
                    raise ValueError('负载增量超过标定阈值，已请求受阻停止；请现场检查阀门')
            if self.motion_last_progress is not None and sample.get('p') and sample.get('q'):
                old=self.motion_last_pose
                if math.dist(sample['p'],old['p'])>.0002 or orientation_gap(sample['q'],old['q'])>math.radians(.15):
                    self.motion_last_progress=time.monotonic();self.motion_last_pose=sample
                if time.monotonic()-self.motion_last_progress>2.5:
                    raise ValueError('末端运动持续无进展，已请求停止')
        except Exception as e:
            _safety_logger.error('valve_workflow.ValveWorkflow.tick: exception handled (details omitted)')
            self.stop(str(e))

    def _pose(self):
        self.node.arm.assert_limits_ready()
        if getattr(self.node.arm,'teach_active',False) or getattr(self.node.arm,'teach_pending',False):
            raise ValueError('请先退出拖动示教并等待真实反馈及规划控制器对齐')
        self.node.arm._healthy()
        sample = self.node.arm.workflow_sample()
        if not sample.get('fresh') or sample.get('error') != 0 or sample.get('busy') or sample.get('holding') or sample.get('xyz_active') or sample.get('controller_active') or (sample.get('gripper') or {}).get('busy'):
            raise ValueError('机械臂未停稳、反馈过期或存在故障')
        if not sample.get('p') or not sample.get('q'): raise ValueError('机械臂 TCP 反馈不可用')
        if len(sample['p'])!=3 or len(sample['q'])!=4 or not all(math.isfinite(v) for v in sample['p']+sample['q']):
            raise ValueError('机械臂 TCP 反馈无效')
        return sample

    def _interlock(self):
        if self.cancel.is_set(): raise ValueError('作业已取消')
        if time.monotonic()-self.heartbeat_at > 2.: raise ValueError('作业页面心跳超时')
        sample = self.node.arm.workflow_sample()
        if not sample.get('fresh') or sample.get('error') != 0: raise ValueError('机械臂反馈失效或存在故障')
        if self.state['phase']=='continuous':
            gripper=sample.get('gripper') or {}
            if not gripper.get('fresh') or gripper.get('fault') or not gripper.get('enabled'):
                raise ValueError('连续旋转时夹爪反馈失效、故障或未使能')
        return sample

    def _chassis_check(self):
        c = self.node.chassis._client()
        data = business(c.nav_state()) or {}
        if data.get('map_id') != self.profile['map_id']:
            raise ValueError('底盘当前地图与作业点位不一致')
        if not data.get('estop',{}).get('available') or data['estop'].get('active'):
            raise ValueError('底盘急停状态不可用或已触发')
        pose = business(c.status_current_pose())
        if not isinstance(pose, dict): raise ValueError('底盘位置反馈不可用')
        target = self.profile['waypoint']['point']
        if not all(math.isfinite(float(pose.get(k,float('nan')))) for k in ('x','y')):
            raise ValueError('底盘位置无效')
        if math.hypot(pose['x']-target['x'],pose['y']-target['y']) > self.profile['position_tolerance']:
            raise ValueError('底盘未到达所选点位或已偏离作业位置')
        reference=self.profile.get('base_pose')
        if reference:
            if math.hypot(pose['x']-reference['x'],pose['y']-reference['y'])>.015:
                raise ValueError('作业过程中底盘位置发生变化，已停止')
            if 'yaw' in reference and 'yaw' in pose and abs(math.atan2(math.sin(pose['yaw']-reference['yaw']),math.cos(pose['yaw']-reference['yaw'])))>.03:
                raise ValueError('作业过程中底盘朝向发生变化，已停止')
        else:self.profile['base_pose']={k:pose[k] for k in ('x','y','yaw') if k in pose}
        return data

    def prepare(self, data):
        if self.active: raise ValueError('已有作业正在运行')
        if not data.get('stationary_confirmed'): raise ValueError('请现场确认底盘已经停稳')
        if self.prepared and self.profile and (int(data['map_id'])!=self.profile['map_id'] or int(data['waypoint_id'])!=self.profile['waypoint_id']):
            raise ValueError('请先松爪、退出并结束原点位作业，再准备新的点位')
        self.prepared=False
        c = self.node.chassis._client(); map_id=int(data['map_id']); point_id=int(data['waypoint_id'])
        points=business(c.waypoints(map_id)); points=points.get('waypoints',[]) if isinstance(points,dict) else points
        point=next((p for p in points if p['id']==point_id and p.get('is_active',True)),None)
        if point is None: raise ValueError('所选点位不属于该地图或已停用')
        key=f'{map_id}:{point_id}'
        self.profile=copy.deepcopy(self.records.get(key,{}))
        self.profile.update(map_id=map_id,waypoint_id=point_id,waypoint=point,
                            position_tolerance=min(.2,max(.05,float(point.get('distance_tolerance',.1)))),
                            steps=self.profile.get('steps',[]))
        self.profile.pop('base_pose',None)
        self.cancel.clear(); self.update('preparing','核对点位并停止底盘导航运动…',total_degrees=0)
        try:
            self._chassis_check()
            business(c.nav_stop_goto_waypoint())
            # Remain localized, but stop navigation commands before manipulating the valve.
            self._pose()
            result=self.node.xyz_3s()
            if not result.get('ok'): raise ValueError(result.get('message','未取得稳定阀门坐标'))
            if self.cancel.is_set(): raise ValueError('作业准备已被取消')
            self.profile['camera_xyz']=result['xyz']
            self.prepared=True
            self.update('ready','已核对点位并取得真实阀门 XYZ；请在下方示教接近、夹持和退出动作',vision=result['xyz'])
            return self.snapshot()
        except Exception as e:
            _safety_logger.error('valve_workflow.ValveWorkflow.prepare: exception handled (details omitted)')
            self.update('failed',str(e)); raise

    def save(self):
        if not self.profile: raise ValueError('请先准备作业点位')
        self.storage.parent.mkdir(parents=True,exist_ok=True)
        self.records[f"{self.profile['map_id']}:{self.profile['waypoint_id']}"]=copy.deepcopy(self.profile)
        temp=self.storage.with_suffix('.tmp'); temp.write_text(json.dumps(self.records,ensure_ascii=False,indent=2))
        temp.chmod(0o600);temp.replace(self.storage)

    def command(self, data):
        # Heartbeat and stop must not wait behind a slow HTTP/vision preparation.
        if data.get('cmd')=='heartbeat':self.heartbeat_at=time.monotonic();return {'ok':True}
        if data.get('cmd')=='stop':self.stop();return self.snapshot()
        with self.command_lock:return self._command(data)

    def _command(self, data):
        cmd=data.get('cmd')
        if getattr(self.node.arm, 'effector_type', None) == 'none':
            grip = cmd == 'grip_adjust' or (cmd == 'capture' and data.get('kind') == 'gripper')
            if cmd in ('preview', 'step') and self.profile:
                steps = self.profile.get('steps', [])
                index = int(data.get('index', -1))
                grip = 0 <= index < len(steps) and steps[index].get('type') == 'gripper'
            if grip:
                raise ValueError('未安装末端执行器')
        if cmd=='heartbeat': self.heartbeat_at=time.monotonic();return {'ok':True}
        if cmd=='stop': self.stop();return self.snapshot()
        if cmd=='prepare': return self.prepare(data)
        if cmd=='finish':
            if self.active: raise ValueError('请先停止机械臂运动')
            if self.prepared:
                self._pose()
                if not data.get('retreated_confirmed'):raise ValueError('请先松爪并退出手轮，再确认可以移动底盘')
            self.cancel.set();self.node.arm.workflow_owner=None
            self.prepared=False
            self.update('idle','作业已结束；阀门是否实际开启需由现场或过程传感器确认')
            return self.snapshot()
        if not self.profile: raise ValueError('请先准备作业点位')
        if not self.prepared: raise ValueError('尚未通过点位、停稳和视觉检查，请重新准备作业')
        if data.get('map_id') is not None and (int(data['map_id'])!=self.profile['map_id'] or int(data['waypoint_id'])!=self.profile['waypoint_id']):
            raise ValueError('所选点位已改变，请结束旧作业并重新准备')
        if self.active: raise ValueError('请等待当前操作结束')
        if cmd=='capture':
            sample=self._pose();kind=data.get('kind')
            if kind=='center': self.profile['center']=sample['p']
            elif kind=='gripper':
                gripper=sample.get('gripper') or {}
                if not gripper.get('fresh'): raise ValueError('夹爪真实反馈不可用')
                self.profile['steps'].append({'type':'gripper','target_mm':gripper['width_mm'],'force_n':.5,'label':str(data.get('label','夹爪动作'))[:60]})
            else:
                self.profile['steps'].append({'type':'move','target':{'p':sample['p'],'q':sample['q']},'label':str(data.get('label','示教位置'))[:60]})
            self.save();return self.snapshot()
        if cmd=='clear': self.profile['steps']=[];self.save();return self.snapshot()
        if cmd=='configure':
            axis=[float(v) for v in data['axis']];step=float(data['step_deg']);direction=int(data['direction'])
            torque=float(data['torque_limit_nm']) if data.get('torque_limit_nm') else None
            if len(axis)!=3 or not all(math.isfinite(v) for v in axis) or sum(v*v for v in axis)<.01:
                raise ValueError('请输入经过现场确认的手轮轴向（基座坐标系）')
            if not .2<=step<=5 or direction not in (-1,1): raise ValueError('单段角度限于 0.2–5°，开阀方向需确认')
            if torque is not None and (not math.isfinite(torque) or torque<=0): raise ValueError('力矩增量阈值需为正数')
            self.profile.update(axis=axis,step_deg=step,direction=direction,torque_limit_nm=torque,
                                calibrated=bool(data.get('calibrated')))
            sample=self._pose()
            self.profile['torque_reference']=sample['effort_nm'].copy() if sample.get('effort_valid') else None
            self.save();return self.snapshot()
        if cmd not in ('preview','step','turn','continuous','grip_adjust'):raise ValueError('无效作业操作')
        if cmd=='grip_adjust':
            data['delta_mm']=float(data.get('delta_mm',0))
            if data['delta_mm'] not in (-1.,1.):raise ValueError('夹爪每次仅允许调整 1 mm')
        self._pose();self._chassis_check()
        if cmd!='preview' and not self._pose().get('execution_ready'):
            raise ValueError('请先通过网页使能机械臂并等待控制器就绪')
        if cmd in ('turn','continuous'):
            if not self.profile.get('center') or not self.profile.get('calibrated'):
                raise ValueError('请示教手轮中心，并确认轴向、抓握姿态及现场标定')
            if not self.profile.get('axis'): raise ValueError('请配置手轮轴向和开阀方向')
        if cmd=='continuous':
            if self.state['phase']!='ready':raise ValueError('停止后请重新核对并准备作业，不能直接重试连续旋转')
            if not self.profile.get('torque_limit_nm'):raise ValueError('请先标定并配置受阻力矩阈值，禁止仅靠距离自动掰到止点')
            if not self._pose().get('effort_valid'):raise ValueError('没有有效的真实关节力矩反馈，禁止连续开阀')
            if not self.profile.get('torque_reference'):raise ValueError('请在正常夹持状态下重新保存参数，记录力矩基准')
        self.cancel.clear();self.heartbeat_at=time.monotonic();self.run_number+=1
        self.node.arm.workflow_owner=f'valve-{self.run_number}'
        self.update('planning','作业请求已提交，等待真实规划和执行反馈')
        self.worker=threading.Thread(target=self._run,args=(dict(data),self.run_number),daemon=True)
        self.worker.start()
        return self.snapshot()

    def _arm_operation(self, cmd, payload, event_type, timeout, baseline=None):
        arm=self.node.arm;cursor=arm.workflow_event_cursor
        arm.submit({'cmd':cmd,'client':arm.workflow_owner,**payload})
        start=time.monotonic();last_progress=start;origin=arm.workflow_sample();last_pose=origin
        last_chassis=start
        while time.monotonic()-start < timeout:
            sample=self._interlock()
            if baseline is not None:
                if not sample.get('effort_valid'):raise ValueError('旋转过程中力矩反馈失效')
                excess=max(abs(sample['effort_nm'][k]-v) for k,v in baseline.items())
                if excess>=self.profile['torque_limit_nm']:raise ValueError('检测到负载增量超过标定阈值，已请求受阻停止；不能据此判定阀门已开')
            if time.monotonic()-last_chassis>1.5:
                self._chassis_check();last_chassis=time.monotonic()
            if cmd=='workflow_execute' and sample.get('p') and last_pose.get('p'):
                angle=abs(sum(a*b for a,b in zip(sample['q'],last_pose['q'])))
                if math.dist(sample['p'],last_pose['p'])>.0002 or angle<math.cos(math.radians(.15)/2):
                    last_progress=time.monotonic();last_pose=sample
                if time.monotonic()-last_progress>2.5:raise ValueError('末端运动无进展，已请求停止；请检查接触、阻力或控制器')
            for index,event in list(arm.workflow_events):
                if index<=cursor:continue
                if event.get('type')=='error':raise ValueError(event.get('message','机械臂拒绝操作'))
                if event.get('type')!=event_type:continue
                if event_type=='gripper':
                    if event.get('state') in ('failed','rejected'):raise ValueError(event.get('message','夹爪操作失败'))
                    if event.get('state')=='reached':return event
                    if cmd=='workflow_gripper_preview' and event.get('state')=='preview':return event
                else:
                    if event.get('ok') is False:raise ValueError(event.get('message','机械臂操作失败'))
                    if event.get('ok') is True:return event
            time.sleep(.05)
        raise TimeoutError('机械臂操作超时')

    def _run(self, data, number):
        try:
            baseline_start=copy.deepcopy(self.profile.get('torque_reference') or self._pose().get('effort_nm',{}))
            while True:
                self._interlock();self._chassis_check()
                cmd=data['cmd'];baseline=None
                if cmd in ('turn','continuous'):
                    pose=self._pose();p=self.profile
                    target=rotation_target(pose,p['center'],p['axis'],p['step_deg']*p['direction'])
                    if self.profile.get('torque_limit_nm') and pose.get('effort_valid'):baseline=baseline_start
                    step={'type':'move','target':target}
                else:
                    if cmd=='grip_adjust':
                        gripper=self._pose().get('gripper') or {}
                        if not gripper.get('fresh'):raise ValueError('夹爪反馈不可用')
                        step={'type':'gripper','target_mm':max(0.,gripper['width_mm']+data['delta_mm']),'force_n':.5}
                    else:step=self.profile['steps'][int(data['index'])]
                seq=number*100000+int(time.monotonic()*10)%100000
                if step['type']=='gripper':
                    if cmd=='preview':
                        self._arm_operation('workflow_gripper_preview',dict(step,seq=seq),'gripper',5)
                        self.update('ready','夹爪指令预览通过；未执行开合');break
                    else:self._arm_operation('workflow_gripper',dict(step,seq=seq),'gripper',6)
                else:
                    planned=self._arm_operation('workflow_plan',{'seq':seq,'target':step['target'],
                        'speed_mm_s':data.get('speed_mm_s',5.),'speed_deg_s':data.get('speed_deg_s',3.)},'plan',8)
                    if cmd=='preview':self.update('ready','真实 MoveIt 规划通过；预览未执行运动');break
                    self.update('continuous' if cmd=='continuous' else 'executing','执行中；监控真实 TCP、力矩及底盘位置')
                    self.torque_baseline=baseline
                    self.motion_last_pose=self.node.arm.workflow_sample()
                    execution_start=copy.deepcopy(self.motion_last_pose)
                    self.motion_last_progress=time.monotonic()
                    self._arm_operation('workflow_execute',{'seq':seq},'execute',float(planned.get('duration_s',25))+20,baseline)
                    self.motion_last_progress=None
                    actual=self._pose()
                    position_tolerance=min(.002,max(.0002,math.dist(execution_start['p'],step['target']['p'])/4))
                    angle_tolerance=min(math.radians(.3),max(math.radians(.05),orientation_gap(execution_start['q'],step['target']['q'])/4))
                    if math.dist(actual['p'],step['target']['p'])>position_tolerance or orientation_gap(actual['q'],step['target']['q'])>angle_tolerance:
                        raise ValueError('动作返回完成，但真实末端未达到本段目标，已停止')
                if cmd in ('turn','continuous'):
                    with self.lock:self.state['total_degrees']+=self.profile['step_deg']
                if cmd!='continuous':self.update('ready','本段动作已由实际反馈核验；请检查抓握及阀门状态');break
        except Exception as e:
            _safety_logger.error('valve_workflow.ValveWorkflow._run: exception handled (details omitted)')
            self.stop(str(e))
        finally:
            self.torque_baseline=None
            self.motion_last_progress=None
            self.node.arm.workflow_owner=None
