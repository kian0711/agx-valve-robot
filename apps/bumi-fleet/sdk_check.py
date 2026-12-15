"""Offline command contract and Linux readiness check. Does not initialize the SDK."""
import argparse
import importlib
import json
from pathlib import Path
import platform
import sys
import math
import time
import threading
import re
from xml.etree import ElementTree
from sdk_catalog import COMMANDS, PREVIEW, REVISION, MODES


def map_command(command, index=0, axes=(0,0,0)):
    if command not in PREVIEW and command not in ('SWITCH','WALK','DEFAULT','STARTTEACH','SAVETEACH'):
        raise ValueError('未开放该命令，禁止直接调用 START 或猜测停止指令')
    if type(index) is not int or not 0 <= index <= 65535:
        raise ValueError('示教索引超出 uint16 范围')
    if command in ('PLAYTEACH','SAVETEACH'):
        if not index:
            raise ValueError('需要正整数示教编号，现场有效范围待核对')
    elif index:
        raise ValueError('此动作不接受示教编号')
    if len(axes)!=3 or any(type(n) not in (int,float) or not -1<=n<=1 for n in axes):
        raise ValueError('三个方向量必须在 -1 至 1 之间')
    if any(axes) and command not in ('WALK','DEFAULT'):
        raise ValueError('预设动作不混发行走速度')
    return (*map(float,axes),command,index)


class HighCommandStream:
    """One instance per isolated controller. Caller supplies fresh, verified device state."""
    def __init__(self, controller, commands, clock=time.monotonic):
        self.ctrl, self.commands, self.clock = controller, commands, clock
        self.lock=threading.Lock()
        self.last=-math.inf
        self.sent=set()
        self.enable_pending=False

    def tick(self, mode, age, event=None, command='DEFAULT', index=0, axes=(0,0,0)):
        with self.lock:
            if type(mode) is not int or mode not in MODES or type(age) not in (int,float) or not 0<=age<=.25:
                raise ValueError('状态缺失或过期')
            if mode==26:
                raise ValueError('保护模式禁止下发')
            if command!='DEFAULT' and (not isinstance(event,str) or not event):
                raise ValueError('动作事件需要唯一编号')
            if event is not None and event in self.sent:
                raise ValueError('事件已提交，禁止重放')
            if self.clock()-self.last < .002:
                raise ValueError('调用间隔小于 2 ms')
            if self.enable_pending:
                if mode==30:
                    raise ValueError('等待使能状态变化，禁止重复切换')
                self.enable_pending=False
            if command=='ENABLE':
                if mode!=30 or any(axes) or index:
                    raise ValueError('仅在失能状态允许单次使能')
                frame=(0.,0.,0.,'START',0)
            else:
                if mode==30:
                    raise ValueError('设备尚未使能')
                frame=map_command(command,index,axes)
            x,y,z,key,number=frame
            members=self.commands.__members__
            if key not in members or 'DEFAULT' not in members:
                raise ValueError('当前 SDK 缺少命令枚举')
            if event is not None:
                self.sent.add(event)
            if command=='ENABLE':
                self.enable_pending=True
            # A transport exception can occur after publish. Never replay an uncertain event.
            self.last=self.clock()
            self.ctrl.publish_cmd(x,y,z,members[key],number)
            return {'command':key,'stage':'submitted','completion_verified':False}


def inspect_sdk(module):
    members=module.ControlCmd.__members__
    required=('instance','init','publish_cmd','subscribe_robot_hardware_status')
    missing=[k for k in required if not callable(getattr(module.HighController,k,None))]
    return {'sdk_commands':sorted(members),'missing_commands':sorted(set(COMMANDS)-set(members)),
            'missing_methods':missing,'sdk_api_compatible':not missing and (set(PREVIEW)|{'START','SWITCH','WALK','DEFAULT'}).issubset(members)}


def inspect_config(path):
    data=json.loads(path.read_text(encoding='utf-8-sig'))
    if not data.get('code'):
        raise ValueError('设备编号未设置')
    xml=Path(data['dds_xml']).resolve(strict=True)
    build=Path(data['sdk_build']).resolve(strict=True)
    if not build.is_dir() or not xml.is_file():
        raise ValueError('配置路径无效')
    root=ElementTree.parse(xml).getroot()
    if root.tag.split('}')[-1]!='CycloneDDS':
        raise ValueError('DDS XML 根节点错误')
    peers=[item for item in root.iter() if item.tag.split('}')[-1]=='Peer']
    sys.path.insert(0,str(build))
    try:
        module=importlib.import_module('highcontrol_py')
        if not Path(module.__file__).resolve().is_relative_to(build):
            raise ValueError('加载的模块不在指定 SDK 目录中')
        header=build.parent/'include'/'common.h'
        match=re.search(r'#define\s+SDK_VERSION\s+"([^"\n]+)"',header.read_text(encoding='utf8')) if header.is_file() else None
        addresses=[p.attrib.get('address') or p.attrib.get('Address') for p in peers]
        return dict(code=data['code'],peer_count=len(peers),reference_peer=addresses==['192.168.55.102'],
                    sdk_header_version=match.group(1) if match else None,**inspect_sdk(module))
    finally:
        sys.path.pop(0)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--config',type=Path,default=Path.home()/'.hrs-observer.json')
    options=parser.parse_args()
    result={'reference':REVISION,'architecture':platform.machine(),'python':platform.python_version(),
            'dds_source_verified':False,'motion_tested':False}
    try:
        result.update(inspect_config(options.config))
    except (OSError,ImportError,AttributeError,KeyError,TypeError,ValueError,ElementTree.ParseError) as exc:
        result.update(error=type(exc).__name__,sdk_api_compatible=False)
    print(json.dumps(result,ensure_ascii=False,indent=2))
    return 0 if result['sdk_api_compatible'] else 1


if __name__=='__main__':
    sys.exit(main())
