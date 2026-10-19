"""Mode-only Nero SDK compatibility fix; never sends position or enable commands."""
import math
import time

def sdk_has_fault(msg):
    errors=getattr(msg,'err_status',0)
    code=getattr(msg,'err_code',errors if isinstance(errors,(int,float)) else 0)
    communication=getattr(msg,'communication_status_joint',None)
    if communication is None:
        communication=[getattr(errors,f'communication_status_joint_{i}',False) for i in range(1,8)]
    return msg.arm_status!=0 or code!=0 or any(communication)

def restore_nero_feedback(arm,timeout=2.,clock=time.monotonic,wall=time.time,sleep=time.sleep):
    # SDK v112/v120 set_normal_mode is a no-op; inherited set_follower_mode
    # sends CanActiveMsgReporting.DISABLE. Use its audited configuration and
    # encoder primitives, explicitly requesting ENABLE, with motion unchanged.
    mode=getattr(arm,'_msg_mode',None)
    if mode is None or not hasattr(mode,'enable_can_push'):
        raise ValueError('SDK 不支持已验证的 Nero 模式恢复接口')
    enums=mode.Enums
    old_move=mode.move_mode
    previous_q=arm.get_joint_angles();previous_s=arm.get_arm_status()
    q_stamp=getattr(previous_q,'timestamp',0);s_stamp=getattr(previous_s,'timestamp',0)
    sent_wall=wall();deadline=clock()+timeout;next_send=clock();attempts=0
    confirmed_since=None;last_pair=None;distinct=0
    arm._set_leader_follower_config(linkage_config=0xFC)
    try:
        while clock()<deadline:
            if clock()>=next_send and attempts<3:
                mode.ctrl_mode=enums.CtrlMode.CAN_CTRL
                mode.move_mode=0xFF  # SDK's own mode-only sentinel; no new target.
                mode.enable_can_push=enums.CanActiveMsgReporting.ENABLE
                try:arm._set_mode()
                finally:
                    mode.move_mode=old_move
                    mode.enable_can_push=enums.CanActiveMsgReporting.INVALID
                attempts+=1;next_send=clock()+.5
            q=arm.get_joint_angles();status=arm.get_arm_status()
            if status is not None and status.hz>=10 and sdk_has_fault(status.msg):
                raise ValueError('切换时设备报告故障，控制门保持关闭')
            now=wall()
            valid=(q is not None and status is not None and q.hz>=10 and status.hz>=10
                and status.msg.ctrl_mode==1 and status.msg.arm_status==0
                and q.timestamp>max(q_stamp,sent_wall) and status.timestamp>max(s_stamp,sent_wall)
                and 0<=now-q.timestamp<=.5 and 0<=now-status.timestamp<=.5
                and len(q.msg)==7 and all(math.isfinite(v) for v in q.msg))
            if valid:
                pair=(q.timestamp,status.timestamp)
                if last_pair!=pair:distinct+=1;last_pair=pair
                if confirmed_since is None:confirmed_since=clock()
                if clock()-confirmed_since>=.2 and distinct>=3:return
            else:confirmed_since=None;distinct=0;last_pair=None
            sleep(.02)
        raise ValueError('模式切换后未收到连续的新鲜七关节反馈；控制门保持关闭')
    finally:
        mode.move_mode=old_move
        mode.enable_can_push=enums.CanActiveMsgReporting.INVALID
