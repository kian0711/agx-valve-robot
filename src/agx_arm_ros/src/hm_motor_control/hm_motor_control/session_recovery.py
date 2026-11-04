"""Read-only session recovery. Never resume or enable a previous motor job."""
import socket
import time
from pathlib import Path
from .protocol import REGISTERS, special

class SessionRecovery:
    def _recovery_init(self):
        self.recovery={'phase':'idle','attempts':0,'reason':'','rx_packets':None,'tx_packets':None}
        self._recover_wanted=False;self._recover_next=0.;self._recover_check=0.
        self._recover_rx_at=0.;self._recover_stop=False

    def _recovery_connected(self):
        self._recover_wanted=True;self._recover_rx_at=time.monotonic()
        self.recovery.update(phase='checking',reason='等待新会话反馈并核对参数')

    def _recovery_received(self):
        self._recover_rx_at=time.monotonic()

    def _recovery_drop(self,reason):
        was_active=bool(self.enabled_requested or self.command)
        self._recover_stop=self._recover_stop or was_active
        # Always disarm before any I/O; a failed stop must never leave a runnable job.
        self.enabled_requested=False;self.command=None;self.owner=None
        if self.operation and self.operation.running:self.operation.finish(reason,time.monotonic())
        if was_active:self.last_stop_reason=reason
        old=self.bus;self.bus=None
        if old:
            if was_active:
                try:old.send(self.motor_id,special(0xFD))
                except Exception:pass
            try:old.close()
            except Exception:pass
        self.parameter_queue.clear();self.pending.clear();self.registers={}
        self.feedback=None;self.feedback_at=0.
        self.recovery.update(phase='waiting',reason=reason)
        self._recover_next=time.monotonic()+1.
        self.event('通信中断，已清除使能和旧任务；只读恢复：'+reason)

    def _recovery_poll(self):
        if not self._recover_wanted:return
        now=time.monotonic()
        # Active jobs retain the existing 0.8 s feedback bound, including failed TX.
        if self.bus and (self.enabled_requested or self.command) and (not self.feedback or now-self.feedback_at>.8):
            self._recovery_drop('电机反馈失联，任务取消');return
        if now<self._recover_check:return
        self._recover_check=now+.5
        if self.bus:
            index=getattr(self.bus,'interface_index',None)
            if index is not None:
                try:
                    if socket.if_nametoindex(self.channel)!=index:
                        self._recovery_drop('CAN 接口已重新枚举');return
                except OSError:
                    self._recovery_drop('CAN 接口已移除');return
            for name in ('rx','tx'):
                try:self.recovery[name+'_packets']=int((Path('/sys/class/net')/self.channel/'statistics'/(name+'_packets')).read_text())
                except (OSError,ValueError):pass
            if now-self._recover_rx_at>3.:
                self._recovery_drop('连续 3 秒无有效回包，检查收发停滞');return
            try:
                self.limits()
                if self.feedback and now-self.feedback_at<.8:
                    if self._recover_stop:
                        if self.feedback.get('enabled'):
                            self._send(self.motor_id,special(0xFD));return
                        self._recover_stop=False
                    self.recovery.update(phase='ready',attempts=0,reason='实时反馈和参数已恢复；保持手动使能')
            except (ValueError,TypeError):pass
            return
        if now<self._recover_next:return
        self.recovery['attempts']+=1
        try:
            link=self.link_state()
            if not (link.get('up') and link.get('bitrate')==1000000 and link.get('can_state')!='BUS-OFF'):
                raise ValueError('等待 CAN 接口恢复为 1 Mbps')
            self.bus=self.factory(self.channel,self.master_id)
            # If standby failed during loss, retry STOP only before querying.
            if self._recover_stop:self._send(self.motor_id,special(0xFD))
            self._recovery_connected();self.last_query=0.;self.parameter_sent_at=0.
            self.parameter_queue.extend(REGISTERS)
            self.event('已重建只读会话，重新读取参数；未使能、旧任务不续跑')
        except Exception as exc:
            if self.bus:
                try:self.bus.close()
                except Exception:pass
            self.bus=None
            self.recovery.update(phase='waiting',reason=str(exc))
            self._recover_next=now+min(30.,2**min(self.recovery['attempts'],5))
