"""Shared presentation for the robot operator console."""
from agx_studio_common.static_resources import static_text
import re
APP_STYLE = static_text('console_theme-1.html', 'agx_studio_web')
NETWORK_SIGNAL = static_text('network_signal-1.html', 'agx_studio_web')
PRODUCT_TOOLS = ('<style>'+static_text('product_console.css', 'agx_studio_web')+'</style>'
                 '<script type="application/json" id="agx-release-info">'+static_text('product_release.json', 'agx_studio_web')+'</script>'
                 '<script>'+static_text('product_console.js', 'agx_studio_web')+'</script>')

# Install resources before enabling the new layout; a partial install must not
# prevent the robot web service (and boot workflow) from starting.
try:
    _dashboard_bootstrap = static_text('mission_bootstrap.html', 'agx_studio_web')
    _dashboard_css = static_text('mission_dashboard.css', 'agx_studio_web')
    _dashboard_js = static_text('mission_dashboard.js', 'agx_studio_web')
except FileNotFoundError:
    import logging
    logging.getLogger(__name__).warning('Dashboard resources missing; using existing layout')
else:
    APP_STYLE += _dashboard_bootstrap+'<style>'+_dashboard_css+'</style>'
    PRODUCT_TOOLS += '<script>'+_dashboard_js+'</script>'

def app_header(active):
    tabs=[('dog','/dog-ops','机器狗移动操作'),('studio','/studio','视觉与机械臂'),('motor','/hm-motor','电机调试'),('network','/network','网络设置'),('fire','/map3d/view?id=20&amp;demo=fire','消防员定位系统')]
    nav=''.join('<a href="'+url+'"'+(' class="active" aria-current="page"' if key==active else '')+(' data-fire-demo="1"' if key=='fire' else '')+'>'+label+'</a>' for key,url,label in tabs)
    return '<div class="app-topbar"><div class="app-topbar-inner"><div class="system-brand"><span class="brand-mark" aria-hidden="true">HRS</span><span class="brand-copy">涵锐杉 · 机器人控制台<small>四足机器人与机械臂协同作业</small></span></div><nav class="app-nav" aria-label="操作界面">'+nav+'</nav>'+NETWORK_SIGNAL+'</div></div>'+PRODUCT_TOOLS


def style_motor_page(raw, embedded=False):
    """Use the shared theme without changing motor scripts or control fields."""
    html=raw.decode('utf-8') if isinstance(raw,bytes) else raw
    if embedded:
        html, count = re.subn(r'(<section\b[^>]*)(>\s*<h2>3\.\s*使能与旋转任务</h2>)',
                              r'\1 id="armMotorActions"\2', html)
        if count != 1:
            raise ValueError('未找到唯一的电机使能与旋转任务区块')
        # Keep the original document and all control nodes/scripts intact so the
        # enable gate, ownership, heartbeat and stop-on-leave retain their behavior.
        compact = '''<style>
html,body{margin:0!important;padding:0!important;background:white!important;min-height:0!important}
main{max-width:none!important;padding:10px!important;margin:0!important}
main> :not(#armMotorActions):not(#message){display:none!important}
main>#armMotorActions{display:block!important;margin:8px 0 0!important;padding:0!important;border:0!important;box-shadow:none!important}
h2{font-size:14px!important;margin:12px 0 8px!important}
.row{gap:8px!important}.row>label:not(.check){flex:1 1 130px;min-width:0}
input:not([type=checkbox]),select{width:100%;max-width:none!important;min-width:0}
button{padding:8px 10px!important;font-size:12px!important}
.hint,label{font-size:12px!important}.status{font-size:12px;padding:8px}
</style>'''
        return html.replace('</head>', APP_STYLE+compact+'</head>',1).encode('utf-8')
    html=html.replace('</head>',APP_STYLE+'</head>',1)
    html=html.replace('<body>','<body class="studio-page motor-page">'+app_header('motor'),1)
    html=html.replace('<a href="/">← 返回控制台</a>','',1)
    return html.encode('utf-8')
