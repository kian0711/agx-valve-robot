"""Shared presentation for the robot operator console."""
from agx_studio_common.static_resources import static_text
APP_STYLE = static_text('console_theme-1.html', 'agx_studio_web')
NETWORK_SIGNAL = static_text('network_signal-1.html', 'agx_studio_web')
PRODUCT_TOOLS = ('<style>'+static_text('product_console.css', 'agx_studio_web')+'</style>'
                 '<script type="application/json" id="agx-release-info">'+static_text('product_release.json', 'agx_studio_web')+'</script>'
                 '<script>'+static_text('product_console.js', 'agx_studio_web')+'</script>')

def app_header(active):
    tabs=[('dog','/dog-ops','机器狗移动操作'),('studio','/studio','视觉与机械臂'),('motor','/hm-motor','电机调试'),('network','/network','网络设置')]
    nav=''.join('<a href="'+url+'"'+(' class="active" aria-current="page"' if key==active else '')+'>'+label+'</a>' for key,url,label in tabs)
    return '<div class="app-topbar"><div class="app-topbar-inner"><div class="system-brand"><span class="brand-mark" aria-hidden="true">HRS</span><span class="brand-copy">涵锐杉 · 机器人控制台<small>四足机器人与机械臂协同作业</small></span></div><nav class="app-nav" aria-label="操作界面">'+nav+'</nav>'+NETWORK_SIGNAL+'</div></div>'+PRODUCT_TOOLS


def style_motor_page(raw):
    """Use the shared theme without changing motor scripts or control fields."""
    html=raw.decode('utf-8') if isinstance(raw,bytes) else raw
    html=html.replace('</head>',APP_STYLE+'</head>',1)
    html=html.replace('<body>','<body class="studio-page motor-page">'+app_header('motor'),1)
    html=html.replace('<a href="/">← 返回控制台</a>','',1)
    return html.encode('utf-8')
