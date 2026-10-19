"""Small quaternion helpers for the local Nero TCP interface (xyzw order)."""

import math


def normalize(quaternion):
    length = math.sqrt(sum(value * value for value in quaternion))
    if not math.isfinite(length) or length < 1e-9:
        raise ValueError("Invalid orientation quaternion")
    return tuple(value / length for value in quaternion)


def multiply(a, b):
    ax, ay, az, aw = a
    bx, by, bz, bw = b
    return normalize((
        aw * bx + ax * bw + ay * bz - az * by,
        aw * by - ax * bz + ay * bw + az * bx,
        aw * bz + ax * by - ay * bx + az * bw,
        aw * bw - ax * bx - ay * by - az * bz,
    ))


def rotate_about_base_axis(quaternion, axis, degrees):
    """Apply a rotation about the selected base_link axis."""
    if axis not in (0, 1, 2):
        raise ValueError("Axis must be X, Y or Z")
    half = math.radians(degrees) / 2.0
    delta = [0.0, 0.0, 0.0, math.cos(half)]
    delta[axis] = math.sin(half)
    return multiply(tuple(delta), normalize(quaternion))


def angle_between_degrees(a, b):
    dot = abs(sum(x * y for x, y in zip(normalize(a), normalize(b))))
    return math.degrees(2.0 * math.acos(min(1.0, max(-1.0, dot))))


def rpy_degrees(quaternion):
    x, y, z, w = normalize(quaternion)
    roll = math.atan2(2.0 * (w * x + y * z), 1.0 - 2.0 * (x * x + y * y))
    pitch_sine = 2.0 * (w * y - z * x)
    pitch = math.asin(max(-1.0, min(1.0, pitch_sine)))
    yaw = math.atan2(2.0 * (w * z + x * y), 1.0 - 2.0 * (y * y + z * z))
    return tuple(math.degrees(value) for value in (roll, pitch, yaw))


def position_distance(a, b):
    return math.sqrt(sum((x - y) ** 2 for x, y in zip(a, b)))
