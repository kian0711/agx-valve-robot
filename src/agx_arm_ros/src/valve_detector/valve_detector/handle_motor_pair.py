"""Read-only arm-pose guard and exact motor preset for the handle pose.

The arm does not move and the motor does not start when this module is imported.
Only an explicit motor-page command may use the preset.
"""

import math


HANDLE_MOTOR_PROFILE = {
    'finish_mode': 'turns',
    'direction': 'positive',
    'rpm': 10.0,
    'duration_s': 119.9,
    'turns': 0.501,
    'torque_stop_nm': 20.001,
    'kd': 2.001,
}

MAX_JOINT_ERROR_RAD = math.radians(0.2)


def handle_pose_status(snapshot, target):
    """Check current, fresh seven-joint feedback against the saved handle pose."""
    telemetry = snapshot.get('telemetry') or {}
    if not telemetry.get('fresh'):
        return {'ready': False, 'message': '机械臂关节反馈不新鲜'}
    if telemetry.get('error') != 0:
        return {'ready': False, 'message': '机械臂存在故障反馈'}
    if (telemetry.get('busy') or telemetry.get('holding')
            or telemetry.get('controller_active') or snapshot.get('teach_active')
            or snapshot.get('teach_pending')):
        return {'ready': False, 'message': '机械臂正在运动或示教'}
    if not snapshot.get('execution_ready'):
        return {'ready': False, 'message': '机械臂未使能或规划控制未就绪'}
    joints = telemetry.get('joints') or {}
    if len(target) != 7 or any(
        name not in joints or not isinstance(joints[name], (int, float))
        or not math.isfinite(joints[name]) for name in target
    ):
        return {'ready': False, 'message': '七关节反馈不完整'}
    max_error = max(abs(joints[name] - angle) for name, angle in target.items())
    result = {'ready': max_error <= MAX_JOINT_ERROR_RAD,
              'max_joint_error_deg': math.degrees(max_error)}
    result['message'] = ('已到按把手位置，可加载绑定参数'
                         if result['ready'] else '机械臂尚未到按把手的位置')
    return result


def paired_motor_command(request, snapshot, target):
    """Replace untrusted form fields with the fixed preset after fresh checks."""
    if request.get('cmd') != 'run_operation' or request.get('paired_pose') != 'handle_horizontal':
        raise ValueError('配对命令格式无效')
    if request.get('site_safe') is not True:
        raise ValueError('请先确认电机现场安全')
    status = handle_pose_status(snapshot, target)
    if not status['ready']:
        raise ValueError(status['message'])
    return {'cmd': 'run_operation', 'client': request.get('client'),
            'site_safe': True, **HANDLE_MOTOR_PROFILE}
