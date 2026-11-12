"""Deployment safeguards operate on temporary files and synthetic device state."""
import copy
import importlib.util
import json
from pathlib import Path
import xml.etree.ElementTree as ET

import pytest

ROOT = Path(__file__).resolve().parents[5]
spec = importlib.util.spec_from_file_location('arm_module_installer', ROOT / 'deploy/arm_control_modules.py')
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def idle():
    return dict(arm=dict(telemetry=dict(fresh=True, error=0), control_mode_fresh=True,
                         control_mode=1, boot_home=dict(ready=True)),
                direction=dict(active=False), workflow=dict(active=False, prepared=False),
                queue=dict(state='idle'), jobs=[dict(phase='ready')],
                motor=dict(active=False, enable_requested=False))


@pytest.mark.parametrize('change', [
    ('arm', 'servo_driver_active', True), ('arm', 'teach_pending', True),
    ('arm', 'control_mode', 2), ('arm', 'control_mode_fresh', False),
    ('direction', 'active', True), ('direction', 'active', None),
    ('workflow', 'prepared', True), ('queue', 'state', 'running'),
    ('motor', 'enable_requested', True),
])
def test_busy_or_unknown_sessions_are_not_restarted(change):
    values = idle()
    section, key, value = change
    values[section][key] = value
    with pytest.raises(RuntimeError):
        installer.check_idle(values)


def test_idle_is_read_only_and_active_tasks_are_rejected():
    values = idle()
    before = copy.deepcopy(values)
    installer.check_idle(values)
    assert values == before
    values['jobs'] = [dict(phase='confirm_arm')]
    with pytest.raises(RuntimeError):
        installer.check_idle(values)


def test_pending_gimbal_boot_action_prevents_reload(tmp_path):
    path = tmp_path / 'home.json'
    path.write_text(json.dumps(dict(enabled=True, last_boot_id='previous')))
    with pytest.raises(RuntimeError):
        installer.check_gimbal_boot(path, 'current')
    path.write_text(json.dumps(dict(enabled=True, last_boot_id='current')))
    before = path.read_bytes()
    installer.check_gimbal_boot(path, 'current')
    assert path.read_bytes() == before


def fixture(tmp_path):
    root, candidate, backup = (tmp_path / name for name in ('live', 'candidate', 'backup'))
    root.mkdir()
    candidate.mkdir()
    rel = 'src/agx_arm_ros/src/agx_studio_web/agx_studio_web/web_arm.py'
    target, source = root / rel, candidate / rel
    target.parent.mkdir(parents=True)
    source.parent.mkdir(parents=True)
    target.write_bytes(b'original\n')
    target.chmod(0o600)
    source.write_bytes(b'reviewed\n')
    entry = dict(path=rel, sha256=installer.sha(source.read_bytes()),
                 before_sha256=installer.sha(target.read_bytes()))
    return root, candidate, backup, target, entry


def test_concurrent_live_changes_are_preserved_before_any_write(tmp_path):
    root, candidate, backup, target, entry = fixture(tmp_path)
    target.write_bytes(b'operator edit\n')
    with pytest.raises(RuntimeError, match='Live file changed'):
        installer.FileTransaction(root, candidate, dict(files=[entry]), backup)
    assert target.read_bytes() == b'operator edit\n' and not backup.exists()


def test_payload_tampering_is_rejected(tmp_path):
    root, candidate, backup, target, entry = fixture(tmp_path)
    entry['sha256'] = '0' * 64
    with pytest.raises(RuntimeError, match='Candidate bytes'):
        installer.FileTransaction(root, candidate, dict(files=[entry]), backup)
    assert target.read_bytes() == b'original\n'


@pytest.mark.parametrize('name', ['../escape.py', '/absolute.py', '.env', 'g11-hm-control/control.py'])
def test_out_of_scope_paths_are_rejected(tmp_path, name):
    root, candidate, backup, _, entry = fixture(tmp_path)
    entry['path'] = name
    with pytest.raises(ValueError):
        installer.FileTransaction(root, candidate, dict(files=[entry]), backup)


def test_file_rollback_preserves_original_permissions_and_removes_only_owned_new_files(tmp_path):
    root, candidate, backup, target, entry = fixture(tmp_path)
    rel = 'src/agx_arm_ros/src/agx_arm_bridge/agx_arm_bridge/arm_application.py'
    source = candidate / rel
    source.parent.mkdir(parents=True)
    source.write_bytes(b'new module\n')
    extra = dict(path=rel, sha256=installer.sha(source.read_bytes()), before_sha256=None)
    transaction = installer.FileTransaction(root, candidate, dict(files=[entry, extra]), backup)
    transaction.apply()
    assert target.read_bytes() == b'reviewed\n'
    assert target.stat().st_mode & 0o777 == 0o600
    transaction.rollback()
    assert target.read_bytes() == b'original\n'
    assert target.stat().st_mode & 0o777 == 0o600
    assert not (root / rel).exists()


def test_rollback_does_not_overwrite_a_later_operator_edit(tmp_path):
    root, candidate, backup, target, entry = fixture(tmp_path)
    transaction = installer.FileTransaction(root, candidate, dict(files=[entry]), backup)
    transaction.apply()
    target.write_bytes(b'new operator edit\n')
    with pytest.raises(RuntimeError, match='Preserve concurrent edits'):
        transaction.rollback()
    assert target.read_bytes() == b'new operator edit\n'


def test_installed_copies_are_updated_and_rolled_back_with_sources(tmp_path):
    root, candidate, backup, _, _ = fixture(tmp_path)
    rel = 'src/agx_arm_ros/src/agx_arm_bridge/agx_arm_bridge/arm_bridge.py'
    live, source = root / rel, candidate / rel
    live.parent.mkdir(parents=True, exist_ok=True)
    source.parent.mkdir(parents=True, exist_ok=True)
    live.write_bytes(b'old bridge\n')
    source.write_bytes(b'new bridge\n')
    entry = dict(path=rel, before_sha256=installer.sha(live.read_bytes()),
                 sha256=installer.sha(source.read_bytes()))
    installed = root / installer.runtime_entries([entry])[0]['path']
    installed.parent.mkdir(parents=True)
    installed.write_bytes(live.read_bytes())
    transaction = installer.FileTransaction(root, candidate, dict(files=[entry]), backup)
    assert len(transaction.entries) == 2
    transaction.apply()
    assert installed.read_bytes() == live.read_bytes() == b'new bridge\n'
    transaction.rollback()
    assert installed.read_bytes() == live.read_bytes() == b'old bridge\n'


def test_different_installed_runtime_is_not_overwritten(tmp_path):
    root, candidate, backup, _, _ = fixture(tmp_path)
    rel = 'src/agx_arm_ros/src/agx_studio_common/agx_studio_common/snapshot_acceptance.py'
    live, source = root / rel, candidate / rel
    live.parent.mkdir(parents=True, exist_ok=True)
    source.parent.mkdir(parents=True, exist_ok=True)
    live.write_bytes(b'baseline\n')
    source.write_bytes(b'new\n')
    entry = dict(path=rel, before_sha256=installer.sha(live.read_bytes()),
                 sha256=installer.sha(source.read_bytes()))
    installed = root / installer.runtime_entries([entry])[0]['path']
    installed.parent.mkdir(parents=True)
    installed.write_bytes(b'unrelated runtime change\n')
    with pytest.raises(RuntimeError, match='Live file changed'):
        installer.FileTransaction(root, candidate, dict(files=[entry]), backup)
    assert installed.read_bytes() == b'unrelated runtime change\n'


@pytest.mark.parametrize('state', ['empty', 'skipped', 'failed'])
def test_missing_or_nonpassing_validation_cannot_authorize_deployment(tmp_path, state):
    suite = ET.Element('testsuite')
    if state != 'empty':
        for i in range(205):
            case = ET.SubElement(suite, 'testcase', name=str(i))
            ET.SubElement(case, 'skipped' if state == 'skipped' else 'failure')
    ET.ElementTree(suite).write(tmp_path / 'controls-production.xml')
    with pytest.raises(RuntimeError, match='validation did not pass'):
        installer.validate_reports(tmp_path)
