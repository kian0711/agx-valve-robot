"""Markup and canvas viewer for Nero feedback and supervised jogging."""
from agx_studio_common.static_resources import static_text
from agx_studio_web.speed_settings_ui import SPEED_SETTINGS_HTML
ARM_HTML = static_text('arm_ui-1.html', 'agx_studio_web')

ARM_HTML += SPEED_SETTINGS_HTML


def _handle_pose_cards():
    import json
    import math
    from agx_arm_bridge.saved_pose import POSES
    from agx_arm_bridge.initial_pose import load_initial_target
    from agx_arm_bridge.operator_poses import load_control_initial
    from agx_arm_bridge.arm_bridge import JOINT_LIMITS
    try:
        initial_target=load_control_initial(limits=JOINT_LIMITS)
        initial_data=json.dumps({'name':'初始位置','joint_names':list(initial_target),'joint_rad':list(initial_target.values())},ensure_ascii=False)
    except (OSError,ValueError,TypeError):
        initial_data=json.dumps({'name':'初始位置','joint_names':[],'joint_rad':[]},ensure_ascii=False)
    try:
        stow_target=load_initial_target(limits=JOINT_LIMITS)
        stow_data=json.dumps({'name':'收纳位置','joint_names':list(stow_target),'joint_rad':list(stow_target.values())},ensure_ascii=False)
    except (OSError,ValueError,TypeError):
        stow_data=json.dumps({'name':'收纳位置','joint_names':[],'joint_rad':[]},ensure_ascii=False)
    cards=[]
    for key,prefix,stamp in [('handle_horizontal','handleHorizontal','2026-10-25 用户提供'),
                             ('handle_vertical','handleVertical','2026-10-25 用户提供')]:
        name,target=POSES[key]
        button='goHandleHorizontal' if key=='handle_horizontal' else 'goHandleVertical'
        data=json.dumps({'name':name,'joint_names':list(target),'joint_rad':list(target.values())},ensure_ascii=False)
        angles=''.join(f'<div><dt>J{i}</dt><dd style="margin:0">{math.degrees(q):.3f}°</dd></div>' for i,q in enumerate(target.values(),1))
        paired_note = ('<p class="hint">已与 <a href="/hm-motor">HM 电机旋转任务</a>配对；到位并停稳后自动载入绑定参数，仍需在电机页确认安全并手动点击执行。</p>' if key == 'handle_horizontal' else '')
        initial_control = ''
        if key == 'handle_vertical':
            initial_control = (
                '<div class="toolbar" style="margin-top:12px"><label>初始位关节速度（°/s） '
                '<input id="initialSpeed" type="number" min="0" step="any" value="10" required style="width:110px"></label>'
                '<button id="goInitial" onclick="goValveRecognitionPosition(\'control_initial\')" disabled>一键机械臂回初始位置</button></div>\n'
                '<p id="initialStatus" class="hint" role="status">与开机准备姿态一致，到位后可直接使用 XYZ/RPY。</p>\n'
                f'<pre id="initialJointData" hidden>\n{initial_data}</pre>\n'
                '<div class="toolbar"><button id="goStow" onclick="goValveRecognitionPosition(\'stow\')" disabled>回到收纳位置</button></div>\n'
                '<p id="stowStatus" class="hint" role="status">收纳后点动可能受自碰撞保护限制；继续操作请先回初始位置。</p>\n'
                f'<pre id="stowJointData" hidden>\n{stow_data}</pre>\n'

            )
        cards.append(
            f'<details id="{prefix}Position" open style="margin:18px 0;padding:16px;border:1px solid #e8e8ed;border-radius:14px;background:#fafafa">\n'
            f'<summary style="cursor:pointer;font-weight:600">\n{name}</summary>\n'
            f'<div class="toolbar" style="margin-top:12px"><label>关节速度（°/s） <input id="{prefix}Speed" type="number" min="0" step="any" value="30" required style="width:110px"></label>'
            f'<button id="{button}" onclick="goValveRecognitionPosition(\'{key}\')" disabled>一键回到{name}</button></div>\n'
            f'<p id="{prefix}Status" class="hint" role="status">等待控制状态与记录位置检查…</p>\n\n'
            f'{paired_note}{initial_control}'
            f'\n<p class="hint">已保存 · {stamp} · 以下为记录的七关节角度。</p>\n'
            f'<dl style="display:grid;grid-template-columns:repeat(auto-fit,minmax(90px,1fr));gap:12px;margin:12px 0;font-size:13px">\n'
            f'{angles}</dl>\n'
            f'<details><summary class="hint">查看完整关节数据（弧度）</summary><pre id="{prefix}Data" style="white-space:pre-wrap;overflow-wrap:anywhere">\n'
            f'{data}</pre></details>\n</details>\n'
        )
    return '\n'.join(cards)


ARM_HTML = ARM_HTML.replace('<div class="grid arm-layout">', _handle_pose_cards()+'\n<div class="grid arm-layout">', 1)

from agx_studio_web.compact_pose_ui import compact_pose_layout
ARM_HTML = compact_pose_layout(ARM_HTML)
