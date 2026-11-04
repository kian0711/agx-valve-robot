"""Mandatory hardware identity, independent of operation mode and Web inputs."""
from dataclasses import dataclass
from pathlib import Path
import re
import yaml


@dataclass(frozen=True)
class HMSite:
    channel: str
    usb_vid: str
    usb_pid: str
    dev_id: int
    arm_channel: str

    def validate(self):
        channels = (self.channel, self.arm_channel)
        if not all(isinstance(c, str) and re.fullmatch(r'can[0-9]+', c) for c in channels) or self.channel == self.arm_channel:
            raise ValueError('HM channel must remain separate from the arm')
        if not all(isinstance(v, str) and re.fullmatch(r'[0-9a-f]{4}', v) for v in (self.usb_vid, self.usb_pid)):
            raise ValueError('mandatory USB VID/PID must be explicit four-digit hex')
        if type(self.dev_id) is not int or self.dev_id < 0:
            raise ValueError('mandatory device index must be a non-negative integer')
        return self


def load_hm_site(path=None):
    if path is None:
        from ament_index_python.packages import get_package_share_directory
        path = Path(get_package_share_directory('agx_studio_common')) / 'config/site.yaml'
    data = yaml.safe_load(Path(path).read_text())
    hm = data['hm']
    return HMSite(hm['can_channel'], hm['usb_vid'], hm['usb_pid'], hm['dev_id'], data['arm']['can_port']).validate()


def render_site_ui(html, site):
    site.validate()
    return html.replace('can2', site.channel).replace('机械臂 can0', '机械臂 ' + site.arm_channel)
