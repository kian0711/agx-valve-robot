"""Shared presentation for the robot operator console."""
APP_STYLE = r'''<style>
/* Operator console: neutral surfaces, restrained fire-service accent, compact type. */
:root{--ui-font:'Microsoft YaHei UI','PingFang SC','Noto Sans SC','Microsoft YaHei',sans-serif;--ink:#272d35;--muted:#6b737d;--line:#dfe3e7;--surface:#fff;--fire:#b8262d;--fire-dark:#941f26;--fire-soft:#fff3f3;--blue:var(--fire);--title-size:22px;--subtitle-size:15px;color-scheme:light}
*{box-sizing:border-box}
html{background:#f1f3f5;scroll-padding-top:88px}
body.ops-page,body.studio-page{margin:0;max-width:none;padding:0;background:#f1f3f5;color:var(--ink);font-family:var(--ui-font);font-size:13px;line-height:1.55;-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility}
.ops-page :is(h1,h2,h3,h4,button,input,select,textarea,label,summary,pre),.studio-page :is(h1,h2,h3,h4,button,input,select,textarea,label,summary,pre){font-family:var(--ui-font);letter-spacing:0}
.app-topbar{position:sticky;top:0;z-index:20;background:#fff;border-top:2px solid var(--fire);border-bottom:1px solid var(--line)}
.app-topbar-inner{max-width:1440px;margin:auto;padding:10px 20px 0;display:flex;flex-direction:column;align-items:center;gap:6px}
.system-brand{font:600 17px/1.5 var(--ui-font);color:var(--ink);text-align:center;letter-spacing:0}
.brand-dot{display:inline-block;width:6px;height:16px;margin-right:10px;vertical-align:-2px;background:var(--fire);border-radius:1px}
.app-nav{display:flex;justify-content:center;gap:20px;flex-wrap:wrap}
.app-nav a{font:400 13px/1.5 var(--ui-font);padding:7px 3px 8px;text-decoration:none;color:var(--muted);border-bottom:2px solid transparent}
.app-nav a.active{color:var(--ink);font-weight:600;border-bottom-color:var(--fire)}
.app-nav a:hover{color:var(--fire)}
.ops-shell{max-width:1440px;margin:auto;padding:14px 20px 20px}
.ops-page .page-header,.studio-page .console-header-inner{text-align:center}
.ops-page .page-header{margin:0 0 12px}
.ops-page .header-line,.studio-page .console-title-row{display:block;position:relative}
.ops-page .header-line>div,.studio-page .console-title-row>div{width:100%}
.ops-page .eyebrow,.studio-page .eyebrow,.page-tag{display:none}
.ops-page h1,.studio-page .console-title-row h1,.motor-page h1{font-size:var(--title-size);line-height:1.4;font-weight:600;color:var(--ink);letter-spacing:0;margin:0 0 4px;text-align:center}
.ops-page h1:after,.studio-page .console-title-row h1:after,.motor-page h1:after{content:none}
.ops-page .header-line p,.studio-page .console-title-row p{font-size:12px;color:var(--muted);line-height:1.5;margin:0;max-width:none}
.connection-strip{display:flex;align-items:center;gap:12px;padding:8px 12px;margin-bottom:12px;background:#fff;border:1px solid var(--line);border-radius:4px}
.connection-strip #chassisState{flex:1;margin:0;padding:0;border:0;background:none;font-size:12px}
.connection-settings{flex:none}
.connection-settings summary{cursor:pointer;font-size:12px;font-weight:400;list-style:none;color:var(--muted)}
.connection-settings summary:after{content:' ▾'}
.connection-settings[open]{flex:1}
.connection-settings[open] summary{margin-bottom:8px}
.connection-settings .fields{max-width:560px}
.connection-strip:has(.connection-settings[open]){flex-wrap:wrap;align-items:flex-start}
.connection-strip:has(.connection-settings[open]) #chassisState{flex-basis:100%;padding-bottom:8px;border-bottom:1px solid var(--line)}
.ops-page section,.ops-page .robot-live,.studio-page .card,.studio-page #arm,.studio-page #xyz-move,.studio-page #detection{padding:14px;border:1px solid var(--line);border-radius:4px;background:#fff;box-shadow:none;min-width:0}
.ops-page .section-heading,.studio-page .section-heading,.studio-page .arm-header{display:flex;align-items:center;justify-content:flex-start;gap:8px;margin:0 0 10px;padding:0 0 9px;border-bottom:1px solid #e9ecef;min-height:0;text-align:left}
.ops-page .section-heading h2,.studio-page .section-heading h2,.studio-page .arm-header h2{margin:0;font-size:var(--subtitle-size);font-weight:600;line-height:1.5;color:var(--ink);letter-spacing:0;text-align:left}
.ops-page .section-number,.studio-page .section-number,.studio-page .arm-header:before{display:none}
.studio-page .section-heading>small,.studio-page .arm-header>span{margin-left:auto;color:var(--muted);font-size:11px;font-weight:400;text-align:right}
.ops-page .robot-live{margin:0 0 12px}
.ops-page .robot-live-heading{display:flex;justify-content:space-between;align-items:center;gap:8px;margin-bottom:10px;padding-bottom:9px;border-bottom:1px solid #e9ecef}
.ops-page .robot-live-heading h3{margin:0;font-size:15px;font-weight:600;color:var(--ink)}
.ops-page .robot-live-heading small{font-size:11px;line-height:1.5;color:var(--muted);max-width:none;text-align:right}
.ops-page .robot-live-grid{grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:12px}
.ops-page .robot-live-title{justify-content:flex-start;font-size:12px;font-weight:500;color:#47515c}
.ops-page .robot-live-stage{height:230px;background:#f5f6f8;border:1px solid #e5e8ec;border-radius:3px}
.ops-page .robot-live-meta{min-height:25px;font:11px/1.5 var(--ui-font);font-variant-numeric:tabular-nums}
.ops-page .robot-live-note{font:11px/1.5 var(--ui-font);margin-top:5px;color:var(--muted)}
.ops-page .robot-live-actions{gap:5px}
.ops-page .robot-live-actions button{min-height:28px;padding:4px 8px;font-size:11px}
.ops-workspace{display:grid;grid-template-columns:minmax(0,1.1fr) minmax(0,1fr);gap:12px;align-items:start}
.ops-page .grid{display:block;min-width:0}
.ops-page .operations{margin:0;position:static}
.ops-page .fields{gap:8px}
.ops-page .fields.three{grid-template-columns:minmax(0,1.15fr) minmax(0,1fr) minmax(90px,.55fr)}
.ops-page label,.studio-page label{font-size:12px;font-weight:400;line-height:1.5;color:#525b66}
.ops-page input,.ops-page select,.studio-page input,.studio-page select{height:32px;padding:0 9px;font-size:13px;line-height:1.4;color:var(--ink);border:1px solid #cdd3da;border-radius:3px;background:#fff;outline:none}
.ops-page input,.ops-page select{margin-top:4px}
.ops-page input[type=checkbox],.studio-page input[type=checkbox]{width:15px;height:15px;margin:0 6px 0 0;padding:0;accent-color:var(--fire);vertical-align:-2px;flex:none}
.ops-page .row{margin-top:9px;gap:7px}
.ops-page .row>label{flex:1 1 180px}
.ops-page .row>button{flex:0 0 auto}
.ops-page .actions{gap:7px;margin-top:9px}
.ops-page button,.studio-page button{font-family:var(--ui-font);font-size:12px;font-weight:400;line-height:1.5;min-height:32px;padding:6px 10px;border:1px solid #cdd3da;border-radius:3px;background:#fff;color:#36414e;letter-spacing:0;box-shadow:none;transition:background .12s;cursor:pointer}
.ops-page button:hover:not(:disabled),.studio-page button:hover:not(:disabled){background:#edf0f3;box-shadow:none;filter:none}
.ops-page button.secondary,.studio-page button.secondary{background:#fff;color:#36414e;border-color:#cdd3da}
.ops-page button.secondary:hover:not(:disabled),.studio-page button.secondary:hover:not(:disabled){background:#edf0f3;box-shadow:none}
.ops-page :is(#startQueue,#startJob,#createJob,#login),.studio-page :is(#prepareArm,#xyzExecute,#goValveRecognition,#runJob,#enable){background:var(--fire);border-color:var(--fire);color:white;font-weight:500}
.ops-page :is(#startQueue,#startJob,#createJob,#login):hover:not(:disabled),.studio-page :is(#prepareArm,#xyzExecute,#goValveRecognition,#runJob,#enable):hover:not(:disabled){background:var(--fire-dark)}
.ops-page button.danger,.studio-page button.stop{background:#fff;color:var(--fire);border-color:#e1b6b9}
.ops-page button.danger:hover:not(:disabled),.studio-page button.stop:hover:not(:disabled){background:var(--fire-soft)}
.studio-page button.emergency{background:var(--fire);border-color:var(--fire);color:#fff;font-weight:600}
.ops-page button:disabled,.studio-page button:disabled{background:#f4f5f6!important;color:#a0a6af!important;border-color:#e3e6ea!important;opacity:1;box-shadow:none;cursor:not-allowed}
.studio-page button.press-active{background:var(--fire-dark)!important;color:#fff!important;border-color:var(--fire-dark)!important;box-shadow:0 0 0 2px rgba(184,38,45,.2)}
.ops-page input:focus,.ops-page select:focus,.studio-page input:focus,.studio-page select:focus{border-color:#667583;box-shadow:0 0 0 2px rgba(73,88,105,.12);outline:none}
.ops-page button:focus-visible,.studio-page button:focus-visible,.app-nav a:focus-visible{outline:2px solid #667583;outline-offset:2px}
.ops-page #pointChoices{max-height:380px;overflow:auto;margin-top:10px;scrollbar-width:thin}
.ops-page #pointChoices.muted:not(:has(.point)){border:1px solid #e5e8ec;border-radius:3px;background:#f8f9fa;padding:14px}
.ops-page .point{padding:10px;margin:0 0 8px;border:1px solid #e1e5e9;border-radius:3px;background:#fff}
.ops-page .point>label{font-weight:600}
.ops-page .point:has(.use-point:checked){border-left:3px solid var(--fire);background:#fafbfc}
.ops-page .point .row{gap:7px 12px;margin:8px 0}
.ops-page .point .row label{font-size:12px;font-weight:400}
.ops-page .point .row:has(input[type=checkbox]){display:grid;grid-template-columns:repeat(2,minmax(0,1fr));align-items:start}
.ops-page .point .row label:has(input[type=checkbox]){display:flex;align-items:flex-start;gap:4px}
.ops-page .point .row label input[type=checkbox]{margin-top:2px}
.ops-page .point .row input:not([type=checkbox]){height:32px}
.ops-page .point button{min-height:28px;font-size:11px;padding:3px 8px}
.ops-page .status-panel,.ops-page #queueStatus,.ops-page #jobSummary{margin-top:7px;padding:8px 10px;border:0;border-radius:3px;background:#f3f5f7;font-size:12px;line-height:1.5;overflow-wrap:anywhere}
.ops-page #message.good{background:#edf5ef;color:#315e43;border-radius:3px;font-weight:400;font-size:12px}
.ops-page #message.error{border-radius:3px;font-size:12px}
.ops-page .safety-note{margin-top:10px;padding:8px 10px;font-size:11px;line-height:1.6;background:#faf7ef;color:#756039;border-left:2px solid #b7985d;border-radius:0}
.ops-page .events-heading{margin:12px 0 6px;font-size:12px;font-weight:500;color:var(--muted);text-align:left}
.ops-page #events{max-height:140px;border:1px solid var(--line);border-radius:3px;font-size:11px;background:#fafbfc}
.ops-page #events:empty{min-height:32px}
.ops-footer{margin-top:12px;display:flex;justify-content:space-between;gap:10px;color:#88919b;font-size:11px}
.studio-page .console-header-inner{max-width:1440px;margin:auto;padding:14px 20px 0}
.studio-page .console-title-row>.back-link{position:absolute;right:0;top:6px;color:var(--muted);font-size:12px;font-weight:400;padding:0}
.studio-page main{max-width:1440px;margin:auto;padding:14px 20px 20px}
.studio-page .grid{gap:12px;align-items:start}
.studio-page .vision-section>.control-bar,.studio-page .control-bar{padding:8px 10px;margin:0 0 10px;background:#f5f6f8;border:0;box-shadow:none;border-radius:3px;gap:8px}
.studio-page .toolbar,.studio-page .toolbar-group{gap:6px}
.studio-page .toolbar-divider{margin:0 4px;background:#d7dce2}
.studio-page .status{border-radius:3px;padding:5px 8px;font-size:11px}
.studio-page .vision-section>.grid>.camera-card{padding:10px;border:1px solid #e3e7eb;border-radius:3px;background:#fff;box-shadow:none}
.studio-page .camera-card .caption{justify-content:space-between;gap:8px;margin-bottom:8px}
.studio-page .camera-card .caption h2{font-size:13px;font-weight:500;color:var(--ink);margin:0;text-align:left}
.studio-page .badge{font-size:10px;font-weight:400;letter-spacing:0;border-radius:2px;background:#f0f2f4;color:#78828d;padding:3px 6px}
.studio-page .vision-section>.grid>.camera-card img{height:210px;border:1px solid #e5e8ec;border-radius:2px;background:#f5f6f8}
.studio-page .hint{font-size:12px;line-height:1.6;color:var(--muted);margin-top:7px}
.studio-page .topic{font:11px/1.5 var(--ui-font);color:#87909a}
.studio-page .xyz-head h3{font-size:13px;font-weight:500;color:var(--ink)}
.studio-page .xyz-head small{font-size:10px}
.studio-page .xyz-panel{margin-top:10px;padding-top:10px}
.studio-page .xyz-values{gap:5px}
.studio-page .xyz-values span{background:#f2f4f6;border-radius:2px;font-family:var(--ui-font);font-variant-numeric:tabular-nums}
.studio-page .xyz-meta{color:#7a8490;line-height:1.5}
.studio-page pre{font:12px/1.6 var(--ui-font);font-variant-numeric:tabular-nums;padding:9px 10px;margin-top:8px;background:#f3f5f7;border:1px solid #e5e8ec;border-radius:3px}
.studio-page #handeye-correction{margin:12px 0}
.studio-page .calibration-fields{gap:8px;margin:8px 0}
.studio-page .calibration-fields input{height:32px;margin-top:4px;font-size:13px;border-radius:3px}
.studio-page .arm-panel{margin-top:12px!important}
.studio-page #arm .arm-layout{grid-template-columns:minmax(0,.85fr) minmax(0,1.75fr);gap:14px;margin-top:12px}
.studio-page #arm .arm-controls{padding:12px;background:#fafbfc;border:1px solid #e2e6eb;border-radius:3px}
.studio-page #arm .viewer-stage{width:100%;height:300px!important;min-height:0;aspect-ratio:auto;border-radius:3px;border-color:#e2e6eb}
.studio-page #arm .step-settings,.studio-page #xyz-move .step-settings{gap:8px;margin-top:8px}
.studio-page #arm .step-settings input,.studio-page #xyz-move .step-settings input{height:32px;padding:0 9px;margin-top:4px;font-size:13px;border-radius:3px}
.studio-page #arm .step-settings input:focus,.studio-page #xyz-move .step-settings input:focus{outline:2px solid #667583;outline-offset:1px;box-shadow:none}
.studio-page #arm #valveRecognitionPosition{margin:10px 0!important;padding:10px!important;border-radius:3px!important;background:#fafbfc!important;border-color:#e1e5e9!important}
.studio-page #valveRecognitionPosition summary{font-size:12px;font-weight:500}
.studio-page #valveRecognitionPosition dl{gap:8px!important;margin:9px 0!important;font-size:12px!important;font-variant-numeric:tabular-nums}
.studio-page #armState{margin:10px 0 5px;line-height:1.5}
.studio-page #armModelStatus{font-family:var(--ui-font)}
.studio-page #arm .subheading{font-size:12px;font-weight:600;color:#4c5866;letter-spacing:0}
.studio-page #jointReadout{margin-top:9px;line-height:1.5;font-size:11px}
.studio-page #jogButtons{gap:6px;margin:8px 0 10px}
.studio-page #jogButtons button{padding:6px 4px;border-radius:3px}
.studio-page .joint-panel{margin-top:12px;padding-top:10px}
.studio-page .joint-step-label{margin:8px 0}
.studio-page .joint-step-label input{height:30px;border-radius:3px}
.studio-page .joint-row{padding:6px 0}
.studio-page .joint-row button{padding:4px;border-radius:3px}
.studio-page .joint-row .joint-value{font-family:var(--ui-font);font-variant-numeric:tabular-nums}
.studio-page .result-card{margin-top:12px}
.studio-page #detection summary{justify-content:space-between}
.studio-page #detection summary h2{font-size:15px;font-weight:500;color:var(--ink)}
.studio-page .footer{padding:12px 0 4px;color:#88919b}
.motor-page main{max-width:1440px;padding:14px 20px 20px}
.motor-page h1 small{display:inline-block;margin:0 0 0 8px;padding:2px 6px;background:#e9edf1;color:#6b7682;border:0;border-radius:2px;font-size:11px;font-weight:400;vertical-align:3px}
.motor-page main>p.hint:first-of-type{text-align:center;margin:0 0 12px;font-size:12px}
.motor-page .card{margin:12px 0;padding:14px}
.motor-page h2{font-size:15px;font-weight:600;color:var(--ink);text-align:left;line-height:1.5;letter-spacing:0;margin:0 0 10px;padding-bottom:9px;border-bottom:1px solid #e9ecef}
.motor-page .row{gap:8px;align-items:flex-end}
.motor-page label{font-size:12px;font-weight:400;line-height:1.5;min-width:0;gap:4px}
.motor-page label:not(.check){flex:1 1 140px}
.motor-page input,.motor-page select{width:100%;height:32px;max-width:none;min-width:0;margin:0;padding:0 9px;border-radius:3px}
.motor-page input[type=checkbox]{width:15px;height:15px;margin:1px 6px 0 0;accent-color:var(--fire)}
.motor-page button{min-height:32px;padding:6px 10px}
.motor-page .status{display:block;padding:8px 10px;font-size:12px;background:#f5f6f8;color:#4c5865;border:1px solid #e2e6eb;border-radius:3px}
.motor-page .status:before{content:none}
.motor-page .feedback{display:grid;gap:7px;grid-template-columns:repeat(auto-fit,minmax(155px,1fr))}
.motor-page .feedback div{padding:10px;background:#f5f6f8;border:0;border-radius:3px;font-size:13px;font-variant-numeric:tabular-nums}
.motor-page #parameters{max-height:130px;overflow:auto}
.motor-page #log{max-height:170px;overflow:auto}
.motor-page pre{font-size:12px;line-height:1.5}
.motor-page details{padding:9px;border:1px solid #e2e6eb;border-radius:3px;background:#fafbfc}
.motor-page details summary{font-size:12px;font-weight:500;color:#4c5865;cursor:pointer}
.motor-page details[open] summary{margin-bottom:8px}
.motor-page label.check{display:flex;align-items:flex-start}
.motor-page a{color:var(--fire-dark)}
.app-topbar .app-nav a:not(.active){color:var(--muted)}
.studio-page #detection summary::before{content:none}
@media(min-width:1100px){
.ops-shell{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);grid-template-areas:'heading heading' 'connection connection' 'live operation' 'points operation' 'footer footer';gap:12px;align-items:start}
.ops-page .page-header{grid-area:heading;margin:0}
.connection-strip{grid-area:connection;margin:0}
.ops-page .robot-live{grid-area:live;margin:0}
.ops-workspace{display:contents}
.ops-page .ops-workspace>.grid{grid-area:points}
.ops-page .operations{grid-area:operation;position:sticky;top:92px}
.ops-footer{grid-area:footer;margin:0}
.studio-page .vision-section>.grid{grid-template-columns:minmax(0,1fr) minmax(0,1fr) minmax(0,.9fr);gap:14px;align-items:start}
.studio-page .vision-section>.grid>.camera-card:first-child{grid-column:1;grid-row:1/span 3}
.studio-page .vision-section>.grid>.camera-card:nth-child(2){display:contents}
.studio-page .vision-section>.grid>.camera-card:nth-child(2)>.caption{grid-column:2;grid-row:1;margin:0;padding-top:10px}
.studio-page .vision-section>.grid>.camera-card:nth-child(2)>img{grid-column:2;grid-row:2}
.studio-page .vision-section>.grid>.camera-card:nth-child(2)>.hint{grid-column:2;grid-row:3;margin:0}
.studio-page .vision-section>.grid>.camera-card:nth-child(2)>.xyz-panel{grid-column:3;grid-row:1/span 3;margin:0;padding:10px 0 0 14px;border-top:0;border-left:1px solid #e3e7eb}
.studio-page #arm .arm-controls{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);column-gap:16px;align-items:start}
.studio-page #arm .arm-controls>:not(.joint-panel){grid-column:1;min-width:0}
.studio-page #arm .arm-controls>.joint-panel{grid-column:2;grid-row:1/span 9;border-top:0;border-left:1px solid #e1e5e9;padding:0 0 0 14px;margin:0}
.motor-page main{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:12px;align-items:start}
.motor-page main>h1,.motor-page main>p.hint:first-of-type,.motor-page main>#message{grid-column:1/-1;margin:0}
.motor-page main>h1{margin-bottom:-8px}
.motor-page main>.card{margin:0}
.motor-page main>.card:nth-of-type(1){grid-column:1}
.motor-page main>.card:nth-of-type(2){grid-column:2}
.motor-page main>.card:nth-of-type(n+3){grid-column:1/-1}
.motor-page .feedback{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:1099px){
.ops-page .robot-live-stage{height:220px}
.studio-page #arm .arm-layout{grid-template-columns:minmax(0,1fr) minmax(0,1.25fr)}
.studio-page .console-title-row>.back-link{position:static;display:inline-block;margin-top:6px}
}
@media(max-width:800px){.ops-workspace{grid-template-columns:1fr}.studio-page #arm .arm-layout{grid-template-columns:1fr}.studio-page #arm .arm-viewer{order:1}.studio-page #arm .arm-controls{order:2}}
@media(max-width:650px){
:root{--title-size:20px;--subtitle-size:15px}
.app-topbar-inner{padding:9px 10px 0;gap:5px}
.system-brand{font-size:13px;line-height:1.5}
.brand-dot{height:12px;width:4px;margin-right:6px;vertical-align:-1px}
.app-nav{gap:12px}.app-nav a{font-size:12px;padding:7px 1px}
.ops-shell,.studio-page main,.motor-page main{padding:12px 10px}
.studio-page .console-header-inner{padding:12px 10px 0}
.ops-page section,.ops-page .robot-live,.studio-page .card{padding:12px}
.connection-strip{padding:8px 10px;gap:8px;align-items:flex-start}
.ops-page .robot-live-grid{grid-template-columns:1fr}
.ops-page .robot-live-stage{height:210px}
.ops-page .robot-live-heading{flex-wrap:wrap}
.ops-page .robot-live-heading small{font-size:11px;text-align:left}
.ops-page .fields.three{grid-template-columns:1fr 1fr}
.ops-page .fields.three label:first-child{grid-column:1/-1}
.ops-page .row>label{flex-basis:100%}
.ops-page .row>button{flex:1 1 auto}
.ops-page button,.studio-page button{min-height:34px}
.ops-page input,.ops-page select,.motor-page input,.motor-page select{height:34px}
.studio-page .section-heading,.studio-page .arm-header{flex-wrap:wrap;gap:4px}
.studio-page .section-heading>small,.studio-page .arm-header>span{margin-left:0;width:100%;text-align:left;display:block}
.studio-page .vision-section>.grid>.camera-card img{height:200px}
.studio-page #arm .viewer-stage{height:260px!important}
.motor-page label:not(.check){flex:1 1 calc(50% - 8px)}
.motor-page .row button{flex:1 1 auto}
.motor-page .feedback{grid-template-columns:repeat(2,minmax(0,1fr))}
.motor-page .feedback div{padding:8px;font-size:12px}
.ops-footer{display:block}.ops-footer span+span{display:block;margin-top:3px}
}
@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}button{transition:none}}

/* Fire service colors, retaining the operator-console layout and typography. */
:root{--ink:#302d2e;--muted:#797274;--line:#e4dcda;--fire:#c22930;--fire-dark:#941f26;--fire-soft:#fff1ef;--fire-yellow:#e8b74a;--blue:var(--fire)}
html,body.ops-page,body.studio-page{background:#f5f2ef}
.app-topbar{background:#8e1e25;border-top-color:#8e1e25;border-bottom:2px solid var(--fire-yellow)}
.system-brand{color:#fffaf4}
.brand-dot{background:var(--fire-yellow)}
.app-topbar .app-nav a:not(.active){color:#f0d7d7}
.app-topbar .app-nav a.active{color:#fff;border-bottom-color:var(--fire-yellow)}
.app-topbar .app-nav a:hover{color:#ffe2a0}
.ops-page h1,.studio-page .console-title-row h1,.motor-page h1{color:#762128}
.ops-page .section-heading h2,.studio-page .section-heading h2,.studio-page .arm-header h2,.ops-page .robot-live-heading h3,.motor-page h2{color:#81282d}
.ops-page .section-heading,.studio-page .section-heading,.studio-page .arm-header,.ops-page .robot-live-heading,.motor-page h2{border-bottom-color:#eeded9}
.ops-page .robot-live-stage,.studio-page .vision-section>.grid>.camera-card img{background:#f7f5f3;border-color:#e7dfdb}
.ops-page .status-panel,.ops-page #queueStatus,.ops-page #jobSummary{background:#f7f3f1}
.connection-settings summary{color:#8e3439}
.ops-page button.secondary,.studio-page button.secondary{border-color:#ddcfca;color:#624b46}
.ops-page button:hover:not(:disabled),.studio-page button:hover:not(:disabled),.ops-page button.secondary:hover:not(:disabled),.studio-page button.secondary:hover:not(:disabled){background:#faf0ea}
.ops-page :is(#startQueue,#startJob,#createJob,#login):hover:not(:disabled),.studio-page :is(#prepareArm,#xyzExecute,#goValveRecognition,#runJob,#enable):hover:not(:disabled),.studio-page button.emergency:hover:not(:disabled){background:var(--fire-dark);color:#fff}
.ops-page .safety-note{background:#fff7df;border-left-color:#dfab32;color:#7a5c23}
.studio-page .badge{background:#f9eee9;color:#9b675e}
.studio-page .xyz-values span,.motor-page .feedback div{background:#f8f3ef}
.studio-page #arm .arm-controls,.studio-page #arm #valveRecognitionPosition,.motor-page details{background:#fcfaf8!important;border-color:#e4dcd7!important}
.studio-page pre,.motor-page .status{background:#f7f3f0;border-color:#e8ddd6}
.ops-page input:focus,.ops-page select:focus,.studio-page input:focus,.studio-page select:focus{border-color:var(--fire);box-shadow:0 0 0 2px rgba(194,41,48,.12)}
.ops-page button:focus-visible,.studio-page button:focus-visible{outline-color:var(--fire)}
.app-nav a:focus-visible{outline-color:var(--fire-yellow)}
.studio-page #arm .step-settings input:focus,.studio-page #xyz-move .step-settings input:focus{outline-color:var(--fire)}
</style>'''

def app_header(active):
    tabs=[('dog','/dog-ops','机器狗移动操作'),('studio','/studio','视觉与机械臂'),('motor','/hm-motor','电机调试'),('network','/network','网络设置')]
    nav=''.join('<a href="'+url+'"'+(' class="active" aria-current="page"' if key==active else '')+'>'+label+'</a>' for key,url,label in tabs)
    return '<div class="app-topbar"><div class="app-topbar-inner"><div class="system-brand"><span class="brand-dot"></span>涵锐杉科技多功能四足机器狗操作界面控制系统</div><nav class="app-nav" aria-label="操作界面">'+nav+'</nav></div></div>'


def style_motor_page(raw):
    """Use the shared theme without changing motor scripts or control fields."""
    html=raw.decode('utf-8') if isinstance(raw,bytes) else raw
    html=html.replace('</head>',APP_STYLE+'</head>',1)
    html=html.replace('<body>','<body class="studio-page motor-page">'+app_header('motor'),1)
    html=html.replace('<a href="/">← 返回控制台</a>','',1)
    return html.encode('utf-8')
