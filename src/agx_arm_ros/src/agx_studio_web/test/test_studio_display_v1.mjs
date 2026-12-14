import {execFileSync} from 'node:child_process';
import assert from 'node:assert/strict';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';

// Link the exact UTF-8 module graph read through the real Studio GET handler.
const fixture = fileURLToPath(new URL('./test_studio_display_v1.py', import.meta.url));
const graph = JSON.parse(execFileSync('python3', ['-B', fixture, '--modules'], {encoding: 'utf8'}));
function link(path) {
  const source = graph.sources[path].replace(/from '(\.\/[\w.]+)'/g,
    (_, ref) => "from '" + link(new URL(ref, 'https://studio.example' + path).pathname) + "'");
  return 'data:text/javascript;base64,' + Buffer.from(source).toString('base64');
}
const {mountStudioDisplay} = await import(link(graph.entry));
const origin = 'https://studio.example';
const config = {version: '1.0.0', modules: ['arm', 'gripper', 'task'], state_ws: '/ws/v1/state'};
const flush = () => new Promise(resolve => setImmediate(resolve));

function fixturePage(change = {}) {
  const root = {}, page = new EventTarget(), document = new EventTarget();
  const requests = [], sockets = [], sent = [], timers = new Set();
  document.getElementById = id => id === 'studio-display-v1' &&
    {querySelector: name => name === '#studio-display-values' && root};
  Object.assign(page, {document, location: {href: origin + '/studio'}, performance,
    requestAnimationFrame: setImmediate, cancelAnimationFrame: clearImmediate,
    setTimeout(fn) { timers.add(fn); return fn; },
    clearTimeout(fn) { timers.delete(fn); },
    async fetch(url, options) {
      requests.push({url, options});
      return {url, status: 200, ok: true, headers: new Headers({'Content-Type': 'application/json; charset=utf-8'}),
        json: async () => config, ...change};
    },
    WebSocket: class {
      constructor(url) {
        this.url = url;
        sockets.push(this);
      }
      send(text) { sent.push(JSON.parse(text)); }
      close() { this.closed = true; }
    }
  });
  return {page, root, requests, sockets, sent, timers};
}

test('one explicit mount, one config per entry, clears on disconnect and releases', async () => {
  const f = fixturePage();
  const handle = mountStudioDisplay(f);
  assert.equal(mountStudioDisplay(f), handle);
  await flush();
  assert.equal(f.requests.length, 1);
  const {url, options} = f.requests[0];
  assert.equal(url, origin + '/api/v1/config');
  const {signal, ...policy} = options;
  assert.deepEqual(policy, {method: 'GET', mode: 'same-origin', cache: 'no-store',
    redirect: 'manual', credentials: 'same-origin'});
  assert.equal(f.sockets.length, 1);
  const ws = f.sockets[0];
  assert.equal(ws.url, 'wss://studio.example/ws/v1/state');
  ws.onopen();
  assert.deepEqual(f.sent, [{type: 'subscribe', modules: config.modules}]);
  ws.onmessage({data: JSON.stringify({version: '1.0.0', type: 'snapshot', items: [{
    path: '/robot/v1/gripper/state', series: '', data: {width_mm: 34},
    header: {source: 'Arm', instance: 'boot', observed_ns: '1', seq: '1', age_ms: 1, valid: true}
  }]})});
  await flush();
  assert.match(f.root.textContent, /34\.0/);
  ws.onclose({code: 1006});
  assert.doesNotMatch(f.root.textContent, /34\.0/);
  assert.equal(f.timers.size, 1);
  f.page.dispatchEvent(new Event('pagehide'));
  assert.equal(f.timers.size, 0);
  assert.ok(signal.aborted);
  f.page.dispatchEvent(new Event('pageshow'));
  await flush();
  assert.equal(f.requests.length, 2);
  f.sockets[1].onclose({code: 4401});
  assert.ok(f.sockets[1].closed);
  assert.equal(f.timers.size, 0);
  handle.unmount();
  const fresh = mountStudioDisplay(f);
  assert.notEqual(fresh, handle);
  handle.unmount();
  await flush();
  fresh.revoke();
  assert.ok(f.sockets[2].closed);
  fresh.unmount();
  f.page.dispatchEvent(new Event('pageshow'));
  await flush();
  assert.equal(f.requests.length, 3);
  assert.equal(f.timers.size, 0);
});

test('reject missing section, login markup, redirect, invalid status or config without polling', async () => {
  const absent = fixturePage();
  absent.page.document.getElementById = () => null;
  assert.equal(mountStudioDisplay(absent), null);
  assert.equal(absent.requests.length, 0);
  for (const change of [{status: 401, ok: false}, {status: 403, ok: false},
    {status: 302, ok: false}, {type: 'opaqueredirect'}, {redirected: true},
    {url: origin + '/login'}, {headers: new Headers({'Content-Type': 'text/html'})},
    {headers: new Headers()}, {json: async () => JSON.parse('<html>')},
    {json: async () => ({...config, version: '2'})}]) {
    const f = fixturePage(change), handle = mountStudioDisplay(f);
    await flush();
    f.page.dispatchEvent(new Event('pageshow'));
    await flush();
    assert.ok(f.root.textContent.includes('未知'));
    assert.equal(f.sockets.length, 0);
    assert.equal(f.requests.length, 1);
    assert.equal(f.timers.size, 0);
    handle.unmount();
  }
});

const taskFixture = fileURLToPath(new URL('./task_only_display_fixture.py', import.meta.url));
const wire = JSON.parse(execFileSync('python3', ['-B', taskFixture], {encoding: 'utf8'}));

async function taskPage() {
  const f = fixturePage({json: async () => wire.config});
  let now = 0;
  f.page.performance = {now: () => now};
  const handle = mountStudioDisplay(f);
  assert.equal(f.root.textContent, '未知');
  await flush();
  assert.equal(f.sockets.length, 1);
  const ws = f.sockets[0];
  ws.onopen();
  assert.deepEqual(f.sent, [{type: 'subscribe', modules: ['task']}]);
  const lookups = [];
  f.page.fetch = (url, options) => new Promise(resolve => {
    lookups.push({url, options, reply: body => resolve({url, ok: true, status: 200,
      headers: new Headers({'Content-Type': 'application/json'}), json: async () => body})});
  });
  return {...f, ws, handle, lookups, text: () => f.root.textContent,
    async receive(data) {
      ws.onmessage({data: JSON.stringify(data)});
      await flush();
      assert.doesNotMatch(f.root.textContent, /机械臂|夹爪|TCP/);
    },
    async expire() {
      now += 5000;
      assert.equal(f.timers.size, 1);
      const [callback] = f.timers;
      f.timers.delete(callback);
      callback();
      await flush();
    }
  };
}

test('real task-only config, idle snapshot, latest ID, unconfirmed cancellation and deletion', async () => {
  const f = await taskPage();
  try {
    await f.receive(wire.empty);
    assert.equal(f.text(), '最新任务 未知');
    await f.receive(wire.ready);
    const id = wire.ready.items[0].data.task_id;
    assert.equal(f.text(), '最新任务 ' + id + ' 待启动');
    await f.receive(wire.cancelled);
    assert.equal(f.text(), '最新任务 ' + id + ' 未知（停止未确认）');
    await f.receive(wire.deleted);
    assert.equal(f.text(), '最新任务 ' + id + ' 未知（已删除）');
    await f.receive(wire.ready);
    assert.match(f.text(), /未知（已删除）$/);
    assert.equal(f.lookups.length, 0);
    await f.expire();
    assert.equal(f.text(), '最新任务 未知');
  } finally {
    f.handle.unmount();
  }
});

test('task-only gap stays unknown until matching repair, clears on expiry and disconnect', async () => {
  const f = await taskPage();
  try {
    await f.receive(wire.empty);
    await f.receive(wire.ready);
    await f.receive(wire.gap);
    assert.equal(f.text(), '最新任务 未知（事件缺口）');
    const id = wire.gap.items[0].data.task_id;
    assert.equal(f.lookups.length, 1);
    assert.equal(f.lookups[0].url, origin + '/api/v1/state?modules=task&task_id=' + id);
    f.lookups[0].reply(wire.repair);
    await flush();
    await flush();
    assert.equal(f.text(), '最新任务 ' + id + ' 待启动');
    await f.expire();
    assert.equal(f.text(), '最新任务 未知');
    await f.receive(wire.newer);
    assert.equal(f.text(), '最新任务 ' + wire.newer.items[0].data.task_id + ' 待启动');
    f.ws.onclose({code: 4401});
    assert.equal(f.text(), '未知');
    assert.equal(f.timers.size, 0);
  } finally {
    f.handle.unmount();
  }
});

test('superseded HTTP result cannot certify an older ID, batched gap queries once', async () => {
  const f = await taskPage();
  try {
    await f.receive(wire.empty);
    await f.receive(wire.ready);
    await f.receive(wire.gap);
    f.lookups[0].reply(wire.superseded);
    await flush();
    await flush();
    assert.equal(f.text(), '最新任务 未知（事件缺口）');
    await f.receive(wire.newer);
    assert.equal(f.text(), '最新任务 ' + wire.newer.items[0].data.task_id + ' 待启动');
  } finally {
    f.handle.unmount();
  }
  const batch = await taskPage();
  try {
    await batch.receive(wire.empty);
    await batch.receive(wire.ready);
    await batch.receive({...wire.gap, items: [...wire.gap.items, ...wire.newer.items]});
    assert.equal(batch.lookups.length, 1);
    assert.ok(batch.lookups[0].url.endsWith(wire.latest.task.task_id));
    assert.equal(batch.text(), '最新任务 未知（事件缺口）');
    batch.ws.onclose({code: 1006});
    assert.ok(batch.lookups[0].options.signal.aborted);
    batch.lookups[0].reply(wire.latest);
    await flush();
    await flush();
    assert.equal(batch.text(), '未知');
  } finally {
    batch.handle.unmount();
  }
});

test('task-only reconnect snapshot, invalid age and foreign module rejection', async () => {
  for (const evidence of [{valid: false}, {observed_ns: '0'}, {age_ms: 5000}]) {
    const f = await taskPage();
    try {
      const snapshot = structuredClone(wire.reconnect);
      Object.assign(snapshot.items[0].header, evidence);
      await f.receive(snapshot);
      assert.equal(f.text(), '最新任务 未知');
    } finally {
      f.handle.unmount();
    }
  }
  const f = await taskPage();
  try {
    await f.receive(wire.reconnect);
    assert.equal(f.text(), '最新任务 ' + wire.latest.task.task_id + ' 待启动');
    const row = {...wire.ready.items[0], path: '/robot/v1/arm/state'};
    await f.receive({...wire.ready, items: [row]});
    assert.ok(f.ws.closed);
    assert.equal(f.text(), '未知');
    assert.equal(f.timers.size, 0);
  } finally {
    f.handle.unmount();
  }
});

test('other partial grants never open a socket or imply task-only permission', async () => {
  for (const modules of [[], ['task', 'task'], ['arm', 'task'], ['task', 'gripper'],
    ['arm', 'gripper'], ['task', 'vision'], ['chassis'], null]) {
    const f = fixturePage({json: async () => ({...config, modules})});
    const handle = mountStudioDisplay(f);
    await flush();
    assert.equal(f.sockets.length, 0);
    assert.equal(f.timers.size, 0);
    assert.equal(f.root.textContent, '未知');
    handle.unmount();
  }
});
