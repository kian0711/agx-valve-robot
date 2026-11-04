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
    from agx_arm_bridge.arm_bridge import JOINT_LIMITS
    try:
        initial_target=load_initial_target(limits=JOINT_LIMITS)
        initial_data=json.dumps({'name':'初始位置','joint_names':list(initial_target),'joint_rad':list(initial_target.values())},ensure_ascii=False)
    except (OSError,ValueError,TypeError):
        initial_data=json.dumps({'name':'初始位置','joint_names':[],'joint_rad':[]},ensure_ascii=False)
    cards=[]
    for key,prefix,stamp in [('handle_horizontal','handleHorizontal','2026-10-25 用户提供'),
                             ('handle_vertical','handleVertical','2026-10-25 用户提供')]:
        name,target=POSES[key]
        button='goHandleHorizontal' if key=='handle_horizontal' else 'goHandleVertical'
        data=json.dumps({'name':name,'joint_names':list(target),'joint_rad':list(target.values())},ensure_ascii=False)
        angles=''.join(f'<div><dt>J{i}</dt><dd style="margin:0">{math.degrees(q):.3f}°</dd></div>' for i,q in enumerate(target.values(),1))
        paired_note = ('<p class="hint">已与 <a href="/hm-motor">HM 电机旋转任务</a>配对；到位并停稳后自动载入绑定参数，仍需在电机页确认安全并手动点击执行。</p>' if key == 'handle_horizontal' else '')
        initial_control = (''.join([static_text('arm_ui-2.html', 'agx_studio_web'), f'{initial_data}', static_text('arm_ui-3.html', 'agx_studio_web')]) if key == 'handle_vertical' else '')
        cards.append(''.join([static_text('arm_ui-4.html', 'agx_studio_web'), f'{prefix}', static_text('arm_ui-5.html', 'agx_studio_web'), f'{name}', static_text('arm_ui-6.html', 'agx_studio_web'), f'{prefix}', static_text('arm_ui-7.html', 'agx_studio_web'), f'{button}', static_text('arm_ui-8.html', 'agx_studio_web'), f'{key}', static_text('arm_ui-9.html', 'agx_studio_web'), f'{name}', static_text('arm_ui-10.html', 'agx_studio_web'), f'{prefix}', static_text('arm_ui-11.html', 'agx_studio_web'), f'{paired_note}', static_text('arm_ui-12.html', 'agx_studio_web'), f'{initial_control}', static_text('arm_ui-13.html', 'agx_studio_web'), f'{stamp}', static_text('arm_ui-14.html', 'agx_studio_web'), f'{angles}', static_text('arm_ui-15.html', 'agx_studio_web'), f'{prefix}', static_text('arm_ui-16.html', 'agx_studio_web'), f'{data}', static_text('arm_ui-17.html', 'agx_studio_web')]))
    return '\n'.join(cards)


ARM_HTML = ARM_HTML.replace('<div class="grid arm-layout">', _handle_pose_cards()+'\n<div class="grid arm-layout">', 1)

from agx_studio_web.compact_pose_ui import compact_pose_layout
ARM_HTML = compact_pose_layout(ARM_HTML)
