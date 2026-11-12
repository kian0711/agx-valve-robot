"""Field Servo integration checks with pure functions and fake service clients."""
import ast
import math
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from source_layout import source_file
from agx_arm_ctrl.servo_guard import anchored_servo_stream_target as anchored
from agx_arm_ctrl.servo_guard import validate_servo_stream_setpoint as bounded


def test_anchored_target_integrates_command_and_still_obeys_guard():
    first = anchored(['j'], [.02], {'j':0.}, None, None, .02)
    assert first == pytest.approx([.0004])
    second = anchored(['j'], [.02], {'j':0.}, {'j':first[0]}, .02, .02)
    assert second == pytest.approx([.0008])
    assert bounded(['j'],second,[.02],{'j':0.},{'j':(-1.,1.)},.02,
                   {'j':first[0]},.02,{'j':.1}) == pytest.approx(second)
    with pytest.raises(ValueError):
        bounded(['j'],second,[.2],{'j':0.},{'j':(-1.,1.)},.02,
                velocity_limits={'j':.1})


@pytest.mark.parametrize('elapsed',[None,0.,-.01,.201,float('nan'),float('inf')])
def test_anchored_invalid_timing_rejected(elapsed):
    with pytest.raises(ValueError):
        anchored(['j'],[.01],{'j':0.},{'j':0.},elapsed,.02)


def extracted(name, file):
    tree = ast.parse(source_file(file).read_text())
    return next(x for x in ast.walk(tree) if isinstance(x,ast.FunctionDef) and x.name==name)


@pytest.mark.parametrize('servo_only',[False,True])
def test_bridge_stop_preserves_planned_cancel_and_servo_separation(servo_only):
    method = extracted('_stop','arm_bridge')
    scope = {'Bool':Mock(),'SetBool':Mock(),'Empty':Mock(),'CancelGoal':Mock(),'emit':Mock()}
    exec(compile(ast.Module(body=[method],type_ignores=[]),'stop','exec'),scope)
    arm = NS(emit=scope['emit'],xyz_verification_lease=Mock(),operation_generation=0,hold_active=True,
             hold_seq=1,_hold_gripper=Mock(),goal_handle=Mock(),stop_futures=[],
             arm_controller_cancel=Mock(),gate_service=Mock(),stop_service=Mock())
    goal = arm.goal_handle
    scope['_stop'](arm,servo_only=servo_only)
    assert goal.cancel_goal_async.call_count == int(not servo_only)
    for service in [arm.arm_controller_cancel,arm.gate_service,arm.stop_service]:
        assert service.call_async.call_count == int(not servo_only)
    assert not arm.hold_active
    arm.xyz_verification_lease.publish.assert_called_once()


def test_continuous_stop_closes_driver_pauses_servo_and_requires_verification():
    class Base:
        def _stop(self,message,**kwargs):
            self.base_stop=(message,kwargs)
    method = extracted('_stop','continuous_jog')
    cls = ast.ClassDef(name='Harness',bases=[ast.Name(id='Base',ctx=ast.Load())],
                       keywords=[],body=[method],decorator_list=[])
    scope={'Base':Base,'time':NS(monotonic=lambda:1.),'math':math,
           'SetBool':Mock(),'Trigger':Mock()}
    exec(compile(ast.fix_missing_locations(ast.Module(body=[cls],type_ignores=[])),
                 'continuous-stop','exec'),scope)
    arm=scope['Harness']()
    for k,v in dict(continuous_active=True,continuous_starting=False,
                    continuous_report={},hold_started_at=0.,joints=None,
                    stop_futures=[],servo_driver=Mock(),servo_pause=Mock(),
                    _zero_velocity=Mock()).items():setattr(arm,k,v)
    arm._stop('release')
    arm._zero_velocity.assert_called_once()
    arm.servo_driver.call_async.assert_called_once()
    arm.servo_pause.call_async.assert_called_once()
    assert arm.stop_verifying and arm.base_stop[1]=={'servo_only':True}


def test_retreat_admission_bound_is_not_relaxed():
    from agx_arm_bridge.limit_recovery import MAX_RECOVERY_EXCESS
    from agx_arm_bridge.limit_recovery import retreat_target,validate_retreat_path
    from agx_arm_bridge.arm_bridge import JOINT_LIMITS
    assert MAX_RECOVERY_EXCESS == .002
    actual=dict.fromkeys(JOINT_LIMITS,0.)
    actual['joint2']=JOINT_LIMITS['joint2'][0]-.003
    target=retreat_target(actual,JOINT_LIMITS)
    trajectory=NS(joint_names=list(actual),points=[NS(positions=list(actual.values())),
                                                  NS(positions=list(target.values()))])
    with pytest.raises(ValueError,match='自动回退范围'):
        validate_retreat_path(trajectory,actual,target)


@pytest.mark.parametrize('velocity',[.02,.2,float('nan')])
def test_driver_validates_raw_and_integrated_targets_before_sdk_output(velocity):
    import time
    import agx_arm_ctrl.servo_guard as guard
    path=Path(__file__).resolve().parents[2]/'agx_arm_ctrl/agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    tree=ast.parse(path.read_text())
    method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_servo_trajectory')
    checked=Mock(wraps=guard.validate_servo_stream_setpoint)
    integrated=Mock(wraps=guard.anchored_servo_stream_target)
    scope={'time':NS(monotonic=lambda:1.),'validate_servo_stream_setpoint':checked,
           'anchored_servo_stream_target':integrated,
           'CONTINUOUS_FEEDBACK_LEASH_RAD':guard.CONTINUOUS_FEEDBACK_LEASH_RAD}
    exec(compile(ast.Module(body=[method],type_ignores=[]),'driver-stream','exec'),scope)
    from agx_arm_ctrl.rolling_segment import RollingSegment
    from agx_arm_ctrl.servo_velocity_filter import ServoVelocityFilter
    scope['RollingSegment'] = RollingSegment
    sdk=Mock()
    sdk.get_joint_angles.return_value=NS(msg=[0.],hz=20)
    sdk.get_arm_status.return_value=NS(msg=NS(arm_status=0,ctrl_mode=1),hz=20)
    arm=NS(servo_active=True,drag_teach_active=False,servo_lease_at=1.,
           servo_packet_at=1.,agx_arm=sdk,arm_joint_names=['j'],
           arm_limits={'j':(-1.,1.)},arm_velocity_limits={'j':.1},
           servo_diagnostics={'start_q':[0.]},_halt_servo=Mock(),
           servo_velocity_filter=ServoVelocityFilter(1),servo_segment=None)
    point=NS(positions=[.0004],velocities=[velocity],
             time_from_start=NS(sec=0,nanosec=20000000))
    scope['_servo_trajectory'](arm,NS(points=[point],joint_names=['j'],
                                     header=NS(stamp=NS(sec=0,nanosec=0))))
    if math.isfinite(velocity) and velocity<=.1:
        assert checked.call_count==2
        # The validated trajectory updates the C2 segment. Only the dedicated
        # sampling timer may send SDK targets, never the network callback.
        sdk.move_j.assert_not_called()
        assert arm.servo_segment is not None
        assert 0 < arm.servo_diagnostics['filtered_velocity'][0] <= velocity
        arm._halt_servo.assert_not_called()
    else:
        arm._halt_servo.assert_called_once()
        sdk.move_j.assert_not_called()
        integrated.assert_not_called()
    sdk.move_js.assert_not_called()


@pytest.mark.parametrize('failed_feedback',[False,True])
def test_driver_gate_checks_feedback_before_changing_sdk_mode(failed_feedback):
    path=Path(__file__).resolve().parents[2]/'agx_arm_ctrl/agx_arm_ctrl/agx_arm_ctrl_single_node.py'
    tree=ast.parse(path.read_text())
    method=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='_servo_gate')
    from agx_arm_ctrl.servo_velocity_filter import ServoVelocityFilter
    scope={'time':NS(monotonic=lambda:1.,time=lambda:1.), 'ServoVelocityFilter':ServoVelocityFilter}
    exec(compile(ast.Module(body=[method],type_ignores=[]),'driver-gate','exec'),scope)
    sdk=Mock()
    sdk.get_arm_status.return_value=NS(hz=20,msg=NS(arm_status=0))
    sdk.get_joint_angles.return_value=None if failed_feedback else NS(hz=20,msg=[0.])
    arm=NS(drag_teach_active=False,_check_arm_ready=lambda:True,agx_arm=sdk,
           speed_percent=100,servo_active=False,arm_joint_names=['j'])
    response=scope['_servo_gate'](arm,NS(data=True),NS())
    assert response.success is not failed_feedback
    assert arm.servo_active is not failed_feedback
    if failed_feedback:
        sdk.set_motion_mode.assert_not_called()
        sdk.set_auto_set_motion_mode_enabled.assert_not_called()
    else:
        sdk.set_motion_mode.assert_called_once_with('j')
        sdk.set_auto_set_motion_mode_enabled.assert_called_once_with(False)
