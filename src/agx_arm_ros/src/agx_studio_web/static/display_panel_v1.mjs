// Explicit mount only. The host owns login and must call revoke on logout.
import {StateClient} from './state_v1.mjs';
import {WatchedTasks} from './watched_tasks_v1.mjs';

const modules = ['arm', 'gripper', 'task'];
const taskPath = '/robot/v1/task/state';
const ttl = path => ({
  '/robot/v1/arm/state': 200,
  '/robot/v1/arm/feedback': 800,
  '/robot/v1/gripper/state': 800,
  [taskPath]: 5000
})[path] ?? 0;
const unknown = '未知';
const phases = {ready: '待启动', accepted: '已接收', running: '进行中', canceling: '取消中',
  succeeded: '成功', failed: '失败', stopped: '已停止', unknown};
const denied = code => [401, 403, 4401, 4403, 1002, 1003, 1008].includes(code);
class Terminal extends Error {}

class PanelClient extends StateClient {
  reconcile(row) {
    // No arm event feed in this view. Never mix a query snapshot into WS feedback.
    if (row.path === taskPath) this.tasks.accept(row, true);
  }
}

function summary(store, tasks, mode) {
  if (!mode) return {text: unknown};
  if (tasks.followLatest) {
    const id = tasks.latestId;
    const task = tasks.read(id);
    if (!task) return {text: tasks.gap ? '最新任务 未知（事件缺口）' : '最新任务 未知'};
    const detail = task.reason === 'deleted' ? '未知（已删除）'
      : task.reason === 'stop_unconfirmed' ? '未知（停止未确认）' : phases[task.phase];
    return {text: '最新任务 ' + id + ' ' + detail, remaining: ttl(taskPath) - task.age};
  }
  let remaining = Infinity;
  function data(path) {
    const row = store.read(path, 'Arm');
    if (!row?.header.valid) return;
    remaining = Math.min(remaining, ttl(path) - row.header.age_ms);
    return row.data;
  }
  const lines = [];
  if (mode === 'full') {
    const arm = data('/robot/v1/arm/state');
    const xyz = data('/robot/v1/arm/feedback')?.tcp?.position_m;
    const grip = data('/robot/v1/gripper/state');
    lines.push(
      '机械臂模式 ' + (arm?.mode_fresh === true && typeof arm.mode === 'string' ? arm.mode : unknown),
      'TCP (mm) ' + (Array.isArray(xyz) && xyz.length === 3 && xyz.every(Number.isFinite)
        ? xyz.map(n => (n * 1000).toFixed(1)).join(', ') : unknown),
      '夹爪开度 (mm) ' + (Number.isFinite(grip?.width_mm) ? grip.width_mm.toFixed(1) : unknown)
    );
  }
  for (const id of tasks.ids) {
    const task = tasks.read(id);
    if (task) remaining = Math.min(remaining, ttl(taskPath) - task.age);
    lines.push('任务 ' + id + ' ' + (task ? phases[task.phase] : unknown));
  }
  return {text: lines.join(' · '), remaining};
}

export function mountDisplay(root, {authenticate, taskIds = [], page = window} = {}) {
  if (typeof authenticate !== 'function') throw new TypeError('Login check required');
  const origin = new URL(page.location.href).origin;
  if (!/^https?:\/\//.test(origin)) throw new TypeError('HTTP(S) origin required');
  const doc = page.document, now = () => page.performance.now();
  let mode, run, retry, deadline, frame, expiry, previous;
  let failures = 0, away = false, stopped = false;

  // A single connection owns the auth check, HTTP lookups, socket and timers.
  function paint() {
    frame = undefined;
    page.clearTimeout(expiry);
    const {text, remaining} = summary(client.store, tasks, mode);
    if (previous !== text) root.textContent = previous = text;
    if (run && Number.isFinite(remaining)) expiry = page.setTimeout(schedule, Math.ceil(remaining));
  }
  function schedule() {
    if (run && frame === undefined) frame = page.requestAnimationFrame(paint);
  }
  function release() {
    const old = run;
    run = mode = undefined;
    old?.abort();
    page.clearTimeout(deadline);
    page.clearTimeout(retry);
    retry = undefined;
    if (frame !== undefined) page.cancelAnimationFrame(frame);
    tasks.reset();
    client.disconnect();
    paint();
  }
  function revoke() {
    stopped = true;
    release();
  }
  function fail(error) {
    if (!run) return;
    if (error instanceof Terminal || denied(error?.status) || denied(error?.code)
        || error?.message === 'Incompatible state packet' || error?.message === 'Unexpected state packet') return revoke();
    release();
    if (++failures <= 5) {
      retry = page.setTimeout(() => {
        retry = undefined;
        enter();
      }, 250 * 2 ** (failures - 1));
    }
  }

  async function get(path, cancel) {
    const owner = run;
    const url = new URL(path, origin);
    if (url.origin !== origin) throw new Terminal();
    const request = new AbortController();
    const abort = () => {
      page.clearTimeout(timeout);
      request.abort();
    };
    owner.signal.addEventListener('abort', abort);
    cancel?.addEventListener('abort', abort);
    const timeout = page.setTimeout(abort, 3000);
    try {
      const response = await page.fetch(url.href, {method: 'GET', mode: 'same-origin',
        cache: 'no-store', credentials: 'same-origin', redirect: 'manual', signal: request.signal});
      if (owner !== run) throw new Error('Obsolete connection');
      if (denied(response.status) || response.redirected || response.type === 'opaqueredirect'
          || (response.url && response.url !== url.href)) throw new Terminal();
      if (!response.ok) throw new Error('Display query failed');
      const body = await response.json();
      if (body?.version !== '1.0.0') throw new Terminal();
      if (request.signal.aborted) throw new Error('Expired display query');
      return body;
    } catch (err) {
      if (owner === run && (err instanceof Terminal || denied(err?.status))) revoke();
      throw err;
    } finally {
      page.clearTimeout(timeout);
      owner.signal.removeEventListener('abort', abort);
      cancel?.removeEventListener('abort', abort);
    }
  }

  const tasks = new WatchedTasks(taskIds, {now, ttl, get, change: schedule, error: schedule});
  const client = new PanelClient({
    now, ttl, get, open: path => new page.WebSocket(origin.replace(/^http/, 'ws') + path),
    onError: fail, onEvent: row => tasks.accept(row),
    onChange() {
      if (!run) return;
      tasks.accept(client.store.read(taskPath, 'dog_ops'));
      schedule();
    }
  });
  client.tasks = tasks;

  async function enter() {
    if (stopped || away || doc.hidden || run || retry !== undefined) return;
    const owner = run = new AbortController();
    deadline = page.setTimeout(() => fail(new Error('Snapshot timeout')), 5000);
    try {
      const authorized = await authenticate({signal: owner.signal});
      if (owner !== run) return;
      if (authorized !== true) return revoke();
      const config = await get('/api/v1/config');
      if (owner !== run) return;
      const granted = config.modules;
      if (config.state_ws !== '/ws/v1/state' || !Array.isArray(granted)) return revoke();
      if (granted.length === 1 && granted[0] === 'task') mode = 'task';
      else if (modules.every(m => granted.includes(m))) mode = 'full';
      else return revoke();
      tasks.followLatest = mode === 'task' && tasks.ids.size === 0;
      client.connect(mode === 'task' ? ['task'] : modules);
      const socket = client.socket;
      // Preserve the server's close code and count only a validated snapshot
      // (including an empty one) as a successful handshake.
      socket.onclose = event => { if (owner === run) fail(event); };
      const receive = socket.onmessage;
      socket.onmessage = event => {
        if (owner !== run) return;
        receive(event);
        if (owner !== run) return;
        page.clearTimeout(deadline);
        failures = 0;
        socket.onmessage = receive;
      };
    } catch (err) {
      if (owner === run) fail(err);
    }
  }
  function visibility() {
    if (doc.hidden) release();
    else enter();
  }
  function leave() { away = true; release(); }
  function show() { away = false; enter(); }
  function unmount() {
    doc.removeEventListener('visibilitychange', visibility);
    page.removeEventListener('pagehide', leave);
    page.removeEventListener('pageshow', show);
    revoke();
  }
  doc.addEventListener('visibilitychange', visibility);
  page.addEventListener('pagehide', leave);
  page.addEventListener('pageshow', show);
  paint();
  enter();
  return {unmount, revoke};
}
