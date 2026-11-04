(function () {
  'use strict';
  function valid(data) {
    return data && data.connected === true && typeof data.battery_percent === 'number' &&
      Number.isFinite(data.battery_percent) && data.battery_percent >= 0 && data.battery_percent <= 100;
  }
  function transition(previous, data) {
    if (!valid(data)) return {state: previous, show: false, known: false};
    const percent = data.battery_percent;
    if (percent >= 25) return {state: 'armed', show: false, known: true};
    if (percent < 20 && previous !== 'notified') return {state: 'notified', show: true, known: true};
    return {state: previous, show: false, known: true};
  }
  if (typeof module !== 'undefined' && module.exports) { module.exports = {valid, transition}; return; }
  if (window.__agxBatteryAlert) return;
  window.__agxBatteryAlert = true;
  const key = 'agx-low-battery-v1';
  let state = 'armed', busy = false, box = null, message = null;
  try { state = sessionStorage.getItem(key) === 'notified' ? 'notified' : 'armed'; } catch (_) {}
  function remember(value) { state = value; try { sessionStorage.setItem(key, value); } catch (_) {} }
  function render(percent) {
    if (!box) {
      box = document.createElement('section');
      box.setAttribute('role', 'alertdialog'); box.setAttribute('aria-modal', 'false');
      box.setAttribute('aria-label', '低电量充电提醒');
      box.style.cssText = 'position:fixed;right:16px;bottom:16px;z-index:2147483000;width:min(340px,calc(100vw - 32px));box-sizing:border-box;padding:18px;background:#fff8ed;border:2px solid #b54b00;border-radius:14px;box-shadow:0 8px 30px #0003;color:#562300;font:16px/1.6 sans-serif';
      const title = document.createElement('strong'); title.textContent = '电量低，请及时充电';
      message = document.createElement('p'); message.style.margin = '8px 0';
      const close = document.createElement('button'); close.type = 'button'; close.textContent = '知道了';
      close.style.cssText = 'padding:8px 18px;min-height:44px;cursor:pointer;border:1px solid #b54b00;border-radius:8px;background:white;color:#562300';
      close.onclick = () => { box.hidden = true; };
      box.append(title, message, close); document.body.append(box);
    }
    message.textContent = '当前电量 '+Number(percent.toFixed(1))+'%，低于 20%。请在安全停止作业后及时充电。';
    box.hidden = false;
  }
  async function poll() {
    if (busy || document.hidden) return;
    busy = true;
    const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 8000);
    try {
      const response = await fetch('/api/dog-ops/state', {credentials:'same-origin', cache:'no-store', signal:controller.signal});
      if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw Error('unavailable');
      const payload = await response.json();
      const data = payload.ok === true ? payload.data : null;
      const next = transition(state, data);
      if (!next.known) throw Error('unavailable');
      remember(next.state);
      if (next.show) render(data.battery_percent);
      else if (box && !box.hidden) {
        if (data.battery_percent >= 20) box.hidden = true;
        else message.textContent = '当前电量 '+Number(data.battery_percent.toFixed(1))+'%，低于 20%。请在安全停止作业后及时充电。';
      }
    } catch (_) {
      if (box && !box.hidden) message.textContent = '刚才检测到低电量；当前电量暂时无法更新，请确认设备连接并检查电量。';
    } finally { clearTimeout(timer); busy = false; }
  }
  function start() { poll(); setInterval(poll, 10000); document.addEventListener('visibilitychange', poll); }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', start, {once:true}); else start();
})();
