"""Run relevant offline regressions without inheriting device policy settings."""
import os
from pathlib import Path
import subprocess
import sys

ROOT = Path('/home/dog/agx_arm')
sys.path.insert(0, str(ROOT / 'deploy'))
from arm_control_modules import web_environment
from project_entry import assert_lease


def main():
    assert_lease()
    environment = web_environment()
    env = {key:value for key,value in environment.items() if not key.startswith('AGX_')}
    sources = [str(p) for p in (ROOT/'src/agx_arm_ros/src').iterdir()
               if p.is_dir() and (p/'setup.py').exists()]
    env['PYTHONPATH'] = ':'.join([str(ROOT/'test_support'), *sources, env.get('PYTHONPATH','')])
    tests = ['tools/test_runtime_optimization.py']
    tests += [str(p.relative_to(ROOT)) for p in (ROOT/'src/agx_arm_ros/src/agx_arm_ctrl/test').glob('test_*.py')
              if any(name in p.name for name in ('servo_', 'rolling_segment'))]
    tests += ['src/agx_arm_ros/src/valve_detector/test/' + name for name in
              ('test_detector.py', 'test_boot_can_maintenance.py', 'test_web_security.py')]
    log = ROOT/'runtime-private/optimization/regression-final.log'
    log.parent.mkdir(exist_ok=True, parents=True)
    with log.open('w') as stream:
        result = subprocess.run([sys.executable, '-m', 'pytest', '-p', 'agx_test_plugin', '-q', *tests],
                                cwd=ROOT, env=env, stdout=stream, stderr=subprocess.STDOUT)
    print(log.read_text()[-4000:])
    print('Full test log:', log)
    return result.returncode


if __name__ == '__main__':
    raise SystemExit(main())
