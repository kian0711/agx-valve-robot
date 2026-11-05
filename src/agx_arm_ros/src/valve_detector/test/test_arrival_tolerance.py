import copy
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from test_dog_ops import FakeBridge, PROFILE
from agx_task_workflow.dog_ops_workflow import DogOps, WorkflowError, validate_profile
from agx_task_workflow.dog_ops_web import DogOpsWeb
from agx_chassis_bridge.chassis_web import ChassisWeb


class ArrivalToleranceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        self.bridge=FakeBridge();self.ops=DogOps(self.bridge,Path(self.tmp.name)/'jobs.json')
        profile=copy.deepcopy(PROFILE)
        profile['points'][0].update(distance_tolerance=.15,angle_tolerance=5.)
        profile['points'][1].update(distance_tolerance=.6,angle_tolerance=10.)
        self.profile=self.ops.profile_put(profile)
        self.job=self.ops.jobs[self.ops.create_job(self.profile['id'])['id']]
        self.bridge.state.update(running=True,pose={'x':1.,'y':0.,'yaw':0.,'time':time.time()})

    def test_save_reload_and_legacy_default(self):
        loaded=DogOps(self.bridge,self.ops.path).profiles[self.profile['id']]
        self.assertEqual(loaded['points'][0]['distance_tolerance'],.15)
        self.assertEqual(loaded['points'][1]['angle_tolerance'],10.)
        self.assertNotIn('distance_tolerance',validate_profile(PROFILE)['points'][0])
        for value in [0,-1,True,float('nan'),float('inf'),'0.1']:
            for key in ('distance_tolerance','angle_tolerance'):
                p=copy.deepcopy(PROFILE);p['points'][0][key]=value
                with self.assertRaises(WorkflowError):validate_profile(p)

    def test_first_next_and_retracted_next_use_each_points_settings(self):
        self.job['phase']='confirm_localization';self.ops.confirm(self.job['id'],True)
        self.assertEqual(self.bridge.calls[-1][1],{'map_id':6,'waypoint_id':62,'distance_tolerance':.15,'angle_tolerance':5.})
        for phase in ['confirm_point','confirm_travel']:
            self.job.update(phase=phase,point_index=0)
            self.bridge.state['nav_serial']['active']=False
            self.ops.confirm(self.job['id'],True)
            self.assertEqual(self.bridge.calls[-1][1],{'map_id':6,'waypoint_id':63,'distance_tolerance':.6,'angle_tolerance':10.})

    def test_queue_next_job_keeps_own_tolerances(self):
        following=self.ops.jobs[self.ops.create_job(self.profile['id'])['id']]
        following['profile']['points'][0].update(distance_tolerance=.4,angle_tolerance=8.)
        self.job['phase']='done'
        self.ops.batch={'id':'batch-test','state':'running','job_ids':[self.job['id'],following['id']],'index':0,'map_id':6}
        self.ops.advance_queue()
        self.assertEqual(self.bridge.calls[-1][1]['distance_tolerance'],.4)
        self.assertEqual(self.bridge.calls[-1][1]['angle_tolerance'],8.)

    def test_web_check_matches_selected_distance_but_still_requires_arrival(self):
        web=DogOpsWeb.__new__(DogOpsWeb);web.ops=self.ops;web.bridge=self.bridge
        self.job['phase']='confirm_arrival'
        self.bridge.state['nav_serial'].update(target_id=62,arrived=True)
        self.bridge.state['pose']['x']=1.14
        web._check_auto_arrival(self.job)
        self.bridge.state['pose']['x']=1.16
        with self.assertRaises(WorkflowError):web._check_auto_arrival(self.job)
        self.job['profile']['points'][0]['distance_tolerance']=.5
        self.bridge.state['pose']['x']=1.4
        web._check_auto_arrival(self.job)
        self.bridge.state['nav_serial']['arrived']=False
        with self.assertRaises(WorkflowError):web._check_auto_arrival(self.job)

    def test_sdk_receives_meters_and_degrees_unchanged(self):
        c=Mock();c.nav_state.return_value={'code':0,'data':{'running':True,'map_id':6,'estop':{'available':True,'active':False}}}
        c.status_current_pose.return_value={'code':0,'data':{'x':1.,'y':0.}}
        c.waypoints.return_value={'code':0,'data':[{'id':62,'is_active':True}]}
        c.nav_goto_waypoint.return_value={'code':0,'data':{}}
        adapter=ChassisWeb();adapter.client=c;adapter.localization=None
        with patch('agx_chassis_bridge.chassis_web.require_boot_home'):
            adapter.command({'cmd':'goto','map_id':6,'waypoint_id':62,'distance_tolerance':.15,'angle_tolerance':5.})
            c.nav_goto_waypoint.assert_called_once_with(62,distance_tolerance=.15,angle_tolerance=5.)
            c.nav_goto_waypoint.reset_mock()
            with self.assertRaises(ValueError):adapter.command({'cmd':'goto','map_id':6,'waypoint_id':62,'distance_tolerance':-1})
            c.nav_goto_waypoint.assert_not_called()
