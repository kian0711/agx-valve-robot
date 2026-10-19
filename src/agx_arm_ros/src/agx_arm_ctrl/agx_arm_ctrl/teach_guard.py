"""Read-only standstill check using fresh leader feedback during teach exit."""
import math
import time


def check_leader_still(arm, count, clock=time.time, sleep=time.sleep, *, feedback_restore_only=False):
    start = clock()
    first = previous = None
    first_stamp = None
    while True:
        feedback = arm.get_leader_joint_angles()
        status = arm.get_arm_status()
        now = clock()
        if (feedback is None or feedback.hz < 10
                or not 0 <= now-feedback.timestamp <= .5):
            raise ValueError('示教关节反馈缺失或过期，禁止切换模式')
        values = list(feedback.msg)
        if len(values) != count or not all(math.isfinite(v) for v in values):
            raise ValueError('示教关节反馈不完整')
        # Mode-only feedback recovery cannot require a stream disabled by teach
        # mode. Known faults still block it; fresh normal status is mandatory
        # AFTER recovery, before declaring exit complete or enabling commands.
        if ((not feedback_restore_only and (status is None or status.hz < 10))
                or (status is not None and (status.msg.arm_status != 0
                or status.msg.motion_status != 0 or getattr(status.msg,'err_code',0) != 0
                or any(getattr(status.msg,'communication_status_joint',[]))
                or any(getattr(status.msg.err_status,f'communication_status_joint_{i}',False) for i in range(1,8)) ))):
            raise ValueError('机械臂状态异常，禁止切换模式')
        if first is None:
            first = values
            first_stamp = feedback.timestamp
        if max(abs(a-b) for a,b in zip(values,first)) > .002:
            raise ValueError('请托住并停稳机械臂后退出示教')
        if previous and feedback.timestamp > previous[0]:
            dt = feedback.timestamp-previous[0]
            if max(abs(a-b)/dt for a,b in zip(values,previous[1])) > .05:
                raise ValueError('请托住并停稳机械臂后退出示教')
        previous = (feedback.timestamp, values)
        if now-start >= .35:
            if feedback.timestamp-first_stamp < .2:
                raise ValueError('示教关节反馈未持续更新')
            return values
        sleep(.03)
