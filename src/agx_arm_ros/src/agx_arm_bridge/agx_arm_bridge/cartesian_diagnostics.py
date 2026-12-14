"""Explain rejected Cartesian plans without treating partial paths as executable."""
import math


def checked_fraction(value):
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0. <= value <= 1.:
        raise ValueError('规划返回的路径比例无效，未执行运动')
    return float(value)


def cartesian_failure(result, limits):
    """Report limits on the *planned* endpoint, never as a measured arm fault.

    A near-bound endpoint is evidence about this IK branch, not proof that all
    IK solutions or other Cartesian targets are unreachable. No motion fallback
    or automatic posture change is selected here.
    """
    fraction = checked_fraction(result.fraction)
    code = result.error_code.val
    details = {'kind': 'partial_path' if code == 1 else 'planner_error',
               'fraction': fraction, 'planner_code': code, 'near_limits': []}
    trajectory = result.solution.joint_trajectory
    if trajectory.points:
        end = trajectory.points[-1].positions
        if len(end) == len(trajectory.joint_names):
            for name, value in zip(trajectory.joint_names, end):
                if name not in limits or not math.isfinite(value):
                    continue
                lo, hi = limits[name]
                margin, side, bound = min((abs(value-lo), '下限', lo),
                                          (abs(value-hi), '上限', hi))
                if margin <= math.radians(.3):
                    details['near_limits'].append({
                        'joint': name, 'side': side,
                        'planned_deg': round(math.degrees(value), 2),
                        'limit_deg': round(math.degrees(bound), 2),
                        'margin_deg': round(math.degrees(margin), 3)})
    if details['near_limits']:
        details['kind'] = 'planned_joint_limit'
        limits_text = '、'.join(f"{item['joint']} {item['side']} {item['limit_deg']:.2f}°"
                               for item in details['near_limits'])
        message = f'规划止于关节限位附近：{limits_text}。'
    elif code != 1:
        message = f'笛卡尔规划失败（规划器代码 {code}）。'
    else:
        message = '当前姿态的直线路径未全部可达。'
    if fraction < .999:
        message += f'完整路径仅规划 {fraction:.0%}，未执行运动；'
    else:
        message += '未执行运动；'
    message += '请先调整姿态或末端位置后重试。'
    details['message'] = message
    return details
