"""Read current feedback server-side; saved positions contain no executable code."""
import math
from agx_arm_bridge.custom_poses import CustomPoses
from agx_arm_bridge.arm_bridge import JOINT_LIMITS

def pose_request(arm,data=None,store=None):
    store=store or CustomPoses()
    if data is None:return {'ok':True,'data':{'poses':store.records()}}
    if not isinstance(data,dict) or set(data)-{'action','name','id'}:raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
    sample=arm.snapshot();t=sample.get('telemetry') or {}
    if t.get('busy') or t.get('holding') or t.get('controller_active') or sample.get('saved_pose',{}).get('active') or getattr(arm,'recovery_active',False):
        raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
    if data.get('action')=='save':
        if not t.get('fresh') or t.get('error') or t.get('stop_pending'):raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        v=t.get('velocity')
        if not isinstance(v,list) or len(v)!=7 or any(isinstance(x,bool) or not isinstance(x,(int,float)) or not math.isfinite(x) or abs(x)>.02 for x in v):
            raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
        row=store.save(data.get('name'),dict(t.get('joints') or {}),JOINT_LIMITS)
        return {'ok':True,'data':row,'message':'Position validation failed; check name, fresh stationary feedback and joint limits'}
    if data.get('action')=='delete':
        store.delete(data.get('id'));return {'ok':True,'message':'Position validation failed; check name, fresh stationary feedback and joint limits'}
    raise ValueError('Position validation failed; check name, fresh stationary feedback and joint limits')
