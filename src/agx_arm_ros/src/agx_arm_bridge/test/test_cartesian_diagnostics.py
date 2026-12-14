"""No hardware: rejected plans stay rejected and identify the planned limit."""
import math
from types import SimpleNamespace as NS
from unittest.mock import Mock
import pytest
from agx_arm_bridge.cartesian_diagnostics import checked_fraction, cartesian_failure
from agx_arm_bridge.arm_bridge import Bridge, JOINT_LIMITS


def response(fraction=.82, code=1, positions=None):
    names=list(JOINT_LIMITS)
    values=positions if positions is not None else [sum(JOINT_LIMITS[n])/2 for n in names]
    return NS(fraction=fraction, error_code=NS(val=code),
              solution=NS(joint_trajectory=NS(joint_names=names,
                  points=[NS(positions=values)])))


@pytest.mark.parametrize('value',[float('nan'),float('inf'),-float('inf'),-.01,1.01,True,None,'1'])
def test_invalid_fraction_rejected(value):
    with pytest.raises(ValueError, match='比例无效'):
        checked_fraction(value)


@pytest.mark.parametrize('joint',list(JOINT_LIMITS))
@pytest.mark.parametrize('side',[0,1])
def test_each_joint_limit_is_reported_as_planned_not_measured(joint,side):
    res=response();names=res.solution.joint_trajectory.joint_names
    res.solution.joint_trajectory.points[-1].positions[names.index(joint)]=JOINT_LIMITS[joint][side]
    detail=cartesian_failure(res,JOINT_LIMITS)
    assert detail['kind']=='planned_joint_limit'
    assert detail['near_limits']==[{'joint':joint,'side':'下限' if side==0 else '上限',
        'planned_deg':round(math.degrees(JOINT_LIMITS[joint][side]),2),
        'limit_deg':round(math.degrees(JOINT_LIMITS[joint][side]),2),'margin_deg':0.}]
    assert '规划止于' in detail['message'] and '未执行运动' in detail['message']
    assert '82%' in detail['message'] and '错误码 1' not in detail['message']


def test_unknown_partial_reason_does_not_invent_collision_or_limit():
    detail=cartesian_failure(response(),JOINT_LIMITS)
    assert detail['near_limits']==[] and detail['kind']=='partial_path'
    assert '未全部可达' in detail['message'] and '限位' not in detail['message']


def test_empty_ik_failure_remains_an_error():
    res=response(0.,-31);res.solution.joint_trajectory.points=[]
    detail=cartesian_failure(res,JOINT_LIMITS)
    assert detail['kind']=='planner_error' and '代码 -31' in detail['message']


@pytest.mark.parametrize('fraction',[float('nan'),float('inf'),-.1,1.1,.82])
def test_failed_plan_cannot_leave_a_stale_executable_plan(fraction):
    rig=NS(operation_generation=2,busy='planning',hold_active=False,hold_seq=0,
           hold_terminal_segment=True,emit=Mock(),plan=object(),plan_seq=4,
           xyz_active=True,xyz_operation={},execute_plan=Mock())
    res=response(fraction)
    if fraction==.82:res.solution.joint_trajectory.points[-1].positions[5]=.95
    Bridge._plan_result(rig,NS(result=lambda:res),5,{},2)
    assert rig.plan is None and rig.plan_seq is None
    assert rig.last_plan_error and rig.emit.call_args.args[0]['ok'] is False
    rig.execute_plan.assert_not_called()
    if fraction==.82:
        assert rig.xyz_operation['planning_failure']['near_limits'][0]['joint']=='joint6'


def test_cancelled_generation_is_not_replaced_by_late_result():
    rig=NS(operation_generation=3,busy=None,emit=Mock(),plan=None)
    future=NS(result=Mock(side_effect=AssertionError('stale response consumed')))
    Bridge._plan_result(rig,future,5,{},2)
    future.result.assert_not_called();rig.emit.assert_not_called()
