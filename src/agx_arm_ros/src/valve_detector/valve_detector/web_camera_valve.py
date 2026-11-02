"""Small web console for the agx_arm_ws camera and valve detector topics."""

import json
import os
import signal
import subprocess
import threading
import time
import queue
import asyncio
from websockets.legacy.server import serve
from rclpy.executors import SingleThreadedExecutor, ExternalShutdownException
from .web_arm import WebArm
from .arm_ui import ARM_HTML
from .chassis_direction import ChassisDirection, DIRECTION_HTML
ARM_HTML = ARM_HTML.replace('<!-- CHASSIS_DIRECTION -->', DIRECTION_HTML)
from .photo_store import PhotoStore
from .photo_ui import PHOTO_HTML
from .panorama import Panorama
from .panorama_ui import PANORAMA_HTML
PHOTO_HTML = PANORAMA_HTML + PHOTO_HTML
from .chassis_web import ChassisWeb
from .jetson_network import JetsonNetwork
from .jetson_network_ui import NETWORK_HTML
from .dog_ops_web import DogOpsWeb
from .handeye_coordinates import CameraArmCoordinates
from .dog_ops_ui import DOG_OPS_HTML
from .valve_workflow import ValveWorkflow
from .console_theme import APP_STYLE, app_header, style_motor_page
from .xyz_ui import XYZ_HTML
from .hm_motor_web import motor_request
from .saved_pose import HANDLE_HORIZONTAL_TARGET
from .handle_motor_pair import HANDLE_MOTOR_PROFILE, handle_pose_status, paired_motor_command
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

import cv2
import rclpy
from cv_bridge import CvBridge, CvBridgeError
from rclpy.node import Node
from sensor_msgs.msg import Image
from std_srvs.srv import Trigger


CAMERA_CMD = (
    "source /opt/ros/humble/setup.bash; "
    "source /home/dog/agx_arm_ws/install/setup.bash; "
    "export ROS_DOMAIN_ID=6; export RMW_IMPLEMENTATION=rmw_fastrtps_cpp; "
    "exec ros2 launch orbbec_camera ob_camera.launch.py camera_name:=camera "
    "serial_number:=CC1N16203VW product_id:=0x0657 "
    "enable_point_cloud:=true enable_colored_point_cloud:=true enable_ir:=false "
    "color_width:=640 color_height:=480 color_fps:=30 color_format:=MJPG "
    "depth_width:=640 depth_height:=400 depth_fps:=30 depth_format:=Y11"
)
DETECTOR_CMD = (
    "source /opt/ros/humble/setup.bash; "
    "source /home/dog/agx_arm_ws/install/setup.bash; "
    "export ROS_DOMAIN_ID=6; export RMW_IMPLEMENTATION=rmw_fastrtps_cpp; "
    "exec ros2 run valve_detector valve_detector "
    "--ros-args -p image_topic:=/camera/color/image_raw"
)
MANAGED_UNITS = {'camera': 'agx-camera.service', 'valve_detector': 'agx-valve-detector.service',
                 'driver': 'agx-arm-driver.service', 'moveit': 'agx-arm-planning.service'}

def managed_systemd():
    return os.environ.get('AGX_SYSTEMD_MANAGED') == '1'

def unit_action(action, name):
    command = ['systemctl', '--user', '--no-block', action, MANAGED_UNITS[name]]
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(command, 1, '', '服务请求失败：'+str(exc))


INDEX_HTML = r'''<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta name="theme-color" content="#f5f5f7"><title>涵锐杉科技多功能四足机器狗操作界面控制系统</title>
<style>
:root{color-scheme:light;--ink:#1d1d1f;--muted:#6e6e73;--blue:#0071e3;--surface:#fff;--line:#e8e8ed}
*{box-sizing:border-box}html{scroll-behavior:smooth;scroll-padding-top:90px}body{margin:0;background:#f5f5f7;color:var(--ink);font:15px/1.5 -apple-system,BlinkMacSystemFont,"SF Pro Display","Segoe UI","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}
header{position:sticky;top:0;z-index:10;background:rgba(250,250,252,.88);backdrop-filter:blur(20px);border-bottom:1px solid rgba(0,0,0,.06)}.nav-shell{max-width:1380px;margin:auto;padding:16px 32px;display:flex;align-items:center;justify-content:space-between;gap:20px}.brand{font-size:20px;letter-spacing:-.7px;font-weight:650}.brand small{font-size:12px;font-weight:400;letter-spacing:0;color:var(--muted);margin-left:14px}nav{display:flex;gap:24px}nav a{color:var(--ink);text-decoration:none;font-size:13px}nav a:hover{color:var(--blue)}
main{padding:46px 32px 32px;max-width:1380px;margin:auto}.hero{margin-bottom:38px}.eyebrow{font-size:12px;font-weight:600;letter-spacing:2px;color:var(--muted);margin:0 0 10px}.hero h1{font-size:clamp(32px,4vw,48px);font-weight:650;letter-spacing:-1.8px;line-height:1.15;margin:0 0 16px}.hero p{color:var(--muted);font-size:17px;margin:0}.section-heading{display:flex;align-items:baseline;justify-content:space-between;gap:16px;margin:30px 0 16px}.section-heading h2{font-size:24px;letter-spacing:-.7px;margin:0}.section-heading span{color:var(--muted);font-size:13px}
.toolbar{display:flex;gap:10px;flex-wrap:wrap;align-items:center;margin-bottom:0}.toolbar-group{display:flex;gap:8px;align-items:center}.toolbar-divider{height:24px;width:1px;background:var(--line);margin:0 8px}.control-bar{padding:18px 22px;margin-bottom:20px;display:flex;justify-content:space-between;gap:18px;align-items:center;flex-wrap:wrap}
button{font:500 13px/1.3 inherit;font-family:inherit;font-size:13px;line-height:1.3;font-weight:500;border:1px solid transparent;border-radius:999px;padding:11px 18px;color:#fff;background:var(--blue);cursor:pointer;transition:background .18s,box-shadow .18s}button:hover:not(:disabled){background:#0077ed;box-shadow:0 3px 12px rgba(0,113,227,.14)}button:active:not(:disabled){background:#0066cc}button.secondary{background:#f0f0f4;color:var(--ink)}button.secondary:hover:not(:disabled){background:#e6e6ec;box-shadow:none}button.stop{background:#fff0ef;color:#b3261e}button.stop:hover:not(:disabled){background:#ffe0de;box-shadow:none}button.emergency{background:#d92d20;color:white}button.emergency:hover:not(:disabled){background:#bc2319}button:disabled{background:#f1f1f4;color:#a0a0a8;cursor:not-allowed;box-shadow:none}button:focus-visible,a:focus-visible{outline:3px solid #80bdff;outline-offset:3px}
.status{font-size:12px;padding:8px 12px;border-radius:999px;background:#f0f0f4;color:var(--muted);display:inline-flex;align-items:center;gap:7px}.status:before{content:'';width:6px;height:6px;border-radius:50%;background:currentColor;flex-shrink:0}.status.ok{background:#eef7f1;color:#287448}.status.bad{background:#fff0ef;color:#b3261e}
.grid{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:22px}.card{background:var(--surface);border:1px solid rgba(0,0,0,.035);border-radius:24px;padding:26px;box-shadow:0 4px 20px rgba(0,0,0,.025);min-width:0}.card h2{font-size:19px;font-weight:600;letter-spacing:-.4px;margin:0 0 12px}.camera-card{padding:22px}.camera-card .caption{display:flex;align-items:center;justify-content:space-between;gap:12px;margin-bottom:16px}.camera-card .caption h2{margin:0}.badge{font-size:10px;letter-spacing:1px;font-weight:600;color:var(--muted);padding:4px 8px;background:#f5f5f7;border-radius:6px}.card img{display:block;width:100%;aspect-ratio:4/3;background:#f1f1f4;border-radius:14px;object-fit:contain;color:var(--muted)}.hint{font-size:12px;line-height:1.7;color:var(--muted);margin-top:12px;overflow-wrap:anywhere}.topic{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:11px;color:#86868b}.result-card{margin-top:24px}.result-card summary{cursor:pointer;display:flex;align-items:center;justify-content:space-between;list-style:none}.result-card summary::-webkit-details-marker{display:none}.result-card summary:after{content:'+';font-size:22px;color:var(--muted)}.result-card[open] summary:after{content:'−'}.result-card h2{margin:0}
.xyz-panel{margin-top:12px;padding-top:12px;border-top:1px solid var(--line)}.xyz-head{display:flex;align-items:center;justify-content:space-between;gap:8px}.xyz-head h3{font-size:14px;font-weight:600;margin:0}.xyz-head small{font-size:11px;font-weight:400;color:var(--muted)}.xyz-head button{padding:7px 12px;font-size:12px;flex-shrink:0}.xyz-values{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.xyz-values span{flex:1 1 85px;min-width:0;padding:7px 5px;border-radius:8px;background:#f5f5f7;text-align:center;font:11px/1.3 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:nowrap}.xyz-meta{font-size:11px;line-height:1.4;color:var(--muted);margin-top:5px;overflow-wrap:anywhere}.tcp-compare{margin-top:9px;padding-top:9px;border-top:1px dashed var(--line)}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f5f5f7;color:#424245;padding:18px;border-radius:14px;min-height:48px;font:12px/1.8 ui-monospace,SFMono-Regular,Consolas,monospace;margin:14px 0 0}.arm-panel{margin-top:30px!important}.arm-header{display:flex;align-items:center;justify-content:space-between;margin-bottom:18px}.arm-header h2{margin:0;font-size:24px}.arm-header span{color:var(--muted);font-size:12px}.arm-layout{grid-template-columns:1.4fr 1fr;gap:30px;margin-top:24px}.arm-controls{order:2;padding:22px;background:#fafafa;border-radius:20px}.arm-viewer{order:1;min-width:0}.arm-viewer .viewer-stage{border-radius:20px;overflow:hidden;border:1px solid var(--line)}#armState{color:var(--muted);font-size:12px;margin:20px 0 6px;line-height:1.9}#armBlock{color:#946200;font-size:12px;margin:0 0 6px}#armEvent{color:var(--muted);font-size:12px;margin:6px 0}#armModelStatus{font-family:ui-monospace,SFMono-Regular,Consolas,monospace;font-size:10px}#jointReadout{font-size:12px;color:var(--muted);line-height:2;margin-top:16px}#jogButtons{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:12px 0 20px}#jogButtons>div{margin:0!important;display:flex;gap:5px}#jogButtons button{padding:12px 6px;flex:1;border-radius:10px;min-width:0;touch-action:none;user-select:none}.subheading{font-size:12px;color:var(--muted);font-weight:600;letter-spacing:.5px}.footer{padding:28px 0 4px;display:flex;justify-content:space-between;font-size:11px;color:#86868b}
@media(max-width:950px){.arm-layout{grid-template-columns:1fr}.arm-controls{order:2}.brand small{display:none}.control-bar{align-items:flex-start}}@media(max-width:650px){.nav-shell{padding:14px 18px}nav{gap:14px}main{padding:30px 16px}.hero{margin-bottom:26px}.hero h1{letter-spacing:-1px}.grid{grid-template-columns:1fr;gap:16px}.card{padding:20px;border-radius:20px}.toolbar-divider{display:none}.control-bar .toolbar{gap:14px}.section-heading span{display:none}.arm-header span{display:none}.footer span:last-child{display:none}}@media(prefers-reduced-motion:reduce){html{scroll-behavior:auto}button{transition:none}}
/* Match the compact card system used by the mobile operations page. */
:root{--blue:#007aff;--line:#e5e5ea}
body{font-size:14px;line-height:1.45}
.nav-shell{max-width:1240px;padding:12px clamp(16px,3vw,36px)}
.brand{font-size:18px}.brand small{font-size:11px}
nav{gap:18px;flex-wrap:wrap}nav a{font-weight:600}
main{max-width:1240px;padding:24px clamp(16px,3vw,36px) 40px}
.hero{margin-bottom:18px}.eyebrow{font-size:11px;font-weight:700;letter-spacing:.11em;margin-bottom:8px}
.hero h1{font-size:clamp(26px,3vw,36px);letter-spacing:-.035em;margin-bottom:4px}.hero p{font-size:13px}
.section-heading{margin:18px 0 10px;gap:10px}.section-heading h2{font-size:18px;letter-spacing:-.02em}.section-heading span{font-size:12px}
.grid{gap:14px}.card{border:1px solid var(--line);border-radius:18px;padding:18px;box-shadow:0 3px 18px rgba(18,32,53,.035)}
.card h2{font-size:18px;letter-spacing:-.02em}.camera-card{padding:18px}.camera-card .caption{margin-bottom:12px}
.card img{border-radius:10px}.badge{border-radius:7px}.hint{line-height:1.55;margin-top:9px}
.control-bar{padding:12px 18px;margin-bottom:14px;gap:12px}.toolbar{gap:8px}
button{min-height:36px;border-radius:9px;padding:7px 12px;font-weight:600;box-shadow:none}
button:hover:not(:disabled){background:#0074ec;box-shadow:none}
button.secondary{background:#f5f5f7;border-color:var(--line)}button.stop{border-color:#ffd4d0}
button:disabled{opacity:.55}.status{border-radius:10px;padding:8px 10px}
.result-card{margin-top:14px}.result-card h2{margin:0}
pre{padding:12px;border-radius:10px;margin-top:10px;line-height:1.6}
.arm-panel{margin-top:14px!important}.arm-header{margin-bottom:12px}.arm-header h2{font-size:18px}
.arm-layout{gap:14px;margin-top:14px}.arm-controls{padding:15px;background:#f5f5f7;border-radius:12px}
.arm-viewer .viewer-stage{border-radius:12px}#armState{margin:12px 0 5px;line-height:1.6}
#arm .step-settings{gap:10px;margin-top:12px}#arm .step-settings input,#xyz-move .step-settings input{height:38px;padding:0 10px;margin-top:5px;border-radius:9px;font-size:14px}
#arm #valveRecognitionPosition{margin:12px 0!important;padding:12px!important;border-radius:11px!important;background:#fbfbfd!important}
#chassis,#xyz-move,#valve-workflow{margin-top:14px!important}
#chassis .toolbar>a[href="/dog-ops"]{padding:8px 12px!important;border-radius:9px!important;background:#007aff!important;font-weight:600}
#valve-workflow>.grid{gap:14px;margin-top:14px!important}
#valve-workflow>.grid>div{padding:14px;border:1px solid var(--line);border-radius:12px;background:#fbfbfd;min-width:0}
#valve-workflow input:not([type=checkbox]),#valve-workflow select{height:38px;border:1px solid #d2d2d7;border-radius:9px;background:#fff;font:inherit}
.footer{padding:18px 0 4px}
@media(max-width:650px){.nav-shell{padding:12px 16px;display:block}.brand{margin-bottom:8px}nav{gap:8px 16px}main{padding:18px 16px 30px}.hero{margin-bottom:14px}.grid{gap:14px}.card{padding:15px;border-radius:15px}.control-bar{padding:12px}.arm-header{align-items:flex-start}.arm-header span{display:none}}
/* The main console uses the same numbered, single-column sections as dog-ops. */
header.console-header{position:static;z-index:auto;background:transparent;backdrop-filter:none;border:0}
.console-header-inner{max-width:1240px;margin:0 auto;padding:24px clamp(16px,3vw,36px) 0}
.console-title-row{display:flex;align-items:end;justify-content:space-between;gap:18px}
.console-title-row h1{font-size:clamp(26px,3vw,36px);line-height:1.15;letter-spacing:-.035em;margin:0 0 4px}
.console-title-row p{margin:0;color:var(--muted);font-size:13px}
.back-link{flex:none;color:#06c;text-decoration:none;font-size:14px;font-weight:600;white-space:nowrap;padding-bottom:5px}
.back-link:hover{text-decoration:underline}
main{padding-top:18px}
.vision-section{padding:18px}
.calibration-fields{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}.calibration-fields label{flex:1 1 130px;font-size:12px;color:var(--muted)}.calibration-fields input{display:block;width:100%;box-sizing:border-box;height:38px;margin-top:5px;padding:0 10px;border:1px solid var(--line);border-radius:9px;background:#fff;font:14px/1.3 inherit;color:var(--ink)}
.section-heading,.arm-header{display:flex;align-items:baseline;justify-content:flex-start;gap:10px;margin:0 0 14px}
.section-heading h2,.arm-header h2{font-size:18px;line-height:1.25;letter-spacing:-.02em;margin:0}
.section-heading small,.arm-header span{margin-left:auto;color:var(--muted);font-size:12px;font-weight:400;text-align:right}
.section-number,.arm-header::before,#detection summary::before{color:#86868b;font-size:12px;font-weight:700;font-variant-numeric:tabular-nums}
#arm .arm-header::before{content:'02'}
#xyz-move .arm-header::before{content:'03'}
#chassis .arm-header::before{content:'04'}
#valve-workflow .arm-header::before{content:'05'}
#detection summary::before{content:'06';margin-right:10px}
.vision-section>.control-bar{border:0;border-radius:10px;background:#f5f5f7;box-shadow:none;margin:0 0 14px;padding:10px 12px}
.vision-section>.grid{align-items:start}
.vision-section>.grid>.camera-card{border:1px solid #e5e5ea;border-radius:11px;background:#fbfbfd;box-shadow:none;padding:14px}
.vision-section>.grid>.camera-card img{height:clamp(210px,22vw,260px);aspect-ratio:auto;object-fit:contain;border:1px solid #e5e5ea;background:#f5f5f7}
.vision-section .caption h2{font-size:15px}
.vision-section .hint{margin-top:8px}
#arm,#xyz-move,#chassis,#valve-workflow,#detection{border:1px solid #e5e5ea;border-radius:18px;box-shadow:0 3px 18px rgba(18,32,53,.035)}
#arm .arm-layout{margin-top:14px}
#arm .arm-controls{background:#fbfbfd;border:1px solid #e5e5ea}
#detection summary{justify-content:flex-start}
#detection summary::after{margin-left:auto}
@media(max-width:900px){.console-title-row{align-items:flex-start;flex-direction:column;gap:4px}.back-link{padding-bottom:0}}
@media(max-width:650px){.console-header-inner{padding:16px 16px 0}.back-link{font-size:12px}.section-heading small,.arm-header span{display:none}.vision-section{padding:15px}.vision-section>.grid>.camera-card{padding:12px}.vision-section>.grid>.camera-card img{height:220px}}
</style></head><body class="studio-page"><!-- APP_HEADER --><header class="console-header"><div class="console-header-inner"><div class="eyebrow">QUADRUPED CONTROL</div><div class="console-title-row"><div><h1>视觉与机械臂工作台</h1><p>相机识别、机械臂调试与末端位置控制</p></div><a class="back-link" href="/dog-ops">机器狗移动操作 ↗</a></div></div></header><main>
<section class="card vision-section" id="vision"><div class="section-heading"><span class="section-number">01</span><h2>视觉工作台</h2><small>Orbbec Camera · OpenCV</small></div>
<div class="card control-bar"><div class="toolbar"><div class="toolbar-group"><button onclick="call('/api/start/camera')">启动相机</button><button class="secondary" onclick="call('/api/stop/camera')">停止</button></div><div class="toolbar-divider"></div>
<div class="toolbar-group"><button onclick="call('/api/start/valve_detector')">启动识别</button><button class="secondary" onclick="call('/api/stop/valve_detector')">停止</button></div></div>
<span id="status" class="status" role="status">连接中...</span></div>
<div class="grid"><section class="card camera-card"><div class="caption"><h2>相机视野</h2><span class="badge">LIVE CAMERA</span></div><img src="/frame/color.jpg" data-camera-preview="color" alt="实时相机画面"><div class="hint">原始彩色图像 <span class="topic">/camera/color/image_raw</span></div></section>
<section class="card camera-card"><div class="caption"><h2>阀门识别</h2><span class="badge">OPENCV</span></div><img src="/frame/valve.jpg" data-camera-preview="valve" alt="阀门识别标注画面"><div class="photo-actions"><button id="photoCapture">拍照保存</button><span id="photoCaptureStatus" class="hint" role="status">保存当前识别画面到网页相册</span><a href="#saved-photos">查看已保存照片</a></div><div class="hint">检测框与置信度 <span class="topic">/valve_detector/image_annotated</span></div><section class="xyz-panel" aria-labelledby="xyz-heading"><div class="xyz-head"><h3 id="xyz-heading">中心 XYZ <small>相机系</small></h3><button id="xyz-fetch" onclick="getValveXYZ()" title="取最近3秒高分前20%的平均XYZ；阀门移动或深度无效时不返回坐标">取值</button></div><div class="xyz-values" id="xyz-result" aria-live="polite"><span>X —</span><span>Y —</span><span>Z —</span></div><div class="xyz-meta" id="xyz-meta">最近 3 秒 · 高分前 20% 均值 · 尚未查询</div><div class="tcp-compare"><div class="xyz-head"><h3>TCP 位置 <small>驱动坐标 · frame 未声明</small></h3></div><div class="xyz-values" id="tcp-result" aria-live="polite"><span>X —</span><span>Y —</span><span>Z —</span></div><div class="xyz-meta" id="tcp-meta">等待机械臂反馈 · 与相机系不可直接相减</div></div><div class="tcp-compare"><div class="xyz-head"><h3>阀门中心 XYZ <small>机械臂基座 · base_link</small></h3></div><div class="xyz-values" id="arm-valve-result" aria-live="polite"><span>X —</span><span>Y —</span><span>Z —</span></div><div class="xyz-meta" id="arm-valve-meta">点击上方取值，同步转换 · 眼在手上标定 2026-09-18</div></div></section></section></div></section>
<!-- ARM_PANEL -->
<!-- HAND_EYE_CORRECTION -->
<!-- PHOTO_PANEL -->
<!-- XYZ_PANEL -->
<!-- CHASSIS_PANEL -->
<!-- WORKFLOW_PANEL -->
<details class="card result-card" id="detection"><summary><h2>检测数据</h2></summary><div class="hint topic">/valve_detector/detections_json</div><pre id="result">等待识别结果...</pre></details>
<footer class="footer"><span>AGX Studio · Nero</span><span>相机 · 视觉识别 · 机械臂</span></footer>
<script>
async function call(path){try{let r=await fetch(path);let d=await r.json();show(d.message||d.error||'完成',!d.ok)}catch(e){show(String(e),true)}await refresh()}
function renderArmValve(p){const values=document.querySelectorAll('#arm-valve-result span'),meta=document.getElementById('arm-valve-meta');if(!p?.ok){values.forEach((e,i)=>e.textContent=['X —','Y —','Z —'][i]);meta.textContent=p?.message||'本次取值无有效机械臂系坐标';return;}[p.x,p.y,p.z].forEach((v,i)=>values[i].textContent=`${'XYZ'[i]} ${(v*1000).toFixed(1)} mm`);const offset=p.offset_mm||[0,0,0];meta.textContent=`取值于 ${new Date().toLocaleTimeString()} · ${p.source_frame} → ${p.frame_id} · 基座补偿 ${offset.map(v=>v.toFixed(1)).join('/')} mm`;}
async function getValveXYZ(){let values=document.querySelectorAll('#xyz-result span'),meta=document.getElementById('xyz-meta'),button=document.getElementById('xyz-fetch');button.disabled=true;meta.textContent='正在查询最近 3 秒数据...';renderArmValve({message:'正在同步转换...'});try{let response=await fetch('/api/valve/xyz_3s',{cache:'no-store'});let data=await response.json();if(!data.ok){values.forEach((e,i)=>e.textContent=['X —','Y —','Z —'][i]);meta.textContent=data.message||data.error||'坐标暂不可用';renderArmValve({message:meta.textContent});show('稳定 XYZ 暂不可用',true);return}let p=data.xyz,mm=v=>(v*1000).toFixed(1);[p.x,p.y,p.z].forEach((v,i)=>values[i].textContent=`${'XYZ'[i]} ${mm(v)} mm`);meta.textContent=`近 ${p.window_s} 秒高分前 ${(p.top_fraction*100).toFixed(0)}% · ${p.selected_samples}/${p.valid_samples} 帧 · ${p.latest_age_s.toFixed(2)} 秒前`;renderArmValve(data.arm_xyz);show(data.arm_xyz?.ok?'相机系与机械臂系 XYZ 已更新':'相机 XYZ 已更新；机械臂系转换暂不可用',!data.arm_xyz?.ok)}catch(e){values.forEach((el,i)=>el.textContent=['X —','Y —','Z —'][i]);meta.textContent='查询失败：'+String(e);renderArmValve({message:meta.textContent});show('稳定 XYZ 查询失败',true)}finally{button.disabled=false}}
async function refreshTcp(){let values=document.querySelectorAll('#tcp-result span'),meta=document.getElementById('tcp-meta');try{let response=await fetch('/api/arm/status',{cache:'no-store'});let data=await response.json(),t=data.telemetry,p=t?.p;if(!t?.fresh||!Array.isArray(p)||p.length!==3||!p.every(Number.isFinite)){values.forEach((e,i)=>e.textContent=['X —','Y —','Z —'][i]);meta.textContent='TCP 反馈不可用或已过期 · 与相机系不可直接相减';return}p.forEach((v,i)=>values[i].textContent=`${'XYZ'[i]} ${(v*1000).toFixed(1)} mm`);meta.textContent='实时 TCP 反馈 · 与相机系不可直接相减'}catch(e){values.forEach((el,i)=>el.textContent=['X —','Y —','Z —'][i]);meta.textContent='TCP 反馈暂不可用'}}
function show(t,bad){let e=document.getElementById('status');e.textContent=t;e.className='status '+(bad?'bad':'ok')}
async function refresh(){try{let r=await fetch('/api/status');let d=await r.json();let c=d.camera?'运行中':'已停止';let v=d.valve_detector?'运行中':'已停止';show('相机：'+c+'；阀门识别：'+v,false);if(d.result)document.getElementById('result').textContent=d.result}catch(e){show('Web 服务连接失败',true)}}
setInterval(refresh,2000);refresh();
setInterval(refreshTcp,1000);refreshTcp();
document.querySelectorAll('[data-camera-preview]').forEach(img=>{let timer;const schedule=()=>{clearTimeout(timer);timer=setTimeout(()=>{if(document.hidden){schedule();return;}img.src='/frame/'+img.dataset.cameraPreview+'.jpg?t='+Date.now();},500);};img.onload=schedule;img.onerror=schedule;schedule();});
</script></main></body></html>'''

HAND_EYE_CORRECTION_HTML = r'''
<section class="card" id="handeye-correction">
  <div class="arm-header"><h2>阀门坐标补偿</h2><span>机械臂基座 · base_link · 单位 mm</span></div>
  <p class="hint">显示坐标 = 原眼在手上标定换算结果 + 下方基座系补偿。此补偿来自一组对应点，只修正平移；保存后重新“取值”查看结果，不会发送机械臂运动指令。</p>
  <div class="calibration-fields">
    <label>补偿 X（mm）<input id="handeye-x" type="number" step="0.1" min="-300" max="300" required></label>
    <label>补偿 Y（mm）<input id="handeye-y" type="number" step="0.1" min="-300" max="300" required></label>
    <label>补偿 Z（mm）<input id="handeye-z" type="number" step="0.1" min="-300" max="300" required></label>
  </div>
  <div class="toolbar"><button id="handeye-save" type="button">保存补偿</button><span id="handeye-status" class="hint" role="status">正在读取当前补偿…</span></div>
</section>
<script>
(()=>{
const inputs=['x','y','z'].map(axis=>document.getElementById('handeye-'+axis));
const status=document.getElementById('handeye-status'),save=document.getElementById('handeye-save');
async function load(){try{const response=await fetch('/api/valve/calibration',{cache:'no-store'});const data=await response.json();if(!response.ok||!data.ok)throw Error(data.message||'读取失败');data.offset_mm.forEach((value,i)=>inputs[i].value=value.toFixed(1));status.textContent='已读取当前补偿 · 原始标定 2026-09-18';}catch(error){status.textContent='补偿读取失败：'+error.message;save.disabled=true;}}
save.addEventListener('click',async()=>{if(inputs.some(input=>!input.reportValidity()))return;const values=inputs.map(input=>Number(input.value));if(values.some(value=>!Number.isFinite(value)))return;save.disabled=true;status.textContent='正在保存…';try{const response=await fetch('/api/valve/calibration',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({offset_mm:values})});const data=await response.json();if(!response.ok||!data.ok)throw Error(data.message||'保存失败');data.offset_mm.forEach((value,i)=>inputs[i].value=value.toFixed(1));status.textContent='补偿已保存；请点击上方“取值”获取新坐标';document.querySelectorAll('#arm-valve-result span').forEach((element,i)=>element.textContent=['X —','Y —','Z —'][i]);document.getElementById('arm-valve-meta').textContent='补偿已更改，请重新取值';}catch(error){status.textContent='保存失败：'+error.message;}finally{save.disabled=false;}});
load();
})();
</script>'''


class StudioHTTPServer(ThreadingHTTPServer):
    request_queue_size = 32


class ValveWebNode(Node):
    def __init__(self):
        super().__init__('valve_web')
        self.declare_parameter('web_port', 8082)
        self.declare_parameter('color_topic', '/camera/color/image_raw')
        self.declare_parameter('annotated_topic', '/valve_detector/image_annotated')
        self.declare_parameter('json_topic', '/valve_detector/detections_json')
        self.port = int(self.get_parameter('web_port').value)
        self.bridge = CvBridge()
        self.xyz_client = self.create_client(Trigger, '/valve_detector/get_xyz_3s')
        self.arm = WebArm()
        self.arm_coordinates = CameraArmCoordinates(self, self.arm)
        self.chassis = ChassisWeb()
        self.chassis.limit_guard = self.arm.assert_limits_ready
        self.jetson_network = JetsonNetwork()
        self.workflow = ValveWorkflow(self)
        self.dog_ops = DogOpsWeb(self)
        self.chassis_direction = ChassisDirection(self)
        self.arm.limit_recovery_permitted = lambda: (not self.chassis_direction.snapshot()['active'] and not self.workflow.active and self.dog_ops.active_job() is None)
        self._arm_commands = queue.Queue(maxsize=30)
        self.arm_launches = {}
        self._sync_since = None
        self._sync_pending = False
        self._last_sync = 0.
        self._lock = threading.Lock()
        self._frames = {'color': None, 'valve': None}
        self._photo_frames_at = {'color':0., 'valve':0.}
        self.photos = PhotoStore()
        self.panorama = Panorama(self.photos)
        self._result = '等待识别结果...'
        self._ui_error = {}
        self._processes = {}
        self._pid_files = {'camera': '/home/dog/logs/valve_web_camera.pid',
                           'valve_detector': '/home/dog/logs/valve_web_detector.pid'}
        self.create_subscription(Image, str(self.get_parameter('color_topic').value),
                                 lambda msg: self._image(msg, 'color'), 10)
        self.create_subscription(Image, str(self.get_parameter('annotated_topic').value),
                                 lambda msg: self._image(msg, 'valve'), 10)
        from std_msgs.msg import String
        self.create_subscription(String, str(self.get_parameter('json_topic').value),
                                 self._json, 10)
        handler = self._handler()
        self.server = StudioHTTPServer(('0.0.0.0', self.port), handler)
        self.server_thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.server_thread.start()
        self._ws_loop = None
        self._ws_server = None
        threading.Thread(target=self._control_thread,daemon=True).start()
        self.get_logger().info(f'AGX camera/valve web on :{self.port}')

    def _image(self, msg, name):
        try:
            image = self.bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')
            ok, encoded = cv2.imencode('.jpg', image, [int(cv2.IMWRITE_JPEG_QUALITY), 85])
            if ok:
                with self._lock:
                    self._frames[name] = encoded.tobytes()
                    self._photo_frames_at[name] = time.monotonic()
        except CvBridgeError as exc:
            self.get_logger().warning(f'image conversion failed: {exc}')

    def _control_thread(self):
        self._ws_loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._ws_loop)
        async def run():
            self._ws_server = await serve(self._control_socket,'0.0.0.0',8083,max_size=4096,ping_interval=10,ping_timeout=10)
            await self._ws_server.wait_closed()
        self._ws_loop.run_until_complete(run())

    async def _control_socket(self, ws, path=None):
        client,seq = None,None
        try:
            await ws.send(json.dumps({'ok':True,'type':'control_ready'}))
            async for raw in ws:
                data = json.loads(raw)
                cmd = data.get('cmd')
                if cmd not in ('jog_start','joint_start','jog_heartbeat','jog_stop'):
                    raise ValueError('实时通道只接受按键控制')
                token = str(data.get('client',''))
                if not token or len(token)>100 or client is not None and token!=client:
                    raise ValueError('按键会话无效')
                client = token
                seq = max(int(data.get('seq',-1)),seq if seq is not None else -1)
                if cmd in ('jog_start','joint_start') and self.chassis_direction.snapshot()['active']:
                    raise ValueError('底盘方向控制进行中，请先松开方向按钮')
                self.arm.submit(data)
                if cmd != 'jog_heartbeat':
                    await ws.send(json.dumps({'ok':True,'seq':data.get('seq'),'cmd':cmd}))
        except Exception as exc:
            try:
                await ws.send(json.dumps({'ok':False,'message':str(exc)}))
            except Exception:
                pass
        finally:
            if client and seq is not None and seq>=0:
                try:
                    self.arm.submit({'cmd':'jog_stop','client':client,'seq':seq})
                except Exception:
                    pass

    def _json(self, msg):
        with self._lock:
            self._result = msg.data

    def _alive(self, name):
        if managed_systemd():
            return unit_action('is-active', name).returncode == 0
        proc = self._processes.get(name)
        if proc is not None and proc.poll() is None:
            return True
        pid_file = self._pid_files[name]
        try:
            pid = int(open(pid_file, encoding='utf-8').read().strip())
            os.kill(pid, 0)
            cmdline = open(f'/proc/{pid}/cmdline', 'rb').read().decode(errors='replace')
            if name == 'camera':
                return 'orbbec_camera' in cmdline
            return 'valve_detector' in cmdline and 'valve_web' not in cmdline
        except (OSError, ValueError):
            return False

    def _start(self, name):
        if managed_systemd():
            result = unit_action('start', name)
            return result.returncode == 0, ('启动命令已发送' if result.returncode == 0 else result.stderr.strip())
        if self._alive(name):
            return False, ('相机' if name == 'camera' else '阀门识别') + '已经在运行'
        command = CAMERA_CMD if name == 'camera' else DETECTOR_CMD
        command = command.replace('export ROS_DOMAIN_ID=6;', 'export ROS_DOMAIN_ID=' + os.environ.get('ROS_DOMAIN_ID', '0') + ';')
        log_path = f'/home/dog/logs/valve_web_{name}.log'
        os.makedirs('/home/dog/logs', exist_ok=True)
        log = open(log_path, 'ab')
        proc = subprocess.Popen(['bash', '-lc', command], stdout=log,
                                stderr=subprocess.STDOUT, start_new_session=True)
        self._processes[name] = proc
        with open(self._pid_files[name], 'w', encoding='utf-8') as f:
            f.write(str(proc.pid))
        return True, ('相机' if name == 'camera' else '阀门识别') + '启动命令已发送'

    def _stop(self, name):
        if managed_systemd():
            result = unit_action('stop', name)
            return result.returncode == 0, ('已停止' if result.returncode == 0 else result.stderr.strip())
        proc = self._processes.get(name)
        if proc is not None and proc.poll() is None:
            os.killpg(proc.pid, signal.SIGTERM)
            self._processes.pop(name, None)
            try:
                os.remove(self._pid_files[name])
            except OSError:
                pass
            return True, ('相机' if name == 'camera' else '阀门识别') + '已停止'
        try:
            pid = int(open(self._pid_files[name], encoding='utf-8').read().strip())
            os.killpg(pid, signal.SIGTERM)
            try:
                os.remove(self._pid_files[name])
            except OSError:
                pass
            return True, ('相机' if name == 'camera' else '阀门识别') + '已停止'
        except (OSError, ValueError):
            return False, ('相机' if name == 'camera' else '阀门识别') + '未运行'

    def _status(self):
        with self._lock:
            result = self._result
        return {'camera': self._alive('camera'), 'valve_detector': self._alive('valve_detector'),
                'result': result}

    def handle_motor_pair(self):
        status = handle_pose_status(self.arm.snapshot(), HANDLE_HORIZONTAL_TARGET)
        return {'ok': True, 'pose_id': 'handle_horizontal',
                'profile': HANDLE_MOTOR_PROFILE, **status}

    def xyz_3s(self):
        if not self.xyz_client.service_is_ready():
            return {'ok': False, 'message': '阀门识别服务未就绪'}
        try:
            future = self.xyz_client.call_async(Trigger.Request())
            done = threading.Event()
            future.add_done_callback(lambda _future: done.set())
            if not done.wait(2.5):
                return {'ok': False, 'message': '查询超时，请检查检测节点'}
            response = future.result()
            payload = json.loads(response.message)
            if not response.success:
                reasons = {
                    'no_valid_xyz_in_last_3s': '最近 3 秒没有有效 XYZ',
                    'latest_xyz_is_stale': '检测或深度数据已过期',
                    'insufficient_valid_xyz_samples': '最近 3 秒有效样本不足 10 帧',
                    'target_moved_during_3s_window': '阀门仍在移动，请停稳约 3 秒再取坐标',
                }
                return {'ok': False, 'message': reasons.get(payload.get('error'), '坐标不可用'),
                        'reason': payload.get('error')}
            return {'ok': True, 'xyz': payload, 'arm_xyz': self.arm_coordinates.convert(payload)}
        except Exception as exc:
            return {'ok': False, 'message': f'读取 XYZ 失败：{exc}'}

    def capture_photo(self, data):
        source=data.get('source','valve')
        if source not in ('valve','color'): raise ValueError('照片来源无效')
        with self._lock:
            jpeg=self._frames[source]
            frame_at=self._photo_frames_at[source]
            result=self._result
        if not jpeg: raise ValueError('当前没有可用画面，请先启动相机和识别')
        topic=str(self.get_parameter('annotated_topic' if source=='valve' else 'color_topic').value)
        photo=self.photos.capture(jpeg,source,time.monotonic()-frame_at,
                                  {'topic':topic,'latest_detector_result':result[:12000]})
        return {'ok':True,'photo':photo,'message':'照片已保存到网页相册'}

    def _handler(self):
        node = self
        class Handler(BaseHTTPRequestHandler):
            def handle_one_request(self):
                if getattr(node,'_closing',False):
                    self.close_connection=True
                    return
                try:
                    return super().handle_one_request()
                except (BrokenPipeError,ConnectionResetError):
                    self.close_connection=True
                except Exception:
                    if not getattr(node,'_closing',False) and rclpy.ok():
                        raise
                    self.close_connection=True

            protocol_version = 'HTTP/1.1'
            def log_message(self, *_args):
                return

            def _json(self, data):
                raw = json.dumps(data, ensure_ascii=False).encode('utf-8')
                self.send_response(200)
                self.send_header('Content-Type', 'application/json; charset=utf-8')
                self.send_header('Content-Length', str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                path = urlparse(self.path).path
                if path == '/api/panorama':
                    self._json(node.panorama.snapshot()); return
                if path == '/api/chassis/direction':
                    self._json(node.chassis_direction.snapshot()); return
                if path == '/api/photos':
                    self._json({'ok':True,'photos':node.photos.list()}); return
                if path.startswith('/api/photos/file/'):
                    name=path[len('/api/photos/file/'):]
                    try: raw=node.photos.read(name)
                    except FileNotFoundError: self.send_error(404); return
                    except ValueError: self.send_error(400); return
                    self.send_response(200); self.send_header('Content-Type','image/jpeg')
                    self.send_header('Content-Length',str(len(raw)))
                    self.send_header('Cache-Control','private, max-age=3600')
                    self.send_header('X-Content-Type-Options','nosniff')
                    disposition='attachment' if parse_qs(urlparse(self.path).query).get('download')==['1'] else 'inline'
                    self.send_header('Content-Disposition',disposition+'; filename="'+name+'"')
                    self.end_headers()
                    try:self.wfile.write(raw)
                    except (BrokenPipeError,ConnectionResetError):pass
                    return

                if path == '/network':
                    raw=NETWORK_HTML.replace('<!-- STYLE -->',APP_STYLE).replace('<!-- HEADER -->',app_header('network')).replace('<!-- TOKEN -->',node.jetson_network.token).encode('utf-8')
                    self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw);return
                if path == '/api/jetson-network/status':
                    try:self._json(node.jetson_network.status())
                    except Exception as exc:self._json({'ok':False,'message':str(exc)})
                    return
                if path == '/':
                    self.send_response(302); self.send_header('Location','/dog-ops')
                    self.send_header('Cache-Control','no-store'); self.end_headers(); return
                if path == '/studio':
                    raw = INDEX_HTML.replace('</head>', APP_STYLE+'</head>').replace('<!-- APP_HEADER -->', app_header('studio')).replace('<!-- HAND_EYE_CORRECTION -->', HAND_EYE_CORRECTION_HTML).replace('<!-- PHOTO_PANEL -->', PHOTO_HTML).replace('<!-- ARM_PANEL -->', ARM_HTML).replace('<!-- XYZ_PANEL -->', XYZ_HTML).replace('<!-- CHASSIS_PANEL -->', '').replace('<!-- WORKFLOW_PANEL -->', '').encode('utf-8')
                    self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw); return
                if path == '/dog-ops':
                    raw = DOG_OPS_HTML.encode('utf-8')
                    self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                    self.send_header('Cache-Control', 'no-store')
                    self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw); return
                if path.startswith('/api/dog-ops/'):
                    try:
                        self._json({'ok': True, 'data': node.dog_ops.get(path[len('/api/dog-ops/') :])})
                    except Exception as exc:
                        self._json({'ok': False, 'message': str(exc), 'error': str(exc)})
                    return
                if path == '/hm-motor':
                    try:
                        raw = style_motor_page(motor_request('/'))
                        self.send_response(200); self.send_header('Content-Type', 'text/html; charset=utf-8')
                        self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw)
                    except Exception as exc: self._json({'ok': False, 'message': str(exc)})
                    return
                if path in ('/api/hm-motor/status', '/api/hm-motor/link'):
                    try: self._json(json.loads(motor_request('/'+path.rsplit('/',1)[-1])))
                    except Exception as exc: self._json({'ok': False, 'message': str(exc)})
                    return
                if path == '/api/hm-motor/handle-profile':
                    self._json(node.handle_motor_pair()); return
                if path == '/api/status': self._json(node._status()); return
                if path == '/api/valve/workflow': self._json(node.workflow.snapshot()); return
                if path == '/api/valve/xyz_3s': self._json(node.xyz_3s()); return
                if path == '/api/valve/calibration':
                    self._json({'ok': True, **node.arm_coordinates.correction.snapshot()}); return
                if path in ('/frame/color.jpg', '/frame/valve.jpg'):
                    name = 'color' if path == '/frame/color.jpg' else 'valve'
                    with node._lock: raw = node._frames[name]
                    if not raw:
                        self.send_error(503, 'Camera frame unavailable'); return
                    self.send_response(200); self.send_header('Content-Type', 'image/jpeg')
                    self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(raw)))
                    self.end_headers()
                    try: self.wfile.write(raw)
                    except (BrokenPipeError, ConnectionResetError): pass
                    return
                if path.startswith('/api/chassis/'):
                    try:
                        route = path[len('/api/chassis/'):]
                        if route == 'state': self._json(node.chassis.state()); return
                        if route == 'maps': self._json(node.chassis.maps()); return
                        if route.startswith('map/'): self._json(node.chassis.map(int(route.split('/')[1]))); return
                        if route.startswith('image/'):
                            raw = node.chassis.image(int(route.split('/')[1]))
                            self.send_response(200); self.send_header('Content-Type', 'image/png')
                            self.send_header('Cache-Control', 'no-store'); self.send_header('Content-Length', str(len(raw)))
                            self.end_headers(); self.wfile.write(raw); return
                        self.send_error(404)
                    except Exception as exc:
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if path == '/api/arm/status': self._json(node.arm.snapshot()); return
                if path == '/api/ui-error': self._json(node._ui_error); return
                if path == '/api/arm/model':
                    self._json({'source': node.arm.model_source, 'visuals': node.arm.visuals, 'error': node.arm.model_error}); return
                if path.startswith('/api/arm/mesh/'):
                    raw = node.arm.mesh_buffers.get(path.rsplit('/', 1)[-1])
                    if raw is None:
                        self.send_error(404); return
                    self.send_response(200); self.send_header('Content-Type', 'application/octet-stream')
                    self.send_header('Content-Length', str(len(raw))); self.end_headers(); self.wfile.write(raw); return
                actions = {'/api/start/camera': ('start', 'camera'), '/api/stop/camera': ('stop', 'camera'),
                           '/api/start/valve_detector': ('start', 'valve_detector'), '/api/stop/valve_detector': ('stop', 'valve_detector')}
                if path in actions:
                    action, name = actions[path]
                    ok, message = getattr(node, '_' + action)(name)
                    self._json({'ok': ok, 'message': message}); return
                streams = {'/stream/color.mjpg': 'color', '/stream/valve.mjpg': 'valve'}
                if path in streams:
                    self.send_response(200); self.send_header('Content-Type', 'multipart/x-mixed-replace; boundary=frame')
                    self.send_header('Cache-Control', 'no-cache'); self.end_headers()
                    try:
                        while True:
                            with node._lock: frame = node._frames[streams[path]]
                            if frame:
                                self.wfile.write(b'--frame\r\nContent-Type: image/jpeg\r\nContent-Length: ' + str(len(frame)).encode() + b'\r\n\r\n' + frame + b'\r\n')
                                self.wfile.flush()
                            time.sleep(0.08)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                self.send_error(404)
            def do_POST(self):
                if urlparse(self.path).path == '/api/panorama':
                    origin = self.headers.get('Origin')
                    if origin and urlparse(origin).netloc != self.headers.get('Host'):
                        self.send_error(403); return
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096 or not self.headers.get('Content-Type', '').startswith('application/json'):
                            raise ValueError('拼接请求格式无效')
                        data = json.loads(self.rfile.read(length))
                        if not isinstance(data, dict): raise ValueError('拼接请求格式无效')
                        self._json({'ok': True, **node.panorama.start(data.get('names'))})
                    except Exception as exc:
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if urlparse(self.path).path == '/api/chassis/direction':
                    origin = self.headers.get('Origin')
                    if origin and urlparse(origin).netloc != self.headers.get('Host'):
                        self.send_error(403); return
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096: raise ValueError('请求长度无效')
                        data = json.loads(self.rfile.read(length))
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        self._json(node.chassis_direction.command(data))
                    except Exception as exc:
                        self._json({'ok':False,'message':str(exc)})
                    return
                if urlparse(self.path).path in ('/api/photos/capture','/api/photos/delete','/api/photos/restore'):
                    origin=self.headers.get('Origin')
                    if origin and urlparse(origin).netloc!=self.headers.get('Host'):
                        self.send_error(403);return
                    try:
                        length=int(self.headers.get('Content-Length','0'))
                        if not 0<length<=4096 or not self.headers.get('Content-Type','').startswith('application/json'):
                            raise ValueError('拍照请求格式无效')
                        data=json.loads(self.rfile.read(length))
                        if not isinstance(data,dict):raise ValueError('拍照请求格式无效')
                        action=urlparse(self.path).path.rsplit('/',1)[-1]
                        if action=='capture':self._json(node.capture_photo(data))
                        else:
                            getattr(node.photos,action)(data.get('name'))
                            self._json({'ok':True,'message':'照片已删除' if action=='delete' else '照片已恢复'})
                    except Exception as exc:self._json({'ok':False,'message':str(exc)})
                    return

                if urlparse(self.path).path in ('/api/jetson-network/scan','/api/jetson-network/connect'):
                    origin=self.headers.get('Origin')
                    if origin and urlparse(origin).netloc!=self.headers.get('Host'):
                        self.send_error(403);return
                    if self.headers.get('X-Jetson-Network-Token')!=node.jetson_network.token:
                        self._json({'ok':False,'message':'网络设置页面已过期，请刷新'});return
                    try:
                        length=int(self.headers.get('Content-Length','0'))
                        if not 0<length<=4096 or not self.headers.get('Content-Type','').startswith('application/json'):raise ValueError('网络请求格式无效')
                        data=json.loads(self.rfile.read(length))
                        if not isinstance(data,dict):raise ValueError('网络请求格式无效')
                        if urlparse(self.path).path.endswith('/scan'):
                            self._json(node.jetson_network.scan(data.get('interface')))
                        else:self._json(node.jetson_network.connect(data))
                    except Exception as exc:self._json({'ok':False,'message':str(exc)})
                    return

                if urlparse(self.path).path == '/api/hm-motor/command':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096: raise ValueError('请求大小无效')
                        data = json.loads(self.rfile.read(length))
                        if not isinstance(data, dict): raise ValueError('请求必须是对象')
                        if data.get('paired_pose') is not None:
                            data = paired_motor_command(data, node.arm.snapshot(), HANDLE_HORIZONTAL_TARGET)
                        self._json(json.loads(motor_request('/command', data)))
                    except Exception as exc: self._json({'ok': False, 'message': str(exc)})
                    return

                path = urlparse(self.path).path
                if path == '/api/valve/calibration':
                    origin = self.headers.get('Origin')
                    if origin and urlparse(origin).netloc != self.headers.get('Host'):
                        self.send_error(403); return
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 1024: raise ValueError('请求长度无效')
                        data = json.loads(self.rfile.read(length))
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        saved = node.arm_coordinates.correction.save(data.get('offset_mm'))
                        self._json({'ok': True, **saved})
                    except Exception as exc:
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if path.startswith('/api/dog-ops/'):
                    origin = self.headers.get('Origin')
                    if origin and urlparse(origin).netloc != self.headers.get('Host'):
                        self.send_error(403); return
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 16384: raise ValueError('请求长度无效')
                        data = json.loads(self.rfile.read(length))
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        self._json({'ok': True, 'data': node.dog_ops.post(path[len('/api/dog-ops/') :], data)})
                    except Exception as exc:
                        self._json({'ok': False, 'message': str(exc), 'error': str(exc)})
                    return
                if urlparse(self.path).path == '/api/valve/workflow':
                    origin = self.headers.get('Origin')
                    if origin and urlparse(origin).netloc != self.headers.get('Host'):
                        self.send_error(403); return
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096: raise ValueError('请求长度无效')
                        data = json.loads(self.rfile.read(length))
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        self._json(node.workflow.command(data))
                    except Exception as exc: self._json({'ok':False,'message':str(exc)})
                    return
                if urlparse(self.path).path == '/api/ui-error':
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096:
                            raise ValueError('Invalid diagnostic body')
                        data = json.loads(self.rfile.read(length))
                        node._ui_error = {'message':str(data.get('message',''))[:600], 'time':time.time()}
                        self._json({'ok':True})
                    except Exception:
                        self.send_error(400)
                    return
                if urlparse(self.path).path in ('/api/chassis/login', '/api/chassis/command'):
                    origin = self.headers.get('Origin')
                    if origin and urlparse(origin).netloc != self.headers.get('Host'):
                        self.send_error(403); return
                    try:
                        length = int(self.headers.get('Content-Length', '0'))
                        if not 0 < length <= 4096: raise ValueError('请求长度无效')
                        data = json.loads(self.rfile.read(length))
                        if not isinstance(data, dict): raise ValueError('请求格式无效')
                        if self.path == '/api/chassis/login':
                            self._json(node.chassis.login(data.get('username', ''), data.get('password', '')))
                        else:
                            node.dog_ops.manual_chassis_guard(data)
                            node.workflow.navigation_guard(data)
                            if node.chassis_direction.snapshot()['active']:
                                if data.get('cmd') not in ('stop','stop_nav'):
                                    raise ValueError('底盘方向控制进行中，请先松开方向按钮')
                                node.chassis_direction.command({'action':'stop','client':'navigation-stop','seq':0,'all':True})
                            self._json(node.chassis.command(data))
                    except Exception as exc:
                        self._json({'ok': False, 'message': str(exc)})
                    return
                if urlparse(self.path).path != '/api/arm':
                    self.send_error(404); return
                origin = self.headers.get('Origin')
                if origin and urlparse(origin).netloc != self.headers.get('Host'):
                    self.send_error(403); return
                try:
                    length = int(self.headers.get('Content-Length', '0'))
                    if not 0 < length <= 4096:
                        raise ValueError('请求长度无效')
                    data = json.loads(self.rfile.read(length))
                    if getattr(node.arm, 'recovery_active', False) and data.get('cmd') not in ('stop', 'disable'):
                        raise ValueError('机械臂恢复中，请等待完成或先停止')
                    if node.chassis_direction.snapshot()['active'] and data.get('cmd') not in ('stop','disable'):
                        raise ValueError('底盘方向控制进行中，请先松开方向按钮')
                    if data.get('cmd') in ('stop','disable') and node.workflow.active:
                        node.workflow.stop('人工停止机械臂，阀门作业已中止')
                    if data.get('cmd') in ('jog_start','joint_start','jog_heartbeat'):
                        raise ValueError('连续点动请通过实时控制通道，请刷新网页')
                    if data.get('cmd') in ('driver', 'moveit'):
                        node._arm_commands.put_nowait(data)
                    else:
                        node.arm.submit(data)
                    self._json({'ok': True, 'message': '操作已提交，请查看反馈'})
                except Exception as exc:
                    self._json({'ok': False, 'message': str(exc)})
        return Handler

    def process_arm_launches(self):
        while not self._arm_commands.empty():
            cmd = self._arm_commands.get_nowait()['cmd']
            if cmd == 'sync_planning':
                self._sync_pending = False
                if self.arm.hold_active or self.arm.busy or self.arm.arm_action_active or not self.arm.ready_for_reseed():
                    continue
                self._last_sync = time.monotonic()
                self.arm.control_joints = None
                self.arm.control_joints_at = 0.
                result = unit_action('restart', 'moveit')
                if result.returncode == 0:
                    self.arm.reseed_required = False
                self.arm.plan = self.arm.plan_seq = None
                self.arm.receive({'message': '正在按当前位置对齐微调控制器' if result.returncode == 0 else result.stderr.strip()})
                continue
            if managed_systemd():
                result = unit_action('start', cmd)
                self.arm.receive({'message': '服务启动命令已发送' if result.returncode == 0 else result.stderr.strip()})
                continue
            if cmd in self.arm_launches and self.arm_launches[cmd].poll() is None:
                continue
            if cmd == 'driver' and self.arm.enable_client.service_is_ready():
                self.arm.receive({'message': '底层驱动已运行'}); continue
            if cmd == 'moveit' and self.arm.cartesian_service.service_is_ready():
                self.arm.receive({'message': '规划服务已运行'}); continue
            launch = ('agx_arm_ctrl start_single_agx_arm.launch.py can_port:=can0 arm_type:=nero effector_type:=agx_gripper auto_enable:=false control_enabled:=false speed_percent:=100'
                      if cmd == 'driver' else 'agx_arm_moveit demo.launch.py arm_type:=nero effector_type:=agx_gripper follow:=true auto_control_gate:=true use_rviz:=false')
            command = 'source /opt/ros/humble/setup.bash; source /home/dog/agx_arm_ws/install/setup.bash; export ROS_DOMAIN_ID='+os.environ.get('ROS_DOMAIN_ID', '0')+'; export RMW_IMPLEMENTATION=rmw_fastrtps_cpp; exec ros2 launch '+launch
            os.makedirs('/home/dog/logs', exist_ok=True)
            with open('/home/dog/logs/valve_web_arm_'+cmd+'.log', 'ab') as log:
                self.arm_launches[cmd] = subprocess.Popen(['bash', '-lc', command], stdout=log, stderr=subprocess.STDOUT, start_new_session=True)
            self.arm.receive({'message': '启动命令已发送，等待服务就绪'})

    def sync_after_home(self):
        if getattr(self.arm, 'recovery_active', False):
            return
        if not managed_systemd() or self._sync_pending or (not self.arm.reseed_required and time.monotonic()-self._last_sync < 30):
            return
        aligned, _ = self.arm._arm_jog_alignment()
        ready = (self.arm.ready_for_reseed() and (self.arm.reseed_required or not aligned) and self.arm.cartesian_service.service_is_ready()
                 and not self.arm.busy and not self.arm.hold_active and not self.arm.arm_action_active
                 and not self.arm.gripper_action_active)
        if not ready:
            self._sync_since = None
            return
        now = time.monotonic()
        if self._sync_since is None:
            self._sync_since = now
        if now-self._sync_since < 2 or not self.arm.gate_service.service_is_ready():
            return
        from std_srvs.srv import SetBool
        self._sync_pending = True
        future = self.arm.gate_service.call_async(SetBool.Request(data=False))
        def closed(done):
            try:
                if not done.result().success:
                    raise ValueError('关闭控制门失败')
                self._arm_commands.put_nowait({'cmd': 'sync_planning'})
            except Exception as exc:
                self._sync_pending = False
                self._last_sync = time.monotonic()
                self.arm.receive({'message': str(exc)})
        future.add_done_callback(closed)

    def close(self):
        self.chassis_direction.close()
        if self._ws_loop and self._ws_server:
            self._ws_loop.call_soon_threadsafe(self._ws_server.close)
        self.server.shutdown()
        self.server.server_close()


def main(args=None):
    rclpy.init(args=args)
    node = ValveWebNode()
    executor = SingleThreadedExecutor()
    executor.add_node(node)
    executor.add_node(node.arm)
    try:
        while rclpy.ok():
            executor.spin_once(timeout_sec=0.02)
            if not rclpy.ok():
                break
            node.process_arm_launches()
            node.workflow.tick()
            node.arm.process()
            node.sync_after_home()
    except (KeyboardInterrupt, ExternalShutdownException):
        pass
    except Exception:
        if rclpy.ok():
            raise
    finally:
        node._closing=True
        node.workflow.cancel.set()
        node.arm.workflow_owner = None
        if rclpy.ok() and (node.arm.hold_active or node.arm.gripper_busy or node.arm.busy in ('executing', 'verifying')):
            node.arm._stop('Web 服务退出')
        executor.shutdown()
        node.close()
        node.arm.destroy_node()
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
