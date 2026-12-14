"""Operator-confirmed staged motion: no robot commands or ROS nodes in tests."""
from types import SimpleNamespace as NS
from unittest.mock import Mock
import copy
import pytest
from agx_task_workflow.prepared_rotation import PreparedRotation
from agx_task_workflow.dog_ops_bridge import DogOpsBridge


def fixture(action='prepare_base_x_minus90'):
    first=NS(poll=Mock(return_value=None),send_signal=Mock(),message='')
    second=NS(poll=Mock(return_value=None),send_signal=Mock(),verified=Mock(return_value=True),message='')
    return_factory=Mock(return_value=first);rotation_factory=Mock(return_value=second)
    arm=NS(snapshot=Mock(return_value={}))
    recovery={};guard=Mock()
    process=PreparedRotation(arm,action,recovery,guard,return_factory=return_factory,rotation_factory=rotation_factory)
    snapshot={'execution_ready':True,'telemetry':{'fresh':True,'error':0,
        'joints':dict(process.target),'velocity':[0.]*7},'saved_pose':{'phase':'done'}}
    arm.snapshot.return_value=snapshot
    return NS(process=process,first=first,second=second,arm=arm,recovery=recovery,guard=guard,
              returning=return_factory,rotating=rotation_factory,snapshot=snapshot)


@pytest.mark.parametrize('action,target',[('prepare_base_x90','relative_base_x90'),('prepare_base_x_minus90','relative_base_x_minus90')])
def test_two_stages_require_real_preparation_and_never_repeat(action,target):
    f=fixture(action)
    assert f.returning.call_args.args[1:3]==('handle_horizontal',4.)
    assert f.process.poll() is None;f.rotating.assert_not_called()
    f.first.poll.return_value=0
    assert f.process.poll() is None
    assert f.rotating.call_args.args[1]==target and f.recovery['stage']=='rotating'
    assert f.process.poll() is None
    assert f.rotating.call_count==1 and f.returning.call_count==1
    f.second.poll.return_value=0
    assert f.process.poll()==0 and f.process.verified(f.snapshot)
    assert f.process.poll()==0 and f.rotating.call_count==1


@pytest.mark.parametrize('bad',['stale','moving','wrong_position','busy','fault','not_ready','invalid_velocity'])
def test_done_without_fresh_stationary_arrival_never_starts_rotation(bad,monkeypatch):
    f=fixture();f.first.poll.return_value=0;t=f.snapshot['telemetry']
    if bad=='stale':t['fresh']=False
    if bad=='moving':t['velocity'][0]=.02
    if bad=='wrong_position':t['joints']['joint4']+=.01
    if bad=='busy':t['controller_active']=True
    if bad=='fault':t['error']=1
    if bad=='not_ready':f.snapshot['execution_ready']=False
    if bad=='invalid_velocity':t['velocity'][0]=float('nan')
    clock=[10.];monkeypatch.setattr('agx_task_workflow.prepared_rotation.time.monotonic',lambda:clock[0])
    assert f.process.poll() is None
    clock[0]=12.1;assert f.process.poll()==1
    f.rotating.assert_not_called();f.first.send_signal.assert_called_once()
    assert not f.process.verified(f.snapshot)


@pytest.mark.parametrize('reason',['已取消','操作端断联','底盘急停状态变化'])
def test_guard_failure_at_boundary_forbids_second_stage(reason):
    f=fixture();f.first.poll.return_value=0;f.guard.side_effect=ValueError(reason)
    assert f.process.poll()==1 and reason in f.process.message
    f.rotating.assert_not_called()
    f.guard.side_effect=None
    assert f.process.poll()==1;f.rotating.assert_not_called()


def test_explicit_stop_latches_even_if_first_stage_later_reports_done():
    f=fixture();f.process.send_signal(None);f.first.poll.return_value=0
    assert f.process.poll()==1;f.rotating.assert_not_called()


def test_failed_first_plan_does_not_rotate():
    f=fixture();f.first.poll.return_value=1;f.snapshot['saved_pose']['message']='准备路径碰撞'
    assert f.process.poll()==1 and '准备路径碰撞' in f.process.message
    f.rotating.assert_not_called()


def test_failed_second_plan_does_not_restart_preparation():
    f=fixture();f.first.poll.return_value=0;f.process.poll()
    f.second.poll.return_value=1;f.second.message='joint6 上限'
    assert f.process.poll()==1 and '旋转段失败' in f.process.message
    f.process.poll();assert f.returning.call_count==1 and f.rotating.call_count==1


def test_second_stage_requires_final_real_feedback():
    f=fixture();f.first.poll.return_value=0;f.process.poll()
    f.second.poll.return_value=0;f.second.verified.return_value=False
    assert f.process.poll()==1 and not f.process.verified(f.snapshot)


@pytest.mark.parametrize('action',['prepare_base_x90','prepare_base_x_minus90'])
def test_both_stages_require_operator_heartbeat(action,monkeypatch):
    import threading
    monkeypatch.setattr('agx_task_workflow.dog_ops_bridge.time.monotonic',lambda:10.)
    rig=NS(recovery={'client':'x','seq':1,'pose_id':action},_recovery_cancelled={},
           _recovery_cancel=threading.Event(),_recovery_seen=8.)
    with pytest.raises(ValueError,match='断联'):DogOpsBridge._check_recovery_session(rig)
    assert rig._recovery_cancel.is_set()


def test_already_prepared_skips_zero_length_return_but_keeps_guard():
    f=fixture();returning=Mock();rotating=Mock(return_value=f.second)
    process=PreparedRotation(f.arm,'prepare_base_x_minus90',{},f.guard,
        return_factory=returning,rotation_factory=rotating)
    returning.assert_not_called();rotating.assert_not_called()
    assert process.poll() is None;rotating.assert_called_once()


def test_stop_before_already_prepared_transition_never_rotates():
    f=fixture();rotating=Mock()
    process=PreparedRotation(f.arm,'prepare_base_x_minus90',{},f.guard,rotation_factory=rotating)
    process.send_signal(None);assert process.poll()==1;rotating.assert_not_called()
