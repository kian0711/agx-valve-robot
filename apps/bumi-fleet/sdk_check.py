"""Offline command contract and Linux readiness check. Does not initialize the SDK."""
import argparse
import importlib
import json
from pathlib import Path
import platform
import sys
from xml.etree import ElementTree
from sdk_catalog import COMMANDS, PREVIEW, REVISION


def map_command(command, index=0):
    if command not in PREVIEW and command != 'START':
        raise ValueError('该命令需要厂家明确控制语义')
    if command == 'PLAYTEACH':
        if type(index) is not int or not 1 <= index <= 999:
            raise ValueError('请指定示教编号')
    elif index != 0:
        raise ValueError('此动作不接受示教编号')
    return (0.0, 0.0, 0.0, command, index)


def publish_checked(controller, commands, command, index=0):
    """Adapter boundary for an already verified controller. Never bound by the preview."""
    x,y,yaw,key,number=map_command(command,index)
    if key not in commands.__members__:
        raise ValueError('当前 SDK 未提供该枚举')
    controller.publish_cmd(x,y,yaw,commands.__members__[key],number)
    return {'command':key,'stage':'submitted','completion_verified':False}


def inspect_sdk(module):
    members=module.ControlCmd.__members__
    required=('instance','init','publish_cmd','subscribe_robot_hardware_status')
    missing=[k for k in required if not callable(getattr(module.HighController,k,None))]
    return {'sdk_commands':sorted(members),'missing_commands':sorted(set(COMMANDS)-set(members)),
            'missing_methods':missing,'sdk_api_compatible':not missing and set(PREVIEW).issubset(members)}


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
        return dict(code=data['code'],peer_count=len(peers),**inspect_sdk(module))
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
