"""Once per OS boot arm homing, with an explicit completion gate."""
import json
import math
import os
import threading
import time
from pathlib import Path

CONFIG = Path('/home/dog/.config/agx-studio/boot-home.json')
STATE = Path('/home/dog/.config/agx-studio/boot-home-state.json')
BOOT_ID = Path('/proc/sys/kernel/random/boot_id')


def auto_home_paused_for_can():
    hold=Path('/home/dog/.config/agx-studio/can-maintenance.json')
    if not hold.exists():return False
    try:return json.loads(hold.read_text()).get('boot_id')==BOOT_ID.read_text().strip()
    except (OSError,ValueError):return True



def boot_status():
    if not CONFIG.exists():
        return {'phase':'disabled','ready':True,'message':'开机回位机制未启用'}
    try:
        config = json.loads(CONFIG.read_text())
        if not config.get('enabled'):
            return {'phase':'disabled','ready':True,'message':'开机回位机制未启用'}
        current = BOOT_ID.read_text().strip()
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
        if state.get('boot_id') != current:
            return {'boot_id':current,'phase':'waiting','ready':False,'message':'等待本次开机机械臂回位核验'}
        return {**state,'ready':state.get('phase') == 'ready'}
    except (OSError, ValueError):
        return {'phase':'failed','ready':False,'message':'开机回位配置或状态读取失败'}


def require_boot_home():
    state = boot_status()
    if not state['ready']:
        raise ValueError(state['message'])


class BootHome:
    def __init__(self, web):
        self.web = web
        self.offline_at = None
        self.attempted = False
        self.planning_wait_at = None
        self.lock = threading.Lock()

    def save(self, phase, message, **extra):
        with self.lock:
            STATE.parent.mkdir(parents=True,exist_ok=True)
            state = {'boot_id':BOOT_ID.read_text().strip(),'phase':phase,
                     'message':message,'updated_at':time.time(),**extra}
            temporary = STATE.with_suffix('.tmp')
            temporary.write_text(json.dumps(state,ensure_ascii=False))
            os.chmod(temporary,0o600)
            temporary.replace(STATE)

    def completed(self, message):
        # Persist completion before calling TTS: restarts cannot repeat speech,
        # and a slow or failed audio interface cannot hold the navigation gate.
        self.save('ready',message,voice={'attempted':True,'interface_accepted':None})
        try:
            voice = self.web.bridge.announce_boot_home()
        except Exception as exc:
            voice = {'interface_accepted':False,'message':str(exc)}
        self.save('ready',message,voice={'attempted':True,**voice})

    def tick(self):
        self.web.bridge.cleanup_boot_voice()
        gate = boot_status()
        if gate['phase'] == 'disabled': return
        b = self.web.bridge
        arm = b.arm_status(); t = arm.get('telemetry') or {}
        if not t.get('fresh'):
            if self.offline_at is None: self.offline_at = time.monotonic()
            if gate['phase'] in ('ready','failed','homing') and not b.recovery['active'] and time.monotonic()-self.offline_at >= 5:
                self.save('waiting','机械臂离线，等待重新上电后回位核验')
                self.attempted = False
            return
        self.offline_at = None
        if gate['ready']: return
        recovery = b.recovery
        if recovery['active']:
            self.save('homing','开机回位执行中，暂不允许导航或其他机械臂动作')
            self.attempted = True
            return
        if recovery['phase'] == 'done' and arm.get('travel_ready') and arm.get('execution_ready'):
            self.completed('本次开机回位已核验，后续操作已解锁')
            return
        if auto_home_paused_for_can():
            return
        if self.attempted or gate['phase'] in ('failed','homing'):
            message = recovery.get('message') if recovery.get('phase') == 'failed' else gate.get('message')
            self.save('failed',message or '回位中断，请点击恢复机械臂重新核验')
            return
        if t.get('error') or t.get('busy') or t.get('holding') or t.get('controller_active'):
            return
        if self.web.active_job() or self.web.ops.queue_status().get('state') in {'pre_retract','waiting_confirmation','running'} or b.node.workflow.active or b.node.workflow.prepared:
            return
        chassis = b.chassis_state()
        if not chassis.get('connected'):
            config = json.loads(CONFIG.read_text())
            b.login(config['username'],config['password'])
            chassis = b.chassis_state()
        estop = chassis.get('estop') or {}
        if not estop.get('available') or estop.get('active') or (chassis.get('nav_serial') or {}).get('active'):
            return
        if arm.get('travel_ready') and t.get('moveit') and t.get('arm_jog_ready'):
            b.ensure_arm_ready(_recovery=True)
            verified = b.arm_status()
            if verified.get('travel_ready') and verified.get('execution_ready'):
                self.completed('已核验机械臂处于开机收纳位置，后续操作已解锁')
                return
        limits=arm.get('joint_limits_deg') or {};joints=t.get('joints') or {}
        inside=(len(limits)==7 and all(
            isinstance(joints.get(n),(int,float)) and math.isfinite(joints[n]) and
            math.radians(lo)<=joints[n]<=math.radians(hi)
            for n,(lo,hi) in limits.items()))
        if inside and not t.get('moveit'):
            if self.planning_wait_at is None: self.planning_wait_at=time.monotonic()
            if time.monotonic()-self.planning_wait_at<25:
                self.save('waiting','关节已在限位内，等待规划正常启动，避免重复重启服务')
                return
        else:
            self.planning_wait_at=None
        self.save('homing','正在自动核验并回到开机收纳位置')
        self.attempted = True
        try:
            b.recover_arm()
        except Exception as exc:
            self.save('failed','开机回位失败：'+str(exc))

    def run(self):
        while not self.web._worker_stop.wait(1):
            try:
                self.tick()
            except Exception:
                # Connection/readiness failures retry without sending motion.
                pass
