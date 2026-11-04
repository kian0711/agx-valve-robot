"""Machine dog operations page for the main AGX Web server."""
from agx_studio_common.static_resources import static_text
try:
    from agx_studio_web.robot_live_ui import ROBOT_LIVE_HTML
except ImportError:
    ROBOT_LIVE_HTML = '<div class="status-panel">实时视图模块未就绪，请联系维护。</div>'

from agx_studio_web.speed_settings_ui import SPEED_SETTINGS_HTML
from agx_studio_web.console_theme import APP_STYLE, app_header
DOG_OPS_HTML = static_text('dog_ops_ui-1.html', 'agx_studio_web')


from agx_studio_web.speed_settings_ui import SPEED_SETTINGS_HTML
_live_markup, _live_script = ROBOT_LIVE_HTML.split('<script>', 1)
DOG_OPS_HTML = DOG_OPS_HTML.replace('<!-- ROBOT_LIVE_PANEL -->', _live_markup, 1).replace('</body>', '<script>'+_live_script+'</body>', 1)
DOG_OPS_HTML = DOG_OPS_HTML.replace('</head>', APP_STYLE+'</head>', 1).replace('<!-- APP_HEADER -->', app_header('dog'), 1)

DOG_OPS_HTML += SPEED_SETTINGS_HTML

