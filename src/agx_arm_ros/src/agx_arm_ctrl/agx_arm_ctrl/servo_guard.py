"""Bounds for continuous Servo output, independent of ROS and hardware."""

import math

CONTINUOUS_FEEDBACK_LEASH_RAD = 0.04


def validate_servo_setpoint(
    names, positions, velocities, actual, limits, velocity_ceiling=math.radians(5.1),
    feedback_leash=0.02,
):
    if len(names) != len(positions) or len(set(names)) != len(names) or set(names) != set(limits):
        raise ValueError("Servo 轨迹必须包含全部七个关节")
    if velocities and len(velocities) != len(names):
        raise ValueError("Servo 速度维数不匹配")
    target = dict(zip(names, positions))
    for name, value in target.items():
        lo, hi = limits[name]
        if not math.isfinite(value) or not lo <= value <= hi:
            raise ValueError(f"Servo 输出超出关节限位：{name} 目标 {math.degrees(value):.3f}°，允许 {math.degrees(lo):.3f}°..{math.degrees(hi):.3f}°")
        if name not in actual or abs(value - actual[name]) > feedback_leash:
            raise ValueError("Servo 输出与实测位置偏差过大")
    if any(not math.isfinite(v) or abs(v) > velocity_ceiling for v in velocities):
        raise ValueError("Servo 关节速度超限")
    return [target[name] for name in limits]


def validate_servo_stream_setpoint(
    names,
    positions,
    velocities,
    actual,
    limits,
    horizon,
    previous=None,
    elapsed=None,
    velocity_limits=None,
    feedback_leash=0.02,
):
    """Bound each accepted command step while retaining the feedback leash."""
    if not math.isfinite(horizon) or not 0 < horizon <= 0.1:
        raise ValueError("Servo 单帧时间跨度无效")
    if len(velocities) != len(names):
        raise ValueError("直接控制需要完整速度反馈")
    # Servo's reported velocity can briefly exceed its requested speed. The
    # JS driver only consumes positions, so bound the transmitted position
    # step below instead of stopping for a small velocity estimate spike.
    ceilings = velocity_limits or {name: math.radians(5.1) for name in limits}
    if set(ceilings) != set(limits) or any(
        not math.isfinite(v) or v <= 0 for v in ceilings.values()
    ):
        raise ValueError("模型关节速度上限无效")
    if any(
        not math.isfinite(v) or abs(v) > ceilings[name] + 1e-6
        for name, v in zip(names, velocities)
    ):
        raise ValueError("Servo 关节速度超出模型上限")
    target = validate_servo_setpoint(
        names, positions, velocities, actual, limits, max(ceilings.values()),
        feedback_leash,
    )
    if previous is None:
        reference = actual
        step_seconds = min(horizon, 0.05)
    else:
        if (
            set(previous) != set(limits)
            or elapsed is None
            or not math.isfinite(elapsed)
            or elapsed < 0
        ):
            raise ValueError("连续点动上一帧状态无效")
        reference = previous
        # Servo targets may lead feedback during sustained motion. Bound the
        # change from the last accepted target using real frame spacing;
        # validate_servo_setpoint independently keeps it near actual joints.
        step_seconds = min(elapsed + 0.01, 0.2)
    bounded = []
    for name, value in zip(limits, target):
        max_step = ceilings[name] * step_seconds + 2 * math.radians(0.001)
        delta = value - reference[name]
        command = reference[name] + max(-max_step, min(max_step, delta))
        if abs(command - actual[name]) > feedback_leash:
            raise ValueError("直接控制目标与实测位置偏差过大，已停止")
        bounded.append(command)
    return bounded


def anchored_servo_stream_target(names, velocities, start, previous, elapsed, horizon):
    """Integrate bounded Servo velocity from the previous command reference."""
    if len(names) != len(velocities) or len(set(names)) != len(names):
        raise ValueError('Servo 速度维数不匹配')
    reference = start if previous is None else previous
    if set(reference) != set(names):
        raise ValueError('连续点动起点关节不匹配')
    dt = min(horizon, .05) if previous is None else elapsed
    if dt is None or not math.isfinite(dt) or not 0 < dt <= .2:
        raise ValueError('连续点动帧间隔无效')
    if any(not math.isfinite(v) for v in velocities):
        raise ValueError('Servo 速度无效')
    return [reference[name] + velocity * dt for name, velocity in zip(names, velocities)]


def intersect_position_limits(hardware, model, margin=0.002):
    """Honor the tighter hardware/model limit with the Servo stopping margin."""
    if set(hardware) != set(model) or not math.isfinite(margin) or margin < 0:
        raise ValueError("硬件和模型关节限位不匹配")
    result = {}
    for name, (a, b) in hardware.items():
        lo, hi = model[name]
        if not all(math.isfinite(v) for v in (a, b, lo, hi)):
            raise ValueError("关节限位无效")
        lower = max(a, lo) + margin
        upper = min(b, hi) - margin
        if lower >= upper:
            raise ValueError("关节限位交集为空")
        result[name] = (lower, upper)
    return result
