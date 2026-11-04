"""Installed site configuration, shared across modes and independent of logging policy."""
from dataclasses import dataclass
from pathlib import Path
import re
import yaml


@dataclass(frozen=True)
class Site:
    chassis_host: str
    chassis_port: int
    arm_can_port: str
    arm_type: str
    effector_type: str
    fw_version: str
    hm_channel: str
    camera_serial: str
    camera_product: str


def load_site(path=None):
    if path is None:
        from ament_index_python.packages import get_package_share_directory
        path = Path(get_package_share_directory('agx_studio_common')) / 'config/site.yaml'
    from agx_studio_common.mode import _UniqueLoader
    data = yaml.load(Path(path).read_text(), Loader=_UniqueLoader)
    chassis, arm, hm, camera = (data[key] for key in ('chassis', 'arm', 'hm', 'camera'))
    result = Site(chassis['host'], chassis['port'], arm['can_port'], arm['arm_type'],
                  arm['effector_type'], arm['fw_version'], hm['can_channel'],
                  camera['serial_number'], camera['product_id'])
    validate_site(result)
    return result


def validate_site(site):
    values = [site.chassis_host, site.arm_type, site.effector_type, site.fw_version,
              site.camera_serial, site.camera_product]
    if not all(isinstance(v, str) and re.fullmatch(r'[A-Za-z0-9_.:-]+', v) for v in values):
        raise ValueError('site values must be explicit scalar identifiers')
    if not re.fullmatch(r'[A-Za-z0-9_.-]+', site.chassis_host):
        raise ValueError('chassis host must be IPv4 or DNS without a port')
    if type(site.chassis_port) is not int or not 1 <= site.chassis_port <= 65535:
        raise ValueError('invalid chassis port')
    for channel in (site.arm_can_port, site.hm_channel):
        if not isinstance(channel, str) or not re.fullmatch(r'can[0-9]+', channel):
            raise ValueError('invalid CAN channel name')
    if site.arm_can_port == site.hm_channel:
        raise ValueError('arm and HM channels must remain separate')
    return site


def site_value(key):
    site = load_site()
    if key not in Site.__dataclass_fields__:
        raise ValueError('unsupported site key')
    return getattr(site, key)
