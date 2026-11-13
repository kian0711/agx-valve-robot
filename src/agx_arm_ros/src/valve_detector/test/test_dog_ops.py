import tempfile
import time
import unittest
from pathlib import Path

from valve_detector.dog_ops_workflow import DogOps, WorkflowError, validate_profile
from valve_detector.dog_ops_web import DogOpsWeb


PROFILE = {
    "name": "两点巡检",
    "map_id": 6,
    "points": [
        {"waypoint_id": 62, "camera": {"start": True, "valve_detection": True}},
        {"waypoint_id": 63},
    ],
}


class FakeBridge:
    def __init__(self):
        self.calls = []
        self.state = {
            "connected": True,
            "estop": {"available": True, "active": False},
            "battery_percent": 36,
            "running": False,
            "map_id": 6,
            "nav_serial": {"active": False, "target_id": 0, "arrived": False},
            "pose": None,
        }
        self.run = {"active": False, "run_id": None, "state": "finished"}

    def chassis_state(self):
        return self.state.copy()

    def chassis_tasks(self):
        return [{"id": 5, "runnable": True, "lifecycle": "active",
                 "program": {"blocks": {"blocks": [{"type": "robot_stand"}]}}}]

    def chassis_current_run(self):
        return self.run.copy()

    def chassis_map(self, map_id):
        assert map_id == 6
        return {"waypoints": [
            {"id": 62, "is_active": True, "point": {"x": 1.0, "y": 0.0}, "distance_tolerance": .1},
            {"id": 63, "is_active": True, "point": {"x": 2.0, "y": 0.0}, "distance_tolerance": .1},
        ]}

    def chassis_command(self, command, **data):
        self.calls.append((command, data))
        if command == "stand":
            self.run = {"active": True, "run_id": 7, "state": "running"}
            return {"run_id": 7}
        if command == "start":
            self.state["running"] = True
            return {"ok": True}
        if command == "goto":
            self.state["nav_serial"] = {"active": True, "target_id": data["waypoint_id"], "arrived": False}
            return {"ok": True}
        if command == "stop":
            self.state["nav_serial"]["active"] = False
            return {"ok": True}
        if command == "stop_nav":
            self.state["running"] = False
            return {"ok": True}
        raise AssertionError(command)

    def camera_action(self, action):
        self.calls.append((action, {}))
        return {"ok": True}

    def camera_status(self):
        return {}

    def ensure_arm_ready(self):
        state = self.arm_status()
        if not state.get('execution_ready'):
            raise WorkflowError('机械臂执行未就绪')
        return state

    def arm_status(self):
        return {"execution_ready": True, "travel_ready": True, "fault_code": 0}

    def arm_action(self, action, **data):
        self.calls.append((action, data))
        return {"ok": True}


class WorkflowTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.bridge = FakeBridge()
        self.path = Path(self.tmp.name) / "jobs.json"
        self.ops = DogOps(self.bridge, self.path)
        profile = self.ops.profile_put(PROFILE)
        self.job_id = self.ops.create_job(profile["id"])["id"]

    def tearDown(self):
        self.tmp.cleanup()

    def _get_to_navigation(self):
        self.ops.start_job(self.job_id, site_safe=True)
        self.bridge.run = {"active": False, "run_id": 7, "state": "finished"}
        self.assertEqual(self.ops.poll(self.job_id)["phase"], "confirm_stand")
        self.ops.confirm(self.job_id, True)
        self.bridge.state["pose"] = {"x": 0.0, "y": 0.0, "yaw": 0.0}
        self.assertEqual(self.ops.poll(self.job_id)["phase"], "confirm_localization")
        self.ops.confirm(self.job_id, True)

    def test_two_point_flow_waits_for_physical_confirmation(self):
        self._get_to_navigation()
        self.assertEqual(self.bridge.calls[-1], ("goto", {"map_id": 6, "waypoint_id": 62}))
        self.bridge.state["nav_serial"]["arrived"] = True
        self.assertEqual(self.ops.poll(self.job_id)["phase"], "confirm_arrival")
        self.assertEqual(self.bridge.calls[-1][0], "goto")
        self.ops.confirm(self.job_id, True)
        self.assertEqual(self.ops.job_get(self.job_id)["phase"], "confirm_point")
        self.assertIn(("start_detector", {}), self.bridge.calls)
        self.ops.confirm(self.job_id, True)
        self.assertEqual(self.bridge.calls[-1], ("goto", {"map_id": 6, "waypoint_id": 63}))
        self.bridge.state["nav_serial"]["arrived"] = True
        self.assertEqual(self.ops.poll(self.job_id)["phase"], "confirm_arrival")
        self.ops.confirm(self.job_id, True)
        self.ops.confirm(self.job_id, True)
        self.assertEqual(self.ops.job_get(self.job_id)["phase"], "done")

    def test_low_battery_does_not_send_motion(self):
        self.bridge.state["battery_percent"] = 10
        with self.assertRaisesRegex(WorkflowError, "低于任务下限"):
            self.ops.start_job(self.job_id, site_safe=True)
        self.assertEqual(self.bridge.calls, [])

    def test_only_one_current_runnable_stand_task_can_start(self):
        valid = self.bridge.chassis_tasks()[0]
        for tasks in ([{k: v for k, v in valid.items() if k != 'runnable'}],
                      [{**valid, 'runnable': False}],
                      [{**valid, 'lifecycle': 'legacy'}],
                      [valid, {**valid, 'id': 6}]):
            with self.subTest(tasks=tasks):
                self.bridge.chassis_tasks = lambda: tasks
                with self.assertRaisesRegex(WorkflowError, '唯一的单次站立任务'):
                    self.ops.start_job(self.job_id, site_safe=True)
                self.assertEqual(self.bridge.calls, [])

    def _live_localization(self):
        self.bridge.state.update(running=True, pose={'x':1.,'y':0.,'yaw':0.,'time':time.time()},
                                 localization={'valid':True})

    def test_deleted_job_recreated_reuses_localization_without_motion(self):
        profile_id = self.ops.job_get(self.job_id)['profile_id']
        self.ops.job_delete(self.job_id)
        new_id = self.ops.create_job(profile_id)['id']
        self._live_localization()
        job = self.ops.start_job(new_id, site_safe=True, auto_mode=True)
        self.assertEqual(job['phase'], 'confirm_localization')
        self.assertTrue(job['reused_localization'])
        self.assertFalse(job['auto_authorized'])
        self.assertEqual(self.bridge.calls, [])
        self.ops.confirm(new_id, True, run_all=True)
        self.assertEqual(self.bridge.calls[-1][0], 'goto')

    def test_queue_can_reuse_idle_localization(self):
        self._live_localization()
        batch = self.ops.start_queue(site_safe=True)
        self.assertEqual(batch['state'], 'waiting_confirmation')
        self.assertEqual(self.ops.job_get(self.job_id)['phase'], 'confirm_localization')
        self.assertEqual(self.bridge.calls, [])

    def test_actual_navigation_still_blocks_new_job(self):
        self._live_localization()
        self.bridge.state['nav_serial']['active'] = True
        with self.assertRaisesRegex(WorkflowError, '正在前往路点'):
            self.ops.start_job(self.job_id, site_safe=True)
        self.assertEqual(self.bridge.calls, [])

    def test_invalid_or_other_map_localization_is_not_reused(self):
        self._live_localization()
        self.bridge.state['localization']['valid'] = False
        with self.assertRaisesRegex(WorkflowError, '定位无效'):
            self.ops.start_job(self.job_id, site_safe=True)
        self.bridge.state['localization']['valid'] = True
        self.bridge.state['pose']['time'] = time.time()-10
        with self.assertRaisesRegex(WorkflowError, '过期'):
            self.ops.start_job(self.job_id, site_safe=True)
        self.bridge.state['map_id'] = 7
        with self.assertRaisesRegex(WorkflowError, '地图与任务不同'):
            self.ops.start_job(self.job_id, site_safe=True)
        self.assertEqual(self.bridge.calls, [])

    def test_third_point_retracts_before_task_completes_even_below_nav_battery(self):
        profile = {**PROFILE, 'points': [
            {'waypoint_id':point_id, 'arm':{'action':'saved_pose', 'pose_name':'阀门识别位置', 'return_before_next':True}}
            for point_id in (62,63,64)]}
        self.ops.job_update(self.job_id, profile)
        self._live_localization()
        self.ops.jobs[self.job_id].update(phase='confirm_point',point_index=2)
        self.bridge.state['battery_percent'] = 18
        self.bridge.arm_status = lambda: {'execution_ready':True,'travel_ready':False,'fault_code':0,
                                          'saved_pose':{'active':False,'phase':'done'},'retract':{'returncode':None}}
        self.assertEqual(self.ops.confirm(self.job_id, True)['phase'], 'confirm_retract')
        self.assertEqual(self.ops.confirm(self.job_id, True)['phase'], 'arm_retracting')
        self.assertEqual(self.bridge.calls[-1][0], 'return_initial_pose')
        self.bridge.arm_status = lambda: {'execution_ready':True,'travel_ready':True,'fault_code':0,
                                          'retract':{'returncode':0}}
        self.assertEqual(self.ops.poll(self.job_id)['phase'], 'confirm_travel')
        self.assertEqual(self.ops.confirm(self.job_id, True)['phase'], 'done')
        self.assertFalse(any(call[0]=='goto' for call in self.bridge.calls))

    def test_low_battery_after_retract_blocks_next_navigation(self):
        self._live_localization()
        self.ops.jobs[self.job_id].update(phase='confirm_travel',point_index=0)
        self.bridge.state['battery_percent'] = 18
        with self.assertRaisesRegex(WorkflowError, '低于任务下限'):
            self.ops.confirm(self.job_id, True)
        self.assertEqual(self.bridge.calls, [])

    def test_point_transition_waits_for_localization_without_cancelling_map(self):
        self._live_localization()
        self.ops.jobs[self.job_id].update(phase='confirm_travel',point_index=0)
        self.bridge.state['localization']['valid'] = False
        job=self.ops.confirm(self.job_id,True)
        self.assertEqual(job['phase'],'waiting_localization')
        self.assertEqual(self.bridge.calls,[])
        self.bridge.state['localization']['valid'] = True
        self.assertEqual(self.ops.poll(self.job_id)['phase'],'confirm_travel')
        self.assertEqual(self.bridge.calls,[])
        self.assertEqual(self.ops.confirm(self.job_id,True)['phase'],'navigating')
        self.assertEqual(self.bridge.calls[-1][1]['waypoint_id'],63)

    def test_localization_wait_timeout_does_not_send_motion(self):
        self._live_localization()
        self.ops.jobs[self.job_id].update(phase='confirm_travel',point_index=0)
        self.bridge.state['localization']['valid'] = False
        self.ops.confirm(self.job_id,True)
        self.ops.jobs[self.job_id]['localization_wait_started_at']=time.time()-31
        self.assertEqual(self.ops.poll(self.job_id)['phase'],'failed')
        self.assertEqual(self.bridge.calls,[])

    def test_localization_recovery_jump_does_not_resume_motion(self):
        self._live_localization()
        self.ops.jobs[self.job_id].update(phase='confirm_travel',point_index=0)
        self.bridge.state['localization']['valid']=False
        self.ops.confirm(self.job_id,True)
        self.bridge.state['localization']['valid']=True
        self.bridge.state['pose']['x']=10
        self.assertEqual(self.ops.poll(self.job_id)['phase'],'failed')
        self.assertEqual(self.bridge.calls,[])

    def test_localization_lost_between_poll_and_goto_waits(self):
        self._live_localization()
        self.ops.jobs[self.job_id].update(phase='confirm_travel',point_index=0)
        def rejected(command, **kwargs):
            self.bridge.state['localization']={'valid':False,'reason':'SLAM 位姿无效'}
            raise ValueError('SLAM 位姿无效')
        self.bridge.chassis_command=rejected
        self.assertEqual(self.ops.confirm(self.job_id,True)['phase'],'waiting_localization')
        self.assertEqual(self.bridge.calls,[])

    def test_invalid_localization_stops_active_navigation(self):
        self._get_to_navigation()
        self.bridge.state['localization'] = {'valid': False, 'reason': 'SLAM NaN'}
        job = self.ops.poll(self.job_id)
        self.assertEqual(job['phase'], 'failed')
        self.assertEqual(job['error'], 'SLAM NaN')
        self.assertEqual(self.bridge.calls[-1][0], 'stop')

    def test_refused_arrival_stops_navigation(self):
        self._get_to_navigation()
        self.bridge.state["nav_serial"]["arrived"] = True
        self.ops.poll(self.job_id)
        job = self.ops.confirm(self.job_id, False)
        self.assertEqual(job["phase"], "failed")
        self.assertEqual([call[0] for call in self.bridge.calls[-2:]], ["stop", "stop_nav"])

    def test_restart_never_resumes_movement(self):
        self.ops.start_job(self.job_id, site_safe=True)
        calls_before = len(self.bridge.calls)
        reloaded = DogOps(self.bridge, self.path)
        self.assertEqual(reloaded.job_get(self.job_id)["phase"], "failed")
        self.assertEqual(len(self.bridge.calls), calls_before)

    def test_unrecognized_arm_target_rejected(self):
        profile = {**PROFILE, "points": [{"waypoint_id": 62, "arm": {"action": "saved_pose", "pose_name": "unknown"}}]}
        with self.assertRaisesRegex(WorkflowError, "只支持"):
            validate_profile(profile)

    def test_arm_must_retract_before_next_navigation(self):
        profile = {**PROFILE, "points": [
            {"waypoint_id": 62, "arm": {"action": "saved_pose", "pose_name": "阀门识别位置"}},
            {"waypoint_id": 63},
        ]}
        profile_id = self.ops.profile_put(profile)["id"]
        job_id = self.ops.create_job(profile_id)["id"]
        self.ops.start_job(job_id, site_safe=True)
        self.bridge.run = {"active": False, "run_id": 7, "state": "finished"}
        self.ops.poll(job_id)
        self.ops.confirm(job_id, True)
        self.bridge.state["pose"] = {"x": 0.0, "y": 0.0, "yaw": 0.0}
        self.ops.poll(job_id)
        self.ops.confirm(job_id, True)
        self.bridge.state["nav_serial"]["arrived"] = True
        self.ops.poll(job_id)
        self.assertEqual(self.ops.confirm(job_id, True)["phase"], "confirm_arm")
        self.ops.confirm(job_id, True)
        self.bridge.arm_status = lambda: {"execution_ready": True, "fault_code": 0,
            "saved_pose": {"phase": "done", "active": False}, "travel_ready": False,
            "retract": {"returncode": None}}
        self.assertEqual(self.ops.poll(job_id)["phase"], "confirm_point")
        self.assertEqual(self.ops.confirm(job_id, True)["phase"], "confirm_retract")
        self.assertNotEqual(self.bridge.calls[-1][0], "goto")
        self.assertEqual(self.ops.confirm(job_id, True)["phase"], "arm_retracting")
        self.bridge.arm_status = lambda: {"execution_ready": True, "fault_code": 0,
            "saved_pose": {"phase": "done", "active": False}, "travel_ready": True,
            "retract": {"returncode": 0}}
        self.assertEqual(self.ops.poll(job_id)["phase"], "confirm_travel")
        self.ops.confirm(job_id, True)
        self.assertEqual(self.bridge.calls[-1], ("goto", {"map_id": 6, "waypoint_id": 63}))

    def test_one_confirmation_runs_point_and_returns_arm_at_last_point(self):
        profile = {**PROFILE, "points": [{
            "waypoint_id": 62,
            "camera": {"start": True, "valve_detection": True},
            "arm": {"action": "saved_pose", "pose_name": "阀门识别位置", "return_initial_after": True},
        }]}
        profile_id = self.ops.profile_put(profile)["id"]
        job_id = self.ops.create_job(profile_id)["id"]
        web = DogOpsWeb.__new__(DogOpsWeb)
        web.ops, web.bridge = self.ops, self.bridge
        self.ops.start_job(job_id, site_safe=True, auto_mode=True)
        self.bridge.run = {"active": False, "run_id": 7, "state": "finished"}
        web._advance_auto_job(self.ops.job_get(job_id))
        self.assertEqual(self.ops.job_get(job_id)["phase"], "localizing")
        self.bridge.state["pose"] = {"x": 0., "y": 0., "yaw": 0., "time": time.time()}
        web._advance_auto_job(self.ops.job_get(job_id))
        self.assertEqual(self.ops.job_get(job_id)["phase"], "confirm_localization")
        self.ops.confirm(job_id, True, run_all=True)
        self.assertTrue(self.ops.job_get(job_id)["auto_authorized"])
        self.bridge.state["pose"] = {"x": 1.01, "y": 0., "yaw": 0., "time": time.time()}
        self.bridge.state["nav_serial"]["arrived"] = True
        web._advance_auto_job(self.ops.job_get(job_id))
        self.assertEqual(self.ops.job_get(job_id)["phase"], "confirm_arm")
        self.assertIn(("start_detector", {}), self.bridge.calls)
        web._advance_auto_job(self.ops.job_get(job_id))
        self.assertEqual(self.ops.job_get(job_id)["phase"], "arm_running")
        self.bridge.arm_status = lambda: {"execution_ready": True, "fault_code": 0,
            "saved_pose": {"phase": "done", "active": False}, "travel_ready": False,
            "retract": {"returncode": None}}
        web._advance_auto_job(self.ops.job_get(job_id))
        self.assertEqual(self.ops.job_get(job_id)["phase"], "confirm_retract")
        web._advance_auto_job(self.ops.job_get(job_id))
        self.assertEqual(self.ops.job_get(job_id)["phase"], "arm_retracting")
        self.bridge.arm_status = lambda: {"execution_ready": True, "fault_code": 0,
            "saved_pose": {"phase": "done", "active": False}, "travel_ready": True,
            "retract": {"returncode": 0}}
        web._advance_auto_job(self.ops.job_get(job_id))
        self.assertEqual(self.ops.job_get(job_id)["phase"], "done")
        self.assertEqual(sum(call[0] == "return_initial_pose" for call in self.bridge.calls), 1)

    def test_auto_arrival_rejects_pose_far_from_target(self):
        web = DogOpsWeb.__new__(DogOpsWeb)
        web.ops, web.bridge = self.ops, self.bridge
        self.bridge.state["pose"] = {"x": 0., "y": 0., "yaw": 0., "time": time.time()}
        self.bridge.state["nav_serial"] = {"target_id": 62, "arrived": True}
        with self.assertRaisesRegex(WorkflowError, "偏离工作点"):
            web._check_auto_arrival(self.ops.job_get(self.job_id))

    def test_profile_and_queued_job_can_be_edited_and_deleted(self):
        original = self.ops.job_get(self.job_id)["profile"]
        profile_id = self.ops.job_get(self.job_id)["profile_id"]
        changed = {**PROFILE, "name": "修改后的模板", "points": [{"waypoint_id": 63}]}
        self.ops.profile_put(changed, profile_id=profile_id)
        self.assertEqual(self.ops.job_get(self.job_id)["profile"], original)
        updated = self.ops.job_update(self.job_id, changed)
        self.assertEqual(updated["profile"]["name"], "修改后的模板")
        self.assertIsNone(updated["profile_id"])
        self.ops.profile_delete(profile_id)
        self.assertFalse(any(p["id"] == profile_id for p in self.ops.profile_list()))
        self.assertTrue(self.ops.job_delete(self.job_id)["deleted"])
        with self.assertRaisesRegex(WorkflowError, "任务不存在"):
            self.ops.job_get(self.job_id)

    def test_running_job_cannot_be_edited_or_deleted(self):
        profile_id = self.ops.job_get(self.job_id)["profile_id"]
        self.ops.start_job(self.job_id, site_safe=True)
        with self.assertRaisesRegex(WorkflowError, "当前阶段"):
            self.ops.job_update(self.job_id, PROFILE)
        with self.assertRaisesRegex(WorkflowError, "运行中的任务不能删除"):
            self.ops.job_delete(self.job_id)
        with self.assertRaisesRegex(WorkflowError, "运行中的任务配置不能修改"):
            self.ops.profile_put(PROFILE, profile_id=profile_id)
        with self.assertRaisesRegex(WorkflowError, "运行中的任务正在使用"):
            self.ops.profile_delete(profile_id)

    def test_return_before_next_option_retracts_without_saved_pose(self):
        profile = {**PROFILE, "points": [
            {"waypoint_id": 62, "arm": {"action": "none", "return_before_next": True}},
            {"waypoint_id": 63},
        ]}
        profile_id = self.ops.profile_put(profile)["id"]
        job_id = self.ops.create_job(profile_id)["id"]
        self.ops.start_job(job_id, site_safe=True)
        self.bridge.run = {"active": False, "run_id": 7, "state": "finished"}
        self.ops.poll(job_id)
        self.ops.confirm(job_id, True)
        self.bridge.state["pose"] = {"x": 0., "y": 0., "yaw": 0.}
        self.ops.poll(job_id)
        self.ops.confirm(job_id, True)
        self.bridge.state["nav_serial"]["arrived"] = True
        self.ops.poll(job_id)
        self.ops.confirm(job_id, True)
        self.bridge.arm_status = lambda: {"execution_ready": True, "fault_code": 0,
            "travel_ready": False, "retract": {"returncode": None}}
        self.assertEqual(self.ops.confirm(job_id, True)["phase"], "confirm_retract")
        self.assertEqual(self.ops.confirm(job_id, True)["phase"], "arm_retracting")

    def test_next_navigation_requires_arm_stowed_even_without_option(self):
        self._get_to_navigation()
        self.bridge.state["nav_serial"]["arrived"] = True
        self.ops.poll(self.job_id)
        self.ops.confirm(self.job_id, True)
        self.bridge.arm_status = lambda: {"execution_ready": True, "fault_code": 0,
            "travel_ready": False, "retract": {"returncode": None}}
        self.assertEqual(self.ops.confirm(self.job_id, True)["phase"], "confirm_retract")
        self.assertNotEqual(self.bridge.calls[-1][0], "goto")

    def test_queue_runs_two_jobs_in_order_without_second_stand(self):
        self.ops.job_update(self.job_id, {**PROFILE, "points": [{"waypoint_id": 62}]})
        second_profile = self.ops.profile_put({**PROFILE, "name": "第二任务", "points": [{"waypoint_id": 63}]})
        second_id = self.ops.create_job(second_profile["id"])["id"]
        batch = self.ops.start_queue(site_safe=True)
        self.assertEqual(batch["job_ids"], [self.job_id, second_id])
        self.assertEqual(batch["state"], "waiting_confirmation")
        self.bridge.run = {"active": False, "run_id": 7, "state": "finished"}
        self.ops.poll(self.job_id)
        self.ops.confirm(self.job_id, True)
        self.bridge.state["pose"] = {"x": 0., "y": 0., "yaw": 0., "time": time.time()}
        self.ops.poll(self.job_id)
        self.ops.confirm(self.job_id, True, run_all=True)
        self.assertEqual(self.ops.advance_queue()["state"], "running")
        self.bridge.state["pose"] = {"x": 1., "y": 0., "yaw": 0., "time": time.time()}
        self.bridge.state["nav_serial"]["arrived"] = True
        self.ops.poll(self.job_id)
        self.ops.confirm(self.job_id, True)
        self.ops.confirm(self.job_id, True)
        self.assertEqual(self.ops.job_get(self.job_id)["phase"], "done")
        self.bridge.state["nav_serial"]["active"] = False
        self.assertEqual(self.ops.advance_queue()["index"], 1)
        self.assertEqual(self.ops.job_get(second_id)["phase"], "navigating")
        self.assertEqual(sum(call[0] == "stand" for call in self.bridge.calls), 1)
        self.assertEqual(self.bridge.calls[-1], ("goto", {"map_id": 6, "waypoint_id": 63}))
        self.bridge.state["pose"] = {"x": 2., "y": 0., "yaw": 0., "time": time.time()}
        self.bridge.state["nav_serial"]["arrived"] = True
        self.ops.poll(second_id)
        self.ops.confirm(second_id, True)
        self.ops.confirm(second_id, True)
        self.assertEqual(self.ops.advance_queue()["state"], "done")

    def test_queue_reorders_and_does_not_resume_after_restart(self):
        profile = self.ops.profile_put({**PROFILE, "points": [{"waypoint_id": 63}]})
        second_id = self.ops.create_job(profile["id"])["id"]
        self.ops.job_move(second_id, "up")
        self.assertEqual([job["id"] for job in self.ops.job_list()[:2]], [second_id, self.job_id])
        self.ops.start_queue(site_safe=True)
        count = len(self.bridge.calls)
        restored = DogOps(self.bridge, self.path)
        self.assertEqual(restored.queue_status()["state"], "failed")
        self.assertEqual(restored.job_get(second_id)["phase"], "failed")
        self.assertEqual(restored.job_get(self.job_id)["phase"], "ready")
        self.assertEqual(len(self.bridge.calls), count)

    def test_queue_returns_arm_before_first_job_when_needed(self):
        self.bridge.arm_status = lambda: {"execution_ready": True, "travel_ready": False,
                                          "fault_code": 0, "busy": None, "retract": {"returncode": None}}
        batch = self.ops.start_queue(site_safe=True)
        self.assertEqual(batch["state"], "pre_retract")
        self.assertEqual(self.bridge.calls[-1][0], "return_initial_pose")
        self.assertEqual(self.ops.job_get(self.job_id)["phase"], "ready")
        self.bridge.arm_status = lambda: {"execution_ready": True, "travel_ready": True,
                                          "fault_code": 0, "busy": None, "retract": {"returncode": 0}}
        self.assertEqual(self.ops.advance_queue()["state"], "waiting_confirmation")
        self.assertEqual(self.ops.job_get(self.job_id)["phase"], "standing")

    def test_queue_retracts_last_point_arm_before_next_job(self):
        self.ops.job_update(self.job_id, {**PROFILE, "points": [{
            "waypoint_id": 62, "arm": {"action": "saved_pose", "pose_name": "阀门识别位置"}}]})
        second = self.ops.profile_put({**PROFILE, "points": [{"waypoint_id": 63}]})
        second_id = self.ops.create_job(second["id"])["id"]
        self.ops.start_queue(site_safe=True)
        self.bridge.run = {"active": False, "run_id": 7, "state": "finished"}
        self.ops.poll(self.job_id)
        self.ops.confirm(self.job_id, True)
        self.bridge.state["pose"] = {"x": 0., "y": 0., "yaw": 0., "time": time.time()}
        self.ops.poll(self.job_id)
        self.ops.confirm(self.job_id, True, run_all=True)
        self.ops.advance_queue()
        self.bridge.state["nav_serial"]["arrived"] = True
        self.ops.poll(self.job_id)
        self.ops.confirm(self.job_id, True)
        self.ops.confirm(self.job_id, True)
        self.bridge.arm_status = lambda: {"execution_ready": True, "fault_code": 0,
            "saved_pose": {"phase": "done", "active": False}, "travel_ready": False,
            "retract": {"returncode": None}}
        self.ops.poll(self.job_id)
        self.assertEqual(self.ops.confirm(self.job_id, True)["phase"], "confirm_retract")
        self.assertEqual(self.ops.job_get(second_id)["phase"], "ready")
        self.ops.confirm(self.job_id, True)
        self.bridge.arm_status = lambda: {"execution_ready": True, "fault_code": 0,
            "saved_pose": {"phase": "done", "active": False}, "travel_ready": True,
            "retract": {"returncode": 0}}
        self.ops.poll(self.job_id)
        self.ops.confirm(self.job_id, True)
        self.assertEqual(self.ops.job_get(self.job_id)["phase"], "done")

    def test_queue_failure_does_not_start_next_job(self):
        next_profile = self.ops.profile_put({**PROFILE, "points": [{"waypoint_id": 63}]})
        next_id = self.ops.create_job(next_profile["id"])["id"]
        self.ops.start_queue(site_safe=True)
        self.ops.jobs[self.job_id]["phase"] = "failed"
        calls = len(self.bridge.calls)
        self.assertEqual(self.ops.advance_queue()["state"], "failed")
        self.assertEqual(self.ops.job_get(next_id)["phase"], "ready")
        self.assertEqual(len(self.bridge.calls), calls)


if __name__ == "__main__":
    unittest.main()

