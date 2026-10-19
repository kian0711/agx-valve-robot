import ast
import json
import math
from pathlib import Path
import time
import unittest
from types import SimpleNamespace as S

root=Path(__file__).parent
tree=ast.parse((root/'saved_pose.py').read_text(encoding='utf-8'))
keep=[]
for item in tree.body:
    if isinstance(item,ast.Assign) and any(isinstance(t,ast.Name) and t.id in ('POSE_NAME','TARGET','ROTATION_TARGET','POSES') for t in item.targets):keep.append(item)
    if isinstance(item,ast.FunctionDef) and item.name=='select_pose':keep.append(item)
scope={'math':math,'time':time}
exec(compile(ast.Module(body=keep,type_ignores=[]),'saved_pose.py','exec'),scope)
tick=next(n for n in ast.walk(tree) if isinstance(n,ast.FunctionDef) and n.name=='tick_saved_pose')
exec(compile(ast.Module(body=[tick],type_ignores=[]),'saved_pose.py','exec'),scope)
limits={'joint1':(-2.70526,2.70526),'joint2':(-1.74,1.74),'joint3':(-2.75,2.75),'joint4':(-1.01,2.14),'joint5':(-2.75,2.75),'joint6':(-.73,.95),'joint7':(-math.pi/2,math.pi/2)}

class Tests(unittest.TestCase):
    def test_existing_command_keeps_recognition_target(self):
        key,name,target=scope['select_pose']({},limits)
        self.assertEqual(key,'recognition');self.assertEqual(target,scope['TARGET'])
    def test_rotation_matches_saved_feedback_exactly(self):
        record=json.loads((root.parents[1]/'records/旋转阀门的位置_20261018_145933.json').read_text(encoding='utf-8'))
        self.assertEqual(list(scope['ROTATION_TARGET'].values()),record['joint_rad'])
    def test_current_rotation_limit_blocks_execution(self):
        with self.assertRaisesRegex(ValueError,'joint4 124.805'):
            scope['select_pose']({'pose_id':'rotation'},limits)
    def test_unknown_pose_cannot_fall_back_to_recognition(self):
        with self.assertRaises(ValueError):scope['select_pose']({'pose_id':'unknown'},limits)
    def test_arrival_uses_selected_rotation_target(self):
        target=scope['ROTATION_TARGET'];now=time.monotonic();events=[]
        n=S(saved_pose_active=True,saved_pose_heartbeat_at=now,saved_pose_deadline=now+10,
            joints_at=now,status_at=now,tcp_at=now,status=S(err_status=0,ctrl_mode=1,communication_status_joint=[False]*7),
            busy='verifying',joints=S(name=list(target),position=list(target.values())),
            saved_pose_target=target,arm_action_active=False,saved_pose_anchor=dict(target),
            saved_pose_stable_at=now-1,saved_pose_operation={'name':'旋转阀门的位置'},receive=events.append)
        scope['tick_saved_pose'](n)
        self.assertTrue(events[0]['ok']);self.assertIn('旋转阀门的位置',events[0]['message'])

if __name__=='__main__':unittest.main()
