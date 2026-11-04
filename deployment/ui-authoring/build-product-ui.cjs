const fs=require('fs'),path=require('path');
const root=path.join(__dirname,'agx_studio_web'),baseline=path.join(__dirname,'ui-source-original');
if(!fs.existsSync(baseline))fs.cpSync(root,baseline,{recursive:true});
const read=p=>fs.readFileSync(path.join(baseline,p),'utf8');
const write=(p,s)=>fs.writeFileSync(path.join(root,p),s);
function replace(s,a,b){if(!s.includes(a))throw Error('Missing anchor '+a.slice(0,100));return s.replace(a,b);}
const css=fs.readFileSync(path.join(__dirname,'product-ui.css'),'utf8');
let theme=read('static/console_theme-1.html').split('/* Fire service colors,')[0].replace(/\s*$/,'');
theme+='\n'+css+'\n</style>\n';write('static/console_theme-1.html',theme);
let header=read('agx_studio_web/console_theme.py');
header=replace(header,'<span class="brand-dot"></span>涵锐杉科技多功能四足机器狗操作界面控制系统','<span class="brand-mark" aria-hidden="true">HRS</span><span class="brand-copy">涵锐杉 · 机器人控制台<small>四足机器人与机械臂协同作业</small></span>');
write('agx_studio_web/console_theme.py',header);
let signal=read('static/network_signal-1.html');
signal=signal.replace(/\.app-topbar-inner\{[\s\S]*?<\/style>/,'</style>');
write('static/network_signal-1.html',signal);
let dog=read('static/dog_ops_ui-1.html');
dog=replace(dog,'<section>\n    <div class="section-heading">','<section id="task-config">\n    <div class="section-heading">');
dog=replace(dog,'<h2>地图与工作点</h2>','<h2>任务配置</h2>');
dog=replace(dog,'<section class="operations">','<section class="operations" id="task-execution">');
dog=replace(dog,'  <div id="armAlarms"','  <div class="ops-group"><h3 class="ops-group-title"><span>1</span>运行准备</h3>\n  <div id="armAlarms"');
dog=replace(dog,'  <div class="row"><label>已保存配置','  </div>\n  <div class="ops-group"><h3 class="ops-group-title"><span>2</span>配置与任务队列</h3><p class="ops-group-note">选取已保存配置创建任务，再按队列顺序执行。</p>\n  <div class="row"><label>已保存配置');
dog=replace(dog,'  <div id="queueStatus">','  </div>\n  <div class="ops-group"><h3 class="ops-group-title"><span>3</span>执行与确认</h3>\n  <div id="queueStatus">');
dog=replace(dog,'  <div class="events-heading">执行记录</div>\n  <div id="events" aria-live="polite"></div>','  </div>\n  <details class="event-details" open><summary>执行记录</summary>\n  <div id="events" aria-live="polite"></div></details>');
dog=replace(dog,'<span class="page-tag">现场操作控制台</span></div></header>','<span class="page-tag">现场操作控制台</span></div><nav class="page-sections" aria-label="本页功能"><a href="#robotLivePanel">实时监控</a><a href="#task-config">任务配置</a><a href="#task-execution">任务执行</a></nav></header>');
write('static/dog_ops_ui-1.html',dog);
let studio=read('static/web_camera_valve-1.html');
studio=replace(studio,'</div><section class="xyz-panel"','</div></section><section class="xyz-panel"');
studio=replace(studio,'</div></section></section></div></section>','</div></section></div></section>');
studio=replace(studio,'</div></div></header><main>','</div><nav class="page-sections" aria-label="本页功能"><a href="#vision">视觉识别</a><a href="#arm">机械臂控制</a><a href="#xyz-move">末端位置</a><a href="#saved-photos">照片记录</a><a href="#detection">检测数据</a></nav></div></header><main>');
write('static/web_camera_valve-1.html',studio);
let net=read('static/jetson_network_ui-1.html');
net=replace(net,'<body>','<body class="studio-page network-page">');
net=replace(net,'<h1>Jetson 网络设置</h1><p class="net-muted">查看 Jetson 的有线、无线地址，并连接 Wi-Fi 热点。</p>','<header class="network-heading"><h1>网络设置</h1><p class="net-muted">查看设备连接状态、网络地址与 Wi-Fi 配置。</p></header>');
// The base studio header selector is broad; this is a page heading, not navigation.
write('static/jetson_network_ui-1.html',net);
let login=fs.readFileSync(path.join(__dirname,'ui-review-original/login.html'),'utf8');
const loginCss=`
:root{--ink:#202c3e;--muted:#65748a;--line:#dfe6ee;--fire:#245bdb;--fire-dark:#1947b1}
body{background:#f3f6fa}header{border-top:0;text-align:left;padding:20px max(24px,calc((100vw - 1120px)/2));border-bottom:1px solid var(--line)}.brand{font-size:17px}.brand:before{width:8px;height:20px;border-radius:3px;background:#b8323b}
main{max-width:1020px;padding:56px 28px 32px}.intro{text-align:left;margin-bottom:28px}h1{font-size:28px;font-weight:700}.intro p{font-size:14px}.layout{grid-template-columns:minmax(0,1fr) minmax(0,.9fr);gap:24px}.panel{padding:32px;border-radius:14px;border-color:#dfe6ee;box-shadow:0 4px 20px #23385905}.panel-heading{border-bottom-color:#edf0f5;margin-bottom:24px}h2{font-size:16px}input{height:46px;border-radius:7px;border-color:#ccd6e3;font-size:15px}input:focus{border-color:#245bdb;box-shadow:0 0 0 3px #245bdb18}button{height:46px;border-radius:7px;font-weight:600}label{font-weight:500;color:#4a5b72}.caption,.connection-note{font-size:12px}.connections li{padding:14px 0;border-color:#edf0f5}.connection-title{font-size:14px}.tag{border-radius:4px;background:#edf3ff;color:#526b90}.notice{background:#f1f5fb;padding:12px;border-radius:7px;line-height:1.7}footer{font-size:12px;margin-top:24px}a{color:#245bdb}.form-note{line-height:1.7}
@media(max-width:680px){header{padding:18px 20px}main{padding:28px 16px}.layout{grid-template-columns:1fr;gap:18px}.panel{padding:24px}.intro{margin-bottom:22px}h1{font-size:24px}}
`;
login=replace(login,'</style>',loginCss+'</style>');
login=replace(login,'<div class="brand">HRS 机器人控制台</div>','<div class="brand">涵锐杉 · 机器人控制台</div>');
login=replace(login,'<a href="http://10.171.57.156/studio">http://10.171.57.156/studio</a>','<a href="/studio">使用当前访问地址进入控制台</a>');
fs.writeFileSync(path.join(__dirname,'login-product.html'),login);
console.log('Updated shared theme, header, operations, studio, network, and login.');
