"""Installed fragments and legacy rendering must retain the approved bytes."""
from pathlib import Path
import hashlib
import json
import os
import runpy
import sys


def test_installed_static_fragments():
    from ament_index_python.packages import get_package_share_directory
    for item in json.loads(Path(__file__).with_name('static-field-manifest.json').read_text()):
        root = Path(get_package_share_directory(item.get('package', 'valve_detector'))) / 'static'
        data = (root / item['name']).read_bytes()
        assert len(data) == item['size']
        assert hashlib.sha256(data).hexdigest() == item['sha256']


def test_ui_matches_reviewed_field_bytes(tmp_path, monkeypatch):
    # Only audited import-time presentation composition; no nodes or services.
    tests = Path(__file__).parent
    output = tmp_path / 'render.json'
    monkeypatch.setattr(sys, 'argv', ['capture_phase7_ui.py', str(tests.parent / 'valve_detector'), str(output)])
    runpy.run_path(str(tests / 'capture_phase7_ui.py'), run_name='__main__')
    assert json.loads(output.read_text()) == json.loads((tests / 'ui-field-sha256.json').read_text())
