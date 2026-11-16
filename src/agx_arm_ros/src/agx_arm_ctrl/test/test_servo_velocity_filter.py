import ast
from pathlib import Path
from types import SimpleNamespace as S
import pytest
from agx_arm_ctrl.servo_velocity_filter import ServoVelocityFilter
from agx_arm_ctrl.rolling_segment import RollingSegment
from agx_arm_ctrl.servo_guard import validate_servo_stream_setpoint, anchored_servo_stream_target, CONTINUOUS_FEEDBACK_LEASH_RAD


def test_vector_ratio_bounds_convergence_and_zero_reset():
    f=ServoVelocityFilter(3)
    for i in range(200):
        v=f.update([.1,-.2,.3],[.01,.03,.02][i%3])
        assert 0<=v[0]<=.1 and -.2<=v[1]<=0 and 0<=v[2]<=.3
        assert v==pytest.approx([v[0],-2*v[0],3*v[0]])
    assert v==pytest.approx([.1,-.2,.3])
    assert f.update([0.,0.,0.],.02)==[0.,0.,0.]
    assert f.first==f.second==[0.,0.,0.]


@pytest.mark.parametrize('v,dt', [([float('nan')],.02),([.1],0),([.1],.201),([.1,.2],.02)])
def test_invalid_input_preserves_state(v,dt):
    f=ServoVelocityFilter(1);f.update([.1],.02)
    before=(f.first[:],f.second[:])
    with pytest.raises(ValueError):f.update(v,dt)
    assert (f.first,f.second)==before


def test_alternating_spike_attenuation():
    f=ServoVelocityFilter(1);out=[]
    for i in range(200):out.append(f.update([.1 if i%2 else -.1],.02)[0])
    assert max(abs(x) for x in out[50:])<.01


def callback():
    path=Path(__file__).resolve().parents[1]/'agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    tree=ast.parse(path.read_text())
    fn=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_servo_trajectory')
    ns=dict(time=S(monotonic=lambda:.02),validate_servo_stream_setpoint=validate_servo_stream_setpoint,
            anchored_servo_stream_target=anchored_servo_stream_target,RollingSegment=RollingSegment,
            CONTINUOUS_FEEDBACK_LEASH_RAD=CONTINUOUS_FEEDBACK_LEASH_RAD)
    exec(compile(ast.Module(body=[fn],type_ignores=[]),str(path),'exec'),ns)
    return ns[fn.name]


def node():
    names=[f'joint{i}' for i in range(1,8)]
    n=S(servo_active=True,drag_teach_active=False,servo_lease_at=0.,servo_packet_at=0.,
        arm_joint_names=names,arm_limits=dict.fromkeys(names,(-1.,1.)),
        arm_velocity_limits=dict.fromkeys(names,1.),servo_diagnostics={'start_q':[0.]*7},
        servo_velocity_filter=ServoVelocityFilter(7),servo_segment=None,halted=[])
    n._halt_servo=n.halted.append
    n.agx_arm=S(get_joint_angles=lambda:S(hz=100,msg=[0.]*7),get_arm_status=lambda:S(hz=100,msg=S(arm_status=0)))
    return n


def message(names,velocities):
    return S(joint_names=names,header=S(stamp=S(sec=0,nanosec=0)),points=[S(
        positions=[0.]*7,velocities=velocities,time_from_start=S(sec=0,nanosec=20000000))])


def test_message_order_does_not_change_filter_or_target():
    a=node();b=node();v=[.001*i for i in range(1,8)]
    callback()(a,message(a.arm_joint_names,v))
    callback()(b,message(b.arm_joint_names[::-1],v[::-1]))
    assert not a.halted and not b.halted
    assert a.servo_diagnostics['last_segment_target_q']==pytest.approx(b.servo_diagnostics['last_segment_target_q'])
    assert a.servo_velocity_filter.second==b.servo_velocity_filter.second


def test_raw_invalid_velocity_cannot_be_hidden_by_filter():
    n=node();callback()(n,message(n.arm_joint_names,[100.]*7))
    assert n.halted and n.servo_segment is None
    assert n.servo_velocity_filter.second==[0.]*7


def test_coherent_reversal_discards_old_sign_memory_on_first_frame():
    f=ServoVelocityFilter(3)
    for _ in range(100):f.update([.1,-.2,.3],.02)
    result=f.update([-.1,.2,-.3],.02)
    assert result[0]<0 and result[1]>0 and result[2]<0
    assert f.reversals==1
    assert result==pytest.approx([result[0],-2*result[0],3*result[0]])


def test_positive_and_negative_step_responses_are_symmetric_after_neutral():
    a,b=ServoVelocityFilter(2),ServoVelocityFilter(2)
    for i in range(100):
        dt=[.01,.02,.03][i%3]
        assert a.update([.2,-.1],dt)==pytest.approx([-v for v in b.update([-.2,.1],dt)])
    a.update([0,0],.02);b.update([0,0],.02)
    for _ in range(20):assert a.update([-.2,.1],.02)==pytest.approx([-v for v in b.update([.2,-.1],.02)])
