"""Arm command admission and execution, independent of HTTP and page code.

The runtime is passed explicitly. Existing owner, release, heartbeat, limit,
recovery and boot gates retain their original order and failure semantics.
"""
import logging
import time
from std_srvs.srv import SetBool
from agx_studio_common.boot_gate import require_boot_home
from agx_arm_bridge import arm_bridge
from agx_arm_bridge.continuous_jog import speed_values
from agx_arm_bridge.limit_recovery import LIMIT_CHECK_COMMANDS

_safety_logger = logging.getLogger('valve_detector.safety.agx_arm_bridge.arm_commands')

def submit_command(self, data):
    if data.get('cmd') in ('jog_stop', 'stop', 'disable'):
        from agx_studio_common.stop_trace import trace_stop
        release = data.get('release_wall_ms')
        # Client clock is untrusted and cannot establish server-side latency.
        trace_stop(self, 'web_received', seq=data.get('seq'),
                   browser_release_wall_ms=release if type(release) in (int, float) and 0 <= release < 1e16 else None,
                   browser_clock='untrusted_client')
    from agx_studio_common.speed_limits import validate_web_command
    validate_web_command(data)
    if data.get('cmd') in ('jog_start','jog_heartbeat') and 'joystick_space' in data:
        from agx_arm_bridge.joystick_vector import vector_command
        vector_command(data)
        for key,limit in (('speed_mm_s',60.),('speed_deg_s',20.)):
            value=data.get(key)
            if type(value) not in (int,float) or not 0 < value <= limit:
                raise ValueError('机械臂摇杆速度超出范围')
    if self.effector_type == "none" and data.get("cmd") in ("workflow_gripper", "workflow_gripper_preview"):
        raise ValueError("未安装末端执行器")
    if getattr(self, 'stop_verifying', False) and data.get('cmd') not in ('stop', 'disable', 'jog_stop', 'jog_heartbeat', 'xyz_heartbeat', 'saved_pose_heartbeat'):
        raise ValueError('停止尚未确认，请等待停稳；超时请使用实体急停')
    if data.get('cmd') not in ('stop','disable','saved_pose_heartbeat','xyz_heartbeat','jog_heartbeat','jog_stop') and data.get('client') != 'dog_ops_recovery':
        require_boot_home()
    if getattr(self, 'recovery_active', False):
        if data.get('cmd') in ('stop', 'disable'):
            self.recovery_stop()
        elif data.get('client') != 'dog_ops_recovery':
            raise ValueError('机械臂恢复中，请等待完成或先停止')
    allowed = {'enable', 'disable', 'jog_start', 'jog_heartbeat', 'jog_stop', 'stop', 'preview', 'teach_on', 'teach_off', 'joint_start', 'joint_preview'}
    allowed |= {'workflow_plan','workflow_execute','workflow_gripper','workflow_gripper_preview'}
    allowed.add("gripper_velocity")
    allowed |= {'xyz_move','xyz_preview','xyz_heartbeat'}
    allowed |= {'saved_pose_move','saved_pose_heartbeat'}
    if data.get('cmd') not in allowed:
        raise ValueError('无效机械臂操作')
    if data['cmd']=='stop' and data.get('seq') is not None:
        self.cancel_sequence(str(data.get('client','')),int(data['seq']))
    if data['cmd']=='saved_pose_heartbeat':
        if self.saved_pose_active and data.get('client')==self.saved_pose_client and data.get('seq')==self.saved_pose_seq:
            self.saved_pose_heartbeat_at=time.monotonic()
        return
    if self.saved_pose_active and data['cmd'] in ('stop','disable'):
        self.cancel_sequence(self.saved_pose_client,self.saved_pose_seq)
    if self.saved_pose_active and data['cmd'] not in ('stop','disable'):
        raise ValueError('记录位置操作进行中，请等待完成或先停止')
    if data['cmd']=='xyz_heartbeat':
        if data.get('client')==self.xyz_client and data.get('seq')==self.xyz_seq:
            self.xyz_heartbeat_at=time.monotonic()
        return
    if data['cmd'] in ('stop','disable') and self.xyz_active:
        self.cancel_sequence(self.xyz_client,self.xyz_seq)
    if data['cmd'] in ('xyz_move','xyz_preview') and (self.xyz_active or self.busy or self.hold_active):
        raise ValueError('已有运动或规划正在进行，请等待完成或先停止')
    if self.workflow_owner and data['cmd'] not in ('stop','disable') and data.get('client') != self.workflow_owner:
        raise ValueError('阀门作业正在占用机械臂，请先停止作业')
    if data['cmd'] in ('jog_start','joint_start') and data.get('release_protocol') != 3:
        raise ValueError('按键控制已升级，请刷新网页后再操作')
    if data['cmd'] == 'jog_stop' and data.get('seq') is not None:
        self.cancel_sequence(str(data.get('client','')), int(data['seq']))
    if data['cmd'] in LIMIT_CHECK_COMMANDS:
        self.assert_limits_ready()
    if data.get("cmd") == "gripper_velocity":
        data = dict(data, _gripper_received_at=time.monotonic())
    self.inbox.put_nowait(data)


def process_commands(self):
    self.tick_limit_recovery()
    self.tick_saved_pose()
    if self.xyz_active and time.monotonic()-self.xyz_heartbeat_at>1.5:
        self.cancel_sequence(self.xyz_client,self.xyz_seq)
        self._stop('XYZ 执行页面心跳中断，已请求停止')
    if self.workflow_stop_reason is not None:
        reason=self.workflow_stop_reason
        self.workflow_stop_reason=None
        self._stop(reason)
        self.owner=None
    while not self.inbox.empty():
        data = self.inbox.get_nowait()
        cmd = data['cmd']
        try:
            token = str(data.get('client', ''))
            if getattr(self, 'stop_verifying', False) and cmd not in ('stop', 'disable', 'jog_stop', 'jog_heartbeat'):
                raise ValueError('停止尚未确认，已拒绝排队运动')
            if self.workflow_owner and cmd not in ('stop','disable') and token != self.workflow_owner:
                raise ValueError('阀门作业占用机械臂，已拒绝其他页面的排队操作')
            if self.saved_pose_active and cmd not in ('stop','disable'):
                raise ValueError('记录位置操作占用机械臂')
            if cmd in LIMIT_CHECK_COMMANDS:
                self.assert_limits_ready()
            if cmd=='saved_pose_move':
                self.start_saved_pose(data)
                continue
            if cmd in ('xyz_move','xyz_preview'):
                self.start_xyz(data,execute=cmd=='xyz_move')
                continue
            if cmd == 'gripper_velocity':
                from agx_arm_bridge.gripper_stream import handle
                handle(self, data)
                continue
            if cmd.startswith('workflow_'):
                if not self.workflow_owner or token != self.workflow_owner:
                    raise ValueError('阀门作业已停止或会话失效')
                if self.teach_active or self.teach_pending:
                    raise ValueError('请退出示教并等待控制器对齐')
                if cmd in ('workflow_execute','workflow_gripper') and not self.workflow_sample()['execution_ready']:
                    raise ValueError('请先通过网页使能机械臂，并确认跟随模式及规划控制器已就绪')
                if cmd == 'workflow_plan':
                    self._healthy()
                    aligned, reason = self._arm_jog_alignment()
                    if not aligned: raise ValueError(reason)
                    self.joint_verify_target = None
                    self.owner = token
                    pose=self.tcp.pose
                    self.preview_desired_duration=target_duration(
                        [pose.position.x,pose.position.y,pose.position.z],
                        [pose.orientation.x,pose.orientation.y,pose.orientation.z,pose.orientation.w],
                        data['target'],data.get('speed_mm_s',5.),data.get('speed_deg_s',3.))
                    self.plan_target(data)
                elif cmd == 'workflow_execute': self.execute_plan(data)
                else: self.gripper_command(data, dry_run=cmd=='workflow_gripper_preview')
                continue
            if cmd in ('jog_start','joint_start') and self.sequence_cancelled(token,int(data['seq'])):
                self.receive({'type':'jog','state':'cancelled','seq':data['seq'],'message':'已松开，本次移动已取消'})
                continue
            if cmd in ('teach_on', 'teach_off'):
                if self.hold_active or self.busy or self.arm_action_active or self.gripper_action_active or self.teach_pending:
                    raise ValueError('请停止运动后切换示教模式')
                if not self.teach_client.service_is_ready():
                    raise ValueError('拖动示教服务未就绪')
                self.teach_pending = True
                enabled = cmd == 'teach_on'
                future = self.teach_client.call_async(SetBool.Request(data=enabled))
                future.add_done_callback(lambda f, value=enabled: self._teach_result(f, value))
                continue
            if cmd in ('jog_start', 'preview', 'joint_start', 'joint_preview'):
                if self.teach_active or self.teach_pending:
                    raise ValueError('请先退出拖动示教，再进行页面微调')
                if self.owner and self.owner != token and (self.hold_active or self.busy):
                    raise ValueError('另一页面正在控制机械臂')
                if not token or len(token) > 100:
                    raise ValueError('缺少控制会话')
                if self.hold_active or self.busy:
                    raise ValueError('机械臂正在规划或运动')
                self.owner = token
                if cmd == 'joint_start':
                    self.start_continuous(data)
                    continue
                if cmd == 'joint_preview':
                    self.start_joint(data, preview=True)
                    continue
                if cmd == 'jog_start':
                    self.start_continuous(data)
                    continue
                mm, deg = arm_bridge.validate_jog_steps(data.get('step_mm', 2.), data.get('step_deg', .5))
                speed_values(data)
                data.update(step_mm=mm, step_deg=deg)
                if cmd == 'preview':
                    self.preview_hold(data)
                else:
                    self.start_hold(data)
            elif cmd == 'jog_heartbeat':
                if token == self.owner and not self.sequence_cancelled(token,int(data.get('seq',-1))):
                    self.hold_heartbeat(data)
            elif cmd == 'jog_stop':
                seq = data.get('seq')
                if token == self.owner and (seq is None or int(seq) == self.hold_seq):
                    self.cancel_sequence(token,self.hold_seq)
                    if self.hold_active or self.busy in ('planning','executing','verifying'):
                        self._stop('按键松开，已请求停止')
                    self.owner = None
            elif cmd == 'stop':
                if self.owner and self.hold_seq is not None:
                    self.cancel_sequence(self.owner,self.hold_seq)
                self._stop('网页已请求停止')
                self.owner = None
            else:
                if self.hold_active or self.busy or self.arm_action_active:
                    raise ValueError('请先停止运动再切换使能状态')
                if not self.enable_client.service_is_ready():
                    raise ValueError('底层驱动未就绪，请先启动机械臂驱动')
                value = cmd == 'enable'
                self.enabled_result = None
                future = self.enable_client.call_async(SetBool.Request(data=value))
                future.add_done_callback(lambda f, v=value: self._enabled(f, v))
        except Exception as exc:
            _safety_logger.error('web_arm.WebArm.process: exception handled (details omitted)')
            if cmd in ('xyz_move','xyz_preview'):
                if not self.xyz_active or data.get('seq')==self.xyz_seq:
                    self.xyz_active=False
                    self.xyz_operation={'phase':'failed','seq':data.get('seq'),'message':str(exc)}
            self.receive({'type': 'error', 'seq': data.get('seq'), 'message': str(exc)})
    self.pump()
