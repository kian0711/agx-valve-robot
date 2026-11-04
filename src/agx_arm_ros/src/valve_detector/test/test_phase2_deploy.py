"""File-only installer tests in pytest temporary directories."""
import hashlib
import importlib.util
import json
from pathlib import Path
import sys

import pytest

ROOT = Path(__file__).resolve().parents[5]


def installer(monkeypatch):
    monkeypatch.syspath_prepend(str(ROOT / 'deploy'))
    spec = importlib.util.spec_from_file_location('phase2_install_files', ROOT / 'deploy/install_files.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_missing_build_changes_nothing(tmp_path, monkeypatch):
    module = installer(monkeypatch)
    work = tmp_path / 'work'
    with pytest.raises(ValueError, match='Build and review'):
        module.install(work, tmp_path / 'units', tmp_path / 'config')
    assert not work.exists()


def test_installer_copies_preserves_and_archives(tmp_path, monkeypatch):
    module = installer(monkeypatch)
    work, units, config = (tmp_path / x for x in ('work', 'units', 'config'))
    prefix = work / 'install'
    for n in ['setup.bash', 'hm_motor_control/lib/hm_motor_control/hm_motor_node',
              'valve_detector/lib/valve_detector/agx-mode',
              'valve_detector/lib/valve_detector/agx-oneshot',
              'agx_studio_common/share/agx_studio_common/config/limits.yaml',
              'agx_studio_common/share/agx_studio_common/config/site.yaml',
              'valve_perception/share/valve_perception/config/handeye_eye_in_hand.yaml',
              'hm_motor_control/share/hm_motor_control/config/site.yaml'] + [
                  name + '/share/ament_index/resource_index/packages/' + name
                  for name in ['agx_arm_bridge', 'agx_chassis_bridge', 'agx_studio_common', 'agx_studio_web', 'agx_task_workflow', 'valve_perception']]:
        f = prefix / n
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('fixture')
    units.mkdir()
    original = units / 'agx-web.service'
    original.write_text('original unit\n')
    module.install(work, units, config)
    assert (config / 'mode.yaml').read_text() == 'mode: production\n'
    assert (config / 'mode.yaml').stat().st_mode & 0o777 == 0o600
    token = (config / 'web-token').read_bytes()
    assert len(token.strip()) >= 43
    assert (config / 'web-token').stat().st_mode & 0o777 == 0o600
    (config / 'mode.yaml').write_text('mode: debug\n')
    module.install(work, units, config)
    assert (config / 'mode.yaml').read_text() == 'mode: debug\n'
    assert (config / 'web-token').read_bytes() == token
    manifests = list((work / 'deployment-archive').glob('*/MANIFEST.json'))
    assert len(manifests) == 2
    all_backups = [entry for f in manifests for entry in json.loads(f.read_text())]
    assert any(Path(e['backup']).read_text() == 'original unit\n' for e in all_backups)
    assert all(hashlib.sha256(Path(e['backup']).read_bytes()).hexdigest() == e['sha256'] for e in all_backups)
    assert str(work / 'deploy/boot/run-web.sh') in original.read_text()
    hm = (units / 'hm-motor.service').read_text()
    assert 'Restart=on-failure' in hm and '/src/' not in hm
    assert 'Restart=always' in original.read_text()


def test_no_automatic_service_actions():
    text = (ROOT / 'deploy/install_files.py').read_text()
    import ast
    tree = ast.parse(text)
    assert not any(isinstance(n, (ast.Import, ast.ImportFrom)) and
                   'subprocess' in ast.unparse(n) for n in ast.walk(tree))
    assert 'os.system' not in text and 'os.exec' not in text
