import time
import unittest
from hm_motor_control.controller import MotorController
from hm_motor_control.protocol import special


class FakeCAN:
    def __init__(self,*args):self.sent=[];self.closed=False
    def send(self,canid,data):self.sent.append((canid,data))
    def recv(self):time.sleep(.01);return None
    def close(self):self.closed=True


class ControllerTests(unittest.TestCase):
    def setUp(self):
        self.c=MotorController(FakeCAN);self.c.alive=False;self.c.worker.join(timeout=.2)
        self.c.link_state=lambda:dict(up=True,bitrate=1000000)
    def tearDown(self):self.c.close()
    def connected(self):self.c.action(dict(cmd='connect'));return self.c.bus
    def ready(self):
        bus=self.connected();self.c.registers={'p_max':12.5,'v_max':30.,'t_max':10.,'can_id':1,'can_master':0}
        self.c.ingest(0,bytes.fromhex('0180008008002021'));return bus
    def enable(self):self.c.action(dict(cmd='enable',client='a',site_safe=True))
    def test_parameter_reads_wait_for_response(self):
        bus=self.connected();self.c.action({'cmd':'read_parameters'})
        self.assertEqual(bus.sent,[])
        self.c.tick();self.assertEqual(len(bus.sent),1)
        self.c.parameter_sent_at-=1;self.c.tick();self.assertEqual(len(bus.sent),1)
        self.c.ingest(0,bytes.fromhex('0100330700000000'))
        self.c.tick();self.assertEqual(len(bus.sent),2)
    def test_parameter_timeout_cancels_queue(self):
        bus=self.connected();self.c.action({'cmd':'read_parameters'});self.c.tick()
        self.c.pending={rid:0 for rid in self.c.pending};self.c.tick()
        self.assertFalse(self.c.pending);self.assertFalse(self.c.parameter_queue)
        self.assertEqual(len(bus.sent),1)
    def test_enabled_feedback_does_not_stop_but_fault_does(self):
        bus=self.ready();self.enable()
        self.c.ingest(0,bytes.fromhex('11727f7ff7ff1e1e'));self.c.tick()
        self.assertTrue(self.c.enabled_requested)
        self.assertNotEqual(bus.sent[-1],(1,special(0xFD)))
        self.c.ingest(0,bytes.fromhex('21727f7ff7ff1e1e'));self.c.tick()
        self.assertFalse(self.c.enabled_requested)
        self.assertEqual(bus.sent[-1],(1,special(0xFD)))
    def start_job(self, **kw):
        self.c.ingest(0,bytes.fromhex('1180008008002021'))
        data=dict(cmd='run_operation',client='a',site_safe=True,finish_mode='valve',rpm=10,
                  direction='positive',duration_s=120,turns=5,torque_stop_nm=2,kd=2)
        data.update(kw);self.c.action(data)
    def test_job_torque_stops_before_next_control_frame(self):
        bus=self.ready();self.enable();self.start_job()
        self.c.feedback['torque_nm']=-2
        count=len(bus.sent);self.c.tick()
        self.assertEqual(bus.sent[count:],[(1,special(0xFD))])
        self.assertEqual(self.c.snapshot()['operation']['stop_reason'],'达到设定扭矩阈值')
        self.assertFalse(self.c.command)
    def test_job_invalid_input_does_not_send_or_start(self):
        bus=self.ready();self.enable();count=len(bus.sent)
        with self.assertRaises(ValueError):self.start_job(torque_stop_nm=0)
        self.assertEqual(len(bus.sent),count);self.assertIsNone(self.c.command)
    def test_job_stale_feedback_stops_and_preserves_reason(self):
        bus=self.ready();self.enable();self.start_job();self.c.feedback_at-=2;self.c.tick()
        self.assertEqual(bus.sent[-1],(1,special(0xFD)))
        self.assertIn('反馈过期',self.c.snapshot()['operation']['stop_reason'])
    def test_late_register_reply_is_not_position_feedback(self):
        self.ready();before=self.c.feedback.copy()
        self.c.ingest(0,bytes.fromhex('010033510000803f'))
        self.assertEqual(self.c.feedback,before)
    def test_connect_never_transmits(self):self.assertEqual(self.connected().sent,[])
    def test_repeated_connect_keeps_existing_session_without_transmitting(self):
        bus=self.connected()
        self.c.action(dict(cmd='connect',motor_id=1,master_id=0))
        self.assertIs(self.c.bus,bus)
        self.assertEqual(bus.sent,[])
        with self.assertRaises(ValueError):
            self.c.action(dict(cmd='connect',motor_id=2,master_id=0))
        self.assertIs(self.c.bus,bus)
    def test_reconnect_replaces_listener_without_motor_command(self):
        old=self.ready()
        self.c.action(dict(cmd='reconnect',motor_id=1,master_id=0))
        self.assertTrue(old.closed)
        self.assertIsNot(self.c.bus,old)
        self.assertEqual(self.c.bus.sent,[])
        self.assertEqual(self.c.registers,{})
        self.assertIsNone(self.c.feedback)
    def test_reconnect_refuses_enabled_motor_without_changing_session(self):
        old=self.ready();self.enable();sent=list(old.sent)
        with self.assertRaisesRegex(ValueError,'禁止重连'):
            self.c.action(dict(cmd='reconnect'))
        self.assertIs(self.c.bus,old)
        self.assertFalse(old.closed)
        self.assertEqual(old.sent,sent)
    def test_can0_is_forbidden(self):
        with self.assertRaises(ValueError):self.c.action(dict(cmd='connect',channel='can0'))
    def test_motor_mapping_is_required(self):
        bus=self.connected()
        with self.assertRaises(ValueError):self.enable()
        self.assertEqual(bus.sent,[])
    def test_enable_is_explicit_and_initializes_neutral_command(self):
        bus=self.ready();self.enable();self.assertEqual(bus.sent[0],(1,special(0xFC)))
        self.assertEqual(len(bus.sent),2);self.assertTrue(self.c.enabled_requested)
    def test_lost_page_heartbeat_sends_standby(self):
        bus=self.ready();self.enable();self.c.heartbeat_at-=2;self.c.tick()
        self.assertEqual(bus.sent[-1],(1,special(0xFD)));self.assertFalse(self.c.enabled_requested)
    def test_old_feedback_and_fault_stop(self):
        bus=self.ready();self.enable();self.c.feedback_at-=2;self.c.tick()
        self.assertEqual(bus.sent[-1],(1,special(0xFD)))
    def test_stop_remains_available_and_clears_motion(self):
        bus=self.ready();self.enable();self.c.action(dict(cmd='stop'))
        self.assertFalse(self.c.enabled_requested);self.assertIsNone(self.c.command)
    def test_invalid_target_does_not_transmit_control(self):
        bus=self.ready();self.enable();count=len(bus.sent)
        with self.assertRaises(ValueError):self.c.action(dict(cmd='start',mode='position',client='a',site_safe=True,position_rad=20))
        self.assertEqual(len(bus.sent),count)
    def test_position_ramp_and_timeout(self):
        bus=self.ready();self.enable()
        self.c.action(dict(cmd='start',mode='position',client='a',site_safe=True,position_rad=.2,duration_s=1))
        self.c.tick();self.assertTrue(self.c.command)
        self.c.command['started']-=2;self.c.tick()
        self.assertEqual(bus.sent[-1],(1,special(0xFD)))
    def test_old_socket_failure_does_not_stop_new_session(self):
        old=self.connected();new=FakeCAN();command={'mode':'position'}
        def recv():
            self.c.bus=new;self.c.command=command;self.c.alive=False
            raise OSError('closed old socket')
        old.recv=recv;self.c.alive=True;self.c._loop()
        self.assertIs(self.c.command,command);self.assertEqual(new.sent,[])
        self.c.command=None
    def test_current_socket_failure_requests_standby(self):
        bus=self.ready();self.enable()
        def recv():
            self.c.alive=False
            raise OSError('receive failed')
        bus.recv=recv;self.c.alive=True;self.c._loop()
        self.assertEqual(bus.sent[-1],(1,special(0xFD)))
        self.assertFalse(self.c.enabled_requested)
    def test_zero_is_not_implicit_and_requires_standby(self):
        bus=self.ready()
        with self.assertRaises(ValueError):self.c.action(dict(cmd='zero'))
        self.assertEqual(bus.sent,[])
        self.enable()
        with self.assertRaises(ValueError):self.c.action(dict(cmd='zero',confirmed=True))


if __name__=='__main__':unittest.main()
