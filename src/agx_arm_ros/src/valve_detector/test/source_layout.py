"""Resolve migrated implementation sources, never test compatibility shims."""
from pathlib import Path
import json
ROOT = Path(__file__).resolve().parents[2]
OWNERS = json.loads(Path(__file__).with_name('phase7-module-map.json').read_text())
def source_file(name):
    name = Path(name).stem
    package = OWNERS.get(name, 'valve_detector')
    candidate = ROOT / package / package / (name + '.py')
    return candidate if candidate.exists() else ROOT / 'valve_detector/valve_detector' / (name + '.py')

def implementation_sources():
    return sorted({source_file(name) for name in OWNERS})
