"""Chassis PCM speech with persisted, restart-safe playback cleanup."""
from agx_studio_common import paths as _paths
import json
import os
import time
from pathlib import Path

PENDING=_paths.config_file('boot-voice-pending.json')
BOOT=Path('/proc/sys/kernel/random/boot_id')


def accepted(result):
    if not isinstance(result,dict) or result.get('code') not in (0,200):
        raise ValueError(result.get('msg','audio request failed') if isinstance(result,dict) else 'audio response invalid')
    return result.get('data')


def play(nav):
    state=accepted(nav.bgm_status()) or {}
    if state.get('playing'): raise ValueError('底盘已有音频在播放，未覆盖当前声音')
    asset=accepted(nav.tts_synthesize('机械臂已回到开机位置，系统准备就绪。',filename='arm_boot_ready.pcm')) or {}
    name=asset.get('name');size=asset.get('size',0)
    if not isinstance(name,str) or Path(name).name!=name or not name.endswith('.pcm') or not 0<size<=256000:
        raise ValueError('合成语音文件无效或超出单次播报长度')
    PENDING.parent.mkdir(parents=True,exist_ok=True)
    tmp=PENDING.with_suffix('.tmp')
    tmp.write_text(json.dumps({'name':name,'boot_id':BOOT.read_text().strip(),'stop_at':time.monotonic()+20}))
    os.chmod(tmp,0o600);tmp.replace(PENDING)
    data=accepted(nav.bgm_play(name,interval_seconds=60)) or {}
    if float(data.get('interval_seconds',0))<30:
        accepted(nav.bgm_stop());PENDING.unlink(missing_ok=True)
        raise ValueError('底盘未接受防重复播报间隔，已停止')
    state=accepted(nav.bgm_status()) or {}
    if not state.get('playing') or state.get('current')!=name:
        raise ValueError('底盘播放器未进入目标语音播放状态')
    return {'interface_accepted':True,'playback_observed':True,'channel':'chassis_pcm',
            'name':name,'message':'底盘播放器已开始成功播报，播放结束后自动停止'}


def cleanup_due():
    if not PENDING.exists(): return False
    data=json.loads(PENDING.read_text())
    return data['boot_id']!=BOOT.read_text().strip() or time.monotonic()>=data['stop_at']


def cleanup(nav):
    if not cleanup_due(): return
    data=json.loads(PENDING.read_text())
    state=accepted(nav.bgm_status()) or {}
    if state.get('playing') and state.get('current')==data['name']:
        accepted(nav.bgm_stop())
    PENDING.unlink(missing_ok=True)
