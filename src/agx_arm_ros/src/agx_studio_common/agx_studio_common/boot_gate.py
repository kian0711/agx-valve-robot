"""Once per OS boot arm homing, with an explicit completion gate."""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger(__name__)
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)
from agx_studio_common.feedback_fault import feedback_recovery_required
import json
import math
import os
import threading
import time
from pathlib import Path
from agx_studio_common.credentials import read_chassis_credentials

CONFIG = _paths.config_file('boot-home.json')
STATE = _paths.config_file('boot-home-state.json')
BOOT_ID = Path('/proc/sys/kernel/random/boot_id')


def auto_home_paused_for_can():
    if feedback_recovery_required(): return True
    hold=_paths.config_file('can-maintenance.json')
    if not hold.exists():return False
    try:return json.loads(hold.read_text()).get('boot_id')==BOOT_ID.read_text().strip()
    except (OSError,ValueError):return True



def boot_status():
    if feedback_recovery_required():
        return {'phase':'failed','ready':False,
                'message':'通信曾中断，请检查 USB/CAN 和关节位置后点击恢复机械臂'}
    if not CONFIG.exists():
        return {'phase':'disabled','ready':True,'message':'开机回位机制未启用'}
    try:
        config = json.loads(CONFIG.read_text())
        if not config.get('enabled'):
            return {'phase':'disabled','ready':True,'message':'开机回位机制未启用'}
        current = BOOT_ID.read_text().strip()
        state = json.loads(STATE.read_text()) if STATE.exists() else {}
        if state.get('boot_id') != current:
            return {'boot_id':current,'phase':'waiting','ready':False,'message':'等待本次开机机械臂回位核验'}
        return {**state,'ready':state.get('phase') == 'ready'}
    except (OSError, ValueError):
        return {'phase':'failed','ready':False,'message':'开机回位配置或状态读取失败'}


def require_boot_home():
    state = boot_status()
    if not state['ready']:
        raise ValueError(state['message'])


