import time
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from hm_motor_control.controller import MotorController
from hm_motor_control.site_config import HMSite
from hm_motor_control.protocol import special

class Bus:
    def __init__(self,*args):self.sent=[];self.closed=False;self.fail=False
    def send(self,cid,data):
        if self.fail:raise OSError('USB gone')
        self.sent.append((cid,data))
    def recv(self):return None
    def close(self):self.closed=True

@pytest.fixture
def c(monkeypatch):
    monkeypatch.setattr('threading.Thread.start',lambda self:None)
    obj=MotorController(Bus,site=HMSite('can2','0c72','0011',1,'can0'))
    obj.link_state=lambda:dict(up=True,bitrate=1000000,can_state='ERROR-ACTIVE')
    obj.action({'cmd':'connect'})
    yield obj
    obj.close()

def test_loss_disarms_even_if_stop_cannot_be_sent(c):
    old=c.bus;old.fail=True;c.enabled_requested=True;c.command={'mode':'rotation'};c.owner='old'
    job=SimpleNamespace(running=True,finish=Mock());c.operation=job
    c._recovery_drop('USB removed')
    assert not c.enabled_requested and c.command is None and c.owner is None and c.bus is None
    job.finish.assert_called_once();assert old.closed and c._recover_stop

def test_readonly_reopen_rereads_parameters_without_enable(c):
    c._recovery_drop('stale');c._recover_next=0;c._recover_check=0;c._recovery_poll()
    assert c.bus is not None and c.parameter_queue
    assert not c.enabled_requested and c.command is None and c.owner is None
    c.tick();assert c.bus.sent and all(cid==0x7ff for cid,data in c.bus.sent)
    assert all(data!=special(0xfc) for cid,data in c.bus.sent)

def test_disconnect_cancels_automatic_recovery(c):
    c.action({'cmd':'disconnect'});c._recover_next=0;c._recover_check=0;c._recovery_poll()
    assert c.bus is None and not c._recover_wanted

def test_interface_generation_change_drops_old_socket(c,monkeypatch):
    c.bus.interface_index=9;monkeypatch.setattr('socket.if_nametoindex',lambda _:10)
    old=c.bus;c._recovery_poll();assert old.closed and c.bus is None

def test_missing_feedback_triggers_recovery(c):
    c._recover_rx_at=time.monotonic()-4;c._recovery_poll()
    assert c.bus is None and c.recovery['phase']=='waiting'

def test_parameter_responses_keep_session_alive(c):
    c._recover_rx_at=time.monotonic()-4;c._recovery_received();c._recovery_poll()
    assert c.bus is not None

def test_unconfirmed_stop_blocks_enable(c):
    c._recover_stop=True
    with pytest.raises(ValueError,match='尚未确认电机待机'):c.action({'cmd':'enable','site_safe':True,'client':'x'})

def test_active_feedback_loss_cancels_job_without_waiting_three_seconds(c):
    c.enabled_requested=True;c.command={'mode':'rotation'};c.feedback={'enabled':True};c.feedback_at=time.monotonic()-1
    c._recovery_poll();assert c.command is None and not c.enabled_requested and c.bus is None

def test_failed_reconnect_is_bounded_by_backoff(c):
    c._recovery_drop('gone');c.link_state=lambda:dict(up=False)
    c._recover_next=0;c._recover_check=0;c._recovery_poll()
    count=c.recovery['attempts'];c._recover_check=0;c._recovery_poll()
    assert c.recovery['attempts']==count and c.bus is None
