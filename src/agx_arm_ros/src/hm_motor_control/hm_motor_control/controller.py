"""Independent can2 session. Construction/startup never sends a CAN command."""
from collections import deque
import json
import socket
import struct
import subprocess
import threading
import time
from pathlib import Path

from .protocol import (REGISTERS,number,integer,mapping,pack_control,special,
                       read_register,read_status,decode_register,decode_status)


from .rotation import RotationJob
from .site_config import load_hm_site


class SocketCAN:
    def __init__(self,channel,master_id,*,policy=None):
        policy = (policy or load_hm_site()).validate()
        if channel != policy.channel:
            raise ValueError('HM only permits the configured independent channel')
        net = Path('/sys/class/net') / channel
        device = (net / 'device').resolve()
        if ((device.parent/'idVendor').read_text().strip() != policy.usb_vid
                or (device.parent/'idProduct').read_text().strip() != policy.usb_pid
                or int((net/'dev_id').read_text().strip(), 0) != policy.dev_id):
            raise ValueError('mandatory HM USB identity mismatch; connection refused')
        self.socket=socket.socket(socket.PF_CAN,socket.SOCK_RAW,socket.CAN_RAW)
        try:
            self.socket.setsockopt(socket.SOL_CAN_RAW,socket.CAN_RAW_FILTER,struct.pack('=II',master_id,0xC00007FF))
            self.socket.settimeout(.01);self.socket.bind((channel,))
            self.interface_index=socket.if_nametoindex(channel)
        except Exception:self.socket.close();raise
    def send(self,arbitration_id,data):
        self.socket.send(struct.pack('=IB3x8s',arbitration_id,len(data),data))
    def recv(self):
        try:
            raw=self.socket.recv(16);canid,dlc,data=struct.unpack('=IB3x8s',raw)
            if canid&0xE0000000:return None
            return canid,data[:dlc]
        except socket.timeout:return None
    def close(self):self.socket.close()


from .session_recovery import SessionRecovery


class MotorController(SessionRecovery):
    def __init__(self,transport_factory=SocketCAN,*,site=None):
        self.site = (site or load_hm_site()).validate()
        self.channel = self.site.channel
        self.factory = (lambda channel, master: SocketCAN(channel, master, policy=self.site)) if transport_factory is SocketCAN else transport_factory
        self.lock=threading.RLock();self.bus=None
        self.motor_id=1;self.master_id=0;self.registers={};self.pending={}
        self.feedback=None;self.feedback_at=0.;self.enabled_requested=False
        self.parameter_queue=deque();self.parameter_sent_at=0.
        self.command=None;self.owner=None;self.heartbeat_at=0.;self.last_send=0.;self.last_query=0.
        self.operation=None;self.last_stop_reason=None
        self.events=deque(maxlen=100);self.alive=True
        self._recovery_init()
        self.worker=threading.Thread(target=self._loop,daemon=True);self.worker.start()

    def event(self,message):self.events.append({'time':time.time(),'message':str(message)})

    def limits(self):
        limits={k:self.registers.get(k) for k in ('p_max','v_max','t_max')}
        if any(v is None for v in limits.values()):raise ValueError('请先读取电机映射参数')
        mapping(limits)
        if self.registers.get('can_id')!=self.motor_id or self.registers.get('can_master')!=self.master_id:
            raise ValueError('请读取并核对电机 ID、主机 ID 与实际映射范围')
        return limits

    def _send(self,canid,data):
        if not self.bus:raise ValueError('请先连接 can2')
        self.bus.send(canid,data)
        self.event(f'TX {canid:03X} {data.hex(" ")}')

    def _stop(self,reason):
        self.last_stop_reason=reason
        if self.operation and self.operation.running:self.operation.finish(reason,time.monotonic())
        self.command=None
        # Disarm locally before attempting CAN standby. If CAN is bus-off, the
        # stop frame may fail; a later bus recovery must never resume motion.
        was_enabled=self.enabled_requested
        self.enabled_requested=False
        if not was_enabled and not self.bus:
            self.event('本地控制状态已清除：'+reason)
            return
        try:
            self._send(self.motor_id,special(0xFD))
            self.event('已请求待机/释放力矩：'+reason)
        except Exception as exc:
            self.event('待机帧发送失败；本地已解除使能，请使用实体急停：'+str(exc))
            raise

    def _fresh(self):
        if not self.feedback or time.monotonic()-self.feedback_at>.8:raise ValueError('电机反馈过期，请先查询状态')
        if self.feedback['error']:raise ValueError(f'电机反馈故障码 {self.feedback["error"]}')
        if max(self.feedback['mos_temperature_c'],self.feedback['rotor_temperature_c'])>=80:
            raise ValueError('电机温度达到调试保护阈值 80°C')
        return self.feedback

    def action(self,data):
        cmd=data.get('cmd')
        with self.lock:
            if cmd=='connect':
                mid=integer(data.get('motor_id',1),1,15);master=integer(data.get('master_id',0),0,2047)
                if master in (mid,0x7FF):raise ValueError('主机 ID 不得与电机 ID 或 0x7FF 冲突')
                if data.get('channel',self.channel)!=self.channel:raise ValueError('仅允许 can2')
                if self.bus:
                    if (mid,master)==(self.motor_id,self.master_id):return
                    raise ValueError('已有连接，请先停止并断开后修改 ID')
                link=self.link_state()
                if not link.get('link_ok', link.get('up') and link.get('bitrate')==1000000):
                    if link.get('can_state')=='BUS-OFF':raise ValueError('can2 处于 BUS-OFF，请恢复总线后再连接')
                    if not link.get('up'):raise ValueError('can2 未启用；请先按手册配置 1 Mbps 后连接')
                    if link.get('bitrate')!=1000000:raise ValueError('当前版本只支持手册规定的经典 CAN 1 Mbps')
                    raise ValueError('can2 链路未就绪')
                # ERROR-ACTIVE is normal; do not block connect/enable on can_state
                self.bus=self.factory(self.channel,master);self.motor_id=mid;self.master_id=master
                self.registers={};self.pending={};self.feedback=None;self.feedback_at=0.
                self._recovery_connected()
                self.event('已打开 can2 监听；未使能、未发送运动指令');return
            if cmd=='reconnect':
                if self.enabled_requested or self.command:
                    raise ValueError('电机仍在使能或运行，禁止重连；请先停止并确认停稳')
                mid=integer(data.get('motor_id',self.motor_id),1,15)
                master=integer(data.get('master_id',self.master_id),0,2047)
                if master in (mid,0x7FF):raise ValueError('主机 ID 不得与电机 ID 或 0x7FF 冲突')
                if data.get('channel',self.channel)!=self.channel:raise ValueError('仅允许 can2')
                link=self.link_state()
                if not link.get('link_ok', link.get('up') and link.get('bitrate')==1000000):
                    if link.get('can_state')=='BUS-OFF':raise ValueError('can2 处于 BUS-OFF，请恢复总线后再重连')
                    raise ValueError('can2 未启用或不是经典 CAN 1 Mbps')
                # ERROR-ACTIVE is normal; do not block reconnect/enable on can_state
                new_bus=self.factory(self.channel,master)
                old_bus=self.bus
                self.bus=new_bus;self.motor_id=mid;self.master_id=master
                self.parameter_queue.clear();self.pending.clear();self.registers={}
                self.feedback=None;self.feedback_at=0.;self.last_query=0.;self.owner=None
                if old_bus:
                    try:old_bus.close()
                    except Exception as exc:self.event('旧监听关闭失败：'+str(exc))
                self._recovery_connected()
                self.event('已重新打开 can2 监听；未使能、未发送运动指令');return
            if cmd=='disconnect':
                self._recover_wanted=False
                self.recovery.update(phase='idle',reason='人工断开')
                if self.bus:
                    if self.enabled_requested or self.command:self._stop('断开调试连接')
                    self.bus.close();self.bus=None
                self.parameter_queue.clear();self.pending.clear()
                self.event('连接已关闭');return
            if cmd=='stop':self._stop('人工停止');return
            if not self.bus:raise ValueError('请先连接 can2')
            if cmd=='query':
                self._send(0x7FF,read_status(self.motor_id));return
            if cmd=='read_parameters':
                if self.enabled_requested or self.command:raise ValueError('请先待机，再读取完整配置')
                if self.parameter_queue or self.pending:raise ValueError('正在读取参数，请等待完成')
                self.parameter_queue.extend(REGISTERS)
                self.event('开始逐项读取参数');return
            if cmd=='heartbeat':
                if data.get('client')==self.owner:self.heartbeat_at=time.monotonic()
                return
            if cmd=='rc_velocity':
                if data.get('site_safe') is not True:raise ValueError('请确认电机转动空间安全、急停可用')
                if not self.enabled_requested or data.get('client')!=self.owner:
                    raise ValueError('遥控调速必须属于当前已使能会话')
                if self._recover_stop or self.parameter_queue or self.pending:
                    raise ValueError('电机恢复或参数读取中')
                f=self._fresh();limits=self.limits();now=time.monotonic()
                if not f.get('enabled') or now-self.feedback_at>.5:
                    raise ValueError('遥控调速需要新鲜的使能反馈')
                if self.command and self.command['mode']!='rc_velocity':
                    raise ValueError('其他动作正在运行')
                if self.command and now-self.command['started']>=.5:
                    self._stop('遥控指令超时');raise ValueError('请回中位重新使能')
                rpm=number(data.get('rpm'))
                max_rpm=number(data.get('max_rpm',10))
                torque_stop=number(data.get('torque_stop_nm',20.001))
                hardware_rpm=min(limits['v_max'],limits['p_max']/1.6)*60/6.283185307179586
                if not .1<=max_rpm<=min(74.6,hardware_rpm):raise ValueError('最高转速超出电机允许范围')
                if not .1<=torque_stop<=min(54,limits['t_max']):raise ValueError('停止扭矩超出电机允许范围')
                if not -max_rpm<=rpm<=max_rpm:raise ValueError('速度超过遥控器设置的最高转速')
                if self.command and (max_rpm,torque_stop)!=(self.command['max_rpm'],self.command['torque_stop_nm']):
                    self._stop('运行中参数变化');raise ValueError('请关闭旋钮控制后修改参数')
                if rpm==0:self._stop('遥控中位停止');return
                velocity=rpm*6.283185307179586/60
                pack_control(0,velocity,0,2.001,0,limits)
                if self.command and self.command['target_velocity']*velocity<0:
                    self._stop('遥控换向需要回中位');raise ValueError('请回中位后换向')
                if not self.command:
                    self.operation=RotationJob(dict(finish_mode='time',rpm=abs(rpm),
                        direction='positive' if rpm>0 else 'negative',
                        torque_stop_nm=torque_stop,kd=2.001),limits,f,now,continuous=True)
                    self.command=dict(mode='rc_velocity',position=0,velocity=0.,kp=0,kd=2.001,torque=0.,
                                      started=now,seconds=.5,ramp_at=now,target_velocity=velocity,
                                      max_rpm=max_rpm,torque_stop_nm=torque_stop)
                    self.last_stop_reason=None
                    self.event(f'启动 G11 比例调速：最高 {max_rpm:g} rpm，停止扭矩 {torque_stop:g} Nm，500ms 指令超时')
                self.command.update(started=now,target_velocity=velocity)
                self.operation.rpm=abs(rpm)
                self.heartbeat_at=now
                return
            if cmd in ('clear_error','zero'):
                if self.enabled_requested or self.command:raise ValueError('请先停止并进入待机')
                if data.get('confirmed') is not True:raise ValueError('请确认操作；置零会改变输出轴零点')
                self._send(self.motor_id,special(0xFB if cmd=='clear_error' else 0xFE))
                self.feedback=None;self.feedback_at=0.;return
            if cmd in ('enable','start','run_operation'):
                if self._recover_stop:raise ValueError('通信恢复后尚未确认电机待机，禁止使能或续跑')
                if self.parameter_queue or self.pending:raise ValueError('请等待参数读取完成')
                if data.get('site_safe') is not True:raise ValueError('请确认电机转动空间安全、急停可用')
                token=str(data.get('client',''))
                if not token or len(token)>100:raise ValueError('控制会话无效')
                if self.enabled_requested and token!=self.owner:raise ValueError('另一页面正在控制电机')
                limits=self.limits();f=self._fresh()
                if 'position_rad' not in f:raise ValueError('请在读取映射范围后重新查询状态')
                self.owner=token;self.heartbeat_at=time.monotonic()
                if cmd=='enable':
                    if self.enabled_requested:raise ValueError('使能请求已发送；请勿重复使能')
                    self._send(self.motor_id,special(0xFC))
                    # Clear any previous target: zero gains, velocity and feedforward.
                    try:self._send(self.motor_id,pack_control(f['position_rad'],0,0,0,0,limits))
                    except Exception:
                        self._stop('初始化失败');raise
                    self.enabled_requested=True;self.last_query=0.;return
                if not self.enabled_requested:raise ValueError('请先显式使能电机')
                if self.command:raise ValueError('请停止当前动作后再启动新动作')
                if cmd=='run_operation':
                    if not f.get('enabled'):raise ValueError('请等待电机反馈确认使能')
                    job=RotationJob(data,limits,f,time.monotonic())
                    pack_control(0,job.velocity,0,job.kd,0,limits)
                    self.operation=job;self.last_stop_reason=None
                    self.command=dict(mode='rotation',position=0,velocity=job.velocity,kp=0,kd=job.kd,
                                      torque=0,started=job.started,seconds=job.seconds)
                    self.last_send=0.;self.event('开始旋转任务：'+job.mode);return
                self.operation=None
                mode=data.get('mode');seconds=number(data.get('duration_s',3))
                if not 0<seconds<=120:raise ValueError('调试时长范围 (0,120] 秒')
                kp=number(data.get('kp',5));kd=number(data.get('kd',.5))
                pos=number(data.get('position_rad',f['position_rad']))
                vel=number(data.get('velocity_rad_s',0));torque=number(data.get('torque_nm',0))
                speed=number(data.get('ramp_speed_rad_s',.2))
                if mode=='position':
                    vel=torque=0
                    if kp<=0 or kd<=0:raise ValueError('位置控制要求 Kp、Kd 大于零')
                    if not 0<speed<=limits['v_max']:raise ValueError('位置斜坡速度超出映射范围')
                elif mode=='velocity':
                    kp=0;pos=0;torque=0
                    if kd<=0:raise ValueError('速度控制要求 Kd 大于零')
                elif mode=='torque':kp=kd=0;pos=vel=0
                else:raise ValueError('控制模式无效')
                pack_control(pos,vel,kp,kd,torque,limits)
                self.command=dict(mode=mode,position=pos,velocity=vel,kp=kp,kd=kd,torque=torque,
                                  speed=speed,start_position=f['position_rad'],started=time.monotonic(),seconds=seconds)
                self.last_send=0.;self.event('已启动 '+mode+' 调试；到时或失联进入待机');return
            raise ValueError('不支持的命令')

    def ingest(self,canid,data):
        if canid!=self.master_id or len(data)!=8:return
        rid=data[3]
        reg=decode_register(data,self.motor_id)
        if reg:
            if self.pending.get(rid,0)>time.monotonic():
                self._recovery_received()
                self.registers[reg[0]]=reg[1];self.pending.pop(rid,None)
                self.event(f'RX 参数 {reg[0]}={reg[1]}')
            return
        try:limits=self.limits()
        except (ValueError,TypeError):limits=None
        feedback=decode_status(data,self.motor_id,limits)
        if feedback:
            self._recovery_received()
            self.feedback=feedback;self.feedback_at=time.monotonic()
            # Log at feedback query rate rather than every high-frequency packet.
            if self.feedback_at-self.last_query<.2:self.event(f'RX {canid:03X} {data.hex(" ")}')

    def tick(self):
        now=time.monotonic()
        if not self.enabled_requested:
            if self.pending and any(deadline<=now for deadline in self.pending.values()):
                self.pending.clear();self.parameter_queue.clear()
                self.event('参数读取超时，已停止后续查询');return
            if self.bus and self.parameter_queue and not self.pending and now-self.parameter_sent_at>=.25:
                rid=self.parameter_queue.popleft();self.pending[rid]=now+2
                self._send(0x7FF,read_register(self.motor_id,rid));self.parameter_sent_at=now
            elif self.bus and not self.parameter_queue and not self.pending and now-self.last_query>.25:
                self._send(0x7FF,read_status(self.motor_id));self.last_query=now
            return
        try:
            f=self._fresh();self.limits()
            if self.command and self.command['mode']=='rc_velocity':
                if (not f.get('enabled') or now-self.feedback_at>.5
                        or max(f['mos_temperature_c'],f['rotor_temperature_c'])>=60
                        or abs(f['torque_nm'])>=self.command['torque_stop_nm']
                        or abs(f['velocity_rad_s'])>self.command['max_rpm']*1.5*6.283185307179586/60):
                    raise ValueError('G11 反馈、温度、扭矩或速度保护停止: '+json.dumps(dict(
                        enabled=f.get('enabled'),age_s=now-self.feedback_at,
                        mos_c=f['mos_temperature_c'],rotor_c=f['rotor_temperature_c'],
                        torque_nm=f['torque_nm'],rpm=f['velocity_rad_s']*60/6.283185307179586)))
            if self.operation and self.operation.running:
                reason=self.operation.observe(f,self.feedback_at,now)
                if reason:self._stop(reason);return
            if now-self.heartbeat_at>1.5:raise ValueError('页面控制心跳失联')
            query_period=.01 if self.command and self.command['mode']=='rc_velocity' else .2
            if now-self.last_query>query_period:
                self._send(0x7FF,read_status(self.motor_id));self.last_query=now
            c=self.command
            if not c:return
            if now-c['started']>=c['seconds']:self._stop('调试时长结束');return
            send_period=.01 if c['mode']=='rc_velocity' else .05
            if now-self.last_send<send_period:return
            pos=c['position']
            if c['mode']=='position':
                delta=pos-c['start_position'];travel=min(abs(delta),c['speed']*(now-c['started']))
                pos=c['start_position']+(travel if delta>=0 else -travel)
            if c['mode']=='rc_velocity':
                step=5*6.283185307179586/60*min(.1,max(0,now-c['ramp_at']))
                delta=c['target_velocity']-c['velocity']
                c['velocity']+=max(-step,min(step,delta))
                c['ramp_at']=now
                self.operation.velocity=c['velocity']
                if self.operation.sign*f['velocity_rad_s']>abs(c['velocity'])+.03:
                    self.operation.assist=0.
                c['torque']=self.operation.control_torque(f,now)
            if c['mode']=='rotation':c['torque']=self.operation.control_torque(f,now)
            self._send(self.motor_id,pack_control(pos,c['velocity'],c['kp'],c['kd'],c['torque'],self.limits()))
            self.last_send=now
        except Exception as exc:self._stop(str(exc))

    def _loop(self):
        while self.alive:
            try:
                with self.lock:
                    self._recovery_poll()
                    bus=self.bus
                frame=bus.recv() if bus else None
                with self.lock:
                    if bus is self.bus:
                        if frame:self.ingest(*frame)
                        self.tick()
                if not bus:time.sleep(.05)
            except Exception as exc:
                with self.lock:
                    if bus is self.bus:
                        self.event('CAN 错误：'+str(exc))
                        if self._recover_wanted:self._recovery_drop('CAN 收发异常：'+str(exc))
                time.sleep(.1)

    def link_state(self):
        try:
            p=subprocess.run(['ip','-j','-details','-statistics','link','show',self.channel],capture_output=True,text=True,timeout=2)
            if p.returncode:raise ValueError(p.stderr.strip())
            d=json.loads(p.stdout)[0];info=d.get('linkinfo',{}).get('info_data',{})
            up='UP' in d.get('flags',[]); bitrate=info.get('bittiming',{}).get('bitrate'); can_state=info.get('state')
            # ERROR-ACTIVE is the normal CAN controller state and must never gate enable.
            # Only BUS-OFF (and interface down / wrong bitrate) is a link fault.
            link_ok=bool(up and bitrate==1000000 and can_state!='BUS-OFF')
            return dict(up=up,state=d.get('operstate'),can_state=can_state,bitrate=bitrate,
                        link_ok=link_ok,statistics=d.get('stats64',{}))
        except Exception as exc:return {'up':False,'link_ok':False,'message':str(exc)}

    def snapshot(self):
        with self.lock:
            try:self.limits();ready=True
            except (ValueError,TypeError):ready=False
            return dict(channel=self.channel,connected=self.bus is not None,motor_id=self.motor_id,master_id=self.master_id,
                        mapping_ready=ready,parameters_reading=bool(self.parameter_queue or self.pending),registers=dict(self.registers),feedback=self.feedback,
                        feedback_age_s=round(time.monotonic()-self.feedback_at,3) if self.feedback else None,
                        enable_requested=self.enabled_requested,active=self.command is not None,
                        mode=self.command['mode'] if self.command else None,control_owner=self.owner,
                        operation=self.operation.snapshot() if self.operation else None,
                        last_stop_reason=self.last_stop_reason,recovery=dict(self.recovery),events=list(self.events))

    def close(self):
        with self.lock:
            self._recover_wanted=False
            if self.bus:
                try:
                    if self.enabled_requested or self.command:self._stop('服务退出')
                finally:self.bus.close();self.bus=None
            self.alive=False

