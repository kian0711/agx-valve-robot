"""All service/exec calls are mocks. No actual unit, SDK, node, or CAN is invoked."""
from source_layout import source_file, implementation_sources
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import Mock
import ast
import json
import os
import signal
import struct
import subprocess
import pytest
from valve_detector import systemd_jobs as jobs
from valve_detector import oneshot_worker as worker


@pytest.mark.parametrize('marker,invocation,cgroup,allowed', [
    ('1', 'a'*32, '0::/user.slice/app.slice/agx-web.service', True),
    ('1', 'a'*32, '0::/user.slice/app.slice/terminal.scope', False),
    ('1', '', '0::/user.slice/app.slice/agx-web.service', False),
    ('0', 'a'*32, '0::/user.slice/app.slice/agx-web.service', False)])
def test_manual_web_refused_before_resources(marker, invocation, cgroup, allowed):
    env = {'AGX_SYSTEMD_MANAGED': marker, 'INVOCATION_ID': invocation}
    if allowed:
        jobs.require_managed_web(env, cgroup)
    else:
        with pytest.raises(RuntimeError):
            jobs.require_managed_web(env, cgroup)


@pytest.mark.parametrize('pose', jobs.POSE_IDS)
@pytest.mark.parametrize('speed', [0.123456789012345, 10.01, 11, 100])
def test_return_instance_exact_speed_and_safe_unit(pose, speed):
    instance = jobs.return_instance(pose, speed)
    assert jobs.decode_return(instance) == (pose, speed)
    assert jobs.checked_unit(jobs.RETURN + instance + '.service')


@pytest.mark.parametrize('pose,speed', [('initial;id', 1), ('../initial', 1),
    ('initial', -1), ('initial', 0), ('initial', float('nan')), ('initial', True),
    ('initial', float('inf')), ('initial', float('-inf'))])
def test_bad_parameters_never_start(pose, speed):
    runner = Mock()
    with pytest.raises(ValueError):
        jobs.MotionUnits(runner).start_return(pose, speed)
    runner.assert_not_called()


@pytest.mark.parametrize('speed', [0, -1, float('nan'), float('inf'), float('-inf')])
def test_forged_encoded_speed_rejected_before_systemctl(speed):
    runner = Mock()
    unit = jobs.RETURN + 'initial-' + struct.pack('!d', speed).hex() + '-' + 'a'*32 + '.service'
    with pytest.raises(ValueError):
        jobs.MotionUnits(runner).request('start', unit)
    runner.assert_not_called()


def test_all_unit_requests_are_argv_and_audited():
    runner = Mock(return_value=NS(returncode=0, stdout=''))
    audit = Mock()
    job = jobs.MotionUnits(runner, audit).start_return('recognition', 10)
    command = runner.call_args.args[0]
    assert command[:4] == ['systemctl', '--user', '--no-block', 'start']
    assert len(command) == 5 and command[-1] == job.unit
    assert audit.call_args.args[1]['unit'] == job.unit
    for action, unit in [('restart', job.unit), ('start', 'untrusted.service')]:
        with pytest.raises(ValueError):
            jobs.MotionUnits(runner).request(action, unit)


def test_stop_independent_of_missing_limits(monkeypatch):
    owner = jobs.MotionUnits(Mock(return_value=NS(returncode=0, stdout='')))
    job = owner.start_return('initial', 10)
    monkeypatch.setattr('valve_detector.speed_limits.load_limits', Mock(side_effect=ValueError('missing')))
    job.send_signal(signal.SIGINT)
    assert owner.runner.call_args.args[0] == ['systemctl', '--user', '--no-block', 'stop', job.unit]


def test_queued_or_unknown_state_is_not_success():
    runner = Mock(return_value=NS(returncode=0, stdout='ActiveState=inactive\nSubState=dead\nExecMainStartTimestampMonotonic=0\nResult=success\nExecMainStatus=0\n'))
    job = jobs.MotionUnits(runner).start_prepare()
    assert job.poll() is None
    runner.side_effect = OSError('unavailable')
    assert job.poll() is None
    runner.side_effect = None
    job.send_signal(signal.SIGINT)
    assert job.poll() == -signal.SIGINT


@pytest.mark.parametrize('state,result,status,expected', [('active','success',0,0),
    ('failed','exit-code',7,7), ('inactive','timeout',0,1)])
def test_completion_retains_failure_and_releases_unit(state, result, status, expected):
    runner = Mock(return_value=NS(returncode=0, stdout=''))
    job = jobs.MotionUnits(runner).start_prepare()
    runner.return_value.stdout = f'ActiveState={state}\nSubState=exited\nExecMainStartTimestampMonotonic=123\nResult={result}\nExecMainStatus={status}\n'
    assert job.poll() == expected
    assert runner.call_args.args[0][2:4] == ['--no-block', 'stop']
    count = runner.call_count
    assert job.poll() == expected and runner.call_count == count


def test_preparation_argv_restores_services_and_preserves_legacy_speed(monkeypatch):
    monkeypatch.setattr('valve_detector.speed_limits.driver_speed', lambda: 100)
    legacy = NS(SPEED_PERCENT=5, CAN_INTERFACE='old', run_arm=Mock())
    runner = Mock()
    worker.prepare_work('a'*32, runner=runner, loader=lambda path: legacy,
        guard=Mock(), monitor_factory=lambda guard: nullcontext(), model_limits={'joint1': (-1, 1)})
    assert legacy.SPEED_PERCENT == 5 and legacy.CAN_INTERFACE == 'can0'
    assert runner.call_args_list[0].args[0] == ['systemctl','--user','stop',*worker.SERVICES]
    assert runner.call_args_list[-1].args[0] == ['systemctl','--user','start',*worker.SERVICES]
    legacy.run_arm.assert_called_once_with(check_only=False, seed_limits={'joint1': (-1, 1)}, prepare_planning=True)


def test_preparation_failures_restore_and_invalid_mode_never_operates(monkeypatch):
    monkeypatch.setattr('valve_detector.speed_limits.driver_speed', lambda: 2)
    legacy = NS(SPEED_PERCENT=5, CAN_INTERFACE='old', run_arm=Mock(side_effect=RuntimeError('fixture')))
    runner = Mock()
    with pytest.raises(RuntimeError):
        worker.prepare_work('a'*32, runner=runner, loader=lambda path: legacy,
            guard=Mock(), monitor_factory=lambda guard: nullcontext(), model_limits={})
    assert legacy.SPEED_PERCENT == 2
    assert runner.call_args.args[0][2] == 'start'
    runner.reset_mock()
    monkeypatch.setattr('valve_detector.speed_limits.driver_speed', Mock(side_effect=ValueError('invalid mode speed')))
    with pytest.raises(ValueError):
        worker.prepare_work('a'*32, runner=runner)
    runner.assert_not_called()


def test_return_exec_is_fixed_argv_only(tmp_path, monkeypatch):
    helper = tmp_path / 'return helper.py'
    helper.write_text('fixture only')
    monkeypatch.setattr(worker.paths, 'workspace_path', lambda value: helper)
    execute = Mock()
    worker.return_work(jobs.return_instance('rotation', 8.5), execv=execute)
    assert execute.call_args.args[1][1:] == [str(helper),'--execute','--speed-deg-s','8.5','--pose-id','rotation']


def test_motion_lock_serializes_and_survives_exec(tmp_path):
    tmp_path.chmod(0o700)
    with worker.motion_lock(tmp_path) as fd:
        assert os.get_inheritable(fd)
        with pytest.raises(BlockingIOError):
            with worker.motion_lock(tmp_path):
                pytest.fail('second motion lock acquired')


def test_no_direct_web_process_launch_or_shell():
    root = Path(__file__).resolve().parents[1] / 'valve_detector'
    for name in ['web_camera_valve.py','dog_ops_bridge.py']:
        text = source_file(name).read_text()
        assert 'subprocess.Popen' not in text
        assert 'source /opt/ros' not in text
        assert 'bash -c' not in text and 'bash -lc' not in text
    tree = ast.parse(source_file('web_camera_valve').read_text())
    cls = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == 'ValveWebNode')
    init = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == '__init__')
    assert ast.unparse(init.body[0]) == 'require_managed_web()'


def test_chassis_guard_uses_token_and_rejects_navigation(monkeypatch):
    monkeypatch.setattr('valve_detector.web_security.read_web_token', lambda: 'fixture-token-only')
    context = Mock()
    context.__enter__ = Mock(return_value=NS(read=lambda: json.dumps({'connected':True,'state':{'nav_serial':{'active':True},'estop':{'available':True,'active':False}}}).encode()))
    context.__exit__ = Mock(return_value=False)
    fetch = Mock(return_value=context)
    monkeypatch.setattr(worker.urllib.request, 'urlopen', fetch)
    with pytest.raises(RuntimeError):
        worker.check_chassis()
    request = fetch.call_args.args[0]
    assert request.get_header('Authorization') == 'Bearer fixture-token-only'


def test_watchdog_failure_interrupts_and_cannot_report_success(monkeypatch):
    guard = Mock(side_effect=[None, RuntimeError('fixture-private-detail')])
    interrupt = Mock()
    monkeypatch.setattr(worker._thread, 'interrupt_main', interrupt)
    class Thread:
        def __init__(self, target, **kwargs):
            self.target = target
        def start(self):
            self.target()
        def join(self, **kwargs):
            pass
    monkeypatch.setattr(worker.threading, 'Thread', Thread)
    watchdog = worker.ChassisWatchdog(guard)
    watchdog.closed = Mock()
    watchdog.closed.wait.return_value = False
    watchdog.__enter__()
    interrupt.assert_called_once()
    with pytest.raises(RuntimeError, match='watchdog'):
        watchdog.__exit__(None, None, None)


def test_stop_during_return_submission_cancels_new_unit(monkeypatch):
    import threading
    from valve_detector.dog_ops_bridge import DogOpsBridge
    event = threading.Event()
    job = Mock()
    def submit(*args):
        event.set()
        return job
    bridge = NS(_recovery_cancel=event, node=NS(motion_units=NS(start_return=submit)))
    monkeypatch.setattr('valve_detector.saved_pose.select_pose', Mock())
    with pytest.raises(ValueError, match='取消'):
        DogOpsBridge._launch_return(bridge, Path('/tmp/unused.log'), 9, 'initial')
    job.send_signal.assert_called_once_with(signal.SIGINT)
