from pathlib import Path
import hashlib,json
root=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector');out=Path('/tmp/limit_recovery_patch');manifest={}
def patch(name,changes):
 p=root/name;s=p.read_text();manifest[name]=hashlib.sha256(p.read_bytes()).hexdigest()
 for old,new in changes:
  assert old in s,(name,old[:50]);s=s.replace(old,new,1)
 compile(s,name,'exec');(out/name).write_text(s)
patch('web_arm.py',[
 ('from .saved_pose import SavedPoseControl','from .saved_pose import SavedPoseControl\nfrom .limit_recovery import LimitRecovery'),
 ('class WebArm(SavedPoseControl,','class WebArm(LimitRecovery, SavedPoseControl,'),
 ('        self.init_saved_pose()','        self.init_saved_pose()\n        self.init_limit_recovery()'),
 ('    def process(self):\n        self.tick_saved_pose()','    def process(self):\n        self.tick_limit_recovery()\n        self.tick_saved_pose()'),
 ("                'last_jog_stop': self.last_jog_stop,","                'limit_recovery': dict(self.limit_recovery),\n                'last_jog_stop': self.last_jog_stop,"),
 ("                self.enabled_result = value","                self.enabled_result = value\n                if value and self.limit_recovery['phase']=='failed':\n                    self._limit_attempted=False\n                    self.limit_recovery={'phase':'idle','message':''}")])
patch('saved_pose.py',[
 ('    def start_saved_pose(self,data):','    def start_saved_pose(self,data,recovery_target=None):'),
 ('        pose_id, pose_name, target = select_pose(data, arm_bridge.JOINT_LIMITS)',"""        if recovery_target is None:
            pose_id, pose_name, target = select_pose(data, arm_bridge.JOINT_LIMITS)
        else:
            from .limit_recovery import retreat_target
            expected=retreat_target(self._healthy(),arm_bridge.JOINT_LIMITS)
            if expected is None or set(recovery_target)!=set(expected) or any(abs(expected[n]-recovery_target[n])>.001 for n in expected):
                raise ValueError('自动限位回退目标已变化')
            pose_id,pose_name,target='limit_retreat','自动限位向内回退',dict(recovery_target)"""),
 ('            first,seconds,scale=validate_path(',"            if self.saved_pose_operation.get('pose_id')=='limit_retreat':\n                from .limit_recovery import validate_retreat_path\n                validate_retreat_path(tr,actual,self.saved_pose_target)\n            first,seconds,scale=validate_path(")])
patch('web_camera_valve.py',[
 ('        self.chassis_direction = ChassisDirection(self)',"        self.chassis_direction = ChassisDirection(self)\n        self.arm.limit_recovery_permitted = lambda: (not self.chassis_direction.snapshot()['active'] and not self.workflow.active and self.dog_ops.active_job() is None)")])
patch('arm_ui.py',[
 ("document.getElementById('armBlock').textContent=armData.jog_reason?", "document.getElementById('armBlock').textContent=armData.limit_recovery?.message&&['planning','executing','verifying','failed'].includes(armData.limit_recovery.phase)?armData.limit_recovery.message:armData.jog_reason?")])
p=out/'limit_recovery.py';s=p.read_text(encoding='utf-8-sig');s=s.replace("        if self._limit_attempted or self.enabled_result is not True:return", "        if self.limit_recovery['phase']=='done':\n            self._limit_attempted=False\n            self.limit_recovery['phase']='idle'\n        if self._limit_attempted or self.enabled_result is not True:return");p.write_text(s)
(out/'manifest.json').write_text(json.dumps(manifest));print('Candidate integration ready')
