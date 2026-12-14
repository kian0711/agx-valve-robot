#!/usr/bin/env python3
"""Read validated launcher values once; no service, CAN or motion operations."""
import argparse
import sys


def values(profile):
    from agx_studio_common.mode import load_mode, Mode
    if profile not in ('default', 'driver', 'camera'):
        raise ValueError('unsupported startup profile')
    try:
        mode = load_mode()
    except Exception:
        # Keep the previous launcher's production logging fallback. The driver
        # still independently enforces explicit speed and installed limits below.
        mode = Mode()
    result = [mode.mode, mode.log_level]
    if profile != 'default':
        from agx_studio_common.site_config import load_site
        site = load_site()
        if profile == 'driver':
            from agx_studio_common.speed_limits import driver_speed
            result += [site.arm_can_port, site.arm_type, site.effector_type,
                       site.fw_version, format(driver_speed(), 'g')]
        else:
            result += [site.camera_serial, site.camera_product]
    if any(not isinstance(v, str) or not v or '\n' in v or '\r' in v for v in result):
        raise ValueError('invalid startup field')
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--profile', choices=('default', 'driver', 'camera'), default='default')
    args = parser.parse_args(argv)
    try:
        result = values(args.profile)
    except Exception:
        print('Startup configuration validation failed; launcher not started', file=sys.stderr)
        return 2
    print('\n'.join(result))
    return 0


if __name__ == '__main__':
    sys.exit(main())
