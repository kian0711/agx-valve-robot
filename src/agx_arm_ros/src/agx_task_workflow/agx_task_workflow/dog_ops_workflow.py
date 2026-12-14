"""Explicit, resumable workflow for chassis, camera and arm operations.

The bridge is supplied by the host Web process. Authorized tasks advance through
start_job/confirm and poll; status snapshots alone never start a task.
"""

from __future__ import annotations
import logging as _exception_logging
_exception_logger = _exception_logging.getLogger('valve_detector.dog_ops_workflow')
_safety_logger = _exception_logging.getLogger("valve_detector.safety." + __name__)

import copy
import json
import math
from agx_studio_common.speed_limits import requested_speed
import os
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Protocol


from agx_task_workflow.point_valve_task import validate_valve
from agx_chassis_bridge.execution_feedback import run_feedback

class WorkflowError(ValueError):
    pass


class Bridge(Protocol):
    def chassis_state(self) -> dict[str, Any]: ...
    def chassis_tasks(self) -> list[dict[str, Any]]: ...
    def chassis_current_run(self) -> dict[str, Any]: ...
    def chassis_map(self, map_id: int) -> dict[str, Any]: ...
    def chassis_command(self, command: str, **data: Any) -> dict[str, Any]: ...
    def camera_action(self, action: str) -> dict[str, Any]: ...
    def camera_status(self) -> dict[str, Any]: ...
    def arm_status(self) -> dict[str, Any]: ...
    def arm_action(self, action: str, **data: Any) -> dict[str, Any]: ...
    # saved_pose_move implementation owns heartbeat until the move ends.
    # arm_status().travel_ready must reflect checked real joint feedback.


ACTIVE = {
    "standing", "confirm_stand", "localizing", "confirm_localization",
    "navigating", "confirm_arrival", "confirm_arm", "arm_running",
    "confirm_point", "confirm_retract", "arm_retracting", "confirm_travel",
    "waiting_localization", "valve_running",
    "point_stopping_navigation", "point_posture_running", "confirm_point_posture", "point_relocalizing",
}
TERMINAL = {"done", "failed", "cancelled"}


def _int_id(value: Any, label: str) -> int:
    if isinstance(value, bool):
        raise WorkflowError(f"{label}必须是正整数")
    try:
        result = int(value)
    except (TypeError, ValueError) as exc:
        raise WorkflowError(f"{label}必须是正整数") from exc
    if result <= 0 or str(result) != str(value).strip():
        raise WorkflowError(f"{label}必须是正整数")
    return result


def validate_profile(raw: dict[str, Any]) -> dict[str, Any]:
    """Validate a user-authored template; never persist credentials or tokens."""
    if not isinstance(raw, dict):
        raise WorkflowError("任务配置必须是对象")
    if set(raw) - {"name", "map_id", "minimum_soc_percent", "points", "arm_speed_deg_s"}:
        raise WorkflowError("任务配置包含不支持的字段")
    name = raw.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 80:
        raise WorkflowError("任务名称长度应为 1 至 80 字符")
    map_id = _int_id(raw.get("map_id"), "地图 ID")
    minimum = raw.get("minimum_soc_percent", 20)
    if isinstance(minimum, bool) or not isinstance(minimum, (int, float)) or not 5 <= minimum <= 100:
        raise WorkflowError("最低电量应为 5 至 100")
    points = raw.get("points")
    if not isinstance(points, list) or not 1 <= len(points) <= 50:
        raise WorkflowError("至少选择一个、最多 50 个工作点")
    cleaned = []
    for item in points:
        if not isinstance(item, dict) or set(item) - {"waypoint_id", "camera", "arm", "valve", "posture", "posture_confirm", "distance_tolerance", "angle_tolerance"}:
            raise WorkflowError("工作点配置格式错误")
        tolerances = {}
        for key, maximum, label in [('distance_tolerance', 10., '位置容差（米）'), ('angle_tolerance', 180., '角度容差（度）')]:
            value = item.get(key)
            if value is not None:
                if isinstance(value, bool) or not isinstance(value, (int,float)) or not math.isfinite(value) or not 0 < value <= maximum:
                    raise WorkflowError(f'{label}必须大于 0 且不超过 {maximum:g}')
                tolerances[key] = float(value)
        posture = item.get('posture', 'none')
        if posture not in ('none', 'stand', 'sit'):
            raise WorkflowError('到点姿态必须选择保持不变、站立或坐下')
        if not isinstance(item.get('posture_confirm', False), bool):
            raise WorkflowError('姿态现场确认开关必须是布尔值')
        waypoint_id = _int_id(item.get("waypoint_id"), "工作点 ID")
        camera = item.get("camera") or {}
        arm = item.get("arm") or {}
        if not isinstance(camera, dict) or set(camera) - {"start", "valve_detection"}:
            raise WorkflowError("相机配置格式错误")
        if not isinstance(arm, dict) or set(arm) - {"action", "pose_name", "return_initial_after", "return_before_next", "steps"}:
            raise WorkflowError("机械臂配置格式错误")
        if not all(isinstance(camera.get(key, False), bool) for key in ("start", "valve_detection")):
            raise WorkflowError("相机开关必须是布尔值")
        if camera.get("valve_detection") and not camera.get("start"):
            raise WorkflowError("启用识别前必须启用相机")
        arm_action = arm.get("action", "none")
        if arm_action not in ("none", "saved_pose"):
            raise WorkflowError("机械臂操作暂只支持已保存姿态")
        pose_name = arm.get("pose_name", "")
        steps=arm.get('steps',[])
        if not isinstance(steps,list) or len(steps)>30:raise WorkflowError('最多30个动作')
        from agx_arm_bridge.custom_poses import CustomPoses
        custom_ids={row['id'] for row in CustomPoses().records()} if any(isinstance(x,dict) and str(x.get('pose_id','')).startswith('custom-') for x in steps) else set()
        for step in steps:
            if (not isinstance(step,dict) or not {'pose_id','delay_s'} <= set(step)
                    or set(step)-{'pose_id','delay_s','speed_deg_s'}
                    or step['pose_id'] not in ({'recognition','rotation','handle_horizontal','handle_vertical','initial'} | custom_ids)):
                raise WorkflowError('位置动作格式错误')
            if 'speed_deg_s' in step:
                requested_speed(step['speed_deg_s'])
            d=step['delay_s']
            if isinstance(d,bool) or not isinstance(d,(int,float)) or not math.isfinite(d) or not 0<=d<=600:raise WorkflowError('等待时间应为0至600秒')
        if steps:arm_action,pose_name='saved_pose','阀门识别位置'

        if arm_action == "saved_pose" and pose_name != "阀门识别位置":
            raise WorkflowError("当前只支持已核对的阀门识别位置")
        if not isinstance(arm.get("return_initial_after", False), bool):
            raise WorkflowError("机械臂回开机位置开关必须是布尔值")
        if not isinstance(arm.get("return_before_next", False), bool):
            raise WorkflowError("前往下一点前回位开关必须是布尔值")
        valve=validate_valve(item.get('valve'))
        if valve['enabled']:
            if steps and steps[-1]['pose_id']!='recognition':raise WorkflowError('阀门作业前最后一步必须是识别位置')
            if arm_action != 'saved_pose':raise WorkflowError('自动阀门作业必须先到阀门识别位置')
            if not camera.get('start'):raise WorkflowError('自动阀门作业必须启用相机')
        cleaned.append({
            "waypoint_id": waypoint_id, "valve": valve, "posture": posture, "posture_confirm": item.get('posture_confirm', False), **tolerances,
            "camera": {"start": camera.get("start", False), "valve_detection": camera.get("valve_detection", False)},
            "arm": {"steps": copy.deepcopy(steps), "action": arm_action, "pose_name": pose_name if arm_action == "saved_pose" else "",
                    "return_initial_after": arm.get("return_initial_after", False),
                    "return_before_next": arm.get("return_before_next", False)},
        })
    return {"name": name.strip(), "map_id": map_id, "minimum_soc_percent": float(minimum), "arm_speed_deg_s": requested_speed(raw.get('arm_speed_deg_s',9.)), "points": cleaned}


class DogOps:
    """One active mobile job, with explicit human confirmation at physical gates.

    The bridge must return normalized dictionaries. The host adapter translates
    existing Web and NavClient responses into this small contract.
    """

    def __init__(self, bridge: Bridge, data_file: str | os.PathLike[str]):
        self.bridge = bridge
        self.path = Path(data_file)
        self._lock = threading.RLock()
        self.profiles: dict[str, dict[str, Any]] = {}
        self.jobs: dict[str, dict[str, Any]] = {}
        self.queue_order: list[str] = []
        self.batch: dict[str, Any] | None = None
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.profiles = data.get("profiles", {})
        self.jobs = data.get("jobs", {})
        known = data.get("queue_order") or []
        self.queue_order = [job_id for job_id in known if job_id in self.jobs and self.jobs[job_id]["phase"] == "ready"]
        self.queue_order.extend(job["id"] for job in sorted(self.jobs.values(), key=lambda item: item["created_at"])
                                if job["phase"] == "ready" and job["id"] not in self.queue_order)
        self.batch = data.get("batch")
        if self.batch and self.batch.get("state") in {"pre_retract", "waiting_confirmation", "running"}:
            self.batch["state"] = "failed"
            self.batch["error"] = "Web 服务重启；队列不会自动继续"
        for job in self.jobs.values():
            if job.get("phase") in ACTIVE:
                job["phase"] = "failed"
                job["error"] = "Web 服务重启；不会自动恢复运动，请核对现场后新建任务"
        self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_name(self.path.name + ".tmp")
        with temp.open("w", encoding="utf-8") as stream:
            json.dump({"profiles": self.profiles, "jobs": self.jobs, "queue_order": self.queue_order,
                       "batch": self.batch}, stream, ensure_ascii=False, indent=2)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temp, self.path)

    def _event(self, job: dict[str, Any], message: str, **facts: Any) -> None:
        job["updated_at"] = time.time()
        job.setdefault("events", []).append({"at": job["updated_at"], "message": message, "facts": facts})
        job["events"] = job["events"][-200:]
        self._save()

    def profile_put(self, profile: dict[str, Any], profile_id: str | None = None) -> dict[str, Any]:
        with self._lock:
            item = validate_profile(profile)
            if profile_id is not None and profile_id not in self.profiles:
                raise WorkflowError("任务配置不存在")
            profile_id = profile_id or uuid.uuid4().hex
            if profile_id in self.profiles and any(
                job["profile_id"] == profile_id and job["phase"] in ACTIVE for job in self.jobs.values()
            ):
                raise WorkflowError("运行中的任务配置不能修改")
            self.profiles[profile_id] = item
            self._save()
            return {"id": profile_id, **copy.deepcopy(item)}

    def profile_list(self) -> list[dict[str, Any]]:
        with self._lock:
            return [{"id": key, **copy.deepcopy(value)} for key, value in self.profiles.items()]

    def profile_delete(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            if profile_id not in self.profiles:
                raise WorkflowError("任务配置不存在")
            if any(job.get("profile_id") == profile_id and job.get("phase") in ACTIVE for job in self.jobs.values()):
                raise WorkflowError("运行中的任务正在使用此配置")
            removed = self.profiles.pop(profile_id)
            self._save()
            return {"id": profile_id, "deleted": True, "name": removed["name"]}

    def create_job(self, profile_id: str) -> dict[str, Any]:
        with self._lock:
            if profile_id not in self.profiles:
                raise WorkflowError("任务配置不存在")
            job_id = uuid.uuid4().hex
            job = {
                "id": job_id, "profile_id": profile_id,
                "profile": copy.deepcopy(self.profiles[profile_id]),
                "phase": "ready", "point_index": 0, "created_at": time.time(),
                "updated_at": time.time(), "events": [], "error": None,
            }
            self.jobs[job_id] = job
            self.queue_order.append(job_id)
            self._event(job, "任务已创建")
            return copy.deepcopy(job)

    def job_get(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            if job_id not in self.jobs:
                raise WorkflowError("任务不存在")
            return copy.deepcopy(self.jobs[job_id])

    def job_list(self) -> list[dict[str, Any]]:
        with self._lock:
            queued = [self.jobs[job_id] for job_id in self.queue_order
                      if job_id in self.jobs and self.jobs[job_id]["phase"] == "ready"]
            other = sorted((job for job in self.jobs.values() if job not in queued),
                           key=lambda item: item["created_at"], reverse=True)
            return [copy.deepcopy(job) for job in queued + other]

    def job_update(self, job_id: str, profile: dict[str, Any]) -> dict[str, Any]:
        with self._lock:
            job = self._job(job_id, "ready")
            self._check_batch_edit(job_id)
            job["profile"] = validate_profile(profile)
            job["profile_id"] = None
            job["point_index"] = 0
            self._event(job, "待执行任务配置已编辑")
            return copy.deepcopy(job)

    def job_delete(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise WorkflowError("任务不存在")
            if job["phase"] in ACTIVE:
                raise WorkflowError("运行中的任务不能删除，请先取消并确认停止")
            self._check_batch_edit(job_id)
            self.jobs.pop(job_id)
            if job_id in self.queue_order:
                self.queue_order.remove(job_id)
            self._save()
            return {"id": job_id, "deleted": True}

    def _check_batch_edit(self, job_id: str) -> None:
        if self.batch and self.batch.get("state") in {"pre_retract", "waiting_confirmation", "running"} and job_id in self.batch.get("job_ids", []):
            raise WorkflowError("连续队列运行期间不能修改或删除其中的任务")

    def job_move(self, job_id: str, direction: str) -> list[dict[str, Any]]:
        with self._lock:
            self._job(job_id, "ready")
            if self.batch and self.batch.get("state") in {"pre_retract", "waiting_confirmation", "running"}:
                raise WorkflowError("连续队列运行期间不能调整顺序")
            if direction not in {"up", "down"}:
                raise WorkflowError("队列方向无效")
            index = self.queue_order.index(job_id)
            other = index + (-1 if direction == "up" else 1)
            if 0 <= other < len(self.queue_order):
                self.queue_order[index], self.queue_order[other] = self.queue_order[other], self.queue_order[index]
                self._save()
            return self.job_list()

    def queue_status(self) -> dict[str, Any]:
        with self._lock:
            return copy.deepcopy(self.batch) if self.batch else {"state": "idle", "job_ids": []}

    def start_queue(self, *, site_safe: bool = False) -> dict[str, Any]:
        with self._lock:
            if site_safe is not True:
                raise WorkflowError("请先确认全部任务路径及机械臂运动区域安全、实体急停可用")
            if self.batch and self.batch.get("state") in {"pre_retract", "waiting_confirmation", "running"}:
                raise WorkflowError("已有连续队列正在执行")
            if any(job["phase"] in ACTIVE for job in self.jobs.values()):
                raise WorkflowError("已有运行中的机器狗任务")
            ids = [job_id for job_id in self.queue_order if self.jobs[job_id]["phase"] == "ready"]
            if not ids:
                raise WorkflowError("队列中没有待开始任务")
            profiles = [self.jobs[job_id]["profile"] for job_id in ids]
            map_id = profiles[0]["map_id"]
            if any(profile["map_id"] != map_id for profile in profiles):
                raise WorkflowError("连续队列中的任务必须使用同一张地图")
            state = self.bridge.chassis_state()
            self._check_connected(state)
            self._check_battery(state, max(profile["minimum_soc_percent"] for profile in profiles))
            self._check_start_navigation(state, map_id)
            if self.bridge.chassis_current_run().get("active"):
                raise WorkflowError("底盘已有运行中的任务")
            waypoints = {int(point["id"]): point for point in self.bridge.chassis_map(map_id).get("waypoints", [])}
            for profile in profiles:
                for point in profile["points"]:
                    wp = waypoints.get(point["waypoint_id"])
                    if not wp or wp.get("is_active") is False:
                        raise WorkflowError(f"工作点 {point['waypoint_id']} 不在地图中或已停用")
            arm = self.bridge.arm_status()
            if arm.get("fault_code", 0) != 0 or arm.get("busy"):
                raise WorkflowError("机械臂故障或正在执行动作")
            batch = {"id": uuid.uuid4().hex, "job_ids": ids, "index": 0, "map_id": map_id,
                     "state": "waiting_confirmation", "started_at": time.time(), "error": None}
            if arm.get("travel_ready") is True:
                self.start_job(ids[0], site_safe=True, auto_mode=True)
            else:
                if arm.get("execution_ready") is not True:
                    raise WorkflowError("机械臂反馈或执行状态未就绪，不能自动回开机位置")
                result = self.bridge.arm_action("return_initial_pose", speed_deg_s=profiles[0].get('arm_speed_deg_s',9.))
                batch["state"] = "pre_retract"
                batch["retract_started_at"] = time.time()
                self._event(self.jobs[ids[0]], "连续队列启动前机械臂回开机位置", result=result)
            self.batch = batch
            self._save()
            return copy.deepcopy(batch)

    def _batch_has_next(self, job: dict[str, Any]) -> bool:
        batch = self.batch
        return bool(batch and batch.get("state") in {"waiting_confirmation", "running"}
                    and batch["job_ids"][batch["index"]] == job["id"]
                    and batch["index"] + 1 < len(batch["job_ids"]))

    def advance_queue(self) -> dict[str, Any]:
        with self._lock:
            batch = self.batch
            if not batch or batch["state"] not in {"pre_retract", "waiting_confirmation", "running"}:
                return self.queue_status()
            if batch["state"] == "pre_retract":
                arm = self.bridge.arm_status()
                retract = arm.get("retract") or {}
                if retract.get("returncode") == 0 and arm.get("travel_ready") is True:
                    self.start_job(batch["job_ids"][0], site_safe=True, auto_mode=True, _from_queue=True)
                    batch["state"] = "waiting_confirmation"
                    self._save()
                elif retract.get("returncode") is not None or time.time() - batch["retract_started_at"] > max(150,float(retract.get('timeout_s',150))):
                    raise WorkflowError("队列启动前机械臂回位失败或超时")
                return self.queue_status()
            job = self.jobs[batch["job_ids"][batch["index"]]]
            if job["phase"] in {"failed", "cancelled"}:
                batch["state"] = "failed" if job["phase"] == "failed" else "cancelled"
                batch["error"] = job.get("error") or "队列任务未完成"
                self._save()
                return self.queue_status()
            if batch["state"] == "waiting_confirmation":
                if job.get("auto_authorized"):
                    batch["state"] = "running"
                    self._save()
                return self.queue_status()
            if job["phase"] != "done":
                return self.queue_status()
            if batch["index"] + 1 >= len(batch["job_ids"]):
                batch["state"] = "done"
                self._save()
                return self.queue_status()
            next_id = batch["job_ids"][batch["index"] + 1]
            following = self._job(next_id, "ready")
            state = self.bridge.chassis_state()
            self._check_connected(state)
            self._check_battery(state, following["profile"]["minimum_soc_percent"])
            if not state.get("running") or state.get("map_id") != batch["map_id"]:
                raise WorkflowError("地图定位已停止或地图不匹配，连续队列停止")
            if (state.get("nav_serial") or {}).get("active"):
                raise WorkflowError("底盘仍在导航，不能启动下一任务")
            pose = state.get("pose") or {}
            if not isinstance(pose.get("time"), (int, float)) or abs(time.time() - pose["time"]) > 5:
                raise WorkflowError("定位反馈不新鲜，不能启动下一任务")
            arm = self.bridge.arm_status()
            if arm.get("travel_ready") is not True:
                raise WorkflowError("机械臂未在已核验的行走收纳姿态")
            point_id = following["profile"]["points"][0]["waypoint_id"]
            wp = next((item for item in self.bridge.chassis_map(batch["map_id"]).get("waypoints", [])
                       if int(item["id"]) == point_id), None)
            if not wp or wp.get("is_active") is False:
                raise WorkflowError("下一任务工作点已停用或不在地图中")
            result = self.bridge.chassis_command("goto", map_id=batch["map_id"], waypoint_id=point_id, **self._point_tolerances(following['profile']['points'][0]))
            following.update(auto_mode=True, auto_authorized=True, phase="navigating", point_index=0,
                             phase_started_at=time.time(), nav_start_pose=pose, queue_run_id=batch["id"])
            if next_id in self.queue_order:
                self.queue_order.remove(next_id)
            batch["index"] += 1
            self._event(following, "上一任务完成，已自动启动队列下一任务", waypoint_id=point_id, result=result)
            return self.queue_status()

    def fail_queue(self, reason: str) -> dict[str, Any]:
        with self._lock:
            if not self.batch or self.batch.get("state") not in {"pre_retract", "waiting_confirmation", "running"}:
                return self.queue_status()
            if self.batch["state"] == "pre_retract":
                try:
                    self.bridge.arm_action("stop")
                except Exception:
                    _safety_logger.error('dog_ops_workflow.DogOps.fail_queue: exception handled (details omitted)')
                    pass
            else:
                current = self.jobs[self.batch["job_ids"][self.batch["index"]]]
                if current["phase"] in ACTIVE:
                    self.cancel(current["id"])
            self.batch["state"] = "failed"
            self.batch["error"] = reason
            self._save()
            return self.queue_status()

    def cancel_queue(self) -> dict[str, Any]:
        with self._lock:
            result = self.fail_queue("人工停止连续队列")
            if self.batch and result["state"] == "failed":
                self.batch["state"] = "cancelled"
                self._save()
            return self.queue_status()

    def _job(self, job_id: str, phase: str) -> dict[str, Any]:
        job = self.jobs.get(job_id)
        if not job:
            raise WorkflowError("任务不存在")
        if job["phase"] != phase:
            raise WorkflowError(f"当前阶段为 {job['phase']}，不能执行此操作")
        return job

    def _check_estop(self, state: dict[str, Any]) -> None:
        estop = state.get("estop") or {}
        if estop.get("available") is not True or estop.get("active") is not False:
            raise WorkflowError("急停状态不可用或已触发")

    def _check_connected(self, state: dict[str, Any]) -> None:
        if state.get("connected") is not True:
            raise WorkflowError("请先连接底盘")
        self._check_estop(state)

    def _check_battery(self, state: dict[str, Any], minimum: float) -> None:
        soc = state.get("battery_percent")
        if not isinstance(soc, (int, float)) or not math.isfinite(soc):
            raise WorkflowError("缺少实时电量，不能开始运动")
        if soc < minimum:
            raise WorkflowError(f"电量 {soc:g}% 低于任务下限 {minimum:g}%")

    def _check_start_navigation(self, state: dict[str, Any], map_id: int) -> bool:
        """A live localization session is not an active waypoint movement."""
        if (state.get('nav_serial') or {}).get('active'):
            raise WorkflowError('底盘正在前往路点，请先停止当前导航')
        if not state.get('running'):
            return False
        if state.get('map_id') != map_id:
            raise WorkflowError('当前定位地图与任务不同，请停止定位后选择任务地图')
        localization = state.get('localization')
        if localization and not localization.get('valid'):
            raise WorkflowError(localization.get('reason') or '当前定位无效，请先恢复定位')
        pose = state.get('pose') or {}
        if not all(isinstance(pose.get(k), (int, float)) and not isinstance(pose[k], bool) and math.isfinite(pose[k]) for k in ('x','y','yaw','time')) or abs(time.time()-pose['time']) > 5:
            raise WorkflowError('当前定位反馈无效或过期，请先恢复定位')
        return True

    def _next_localization_ready(self, state):
        localization = state.get('localization')
        if localization is None:
            return True
        pose = state.get('pose') or {}
        return bool(localization.get('valid') and all(
            isinstance(pose.get(k), (int,float)) and not isinstance(pose[k],bool) and math.isfinite(pose[k])
            for k in ('x','y','yaw','time')) and abs(time.time()-pose['time']) <= 5)

    def _wait_before_next_navigation(self, job, state):
        if self._next_localization_ready(state):
            return False
        job['resume_after_localization'] = job['phase']
        job['phase'] = 'waiting_localization'
        job['localization_wait_started_at'] = time.time()
        job['localization_diagnostic'] = state.get('localization')
        self._event(job, '点位动作已完成，等待实时定位恢复；暂不前往下一点',
                    localization=state.get('localization'))
        return True

    @staticmethod
    def _point_tolerances(point):
        return {key:point[key] for key in ('distance_tolerance','angle_tolerance') if point.get(key) is not None}

    def _goto_next_point(self, job, state, point):
        if self._wait_before_next_navigation(job, state):
            return True, None
        try:
            return False, self.bridge.chassis_command('goto', map_id=job['profile']['map_id'], waypoint_id=point['waypoint_id'], **self._point_tolerances(point))
        except ValueError as exc:
            if not str(exc).startswith('SLAM '):
                raise
            latest = self.bridge.chassis_state()
            if latest.get('running') and latest.get('map_id') == job['profile']['map_id'] and not (latest.get('nav_serial') or {}).get('active') and self._wait_before_next_navigation(job, latest):
                return True, None
            raise

    def start_job(self, job_id: str, *, site_safe: bool = False, auto_mode: bool = False,
                  _from_queue: bool = False) -> dict[str, Any]:
        with self._lock:
            if site_safe is not True:
                raise WorkflowError("请先确认机器狗运动区域安全、实体急停可用")
            if not _from_queue and self.batch and self.batch.get("state") in {"pre_retract", "waiting_confirmation", "running"}:
                raise WorkflowError("连续队列正在运行")
            job = self._job(job_id, "ready")
            if any(j["id"] != job_id and j["phase"] in ACTIVE for j in self.jobs.values()):
                raise WorkflowError("已有运行中的机器狗移动任务")
            state = self.bridge.chassis_state()
            self._check_connected(state)
            self._check_battery(state, job["profile"]["minimum_soc_percent"])
            reuse_localization = self._check_start_navigation(state, job['profile']['map_id'])
            run = self.bridge.chassis_current_run()
            if run.get("active"):
                raise WorkflowError("底盘已有运行中的任务")
            map_data = self.bridge.chassis_map(job["profile"]["map_id"])
            waypoints = {int(p["id"]): p for p in map_data.get("waypoints", [])}
            for point in job["profile"]["points"]:
                wp = waypoints.get(point["waypoint_id"])
                if not wp or wp.get("is_active") is False:
                    raise WorkflowError(f"工作点 {point['waypoint_id']} 不在地图中或已停用")
            if reuse_localization:
                arm = self.bridge.arm_status()
                if arm.get('travel_ready') is not True:
                    raise WorkflowError('机械臂未回开机行走姿态，请先回位或通过连续队列启动前回位')
                job.update(auto_mode=auto_mode is True, auto_authorized=False,
                           phase='confirm_localization', phase_started_at=time.time(),
                           reused_localization=True)
                if job_id in self.queue_order:
                    self.queue_order.remove(job_id)
                self._event(job, '已复用当前地图定位，请现场核对站稳、位置与朝向', pose=state['pose'])
                return copy.deepcopy(job)
            stand = []
            for task in self.bridge.chassis_tasks():
                if task.get("runnable") is not True or task.get("lifecycle") == "legacy":
                    continue
                blocks = ((task.get("program") or {}).get("blocks") or {}).get("blocks") or []
                if len(blocks) == 1 and blocks[0].get("type") == "robot_stand" and not blocks[0].get("next") and not blocks[0].get("inputs"):
                    stand.append(task)
            if len(stand) != 1:
                raise WorkflowError("未找到唯一的单次站立任务")
            result = self.bridge.chassis_command("stand", task_id=int(stand[0]["id"]))
            job["auto_mode"] = auto_mode is True
            job["auto_authorized"] = False
            job["stand_run_id"] = result.get("run_id")
            job["phase"] = "standing"
            job["phase_started_at"] = time.time()
            if job_id in self.queue_order:
                self.queue_order.remove(job_id)
            self._event(job, "已下发单次站立", task_id=stand[0]["id"], result=result)
            return copy.deepcopy(job)

    def _arrival_feedback(self, job, state):
        nav = dict(state.get('nav_serial') or {})
        target = job['profile']['points'][job['point_index']]['waypoint_id']
        if nav.get('target_id') == target and nav.get('arrived') is True:
            return nav
        read = getattr(self.bridge, 'chassis_arrived', None)
        if read is None:return nav
        try:
            evidence = read(target)
            job['arrival_diagnostic'] = evidence
            at = evidence.get('arrived_at')
            fresh = isinstance(at,(int,float)) and not isinstance(at,bool) and math.isfinite(at) and job.get('phase_started_at',time.time()) <= at <= time.time()+1
            if evidence.get('target_id') == target and evidence.get('arrived') is True and fresh:
                nav.update(target_id=target,arrived=True)
        except Exception as exc:
            _exception_logger.warning('dog_ops_workflow.arrival_feedback: receipt read failed (details omitted)')
            job['arrival_diagnostic']={'error':str(exc)}
        return nav

    def _begin_point_posture(self, job, posture, resume='work'):
        arm = self.bridge.arm_status()
        if arm.get('travel_ready') is not True or arm.get('busy') or arm.get('fault_code', 0):
            raise WorkflowError('切换站立/坐下前，机械臂必须已收纳且反馈正常')
        job.update(phase='point_stopping_navigation', phase_started_at=time.time(),
                   point_posture=posture, posture_resume=resume)
        try:
            self.bridge.chassis_command('stop')
            self.bridge.chassis_command('stop_nav')
        except Exception as exc:
            _safety_logger.error('dog_ops_workflow.point_posture: navigation stop failed; posture withheld (details omitted)')
            job.update(phase='failed', error='停止导航失败，未执行姿态动作：'+str(exc))
            self._event(job, job['error'])
            return
        self._event(job, '等待导航停止后执行点位姿态', posture=posture)

    def _start_point_work(self, job):
        point = job['profile']['points'][job['point_index']]
        if point['camera']['start']:
            self.bridge.camera_action('start_camera')
        if point['camera']['valve_detection'] and not point.get('valve', {}).get('enabled'):
            self.bridge.camera_action('start_detector')
        job['phase'] = 'confirm_arm' if point['arm']['action'] == 'saved_pose' else 'confirm_point'
        self._event(job, '点位准备完成，等待机械臂空间或本点任务确认', waypoint_id=point['waypoint_id'])

    def _stand_before_travel(self, job, resume):
        following = job['point_index']+1 < len(job['profile']['points']) or self._batch_has_next(job)
        if following and job.get('confirmed_point_posture') == 'sit':
            self._begin_point_posture(job, 'stand', resume)
            return True
        return False

    def _poll_point_posture(self, job, state):
        elapsed = time.time()-job['phase_started_at']
        phase = job['phase']
        try:
            self._check_battery(state, job['profile']['minimum_soc_percent'])
            if phase == 'point_stopping_navigation':
                if state.get('running') is False and (state.get('nav_serial') or {}).get('active') is False:
                    arm = self.bridge.arm_status()
                    if arm.get('travel_ready') is not True or arm.get('busy') or arm.get('fault_code', 0):
                        raise WorkflowError('姿态动作前机械臂收纳状态变化')
                    result = self.bridge.chassis_command(job['point_posture'])
                    job.update(phase='point_posture_running', phase_started_at=time.time(),
                               point_posture_run_id=result.get('run_id'))
                    self._event(job, '点位姿态请求已接受，等待本次执行反馈', posture=job['point_posture'])
                elif elapsed > 20:
                    raise WorkflowError('导航停止反馈超时，未执行姿态动作')
            elif phase == 'point_posture_running':
                try:
                    run, read_error = self.bridge.chassis_current_run(), False
                except Exception:
                    _exception_logger.warning('dog_ops_workflow.point_posture: current-run feedback unavailable (details omitted)')
                    run, read_error = {}, True
                feedback = run_feedback(job.get('point_posture_run_id'), run, elapsed, read_error)
                job['execution_feedback'] = feedback
                if feedback['phase'] == 'software_complete':
                    job['phase'] = 'confirm_point_posture'
                    if job['profile']['points'][job['point_index']].get('posture_confirm', False):
                        self._event(job, '姿态任务软件完成，请现场确认实际站立或坐下')
                    else:
                        self._event(job, '本次姿态任务 SDK 反馈完成，按配置自动继续')
                        self.confirm(job['id'], True)
                elif feedback['phase'] in ('failed', 'unconfirmed'):
                    raise WorkflowError(feedback['message'])
            elif phase == 'point_relocalizing':
                pose = state.get('pose') or {}
                fresh = all(isinstance(pose.get(k), (int,float)) and not isinstance(pose[k], bool) and math.isfinite(pose[k]) for k in ('x','y','yaw','time')) and 0 <= time.time()-pose['time'] <= 5 and pose['time'] >= job['phase_started_at']
                if state.get('running') and state.get('map_id') == job['profile']['map_id'] and fresh and (state.get('localization') or {}).get('valid') is True:
                    point = job['profile']['points'][job['point_index']]
                    wp = next((p for p in self.bridge.chassis_map(state['map_id']).get('waypoints', []) if p['id'] == point['waypoint_id']), {})
                    target = wp.get('point') or {}
                    if not all(isinstance(target.get(k), (int,float)) and math.isfinite(target[k]) for k in ('x','y')) or math.hypot(pose['x']-target['x'],pose['y']-target['y']) > point.get('distance_tolerance', .35):
                        raise WorkflowError('姿态切换后定位偏离工作点，请重新核对')
                    if (state.get('nav_serial') or {}).get('active'):
                        raise WorkflowError('姿态切换后底盘仍在移动')
                    if job['posture_resume'] == 'work':
                        self._start_point_work(job)
                    else:
                        job['phase'] = job['posture_resume']
                elif elapsed > 90:
                    raise WorkflowError('姿态切换后定位恢复超时，未继续作业或导航')
        except Exception as exc:
            _safety_logger.error('dog_ops_workflow.point_posture: workflow aborted (details omitted)')
            job.update(phase='failed', error=str(exc))
            self._event(job, '点位姿态流程中止', error=str(exc))

    def poll(self, job_id: str) -> dict[str, Any]:
        """Advance an authorized task; failed guards never start a new action."""
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise WorkflowError("任务不存在")
            phase = job["phase"]
            if phase in TERMINAL or phase == "ready":
                return copy.deepcopy(job)
            state = self.bridge.chassis_state()
            try:
                self._check_connected(state)
            except WorkflowError as exc:
                if phase == "valve_running":self.bridge.point_valve.stop()
                job["phase"], job["error"] = "failed", str(exc)
                self._event(job, "底盘连接或急停异常", error=str(exc))
                return copy.deepcopy(job)
            if phase in {'point_stopping_navigation', 'point_posture_running', 'point_relocalizing'}:
                self._poll_point_posture(job, state)
            elif phase == 'waiting_localization':
                job['localization_diagnostic'] = state.get('localization')
                if self._next_localization_ready(state) and state.get('running') and state.get('map_id') == job['profile']['map_id']:
                    pose = state.get('pose') or {}
                    wp = next((p for p in self.bridge.chassis_map(state['map_id']).get('waypoints', [])
                               if p['id'] == job['profile']['points'][job['point_index']]['waypoint_id']), None)
                    point = (wp or {}).get('point') or {}
                    tolerance = job['profile']['points'][job['point_index']].get('distance_tolerance', .35)
                    if not all(isinstance(point.get(k), (int,float)) and math.isfinite(point[k]) for k in ('x','y')) or math.hypot(pose['x']-point['x'],pose['y']-point['y']) > tolerance:
                        job['phase'],job['error'] = 'failed','定位恢复后偏离已到工作点，请现场重新核对定位'
                        self._event(job, job['error'], pose=pose)
                    elif (state.get('nav_serial') or {}).get('active') or not self.bridge.arm_status().get('travel_ready'):
                        job['phase'],job['error'] = 'failed','等待定位期间底盘运动或机械臂收纳状态变化'
                        self._event(job, job['error'])
                    else:
                        job['phase'] = job.pop('resume_after_localization')
                        self._event(job, '连续有效定位已恢复且与当前工作点一致，准备继续剩余点位', pose=pose)
                elif time.time()-job['localization_wait_started_at'] > 30:
                    job['phase'],job['error'] = 'failed','实时定位30秒未恢复，请恢复定位后重新开始；已完成点位不代表剩余点位完成'
                    self._event(job, job['error'], localization=state.get('localization'))
            elif phase == "standing":
                try:
                    run = self.bridge.chassis_current_run()
                    read_error = False
                except Exception:
                    _exception_logger.warning('dog_ops_workflow.standing: current-run feedback unavailable (details omitted)')
                    run, read_error = {}, True
                feedback = run_feedback(job.get('stand_run_id'), run,
                                        time.time()-job.get('phase_started_at', time.time()), read_error)
                job['execution_feedback'] = feedback
                if feedback['phase'] == 'software_complete':
                    job["phase"] = "confirm_stand"
                    self._event(job, "站立任务软件完成，等待现场确认")
                elif feedback['phase'] == 'failed':
                    job["phase"], job["error"] = "failed", "站立任务失败"
                    self._event(job, "站立任务失败", run=run)
                elif feedback['phase'] == 'unconfirmed':
                    job["phase"], job["error"] = "failed", feedback["message"]
                    self._event(job, "站立任务超时", run=run)
            elif phase == "localizing":
                pose = state.get("pose") or {}
                if state.get("running") and state.get("map_id") == job["profile"]["map_id"] and all(
                    isinstance(pose.get(k), (int, float)) and math.isfinite(pose[k]) for k in ("x", "y", "yaw")
                ):
                    job["phase"] = "confirm_localization"
                    self._event(job, "收到定位位姿，等待现场核对位置与朝向", pose=pose)
                elif time.time() - job.get("phase_started_at", time.time()) > 90:
                    job["phase"], job["error"] = "failed", "定位超时"
                    self._event(job, "定位超时")
            elif phase == "navigating":
                localization = state.get('localization')
                if localization and not localization.get('valid'):
                    stop_error = None
                    try:
                        self.bridge.chassis_command('stop')
                    except Exception as exc:
                        _safety_logger.error('dog_ops_workflow.DogOps.poll: exception handled (details omitted)')
                        stop_error = str(exc)
                    job['phase'], job['error'] = 'failed', localization.get('reason') or 'SLAM 定位反馈失效'
                    self._event(job, 'SLAM 定位反馈失效，已请求停止导航', stop_error=stop_error)
                    return copy.deepcopy(job)
                nav = self._arrival_feedback(job, state)
                point = job["profile"]["points"][job["point_index"]]
                soc = state.get("battery_percent")
                if not isinstance(soc, (int, float)) or not math.isfinite(soc) or soc < job["profile"]["minimum_soc_percent"]:
                    stop_error = None
                    try:
                        self.bridge.chassis_command("stop")
                    except Exception as exc:
                        _safety_logger.error('dog_ops_workflow.DogOps.poll: exception handled (details omitted)')
                        stop_error = str(exc)
                    job["phase"], job["error"] = "failed", "导航中电量低于下限或电量反馈丢失"
                    self._event(job, "导航中电量门槛失效", battery_percent=soc, stop_error=stop_error)
                    return copy.deepcopy(job)
                if nav.get("target_id") == point["waypoint_id"] and nav.get("arrived") is True:
                    job["phase"] = "confirm_arrival"
                    self._event(job, "底盘报告到达，等待现场核对", waypoint_id=point["waypoint_id"], pose=state.get("pose"))
                elif time.time() - job.get("phase_started_at", time.time()) > 180:
                    stop_error = None
                    try:
                        self.bridge.chassis_command("stop")
                    except Exception as exc:
                        _safety_logger.error('dog_ops_workflow.DogOps.poll: exception handled (details omitted)')
                        stop_error = str(exc)
                    job["phase"], job["error"] = "failed", "前往工作点超时"
                    self._event(job, "前往工作点超时", waypoint_id=point["waypoint_id"], stop_error=stop_error)
                elif time.time() - job.get("phase_started_at", time.time()) > 25 and isinstance(job.get("nav_start_pose"), dict):
                    pose = state.get("pose") or {}
                    start = job["nav_start_pose"]
                    if all(isinstance(pose.get(k), (int, float)) and isinstance(start.get(k), (int, float)) for k in ("x", "y", "yaw")):
                        moved = math.hypot(pose["x"] - start["x"], pose["y"] - start["y"])
                        turned = abs(math.atan2(math.sin(pose["yaw"] - start["yaw"]), math.cos(pose["yaw"] - start["yaw"])))
                        if moved < .05 and turned < .1:
                            stop_error = None
                            try:
                                self.bridge.chassis_command("stop")
                            except Exception as exc:
                                _safety_logger.error('dog_ops_workflow.DogOps.poll: exception handled (details omitted)')
                                stop_error = str(exc)
                            job["phase"], job["error"] = "failed", "导航25秒无位姿变化，且未收到本次目标到达确认；请核对目标点、定位坐标和朝向"
                            self._event(job, "导航无位姿进展", waypoint_id=point["waypoint_id"], stop_error=stop_error)
                            return copy.deepcopy(job)
            elif phase == "arm_running":
                arm = self.bridge.arm_status()
                saved = arm.get("saved_pose") or {}
                if saved.get("phase") == "done" and saved.get("active") is False and arm.get("fault_code", 0) == 0:
                    point=job['profile']['points'][job['point_index']]
                    steps=point['arm'].get('steps') or [{'pose_id':'recognition','delay_s':0}]
                    index=job.get('action_index',0)
                    if job.get('action_seq') is not None and (saved.get('seq')!=job['action_seq'] or saved.get('client')!='dog_ops'):
                        if time.time()-job['phase_started_at']>150:
                            self.bridge.arm_action('stop');job['phase'],job['error']='failed','动作反馈不匹配超时'
                        return copy.deepcopy(job)
                    job.setdefault('action_wait_until',time.time()+steps[index]['delay_s'])
                    if time.time()<job['action_wait_until']:return copy.deepcopy(job)
                    if index+1<len(steps):
                        if (state.get('nav_serial') or {}).get('active') or not arm.get('execution_ready') or arm.get('busy'):
                            self.bridge.arm_action('stop');job['phase'],job['error']='failed','下一动作前状态未就绪'
                            return copy.deepcopy(job)
                        try:
                            result=self.bridge.arm_action('saved_pose_move',pose_name='阀门识别位置',pose_id=steps[index+1]['pose_id'],speed_deg_s=steps[index+1].get('speed_deg_s',job['profile'].get('arm_speed_deg_s',9.)))
                        except Exception as exc:
                            _safety_logger.error('dog_ops_workflow.saved_pose_sequence: next action rejected; stopping (details omitted)')
                            self.bridge.arm_action('stop');job['phase'],job['error']='failed',str(exc)
                            return copy.deepcopy(job)
                        job.update(action_index=index+1,action_seq=result.get('seq'),phase_started_at=time.time())
                        job.pop('action_wait_until',None)
                        self._event(job,'执行下一常用位置',pose_id=steps[index+1]['pose_id'])
                        return copy.deepcopy(job)
                    if point.get('valve',{}).get('enabled'):
                        self.bridge.point_valve.start(point['valve'])
                        job['phase']='valve_running'
                        self._event(job,'机械臂已到识别位，开始自动取值、标定坐标移动和阀门作业')
                    else:
                        job["phase"] = "confirm_point"
                        self._event(job, "机械臂报告到达保存姿态，等待现场确认", saved_pose=saved)
                elif saved.get("phase") in ("failed", "error", "stopped") or arm.get("fault_code", 0) != 0:
                    job["phase"], job["error"] = "failed", "机械臂动作失败或出现故障"
                    self._event(job, "机械臂动作失败", saved_pose=saved, fault_code=arm.get("fault_code"))
                elif time.time() - job.get("phase_started_at", time.time()) > max(150,float(saved.get('duration_s',0))+45):
                    self.bridge.arm_action("stop")
                    job["phase"], job["error"] = "failed", "机械臂动作超时"
                    self._event(job, "机械臂动作超时")
            elif phase == 'valve_running':
                result=self.bridge.point_valve.snapshot()
                job['valve_result']=result
                # Persist the resulting step with its event, even when the
                # terminal stage matches the previous snapshot.
                changed = job.get("valve_stage") != result["phase"]
                if result["phase"] == "done":
                    job["phase"] = "confirm_point"
                elif result["phase"] == "failed":
                    job["phase"], job["error"] = "failed", result["message"]
                if changed or job["phase"] != phase:
                    job["valve_stage"] = result["phase"]
                    self._event(job, result["message"])
            elif phase == "arm_retracting":
                arm = self.bridge.arm_status()
                retract = arm.get("retract") or {}
                if retract.get("returncode") == 0 and arm.get("travel_ready") is True:
                    job["phase"] = "confirm_travel"
                    self._event(job, "机械臂已回行走收纳姿态，等待现场确认", retract=retract)
                elif retract.get("returncode") is not None and retract.get("returncode") != 0:
                    job["phase"], job["error"] = "failed", "机械臂回收失败"
                    self._event(job, "机械臂回收失败", retract=retract)
                elif time.time() - job.get("phase_started_at", time.time()) > max(150,float(retract.get('timeout_s',150))):
                    self.bridge.arm_action("stop")
                    job["phase"], job["error"] = "failed", "机械臂回收超时"
                    self._event(job, "机械臂回收超时")
            return copy.deepcopy(job)

    def confirm(self, job_id: str, accepted: bool, *, run_all: bool = False) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job or job["phase"] not in {
                "confirm_stand", "confirm_localization", "confirm_arrival", "confirm_arm", "confirm_point",
                "confirm_retract", "confirm_travel", "confirm_point_posture",
            }:
                raise WorkflowError("当前没有待确认的步骤")
            phase = job["phase"]
            if run_all and (phase != "confirm_localization" or not job.get("auto_mode")):
                raise WorkflowError("仅可在现场核对站姿、定位、路径和机械臂空间后启用连续执行")
            if not accepted:
                stop_errors = []
                if phase in {"confirm_localization", "confirm_arrival"}:
                    for action in ("stop", "stop_nav"):
                        try:
                            self.bridge.chassis_command(action)
                        except Exception as exc:
                            _exception_logger.warning('dog_ops_workflow.DogOps.confirm: exception handled (details omitted)')
                            stop_errors.append(f"{action}: {exc}")
                if phase in {"confirm_arm", "confirm_retract"}:
                    try:
                        self.bridge.arm_action("stop")
                    except Exception as exc:
                        _safety_logger.error('dog_ops_workflow.DogOps.confirm: exception handled (details omitted)')
                        stop_errors.append(f"arm stop: {exc}")
                job["phase"], job["error"] = "failed", f"现场否定 {phase}"
                self._event(job, "现场否定，流程停止", phase=phase, stop_errors=stop_errors)
                return copy.deepcopy(job)
            state = self.bridge.chassis_state()
            self._check_connected(state)
            if phase not in {'confirm_point', 'confirm_retract', 'confirm_travel'}:
                self._check_battery(state, job["profile"]["minimum_soc_percent"])
            if phase == 'confirm_point_posture':
                if state.get('running') or (state.get('nav_serial') or {}).get('active'):
                    raise WorkflowError('确认姿态时导航状态发生变化，请先停止并核对')
                # Automatic continuation requires the matched SDK completion above;
                # optional on-site confirmation is independent of software completion.
                job['confirmed_point_posture'] = job['point_posture']
                result = self.bridge.chassis_command('start', map_id=job['profile']['map_id'])
                job.update(phase='point_relocalizing', phase_started_at=time.time())
                self._event(job, '姿态确认通过，恢复定位后继续', result=result)
            elif phase == "confirm_stand":
                result = self.bridge.chassis_command("start", map_id=job["profile"]["map_id"])
                job["phase"] = "localizing"
                job["phase_started_at"] = time.time()
                self._event(job, "现场确认站稳，已启动地图定位", result=result)
            elif phase == "confirm_localization":
                point = job["profile"]["points"][job["point_index"]]
                if not state.get("running") or state.get("map_id") != job["profile"]["map_id"]:
                    raise WorkflowError("地图定位已停止或地图不匹配")
                result = self.bridge.chassis_command("goto", map_id=job["profile"]["map_id"], waypoint_id=point["waypoint_id"], **self._point_tolerances(point))
                if run_all:
                    job["auto_authorized"] = True
                job["phase"] = "navigating"
                job["phase_started_at"] = time.time()
                job["nav_start_pose"] = state.get("pose")
                self._event(job, "现场确认定位，已发往工作点", waypoint_id=point["waypoint_id"], result=result)
            elif phase == "confirm_arrival":
                nav = self._arrival_feedback(job, state)
                point = job["profile"]["points"][job["point_index"]]
                if nav.get("target_id") != point["waypoint_id"] or nav.get("arrived") is not True:
                    raise WorkflowError("底盘到达状态已变化，请重新核对")
                # Arrival may have already ended the waypoint process. Keep localization running.
                if nav.get("active") is not False:
                    self.bridge.chassis_command("stop")
                if point.get('posture', 'none') != 'none':
                    self._begin_point_posture(job, point['posture'])
                else:
                    self._start_point_work(job)
            elif phase == "confirm_arm":
                if (state.get("nav_serial") or {}).get("active"):
                    raise WorkflowError("底盘仍在移动，机械臂不能展开")
                arm = self.bridge.arm_status()
                if not arm.get("execution_ready") or arm.get("busy") or arm.get("fault_code", 0) != 0:
                    raise WorkflowError("机械臂反馈或执行状态未就绪")
                point=job['profile']['points'][job['point_index']]
                steps=point['arm'].get('steps') or [{'pose_id':'recognition','delay_s':0}]
                job['action_index']=0
                job.pop('action_wait_until',None)
                result = self.bridge.arm_action("saved_pose_move", pose_name="阀门识别位置", pose_id=steps[0]['pose_id'], speed_deg_s=steps[0].get('speed_deg_s',job["profile"].get('arm_speed_deg_s',9.)))
                job['action_seq']=result.get('seq')
                job["phase"] = "arm_running"
                job["phase_started_at"] = time.time()
                self._event(job, "现场确认机械臂空间安全，已提交保存姿态动作", result=result)
            elif phase == "confirm_point":
                next_index = job["point_index"] + 1
                current_point = job["profile"]["points"][job["point_index"]]
                has_following = next_index < len(job["profile"]["points"]) or self._batch_has_next(job)
                retract_requested = current_point["arm"].get("return_initial_after", False) or current_point["arm"].get("return_before_next", False)
                if retract_requested or has_following:
                    arm = self.bridge.arm_status()
                    if arm.get("travel_ready") is not True:
                        job["phase"] = "confirm_retract"
                        self._event(job, "请确认机械臂回到开机行走姿态的路径安全")
                        return copy.deepcopy(job)
                if self._stand_before_travel(job, 'confirm_point'):
                    return copy.deepcopy(job)
                if next_index >= len(job["profile"]["points"]):
                    job["phase"] = "done"
                    self._event(job, "全部工作点已完成")
                else:
                    point = job["profile"]["points"][next_index]
                    self._check_battery(state, job['profile']['minimum_soc_percent'])
                    if not state.get("running") or state.get("map_id") != job["profile"]["map_id"]:
                        raise WorkflowError("地图定位已停止或地图不匹配")
                    waiting, result = self._goto_next_point(job, state, point)
                    if waiting:
                        return copy.deepcopy(job)
                    job["point_index"] = next_index
                    job["phase"] = "navigating"
                    job["phase_started_at"] = time.time()
                    job["nav_start_pose"] = state.get("pose")
                    self._event(job, "已发往下一个工作点", waypoint_id=point["waypoint_id"], result=result)
            elif phase == "confirm_retract":
                if (state.get("nav_serial") or {}).get("active"):
                    raise WorkflowError("底盘仍在移动，机械臂不能回收")
                arm = self.bridge.arm_status()
                if not arm.get("execution_ready") or arm.get("busy") or arm.get("fault_code", 0) != 0:
                    raise WorkflowError("机械臂反馈或执行状态未就绪")
                result = self.bridge.arm_action("return_initial_pose", speed_deg_s=job["profile"].get('arm_speed_deg_s',9.))
                job["phase"] = "arm_retracting"
                job["phase_started_at"] = time.time()
                self._event(job, "已提交机械臂回开机行走姿态", result=result)
            elif phase == "confirm_travel":
                arm = self.bridge.arm_status()
                if arm.get("travel_ready") is not True:
                    raise WorkflowError("机械臂真实关节尚未到行走收纳姿态")
                if self._stand_before_travel(job, 'confirm_travel'):
                    return copy.deepcopy(job)
                if job["point_index"] + 1 >= len(job["profile"]["points"]):
                    job["phase"] = "done"
                    self._event(job, "机械臂已回开机位置，全部工作点完成")
                    return copy.deepcopy(job)
                point = job["profile"]["points"][job["point_index"] + 1]
                self._check_battery(state, job['profile']['minimum_soc_percent'])
                if not state.get("running") or state.get("map_id") != job["profile"]["map_id"]:
                    raise WorkflowError("地图定位已停止或地图不匹配")
                waiting, result = self._goto_next_point(job, state, point)
                if waiting:
                    return copy.deepcopy(job)
                job["point_index"] += 1
                job["phase"] = "navigating"
                job["phase_started_at"] = time.time()
                job["nav_start_pose"] = state.get("pose")
                self._event(job, "机械臂收纳确认，已发往下一个工作点", waypoint_id=point["waypoint_id"], result=result)
            return copy.deepcopy(job)

    def cancel(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            job = self.jobs.get(job_id)
            if not job:
                raise WorkflowError("任务不存在")
            if job["phase"] in {"done", "cancelled"}:
                return copy.deepcopy(job)
            errors = []
            for action in ("stop", "stop_nav"):
                try:
                    self.bridge.chassis_command(action)
                except Exception as exc:
                    _safety_logger.error('dog_ops_workflow.DogOps.cancel: exception handled (details omitted)')
                    errors.append(f"{action}: {exc}")
            if job["phase"] in {"arm_running", "arm_retracting", "valve_running"}:
                try:
                    self.bridge.arm_action("stop")
                except Exception as exc:
                    _safety_logger.error('dog_ops_workflow.DogOps.cancel: exception handled (details omitted)')
                    errors.append(f"arm stop: {exc}")
            original_error = job.get('error')
            job["phase"] = "failed" if original_error or errors else "cancelled"
            job["error"] = original_error or "; ".join(errors) or None
            job['stop_errors'] = errors
            if job_id in self.queue_order:
                self.queue_order.remove(job_id)
            self._event(job, "已请求取消任务", errors=errors)
            return copy.deepcopy(job)
