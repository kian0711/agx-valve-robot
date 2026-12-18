"""Offline boot sequencing tests; no ROS services or motor commands."""
import ast
import json
import math
import os
from pathlib import Path
import sys
import tempfile
import threading
import time
import types
import unittest
from unittest.mock import Mock, patch
ROOT=Path(__file__).resolve().parents[1]
SOURCE=ROOT/'src/agx_arm_ros/src/agx_task_workflow/agx_task_workflow/boot_home.py'
class BootJogReadyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name);self.config=self.root/'config';self.state=self.root/'state';boot=self.root/'boot';boot.write_text('boot-test')
        self.target={f'joint{i}':0.0 for i in range(1,8)}
        self.config.write_text(json.dumps({'enabled':True,'startup_jog_pose_id':'test-ready','startup_jog_target':self.target}))
        self.paused=Mock(return_value=False)
        self.ns=dict(json=json,math=math,os=os,threading=threading,time=time,Path=Path,
                     CONFIG=self.config,STATE=self.state,BOOT_ID=boot,auto_home_paused_for_can=self.paused,
                     boot_status=lambda:{**json.loads(self.state.read_text()),'ready':json.loads(self.state.read_text())['phase']=='ready'},require_boot_home=Mock())
        tree=ast.parse(SOURCE.read_text());cls=next(n for n in tree.body if isinstance(n,ast.ClassDef) and n.name=='BootHome')
        exec(compile(ast.Module(body=[cls],type_ignores=[]),str(SOURCE),'exec'),self.ns)
        self.selector=Mock(return_value=('test-ready','Ready',self.target))
        modules={'agx_arm_bridge':types.ModuleType('agx_arm_bridge'),
                 'agx_arm_bridge.saved_pose':types.SimpleNamespace(select_pose=self.selector),
                 'agx_arm_bridge.arm_bridge':types.SimpleNamespace(JOINT_LIMITS={})}
        p=patch.dict(sys.modules,modules);p.start();self.addCleanup(p.stop)
        self.arm={'travel_ready':True,'execution_ready':True,'telemetry':{
            'fresh':True,'error':0,'velocity':[0.]*7,'joints':dict(self.target),'gripper':{'fault':False}}}
        self.bridge=Mock();self.bridge.arm_status.return_value=self.arm
        self.bridge.announce_boot_home.return_value={'interface_accepted':True}
        self.bridge.recovery={'active':False,'phase':'done','pose_id':'test-ready'}
        self.bridge.recovery['client']='boot-jog-ready'
        self.bridge.recover_arm.side_effect=lambda **kw: self.bridge.recovery.update(seq=kw['seq'])
        self.home=self.ns['BootHome'](types.SimpleNamespace(bridge=self.bridge))
    def handoff(self, ready=False):
        self.home.save('waiting', 'aligned', aligned_rad=[0.] * 7, verify_ready_only=ready)
        self.arm.update(control_mode=1, joint_ready=True, enable_service=True, travel_ready=False)
        self.arm['telemetry'].update(moveit=True, arm_jog_ready=True, arm_status=0)
        self.bridge.recovery = {'phase': 'idle', 'active': False}
        self.bridge.node.workflow = types.SimpleNamespace(active=False, prepared=False)
        self.bridge.chassis_state.return_value = {'connected': True, 'estop': {'available': True}}
        self.home.web.active_job = Mock(return_value=None)
        self.home.web.ops = Mock()
        self.home.web.ops.queue_status.return_value = {'state': 'idle'}
        self.home._start_limit_prepare = Mock(return_value=False)
        self.bridge.recover_arm.side_effect = None

    def test_handoff_waits_for_chassis_then_returns_once_at_low_speed(self):
        self.handoff()
        chassis = self.bridge.chassis_state.return_value
        chassis['estop']['active'] = True
        self.home.tick()
        self.assertIn('aligned_rad', json.loads(self.state.read_text()))
        self.bridge.recover_arm.assert_not_called()
        chassis['estop']['active'] = False
        self.home.tick()
        self.assertEqual(self.phase(), 'homing')
        self.assertEqual(self.bridge.recover_arm.call_args.kwargs['speed_deg_s'], 4.)
        self.bridge.recovery['active'] = True
        self.home.tick()
        self.bridge.recover_arm.assert_called_once()

    def test_drift_after_sdk_handoff_does_not_start_homing(self):
        self.handoff()
        self.arm['telemetry']['joints']['joint7'] = math.radians(.2)
        self.home.tick()
        self.assertEqual(self.phase(), 'failed')
        self.arm['telemetry']['fresh'] = False
        self.home.offline_at = time.monotonic() - 10
        self.home.tick()
        self.assertEqual(self.phase(), 'failed')
        self.bridge.recover_arm.assert_not_called()

    def test_verified_initial_pose_does_not_stow_or_unfold_again(self):
        self.handoff(ready=True)
        poses = types.SimpleNamespace(load_control_initial=Mock(return_value=self.target))
        with patch.dict(sys.modules, {'agx_arm_bridge.operator_poses': poses}):
            self.home.tick()
            self.assertEqual(self.phase(), 'preparing_jog')
            for i in range(7):
                self.observe(i * .12)
        self.assertEqual(self.phase(), 'ready')
        self.bridge.recover_arm.assert_not_called()

    def test_estop_during_stationary_verification_blocks_ready(self):
        self.handoff(ready=True)
        poses = types.SimpleNamespace(load_control_initial=Mock(return_value=self.target))
        with patch.dict(sys.modules, {'agx_arm_bridge.operator_poses': poses}):
            self.home.tick()
            self.bridge.chassis_state.return_value['estop']['active'] = True
            self.observe(0.)
        self.assertEqual(self.phase(), 'failed')
        self.bridge.recover_arm.assert_not_called()

    def test_failed_target_check_does_not_auto_retry_on_next_tick(self):
        self.selector.return_value=('test-ready','Ready',dict(self.target,joint7=.3))
        self.home.completed('home')
        self.selector.reset_mock()
        self.home.tick()
        self.assertEqual(self.phase(),'failed')
        self.selector.assert_not_called()
        self.bridge.recover_arm.assert_not_called()

    def test_interrupted_stage_stays_failed_after_web_restart(self):
        self.home.completed('home')
        self.home.jog_prepare=None
        self.home.tick()
        self.bridge.recover_arm.reset_mock()
        restarted=self.ns['BootHome'](types.SimpleNamespace(bridge=self.bridge))
        restarted.tick()
        self.assertEqual(self.phase(),'failed')
        self.bridge.recover_arm.assert_not_called()

    def phase(self):return json.loads(self.state.read_text())['phase']
    def test_tick_tracks_preparation_without_releasing_gate(self):
        self.home.completed('home');self.bridge.recovery['active']=True
        self.home.tick();self.assertEqual(self.phase(),'preparing_jog')
        self.bridge.recover_arm.assert_called_once()
    def test_ready_boot_restart_does_not_expand_again(self):
        self.home._completed('ready');self.home.tick()
        self.bridge.recover_arm.assert_not_called()
    def test_legacy_site_keeps_existing_home(self):
        self.config.write_text('{"enabled":true}');self.home.completed('home')
        self.assertEqual(self.phase(),'ready');self.bridge.recover_arm.assert_not_called()
    def test_configured_site_uses_guarded_slow_return(self):
        self.home.completed('home')
        self.assertEqual(self.phase(),'preparing_jog')
        self.bridge.recover_arm.assert_called_once()
        args=self.bridge.recover_arm.call_args.kwargs
        self.assertEqual({k:v for k,v in args.items() if k!='seq'},
                         dict(speed_deg_s=4.,pose_id='test-ready',client='boot-jog-ready',return_only=True))
        self.assertIs(type(args['seq']),int)
        self.bridge.announce_boot_home.assert_not_called()
    def test_changed_pose_is_rejected_before_motion(self):
        self.selector.return_value=('test-ready','Ready',dict(self.target,joint7=.3))
        self.home.completed('home');self.assertEqual(self.phase(),'failed')
        self.bridge.recover_arm.assert_not_called()
    def test_maintenance_does_not_start(self):
        self.paused.return_value=True;self.home.completed('home')
        self.bridge.recover_arm.assert_not_called();self.assertFalse(self.state.exists())
    def test_non_stowed_or_faulted_start_rejected(self):
        for fault in ('stow','gripper'):
            with self.subTest(fault=fault):
                self.arm['travel_ready']=fault!='stow'
                self.arm['telemetry']['gripper']['fault']=fault=='gripper'
                self.home.completed('home');self.assertEqual(self.phase(),'failed')
        self.bridge.recover_arm.assert_not_called()
    def observe(self, seconds, speed=0., offset=0.):
        self.arm['telemetry']['velocity'][0] = speed
        self.arm['telemetry']['joints']['joint1'] = math.radians(offset)
        with patch.object(time, 'monotonic', return_value=seconds):
            self.home.tick()

    def test_waits_for_completion_before_reading_final_snapshot(self):
        self.home.completed('home')
        self.bridge.arm_status.reset_mock()
        self.bridge.recovery['active'] = True
        self.observe(0)
        self.bridge.arm_status.assert_not_called()
        self.bridge.recovery['active'] = False
        for i in range(8):
            self.observe(1 + i * .12)
        self.assertEqual(self.phase(), 'ready')
        self.bridge.recover_arm.assert_called_once()

    def planning_lag(self):
        self.arm.update(execution_ready=False, control_mode_fresh=True, control_mode=1,
                        enabled_result=True, joint_ready=True, limit_recovery={'phase':'idle'})
        self.arm['telemetry'].update(arm_status=0, moveit=True, arm_jog_ready=False)

    def test_planning_must_realign_then_complete_a_new_quiet_window(self):
        self.home.completed('home')
        for i in range(5):
            self.observe(i * .12)
        self.planning_lag()
        self.observe(.6)
        self.assertEqual(self.phase(), 'preparing_jog')
        self.arm.update(execution_ready=True)
        self.arm['telemetry']['arm_jog_ready'] = True
        self.observe(.75)
        self.assertEqual(self.phase(), 'preparing_jog')
        for i in range(1, 8):
            self.observe(.75 + i * .12)
        self.assertEqual(self.phase(), 'ready')
        self.bridge.recover_arm.assert_called_once()

    def test_planning_lag_never_retries_motion_or_extends_deadline(self):
        self.home.completed('home')
        self.planning_lag()
        self.observe(0)
        self.observe(8.1)
        self.assertEqual(self.phase(), 'failed')
        self.bridge.recover_arm.assert_called_once()
        self.bridge.announce_boot_home.assert_not_called()

    def test_fault_during_alignment_fails_immediately(self):
        self.home.completed('home')
        self.planning_lag()
        self.observe(0)
        self.arm['telemetry']['gripper']['fault'] = True
        self.observe(.12)
        self.assertEqual(self.phase(), 'failed')
        self.assertIn('夹爪', json.loads(self.state.read_text())['message'])
        self.bridge.recover_arm.assert_called_once()

    def test_velocity_spikes_require_quiet_endpoints_and_stable_positions(self):
        self.home.completed('home')
        self.arm['travel_ready'] = False
        for i, speed in enumerate([.035, .012, .006, .046, .039, .06, .01, .01, .052]):
            self.observe(i * .12, speed, .012 if i % 2 else -.012)
            self.assertEqual(self.phase(), 'preparing_jog')
        self.observe(1.08, .002)
        self.assertEqual(self.phase(), 'ready')
        self.bridge.announce_boot_home.assert_called_once()
        self.bridge.recover_arm.assert_called_once()

    def test_velocity_never_settles_no_replay(self):
        self.home.completed('home')
        for i in range(42):
            self.observe(i * .2, .01)
        self.assertEqual(self.phase(), 'failed')
        self.assertIn('停稳', json.loads(self.state.read_text())['message'])
        self.bridge.recover_arm.assert_called_once()

    def test_drift_or_sampling_gap_invalidates_window(self):
        for kind in ('gap', 'drift'):
            with self.subTest(kind=kind):
                self.home.completed('home')
                for i in range(5):
                    self.observe(i * .12)
                self.observe(1.4 if kind == 'gap' else .72, offset=.05 if kind == 'drift' else 0.)
                self.assertEqual(self.phase(), 'preparing_jog')
                self.observe(8.1)
                self.assertEqual(self.phase(), 'failed')

    def test_session_change_and_faults_block_even_after_quiet_samples(self):
        for kind in ('seq', 'can', 'gripper', 'busy', 'stale'):
            with self.subTest(kind=kind):
                self.home.completed('home')
                for i in range(5):
                    self.observe(i * .12)
                t = self.arm['telemetry']
                if kind == 'seq': self.bridge.recovery['seq'] += 1
                if kind == 'can': self.paused.return_value = True
                if kind == 'gripper': t['gripper']['fault'] = True
                if kind == 'busy': t['busy'] = 'moving'
                if kind == 'stale': t['fresh'] = False
                self.observe(.75)
                self.assertEqual(self.phase(), 'failed')
                self.paused.return_value = False
                t.update(fresh=True, busy=None, gripper={'fault':False})
        self.bridge.announce_boot_home.assert_not_called()
    def test_active_return_keeps_gate_closed(self):
        self.home.completed('home');self.bridge.recovery['active']=True
        self.home._wait_jog_prepare(self.arm);self.assertEqual(self.phase(),'preparing_jog')
    def test_bad_completion_never_unlocks(self):
        for kind in ('position','stale','wrong_pose','failure'):
            with self.subTest(kind=kind):
                self.arm['telemetry'].update(joints=dict(self.target),velocity=[0.]*7,fresh=True)
                self.bridge.recovery.update(phase='done',pose_id='test-ready')
                self.home.completed('home')
                if kind=='position':self.arm['telemetry']['joints']['joint7']=.1
                if kind=='stale':self.arm['telemetry']['fresh']=False
                if kind=='wrong_pose':self.bridge.recovery['pose_id']='initial'
                if kind=='failure':self.bridge.recovery['phase']='failed'
                self.home._wait_jog_prepare(self.arm);self.assertEqual(self.phase(),'failed')
    def test_restart_during_preparation_never_restarts_motion(self):
        self.home.completed('home');self.bridge.recover_arm.reset_mock()
        self.home.jog_prepare=None;self.home._wait_jog_prepare(self.arm)
        self.assertEqual(self.phase(),'failed');self.bridge.recover_arm.assert_not_called()
if __name__=='__main__':unittest.main()
