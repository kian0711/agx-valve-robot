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


def execution_panel_html():
    """Embed the original task controls without loading another camera/3D view."""
    html = static_text('dog_ops_ui-1.html', 'agx_studio_web')
    compact = '''<style>
html,body{margin:0!important;padding:0!important;min-height:0!important;max-width:none!important;background:white!important}
body>.app-topbar,body>.ops-shell{display:none!important}
#taskExecutionPanel{padding:12px;min-width:0;background:white}
#taskExecutionPanel .row{display:flex;flex-wrap:wrap;gap:8px}
#taskExecutionPanel .row>label{flex:1;min-width:0}
#taskExecutionPanel select{width:100%;min-width:0}
#taskExecutionPanel .execution-actions{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:8px}
#taskExecutionPanel button{white-space:normal;font-size:12px}
#taskExecutionPanel #events{max-height:240px;overflow:auto}
#taskExecutionPanel .ops-group{margin-top:14px}
@media(max-width:380px){#taskExecutionPanel .execution-actions{grid-template-columns:1fr}}
</style>'''
    mount = '''<script>
document.addEventListener('DOMContentLoaded',()=>{
 const panel=document.createElement('div');panel.id='taskExecutionPanel';
 const selector=document.createElement('div');selector.className='row';
 const label=document.createElement('label');label.append('选择任务');label.append(document.getElementById('jobs'));
 selector.append(label,document.getElementById('stopNavigation'));
 panel.append(selector,document.getElementById('message'),document.getElementById('opsRefreshStatus'),document.getElementById('executionConfirmGroup'),document.getElementById('executionEventDetails'));
 const link=document.createElement('a');link.href='/dog-ops';link.target='_top';link.textContent='打开任务配置与完整队列 →';link.className='hint';panel.append(link);
 document.body.append(panel);
});
</script>'''
    return html.replace('</head>', APP_STYLE+compact+'</head>', 1).replace('<!-- APP_HEADER -->', app_header('dog'), 1).replace('</body>', mount+'</body>', 1)

