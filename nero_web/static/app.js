"use strict";
const $ = id => document.getElementById(id);
let session = null, state = null, op = 0, held = null, pending = false, pollBusy = false, pulseBusy = false;
let toastTimer, lastLog = -1;
const axes = ["X", "Y", "Z", "Rx", "Ry", "Rz"];
const poseNames = ["X", "Y", "Z", "Roll", "Pitch", "Yaw"];

function toast(text) {
  $("toast").textContent = text; $("toast").hidden = false;
  clearTimeout(toastTimer); toastTimer = setTimeout(() => { $("toast").hidden = true; }, 4500);
}
async function api(path, data, timeout = 2500, keepalive = false) {
  const controller = new AbortController(), timer = setTimeout(() => controller.abort(), timeout);
  const headers = {"X-Control-Token": session.token, "X-Client-ID": session.client};
  if (data !== undefined) headers["Content-Type"] = "application/json";
  try {
    const response = await fetch(path, {method: data === undefined ? "GET" : "POST", headers,
      body: data === undefined ? undefined : JSON.stringify(data), signal: controller.signal, keepalive});
    const result = await response.json();
    if (!response.ok) throw new Error(result.error || "请求失败");
    return result;
  } finally { clearTimeout(timer); }
}
async function confirmAction(title, text) {
  const dialog = $("confirm"); $("confirm-title").textContent = title; $("confirm-text").textContent = text;
  dialog.returnValue = "cancel"; dialog.showModal();
  return new Promise(resolve => dialog.addEventListener("close", () => resolve(dialog.returnValue === "yes"), {once:true}));
}
function stopMotion(force = false) {
  const old = held;
  held = null;
  document.querySelectorAll(".held").forEach(button => button.classList.remove("held"));
  if (!session || !state?.owner || (!old && !force && !state.active && !pending)) return;
  // Preserve the operation id: a delayed pointerdown cannot overtake this stop.
  const stoppedOp = old ? old.op : ++op;
  api("/api/command", {action:"stop", op:stoppedOp}, 2000, true).catch(error => toast("停止请求未确认：" + error.message));
}
function beginJog(axis, direction, button) {
  if (held || pending || !state?.arm_ready) return;
  const operation = ++op;
  held = {op:operation, button}; button.classList.add("held");
  api("/api/command", {action:"jog", op:operation, axis, direction,
    speed:Number($("speed").value), angular:Number($("angular").value)}).catch(error => {
      if (held?.op === operation) stopMotion();
      toast(error.message);
    });
}
for (let i=0; i<6; i++) {
  const cell = document.createElement("div"); cell.className = "pose-cell";
  const label = document.createElement("label"); label.textContent = poseNames[i];
  const value = document.createElement("strong"); value.id = "pose-"+i; value.textContent = "—";
  const unit = document.createElement("small"); unit.textContent = i<3 ? "mm" : "°";
  cell.append(label,value,unit); $("pose-grid").append(cell);
  const row = document.createElement("div"); row.className = "axis-row";
  const name = document.createElement("span"); name.className = "axis-name"; name.textContent = axes[i]; row.append(name);
  for (const direction of [-1,1]) {
    const button = document.createElement("button"); button.className = "jog-btn";
    button.textContent = direction<0 ? "−" : "+"; button.disabled = true;
    button.setAttribute("aria-label", `长按 ${axes[i]} ${direction<0 ? "负" : "正"}方向`);
    button.addEventListener("pointerdown", event => {
      if (event.button !== 0) return;
      event.preventDefault(); beginJog(i,direction,button);
      if (held?.button === button) button.setPointerCapture(event.pointerId);
    });
    button.addEventListener("pointermove", event => {
      if (held?.button !== button) return;
      const r = button.getBoundingClientRect();
      if (event.clientX < r.left || event.clientX > r.right || event.clientY < r.top || event.clientY > r.bottom) stopMotion();
    });
    for (const event of ["pointerup","pointercancel","lostpointercapture","pointerleave"]) {
      button.addEventListener(event, () => { if (held?.button === button) stopMotion(); });
    }
    button.addEventListener("keydown", event => {
      if ([" ","Enter"].includes(event.key)) { event.preventDefault(); if (!event.repeat) beginJog(i,direction,button); }
    });
    button.addEventListener("keyup", event => { if ([" ","Enter"].includes(event.key) && held?.button === button) stopMotion(); });
    row.append(button);
  }
  $(i<3 ? "linear" : "angular-axes").append(row);
}
for (let i=1;i<=7;i++) {
  const joint = document.createElement("div"); joint.className = "joint";
  const label = document.createElement("span"); label.textContent = `J${i}`;
  const value = document.createElement("b"); value.id = `joint-${i}`; value.textContent = "—";
  joint.append(label,value); $("joints").append(joint);
}
function dot(id, on) { $(id).className = "dot" + (on ? " on" : ""); }
function render(s) {
  state = s;
  if (window.dispatchEvent) window.dispatchEvent(new CustomEvent("nero-state", {detail:s}));
  if (held && (!s.connected || !s.fresh || !s.owner)) stopMotion();
  if (held && !s.active && !s.arm_ready) {
    // Rejection, stop or upper travel limit. Never restart on a still-held key.
    held.button.classList.remove("held"); held = null;
  }
  $("mode").textContent = s.mode === "real" ? "真实设备" : s.mode === "demo" ? "离线演示" : "未连接";
  $("mode").className = "badge" + (s.mode === "real" ? " real" : "");
  $("notice").className = "notice" + (s.mode === "demo" ? " demo" : "");
  $("notice").textContent = s.mode === "demo" ? "离线演示 · 所有数值与动作均为模拟，不连接机械臂。" : s.mode === "real" ? "真实设备控制 · 按住方向按钮会请求实际运动。先确认工作区域，保持实体急停可用。" : "选择离线演示查看操作，或连接 Jetson 读取真机状态。连接不会自动运动。";
  $("connect").disabled = $("demo").disabled = pending || s.occupied;
  $("disconnect").disabled = !s.owner || pending;
  $("stop").disabled = !s.owner || !s.connected;
  for (const id of ["host","user","workspace"]) $(id).disabled = s.occupied;
  $("link-state").textContent = s.connected ? "已连接" : s.occupied ? "连接中 / 需重连" : "未连接";
  $("owner-note").textContent = s.owner ? "此页面持有控制权" : s.occupied ? "另一页面正在控制" : "仅限本机访问";
  dot("link-dot",s.connected); dot("feedback-dot",s.fresh); dot("moveit-dot",s.moveit);
  $("feedback").textContent = s.fresh ? "在线" : "无有效反馈";
  $("moveit").textContent = s.moveit ? "就绪" : "未就绪";
  $("fault").textContent = s.error ?? "—"; $("age").textContent = s.age_ms === null ? "—" : s.age_ms + " ms";
  const values = [...(s.position_mm || [null,null,null]), ...(s.rpy_deg || [null,null,null])];
  values.forEach((v,i) => { $("pose-"+i).textContent = v === null ? "—" : Number(v).toFixed(2); });
  for (let i=1;i<=7;i++) { const v=s.joints["joint"+i]; $("joint-"+i).textContent = v === undefined ? "—" : (v*180/Math.PI).toFixed(2)+"°"; }
  $("activity").textContent = s.active ? (s.active.kind === "jog" ? "末端运动中 · 松开停止" : "夹爪动作中") : s.fresh ? "实时反馈有效" : "等待实时反馈";
  $("arm-reason").textContent = s.active ? "操作进行中；松开按键或按 Esc 停止" : s.arm_ready ? "运动接口就绪 · 单次长按有范围上限" : s.arm_reason || "请等待反馈、控制器或停止过程就绪";
  $("arm-reason").className = "jog-warning" + (s.arm_ready ? " ready" : "");
  document.querySelectorAll(".jog-btn").forEach(button => { button.disabled = held?.button === button ? false : !s.arm_ready || !!held || pending; });
  const g = s.gripper;
  $("width").textContent = g.width_mm === undefined ? "—" : g.width_mm.toFixed(2);
  $("force").textContent = g.force_n === undefined ? "— N" : g.force_n.toFixed(2)+" N";
  $("max-range").textContent = g.max_mm ? `最大 ${g.max_mm} mm` : "行程未确认";
  $("gripper-status").textContent = !g.fresh ? "无有效夹爪反馈" : g.fault ? "夹爪故障" : `${g.enabled ? "已使能" : "未使能"} · ${g.homed ? "已回零" : "未回零"}`;
  document.querySelector(".gripper-art").style.setProperty("--opening", `${Math.max(0,Math.min(35,(g.width_mm||0)/100*35))}%`);
  $("close-gripper").disabled = pending || !s.gripper_ready || !(g.width_mm>0.25);
  $("open-gripper").disabled = pending || !s.gripper_ready || !(g.width_mm<(g.max_mm||30)-0.25);
  $("max-gripper").disabled = pending || !s.gripper_ready || !g.max_mm || g.width_mm>=g.max_mm-0.8;
  $("query-range").disabled = pending || !s.gripper_ready;
  const latest = s.logs.at(-1)?.id;
  if (latest !== lastLog) {
    lastLog=latest; $("logs").replaceChildren();
    for (const entry of [...s.logs].reverse()) {
      const line=document.createElement("div"); line.className="log-line "+entry.level;
      const time=document.createElement("time"); time.textContent=entry.time;
      const text=document.createElement("span"); text.textContent=entry.message;
      line.append(time,text); $("logs").append(line);
    }
  }
}
async function connect(mode) {
  if (mode === "real" && !await confirmAction("连接真实设备", "连接将读取 Jetson 状态。后续按住方向按钮或点击夹爪按钮会驱动真机。请关闭其他控制端，确认现场可操作。")) return;
  pending=true;
  try { await api("/api/connect", {mode, confirmed:mode==="real", host:$("host").value, user:$("user").value, workspace:$("workspace").value}); }
  catch(error) { toast(error.message); }
  finally { pending=false; await poll(); }
}
async function action(data) {
  if (pending) return;
  pending=true;
  try { await api("/api/command", {...data, op:++op}); }
  catch(error) { if (data.action !== "query_range") stopMotion(true); toast(error.message); }
  finally { pending=false; await poll(); }
}
$("connect-form").addEventListener("submit", event=>{event.preventDefault();connect("real");});
$("demo").addEventListener("click",()=>connect("demo"));
$("disconnect").addEventListener("click",async()=>{stopMotion();try{await api("/api/disconnect",{});}catch(e){toast(e.message);}await poll();});
$("stop").addEventListener("click",()=>stopMotion(true));
$("open-gripper").addEventListener("click",()=>action({action:"gripper_step",direction:1}));
$("close-gripper").addEventListener("click",()=>action({action:"gripper_step",direction:-1}));
$("query-range").addEventListener("click",()=>action({action:"query_range"}));
$("max-gripper").addEventListener("click",async()=>{
  const maximum=state?.gripper?.max_mm;
  if (maximum && await confirmAction("张开到设备最大", `夹爪将逐步张开到 ${maximum} mm。\n请确认夹爪空载、两侧空间足够，并可随时急停。`)) await action({action:"gripper_max",confirmed:true});
});
for (const name of ["blur","pagehide"]) window.addEventListener(name,()=>stopMotion());
document.addEventListener("visibilitychange",()=>{if(document.hidden)stopMotion();});
window.addEventListener("pointerup",()=>{if(held)stopMotion();});
window.addEventListener("keydown",event=>{if(event.key==="Escape")stopMotion(true);});
async function poll() {
  if (!session || pollBusy) return;
  pollBusy=true;
  try { render(await api("/api/state")); }
  catch(error) {
    stopMotion(); if (state) { state.fresh=false; state.arm_ready=false; state.gripper_ready=false; render(state); }
    $("feedback").textContent="本地服务连接中断";
  } finally { pollBusy=false; }
}
setInterval(async()=>{
  if (!session || !state?.owner || !state.connected || !state.fresh || document.hidden || !document.hasFocus() || pulseBusy) return;
  pulseBusy=true;
  try { await api("/api/command",{action:"pulse",hold:held?.op ?? null},800); }
  catch(error) { stopMotion(); }
  finally { pulseBusy=false; }
},150);
setInterval(poll,250);
setInterval(()=>{$("clock").textContent=new Date().toLocaleString("zh-CN",{hour12:false});},1000);
(async()=>{try{session=await (await fetch("/api/session")).json();await poll();}catch(e){toast("本地服务未连接，请重新打开启动地址。");}})();
window.neroConsole = {api, session:()=>session, state:()=>state, toast};

// Hash navigation keeps the original exclusive control session alive.
// Separate windows get their own session and cannot take over an existing owner.
function navigatePage() {
  const names={arm:"机械臂控制",moveit:"MoveIt 可视化",camera:"相机画面",gripper:"夹爪控制",valve:"视觉转阀流程"};
  const requested=window.location.hash.slice(1);
  const page=Object.hasOwn(names,requested)?requested:"arm";
  if(document.body.dataset.page!==page) stopMotion();
  document.body.dataset.page=page;
  document.title="NERO · 机械臂控制台";
  $("page-title").textContent=names[page];
  $("open-page").href=`/#${page}`;
  if(document.getElementById("valve-camera-slot")) {
    const card=document.querySelector(".camera-card");
    if(card) (page==="valve"?$("valve-camera-slot"):document.querySelector(".visual-layout")).append(card);
  }
  document.querySelectorAll("[data-page-link]").forEach(link=>{
    if(link.dataset.pageLink===page)link.setAttribute("aria-current","page");
    else link.removeAttribute("aria-current");
  });
}
window.addEventListener("hashchange",navigatePage);
if(window.location) navigatePage();

// UI-only workflow: no ROS calls, motion requests or calibration publication.
if(document.getElementById("valve-preview")) {
  const valveNav=document.createElement("a");
  valveNav.href="#valve";valveNav.textContent="视觉转阀";
  valveNav.setAttribute("data-page-link","valve");
  const nav=document.querySelector(".page-nav");
  if(nav?.insertBefore)nav.insertBefore(valveNav,$("open-page"));
  function valveDraft() {
    const fields=[["angle",1,180],["approach",10,150],["speed",1,5]];
    const values=fields.map(([key,min,max])=>{
      const raw=$("valve-"+key).value, value=Number(raw);
      if(!raw.trim()||!Number.isFinite(value)||value<min||value>max)throw new Error("请检查角度、接近距离和速度的输入范围。");
      return value;
    });
    const direction=$("valve-direction").value==="ccw"?"逆时针":"顺时针";
    return {direction,angle:values[0],approach:values[1],speed:values[2]};
  }
  function draftChanged(){
    $("valve-sequence").textContent="参数已变更，请重新生成流程示意（不执行真机）。";
    try{const d=valveDraft();$("valve-summary").textContent=`${d.direction} ${d.angle}° · 接近 ${d.approach} mm · ${d.speed}°/s`;}
    catch(e){$("valve-summary").textContent=e.message;}
  }
  for(const id of ["direction","angle","approach","speed","model","frame","x","y","z","roll","pitch","yaw"])
    $("valve-"+id).addEventListener("input",draftChanged);
  $("valve-preview").addEventListener("click",()=>{
    try{
      const d=valveDraft();
      $("valve-sequence").textContent=`流程示意（非 MoveIt 轨迹，未执行）：识别阀门 → 用模型外参换算目标 → 规划至距目标 ${d.approach} mm 的预接近点 → 对准转轴并接近 → 夹持确认 → ${d.direction}旋转 ${d.angle}°（${d.speed}°/s）→ 松开并沿接近路径撤离 → 检查结果。\n当前所有步骤均待验证，未调用运动接口。`;
    }catch(e){$("valve-sequence").textContent=e.message;}
  });
  if(window.location)navigatePage();
}
