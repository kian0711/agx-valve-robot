import math
from types import SimpleNamespace as NS
from unittest.mock import Mock
import numpy as np
import pytest
from scipy.spatial.transform import Rotation as R
from agx_arm_bridge.base_x_lower import ACTION, target, validate_path, retime
from agx_arm_bridge.relative_shortcuts import shortcut_target
from agx_arm_bridge.arm_application import ArmApplication
from agx_arm_bridge.arm_bridge import Bridge

MODEL = """<robot name="test"><link name="base_link"/><link name="lift"/><link name="turn"/><link name="tcp_link"/>
<joint name="z" type="prismatic"><parent link="base_link"/><child link="lift"/><origin xyz="0.2 0.1 0.3"/><axis xyz="0 0 1"/></joint>
<joint name="angle" type="revolute"><parent link="lift"/><child link="turn"/><axis xyz="1 0 0"/></joint>
<joint name="fixed" type="fixed"><parent link="turn"/><child link="tcp_link"/><origin rpy="0.8 0.6 1.2"/></joint></robot>"""

def make_path(angles, travel=.06):
    return NS(joint_names=['z','angle'],points=[NS(positions=[travel*a/90,math.radians(a)]) for a in angles])

def desired():
    return target([.2,.1,.3],R.from_euler('xyz',[.8,.6,1.2]).as_quat())[0]

def test_fixed_base_rotation_and_synchronized_downward_travel():
    initial=R.from_euler('xyz',[.8,.6,1.2])
    end,duration,waypoints=shortcut_target([.2,.1,.3],initial.as_quat(),ACTION)
    assert duration==22.5 and len(waypoints)==45
    for i,w in enumerate(waypoints,1):
        expected=R.from_rotvec([-math.radians(2*i),0,0])*initial
        assert (expected.inv()*R.from_quat(w['q'])).magnitude()<1e-12
        assert w['p']==pytest.approx([.2,.1,.3-.06*i/45])
    assert end['p']==pytest.approx([.2,.1,.24])

def test_complete_combined_geometry_accepted():
    r=validate_path(make_path(range(0,-91,-2)),desired(),MODEL)
    assert r['max_path_error_mm']==0 and r['max_axis_error_deg']==0

@pytest.mark.parametrize('angles,travel',[(list(range(0,91,2)),.06),([0,-20,-40],.06),([0,-60,-40,-90],.06),([0,-92,-90],.06),([0,-45,-90],0.),([0,-45,-90],.07)])
def test_partial_wrong_direction_reversal_and_wrong_travel_rejected(angles,travel):
    with pytest.raises(ValueError):validate_path(make_path(angles,travel),desired(),MODEL)

def test_wrong_axis_or_orbit_rejected():
    for model in [MODEL.replace('axis xyz="1 0 0"','axis xyz="0 1 0"'),MODEL.replace('rpy="0.8 0.6 1.2"','xyz="0 0.1 0" rpy="0.8 0.6 1.2"')]:
        with pytest.raises(ValueError):validate_path(make_path([0,-45,-90]),desired(),model)

def test_target_translation_cannot_be_changed():
    end=desired();end['p'][2]-=.01
    with pytest.raises(ValueError):validate_path(make_path([0,-45,-90]),end,MODEL)

def test_joint_speed_capped_independently_of_ui():
    names=[f'joint{i}' for i in range(1,8)];limits={n:(-3.,3.) for n in names}
    tr=NS(joint_names=names,points=[NS(positions=[v]*7,velocities=[1.]*7,accelerations=[0.]*7,time_from_start=NS(sec=i,nanosec=0)) for i,v in enumerate([0.,1.])])
    duration=retime(tr,dict.fromkeys(names,0.),limits,{n:(2.,2.) for n in names})
    assert duration>=1/math.radians(4.)
    assert max(abs(v) for p in tr.points for v in p.velocities)<=math.radians(4.)+1e-10
    tr.points[-1].positions[0]=4.
    with pytest.raises(ValueError):retime(tr,dict.fromkeys(names,0.),limits,{n:(2.,2.) for n in names})

def test_new_action_requires_recovery_owner_and_does_not_execute_on_import():
    pose=NS(position=NS(x=.2,y=.1,z=.3),orientation=NS(x=0.,y=0.,z=0.,w=1.))
    rig=NS(teach_active=False,teach_pending=False,reseed_required=False,busy=False,hold_active=False,
           arm_action_active=False,gripper_action_active=False,gripper_busy=False,recovery_active=True,
           _healthy=Mock(),sequence_cancelled=lambda *a:False,_arm_jog_alignment=lambda:(True,''),
           workflow_sample=lambda:{'execution_ready':True},tcp=NS(pose=pose),plan_target=Mock())
    rig._target_pose=lambda p:Bridge._target_pose(rig,p)
    data=dict(client='dog_ops_recovery',seq=1,coordinate_mode='shortcut',shortcut=ACTION,speed_mm_s=5.)
    with pytest.raises(ValueError):ArmApplication.start_xyz(rig,dict(data,client='arbitrary-client'),True)
    ArmApplication.start_xyz(rig,data,False)
    command=rig.plan_target.call_args.args[0]
    assert not rig.xyz_execute and len(command['waypoints'])==45
    assert command['target']['p']==pytest.approx([.2,.1,.24])


def test_partial_cartesian_fraction_never_reaches_execution():
    rig=NS(operation_generation=1,busy='planning',xyz_active=True,xyz_operation={'shortcut':ACTION},
           hold_active=False,emit=Mock())
    Bridge._plan_result(rig,NS(result=lambda:NS(fraction=.9999)),1,{},1)
    assert rig.plan is None
    assert rig.emit.call_args.args[0]['ok'] is False
    assert '完整路径不可达' in rig.last_plan_error
