"""Active source, installed fragments and rendering retain the field baseline."""
import ast
from pathlib import Path
import hashlib
import json
import os
import runpy
import sys


def test_installed_static_fragments():
    from ament_index_python.packages import get_package_share_directory
    source_root = Path(__file__).resolve().parents[2]
    manifest = json.loads(Path(__file__).with_name('static-field-manifest.json').read_text())
    references = set()
    for package in ('agx_studio_web', 'agx_studio_common', 'agx_chassis_bridge'):
        for source in (source_root / package / package).glob('*.py'):
            for call in ast.walk(ast.parse(source.read_text())):
                if (isinstance(call, ast.Call) and isinstance(call.func, ast.Name)
                        and call.func.id == 'static_text' and call.args
                        and isinstance(call.args[0], ast.Constant)):
                    owner = call.args[1].value if len(call.args) > 1 else 'valve_detector'
                    references.add((source.stem, owner, call.args[0].value))
    # Retired, unreferenced fragments are not runtime dependencies. Newly used
    # resources must be reviewed and added rather than silently left unchecked.
    assert references == {(item['module'], item['package'], item['name']) for item in manifest}
    for item in manifest:
        root = Path(get_package_share_directory(item.get('package', 'valve_detector'))) / 'static'
        data = (root / item['name']).read_bytes()
        source_data = (source_root / item['package'] / 'static' / item['name']).read_bytes()
        assert data == source_data, (item['package'], item['name'])
        assert len(data) == item['size'], item['name']
        assert hashlib.sha256(data).hexdigest() == item['sha256'], item['name']


def test_ui_matches_reviewed_field_bytes(tmp_path, monkeypatch):
    # Only audited import-time presentation composition; no nodes or services.
    tests = Path(__file__).parent
    output = tmp_path / 'render.json'
    monkeypatch.setattr(sys, 'argv', ['capture_phase7_ui.py', str(tests.parent / 'valve_detector'), str(output)])
    runpy.run_path(str(tests / 'capture_phase7_ui.py'), run_name='__main__')
    assert json.loads(output.read_text()) == json.loads((tests / 'ui-field-sha256.json').read_text())
