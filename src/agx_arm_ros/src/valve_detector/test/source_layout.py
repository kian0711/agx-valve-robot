"""Resolve migrated implementation sources, never test compatibility shims."""
from pathlib import Path
import json
ROOT = Path(__file__).resolve().parents[2]
OWNERS = json.loads(Path(__file__).with_name('phase7-module-map.json').read_text())
def source_file(name):
    name = Path(name).stem
    migrated = {'web_arm': 'arm_application', 'arm_commands': 'arm_commands',
                'arm_state': 'arm_state', 'arm_model': 'arm_model',
                'planning_lifecycle': 'planning_lifecycle', 'snapshot_diagnostics': 'snapshot_diagnostics'}
    if name in migrated:
        return ROOT / 'agx_arm_bridge/agx_arm_bridge' / (migrated[name] + '.py')
    package = OWNERS.get(name, 'valve_detector')
    candidate = ROOT / package / package / (name + '.py')
    return candidate if candidate.exists() else ROOT / 'valve_detector/valve_detector' / (name + '.py')

def implementation_sources():
    return sorted({source_file(name) for name in OWNERS})


def function_source(module, name):
    """Locate the actual owner of an extracted control function."""
    if module.removesuffix('.py') == 'web_arm':
        if name == 'snapshot':
            return source_file('arm_state'), name
        if name in ('submit', 'process'):
            return source_file('arm_commands'), {'submit':'submit_command', 'process':'process_commands'}[name]
    return source_file(module), name
