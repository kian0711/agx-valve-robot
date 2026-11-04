import math
import unittest
from hm_motor_control.rotation import RotationJob

LIMITS={'p_max':12.5,'v_max':45.,'t_max':54.}
def feedback(p=0,t=0,v=0,enabled=True):
    return dict(position_rad=p,torque_nm=t,velocity_rad_s=v,enabled=enabled)
def make(**kw):
    data=dict(finish_mode='valve',rpm=10,direction='positive',duration_s=120,turns=5,torque_stop_nm=2,kd=2)
    data.update(kw);return RotationJob(data,LIMITS,feedback(),10)

class RotationTests(unittest.TestCase):
    def test_torque_stop_both_directions_and_exact_threshold(self):
        for t in (2,-2):
            j=make();self.assertEqual(j.observe(feedback(t=t),10.1,10.1),'达到设定扭矩阈值')
    def test_time_and_turn_limits(self):
        j=make(finish_mode='time',duration_s=1)
        self.assertEqual(j.observe(feedback(),11,11),'达到设定时间')
        j=make(finish_mode='turns',turns=.01)
        self.assertEqual(j.observe(feedback(p=.063,v=.5),10.2,10.2),'达到目标圈数')
    def test_reverse_and_wrap_count(self):
        j=make(direction='negative',finish_mode='turns',turns=1)
        j.last_position=-12.49
        self.assertIsNone(j.observe(feedback(p=12.49,v=-.2),10.1,10.1))
        self.assertAlmostEqual(j.snapshot()['actual_turns'],.02/(2*math.pi))
    def test_valve_backup_limits_do_not_claim_valve_arrival(self):
        j=make(turns=.01)
        self.assertIn('未确认阀门到位',j.observe(feedback(p=.063,v=.5),10.2,10.2))
        j=make(duration_s=1)
        self.assertIn('目标未完成',j.observe(feedback(),11,11))
    def test_stall_reverse_and_jump(self):
        self.assertIn('无实际转动',make().observe(feedback(),15.1,15.1))
        self.assertIn('方向',make().observe(feedback(p=-.15,v=-.5),10.2,10.2))
        self.assertIn('跳变',make().observe(feedback(p=4),10.1,10.1))
    def test_invalid_and_nonfinite_rejected(self):
        for kw in [dict(torque_stop_nm=0),dict(torque_stop_nm=float('nan')),dict(rpm=float('inf')),
                   dict(direction='bad'),dict(duration_s=601),dict(turns=0),dict(kd=0)]:
            with self.assertRaises((ValueError,TypeError)):make(**kw)
    def test_impossible_turn_duration_rejected(self):
        with self.assertRaisesRegex(ValueError,'至少需要'):make(finish_mode='turns',rpm=2,turns=5,duration_s=20)
    def test_integral_bounded_and_directional(self):
        for sign,direction in [(1,'positive'),(-1,'negative')]:
            j=make(direction=direction,rpm=2,torque_stop_nm=6)
            values=[j.control_torque(feedback(),10+i*.05) for i in range(101)]
            self.assertGreater(sign*values[-1],1.)
            self.assertLessEqual(abs(j.assist),2.)
            self.assertTrue(all(abs(b-a)<=.025001 for a,b in zip(values,values[1:])))
            self.assertEqual(make().assist,0.)
    def test_combined_command_bounded(self):
        j=make(torque_stop_nm=.2)
        f=feedback(v=0)
        t=j.control_torque(f,10.1)
        self.assertLessEqual(abs(t+j.kd*(j.velocity-f['velocity_rad_s'])),.160001)
    def test_no_enabled_feedback_is_not_running(self):
        self.assertIn('未保持使能',make().observe(feedback(enabled=False),10.1,10.1))

if __name__=='__main__':unittest.main()
