"""Machine-dog mobile operations API mounted in the existing 8082 Web server."""
from agx_studio_common import paths as _paths
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.dog_ops_web')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)

import math
import threading
import time

from agx_task_workflow.dog_ops_bridge import DogOpsBridge
from agx_task_workflow.dog_ops_workflow import DogOps, WorkflowError, ACTIVE
from agx_task_workflow.boot_home import BootHome, require_boot_home


class DogOpsWeb:
    def __init__(self, node, storage=None, *, start_worker=True, report_tasks=False):
        self.bridge = DogOpsBridge(node)
        path = storage or str(_paths.config_file('dog-ops.json'))
        if report_tasks:
            from agx_task_workflow.task_feed import ReportingDogOps
            self.ops = ReportingDogOps(self.bridge, path)
            self.task_feed = self.ops.feed
        else:
            self.ops = DogOps(self.bridge, path)
            self.task_feed = None
        self._worker_stop = threading.Event()
        if start_worker:
            threading.Thread(target=self._run_auto_jobs, name='dog-ops-auto', daemon=True).start()
            self.boot_home = BootHome(self)
            threading.Thread(target=self.boot_home.run, name='arm-boot-home', daemon=True).start()

    def request_worker_stop(self):
        """Wake both scheduler loops. This does not cancel in-flight commands."""
        self._worker_stop.set()

    def _check_auto_arrival(self, job):
        point_id = job['profile']['points'][job['point_index']]['waypoint_id']
        state = self.bridge.chassis_state()
        pose = state.get('pose') or {}
        # Use the same fresh SDK arrival evidence as poll/confirm; otherwise an
        # SDK-only arrival advances poll and is immediately rejected here.
        nav = self.ops._arrival_feedback(job, state)
        if nav.get('target_id') != point_id or nav.get('arrived') is not True:
            raise WorkflowError('底盘到达反馈已变化')
        if not isinstance(pose.get('time'), (int, float)) or abs(time.time() - pose['time']) > 5:
            raise WorkflowError('定位位姿不新鲜，不能自动确认到达')
        waypoints = self.bridge.chassis_map(job['profile']['map_id']).get('waypoints', [])
        target = next((item for item in waypoints if int(item['id']) == point_id), None)
        coords = (target or {}).get('point') or {}
        if not all(isinstance(item, (int, float)) and math.isfinite(item) for item in
                   (pose.get('x'), pose.get('y'), coords.get('x'), coords.get('y'))):
            raise WorkflowError('缺少实时定位或目标坐标，不能自动确认到达')
        tolerance = max(.2, min(.35, float(target.get('distance_tolerance') or .1) + .1))
        tolerance = job['profile']['points'][job['point_index']].get('distance_tolerance', tolerance)
        if math.hypot(pose['x'] - coords['x'], pose['y'] - coords['y']) > tolerance:
            raise WorkflowError('底盘报告到达，但定位位置偏离工作点')

    def _advance_auto_job(self, job):
        gates = {'confirm_arrival', 'confirm_arm', 'confirm_point', 'confirm_retract', 'confirm_travel'}
        job = self.ops.poll(job['id'])
        if job['phase'] == 'confirm_stand':
            # Starting localization is stationary. The one on-site
            # confirmation happens after a live map pose is available.
            self.ops.confirm(job['id'], True)
        elif job.get('auto_authorized') and job['phase'] in gates:
            if job['phase'] in {'confirm_arm', 'confirm_retract'}:
                self.bridge.ensure_arm_ready()
            if job['phase'] == 'confirm_arrival':
                self._check_auto_arrival(job)
            self.ops.confirm(job['id'], True)

    def _run_auto_jobs(self):
        while not self._worker_stop.wait(.75):
            # Creation and deletion mutate jobs under this same lock. Release
            # it before polling the owner or advancing the queue.
            with self.ops._lock:
                job = self.active_job()
            if self._worker_stop.is_set():
                return
            try:
                if job and job.get('auto_mode'):
                    self._advance_auto_job(job)
                    if self._worker_stop.is_set():
                        return
                self.ops.advance_queue()
            except Exception as exc:
                _exception_logger.warning('dog_ops_web.DogOpsWeb._run_auto_jobs: exception handled (details omitted)')
                try:
                    if self.ops.queue_status().get('state') in {'pre_retract', 'waiting_confirmation', 'running'}:
                        self.ops.fail_queue(str(exc))
                    elif job and job.get('auto_mode'):
                        with self.ops._lock:
                            current = self.ops.jobs.get(job['id'])
                            if current and current['phase'] in ACTIVE:
                                current['error'] = str(exc)
                                self.ops._event(current, '连续执行保护停止', error=str(exc))
                        self.ops.cancel(job['id'])
                except Exception:
                    _safety_logger.error('dog_ops_web.DogOpsWeb._run_auto_jobs: exception handled (details omitted)')
                    pass

    def active_job(self):
        return next((job for job in self.ops.jobs.values() if job.get('phase') in ACTIVE), None)

    def manual_chassis_guard(self, data):
        if self.bridge.recovery['active']:
            if data.get('cmd') not in ('stop', 'stop_nav'):
                raise WorkflowError('机械臂恢复中，禁止底盘动作')
            self.bridge._recovery_cancel.set()
        job = self.active_job()
        if not job:
            return
        if data.get('cmd') not in ('stop', 'stop_nav'):
            raise WorkflowError('机器狗移动任务正在运行；请先取消任务')
        if job.get('phase')=='valve_running':self.bridge.point_valve.stop()
        # Manual stop must remain available. Mark the job stopped so polling
        # cannot move to the next point based on an old arrival notification.
        with self.ops._lock:
            job['phase'] = 'failed'
            job['error'] = '人工停止底盘'
            self.ops._event(job, '人工停止底盘，任务已中止')

    def get(self, route):
        parts = [part for part in route.split('/') if part]
        if parts == ['state']:
            return self.bridge.chassis_state()
        if parts == ['recovery']:
            return self.bridge.recovery_status()
        if parts == ['maps']:
            return self.bridge.chassis_maps()
        if len(parts) == 2 and parts[0] == 'maps':
            return self.bridge.chassis_map(int(parts[1]))
        if parts == ['profiles']:
            return self.ops.profile_list()
        if parts == ['jobs']:
            return self.ops.job_list()
        if parts == ['queue']:
            return self.ops.queue_status()
        if len(parts) == 2 and parts[0] == 'jobs':
            return self.ops.job_get(parts[1])
        if len(parts) == 3 and parts[0] == 'jobs' and parts[2] == 'poll':
            return self.ops.poll(parts[1])
        raise WorkflowError('接口不存在')

    def post(self, route, data):
        parts = [part for part in route.split('/') if part]
        if parts == ['localization', 'reseed']:
            if data.get('pose_confirmed') is not True:
                raise WorkflowError('必须现场确认当前位置与朝向')
            if self.active_job() or self.ops.queue_status().get('state') in {'pre_retract','waiting_confirmation','running'} or self.bridge.node.workflow.active or self.bridge.node.workflow.prepared:
                raise WorkflowError('请先停止当前任务和队列')
            return self.bridge.chassis_command('relocalize', map_id=int(data['map_id']),
                waypoint_id=int(data['waypoint_id']), pose_confirmed=True)
        if parts in (['recovery', 'start'], ['recovery', 'return'], ['recovery', 'control']):
            if data.get('site_safe') is not True:
                raise WorkflowError('必须先确认机械臂回位空间安全和急停可用')
            if self.active_job() or self.ops.queue_status().get('state') in {'pre_retract','waiting_confirmation','running'} or self.bridge.node.workflow.active or self.bridge.node.workflow.prepared:
                raise WorkflowError('请先停止任务队列和当前作业再恢复')
            options = {'return_only': True} if parts[-1] == 'return' else ({'align_only':True} if parts[-1]=='control' else {})
            return self.bridge.recover_arm(speed_deg_s=data.get('speed_deg_s',9.),pose_id=data.get('pose_id','initial'),
                                          client=None if parts[-1]=='control' else data.get('client'),seq=None if parts[-1]=='control' else data.get('seq'), distance_mm=data.get('distance_mm'), **options)
        if parts == ['recovery', 'heartbeat']:
            return self.bridge.recovery_heartbeat(data.get('client'),data.get('seq'))
        if parts == ['recovery', 'stop']:
            return self.bridge.cancel_recovery(data)
        if self.bridge.recovery['active'] and (parts == ['queue','start'] or (len(parts)==3 and parts[0]=='jobs' and parts[2] in {'start','confirm'})):
            raise WorkflowError('机械臂恢复中，请等待核验完成')
        if parts == ['login']:
            self.bridge.login(str(data.get('username', '')), str(data.get('password', '')))
            return {'connected': True}
        if parts == ['profiles']:
            return self.ops.profile_put(data)
        if len(parts) == 3 and parts[0] == 'profiles':
            if parts[2] == 'update':
                return self.ops.profile_put(data, profile_id=parts[1])
            if parts[2] == 'delete':
                return self.ops.profile_delete(parts[1])
        if parts == ['jobs']:
            return self.ops.create_job(str(data.get('profile_id', '')))
        if parts == ['queue', 'start']:
            require_boot_home()
            if data.get('site_safe') is True:
                if self.active_job() or self.ops.queue_status().get('state') in {'pre_retract','waiting_confirmation','running'}:
                    raise WorkflowError('已有运行中的任务，请先停止')
                self.bridge.ensure_arm_ready()
            return self.ops.start_queue(site_safe=data.get('site_safe') is True)
        if parts == ['queue', 'stop']:
            return self.ops.cancel_queue()
        if len(parts) == 3 and parts[0] == 'jobs':
            job_id = parts[1]
            if parts[2] == 'move':
                return self.ops.job_move(job_id, str(data.get('direction', '')))
            if parts[2] == 'update':
                return self.ops.job_update(job_id, data)
            if parts[2] == 'delete':
                return self.ops.job_delete(job_id)
            if parts[2] == 'start':
                require_boot_home()
                job = self.ops.job_get(job_id)
                if data.get('site_safe') is True and any(p['arm'].get('action') == 'saved_pose' or p['arm'].get('return_initial_after') or p['arm'].get('return_before_next') for p in job['profile']['points']):
                    if self.active_job() or job['phase'] != 'ready':
                        raise WorkflowError('任务未处于待开始状态')
                    self.bridge.ensure_arm_ready()
                return self.ops.start_job(job_id, site_safe=data.get('site_safe') is True,
                                          auto_mode=data.get('auto_mode') is True)
            if parts[2] == 'confirm':
                if not isinstance(data.get('accepted'), bool):
                    raise WorkflowError('必须明确确认或否定')
                if data['accepted'] and self.ops.job_get(job_id)['phase'] in {'confirm_arm','confirm_retract'}:
                    self.bridge.ensure_arm_ready()
                return self.ops.confirm(job_id, data['accepted'], run_all=data.get('run_all') is True)
            if parts[2] == 'cancel':
                return self.ops.cancel(job_id)
        raise WorkflowError('接口不存在')
