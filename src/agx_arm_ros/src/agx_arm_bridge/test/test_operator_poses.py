"""Operator home must never fall back to folded transport stow."""
import json
from unittest.mock import Mock
import pytest
from agx_arm_bridge import operator_poses, saved_pose


@pytest.fixture
def configured(tmp_path):
    limits={f'joint{i}':(-2.,2.) for i in range(1,8)}
    target=dict.fromkeys(limits,0.)
    config=tmp_path/'boot.json'
    config.write_text(json.dumps(dict(startup_jog_pose_id='custom-'+'a'*32,startup_jog_target=target)))
    poses=Mock()
    poses.get.return_value=('custom-'+'a'*32,'准备位',dict(target))
    return config,poses,target,limits


def test_operator_home_is_exact_commissioned_target(configured):
    config,poses,target,limits=configured
    result=operator_poses.load_control_initial(limits=limits,config_path=config,poses=poses)
    assert result==target and result is not target
    poses.get.assert_called_once_with('custom-'+'a'*32,limits)


@pytest.mark.parametrize('bad', [None,{}, {'joint1':0.}, 'invalid'])
def test_missing_or_incomplete_commissioning_never_returns_stow(configured,bad):
    config,poses,target,limits=configured
    data=json.loads(config.read_text());data['startup_jog_target']=bad
    config.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        operator_poses.load_control_initial(limits=limits,config_path=config,poses=poses)
    poses.get.assert_not_called()


@pytest.mark.parametrize('bad', [.1,True,float('nan'),float('inf')])
def test_edited_or_invalid_commissioned_pose_is_rejected(configured,bad):
    config,poses,target,limits=configured
    data=json.loads(config.read_text());data['startup_jog_target']['joint7']=bad
    config.write_text(json.dumps(data))
    with pytest.raises(ValueError):
        operator_poses.load_control_initial(limits=limits,config_path=config,poses=poses)


def test_deleted_commissioned_pose_fails_closed(configured):
    config,poses,target,limits=configured
    poses.get.side_effect=ValueError('pose missing')
    with pytest.raises(ValueError,match='pose missing'):
        operator_poses.load_control_initial(limits=limits,config_path=config,poses=poses)


def test_initial_and_transport_targets_remain_separate(monkeypatch,configured):
    _,_,target,limits=configured
    stow=dict(target,joint7=1.22)
    monkeypatch.setattr(operator_poses,'load_control_initial',lambda **kw:dict(target))
    monkeypatch.setattr(saved_pose,'load_initial_target',lambda **kw:dict(stow))
    assert saved_pose.select_pose({'pose_id':'control_initial'},limits)[2]==target
    assert saved_pose.select_pose({'pose_id':'stow'},limits)[2]==stow
    # Boot and navigation still use the legacy folded target internally.
    assert saved_pose.select_pose({'pose_id':'initial'},limits)[2]==stow
