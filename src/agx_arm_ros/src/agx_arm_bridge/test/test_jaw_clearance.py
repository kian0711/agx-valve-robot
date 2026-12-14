"""Read-only planning and cancellation contracts for the jaw pivot."""
from concurrent.futures import Future
import time
from types import SimpleNamespace as NS
from unittest.mock import Mock

import numpy as np
import pytest

from agx_arm_bridge import jaw_clearance as jc
from agx_arm_bridge.arm_bridge import JOINT_LIMITS
from agx_arm_bridge.xyz_path_geometry import tcp_fk


def test_batch_fk_and_jacobian_match_independent_model():
    names = list(reversed(JOINT_LIMITS))
    model = '<robot name="example">'
    for i in range(7):
        parent = 'base_link' if i == 0 else f'link{i}'
        child = 'tcp_link' if i == 6 else f'link{i+1}'
        model += (f'<joint name="joint{i+1}" type="revolute"><parent link="{parent}"/>'
                  f'<child link="{child}"/><origin xyz=".03 -.02 .1" rpy=".2 .7 .4"/>'
                  '<axis xyz="0 0 1"/></joint>')
    model += '</robot>'
    q = np.linspace(-.4, .6, 14).reshape((2, 7))
    p, r, jac = jc._kinematics(q, names, jc.tcp_chain(model))
    for i, row in enumerate(q):
        reference = tcp_fk(dict(zip(names, row)), model)
        assert p[i] == pytest.approx(reference[:3, 3])
        assert r[i] == pytest.approx(reference[:3, :3])
        for col, name in enumerate(names):
            shifted = dict(zip(names, row))
            shifted[name] += 1e-6
            m = tcp_fk(shifted, model)
            assert jac[i, :3, col] == pytest.approx((m[:3, 3]-p[i])/1e-6, abs=1e-6)


def rig(monkeypatch, fraction=1.):
    trajectory = NS(joint_names=list(JOINT_LIMITS), points=['original'])
    result = NS(fraction=fraction, error_code=NS(val=1), solution=NS(joint_trajectory=trajectory))
    arm = NS(operation_generation=7, busy='planning', xyz_active=True, xyz_seq=9,
             xyz_operation={'shortcut': jc.jaw_pivot.ACTION}, xyz_client='test',
             xyz_heartbeat_at=time.monotonic(), sequence_cancelled=Mock(return_value=False),
             jaw_validity=Mock(), create_timer=Mock(), destroy_timer=Mock(),
             _planning_urdf='test', _plan_result=Mock())
    pending = []
    def schedule(req):
        pending.append(Future())
        return pending[-1]
    arm.jaw_validity.call_async.side_effect = schedule
    monkeypatch.setattr(jc, 'candidate', Mock(return_value=(['new'], np.zeros((12,7)), {})))
    jc.refine(arm, NS(result=lambda:result), 9, {}, 7, JOINT_LIMITS)
    return arm, trajectory, pending


def test_requires_all_collision_replies(monkeypatch):
    arm, tr, pending = rig(monkeypatch)
    assert len(pending) == 6
    for i in range(12):
        assert tr.points == ['original']
        arm._plan_result.assert_not_called()
        pending[i].set_result(NS(valid=True))
    assert tr.points == ['new']
    arm._plan_result.assert_called_once()
    arm.destroy_timer.assert_called_once()


@pytest.mark.parametrize('failure', ['collision', 'lost', 'cancel', 'stale', 'timeout', 'exception'])
def test_failure_never_uses_candidate_or_falls_back(monkeypatch, failure):
    arm, tr, pending = rig(monkeypatch)
    if failure == 'stale':
        arm.operation_generation += 1
    elif failure == 'lost':
        arm.xyz_heartbeat_at -= 2
    elif failure == 'cancel':
        arm.sequence_cancelled.return_value = True
    elif failure == 'timeout':
        now = time.monotonic() + 14
        arm.xyz_heartbeat_at = now
        monkeypatch.setattr(jc.time, 'monotonic', lambda:now)
    if failure == 'collision':
        pending[2].set_result(NS(valid=False, contacts=[1]))
    elif failure == 'exception':
        pending[1].set_exception(RuntimeError())
    else:
        arm.create_timer.call_args.args[1]()
    assert tr.points == ['original'] and all(f.done() for f in pending)
    if failure == 'stale':
        arm._plan_result.assert_not_called()
    else:
        arm._plan_result.assert_called_once()
        with pytest.raises(ValueError):
            arm._plan_result.call_args.args[0].result()


def test_partial_path_does_not_enter_optimizer(monkeypatch):
    arm, tr, pending = rig(monkeypatch, .99)
    jc.candidate.assert_not_called()
    assert not pending and tr.points == ['original']
    assert arm._plan_result.call_args.args[0].result().fraction == .99
