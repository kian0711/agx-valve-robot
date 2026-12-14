import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {mountDisplay} from '../static/display_panel_v1.mjs';

const script = fileURLToPath(new URL('./display_panel_fixture.py', import.meta.url));
const packets = JSON.parse(execFileSync('python3', ['-B', script], {encoding: 'utf8'}));
const origin = 'https://studio.example';
const flush = () => new Promise(resolve => setImmediate(resolve));
const response = (body, status = 200) => ({status, ok: status === 200, json: async () => body});

function fixture({ids = ['A', 'B'], login = () => true, config = response(packets.config)} = {}) {
  const page = new EventTarget(), document = new EventTarget(), timers = new Map();
  const queries = [], sockets = [], sent = [], paints = [], trace = [];
  let now = 0, next = 0;
  function tick(target) {
    assert.ok(target >= now);
    while (timers.size) {
      const [key, timer] = [...timers].sort((a, b) => a[1].at - b[1].at)[0];
      if (timer.at > target) break;
      now = timer.at;
      timers.delete(key);
      timer.fn();
    }
    now = target;
  }
  Object.assign(page, {
    document, location: {href: origin + '/studio'}, performance: {now: () => now},
    setTimeout(fn, delay) { timers.set(++next, {fn, at: now + delay}); return next; },
    clearTimeout(key) { timers.delete(key); },
    requestAnimationFrame(fn) { return page.setTimeout(fn, (Math.floor(now * .06 + 1e-8) + 1) / .06 - now); },
    cancelAnimationFrame(key) { timers.delete(key); },
    fetch(url, options) {
      const {signal, ...policy} = options;
      assert.deepEqual(policy, {method: 'GET', credentials: 'same-origin', mode: 'same-origin',
        cache: 'no-store', redirect: 'manual'});
      if (url === origin + '/api/v1/config') {
        trace.push('config');
        return config;
      }
      assert.ok(url.startsWith(origin + '/api/v1/state?modules=task&task_id='));
      // Deliberately allow a late response even after abort.
      return new Promise(resolve => queries.push({signal, id: new URL(url).searchParams.get('task_id'),
        answer: (...args) => resolve(response(...args))}));
    },
    WebSocket: class {
      constructor(url) {
        assert.equal(url, 'wss://studio.example/ws/v1/state');
        sockets.push(this);
        trace.push('open');
      }
      send(data) { sent.push(JSON.parse(data)); }
      close() { this.closed = true; }
      packet(body) { this.onmessage({data: JSON.stringify(body)}); }
    }
  });
  const root = {set textContent(text) { paints.push({text, at: now}); }};
  const panel = mountDisplay(root, {page, taskIds: ids,
    authenticate(args) { trace.push('auth'); return login(args); }});
  return {page, panel, queries, sockets, sent, paints, trace, tick, timers,
    text: () => paints.at(-1).text,
    hide(hidden) {
      document.hidden = hidden;
      document.dispatchEvent(new Event('visibilitychange'));
    },
    async start(snapshot = packets.snapshot) {
      await flush();
      const ws = sockets.at(-1);
      ws.onopen();
      ws.packet(snapshot);
      return ws;
    }};
}

test('interleaved tasks, missing A, only B exposes the gap and repairs arrive backwards', async () => {
  const f = fixture(), ws = await f.start();
  assert.deepEqual(f.trace, ['auth', 'config', 'open']);
  f.tick(20);
  assert.match(f.text(), /机械臂模式 1 .*300.0, 0.0, 200.0 .*40.0 .*任务 A 未知 · 任务 B 待启动/);
  ws.packet(packets.a);
  ws.packet(packets.b);
  f.tick(40);
  assert.match(f.text(), /任务 A 进行中 · 任务 B 进行中/);
  assert.equal(packets.lost.items[0].data.task_id, 'A');
  ws.packet(packets.gap);
  f.tick(60);
  assert.match(f.text(), /任务 A 未知 · 任务 B 未知/);
  assert.deepEqual(f.queries.map(q => q.id), ['A', 'A', 'B']);
  assert.ok(f.queries[0].signal.aborted);
  f.queries[2].answer(packets.finalB);
  await flush();
  f.tick(80);
  assert.match(f.text(), /任务 A 未知 · 任务 B 失败/);
  assert.equal(packets.finalA.items[0].data.task_id, 'B');
  f.queries[1].answer(packets.finalA);
  await flush();
  f.queries[0].answer(packets.first);
  ws.packet(packets.lost);
  ws.packet(packets.a);
  await flush();
  f.tick(100);
  assert.match(f.text(), /任务 A 成功 · 任务 B 失败/);
  f.tick(5060);
  assert.match(f.text(), /任务 A 未知 · 任务 B 未知/);
  f.panel.unmount();
});

test('wrong task, different boot, pre-gap reply and invalid evidence stay unknown', async () => {
  for (const kind of ['wrong', 'boot', 'old', 'invalid', 'aged', 'missing']) {
    const f = fixture({ids: ['A']}), ws = await f.start();
    f.queries[0].answer(packets.first);
    await flush();
    f.tick(20);
    assert.match(f.text(), /任务 A 待启动/);
    ws.packet(packets.gap);
    const body = structuredClone(packets.finalA);
    if (kind === 'boot') body.task.header.instance = 'another';
    if (kind === 'invalid') body.task.header.valid = false;
    if (kind === 'aged') body.task.header.age_ms = 4900;
    f.tick(300);
    f.queries[1].answer(kind === 'wrong' ? packets.finalB : kind === 'old' ? packets.first : body,
      kind === 'missing' ? 503 : 200);
    await flush();
    f.tick(350);
    assert.match(f.text(), /任务 A 未知$/, kind);
    f.panel.unmount();
  }
});

test('silent source expiry, trusted source and validity checks, no idle redraw loop', async () => {
  const f = fixture({ids: []}), packet = structuredClone(packets.snapshot);
  packet.items.find(x => x.path.endsWith('arm/state')).header.age_ms = 150;
  packet.items.find(x => x.path.endsWith('arm/feedback')).header.observed_ns = '0';
  packet.items.find(x => x.path.endsWith('gripper/state')).header.source = 'Other';
  await f.start(packet);
  f.tick(20);
  assert.match(f.text(), /模式 1 .*TCP \(mm\) 未知 .*开度 \(mm\) 未知/);
  f.tick(80);
  assert.match(f.text(), /模式 未知/);
  f.tick(10000);
  assert.equal(f.timers.size, 0);
  assert.equal(f.paints.length, 3);
  f.panel.unmount();
});

test('disconnect clears synchronously, no stale callbacks or command replay on re-entry', async () => {
  const f = fixture(), first = await f.start();
  f.tick(25);
  first.onclose({code: 1006});
  assert.doesNotMatch(f.text(), /40.0|待启动/);
  assert.ok(f.queries[0].signal.aborted);
  f.tick(274);
  assert.equal(f.sockets.length, 1);
  f.tick(275);
  const second = await f.start();
  f.queries[0].answer(packets.finalA);
  first.packet(packets.gap);
  await flush();
  f.tick(300);
  assert.match(f.text(), /任务 A 未知 · 任务 B 待启动/);
  f.hide(true);
  assert.ok(second.closed && f.queries[1].signal.aborted);
  assert.equal(f.timers.size, 0);
  f.hide(false);
  const third = await f.start();
  f.page.dispatchEvent(new Event('pagehide'));
  assert.ok(third.closed);
  f.hide(false);
  await flush();
  assert.equal(f.sockets.length, 3);
  f.page.dispatchEvent(new Event('pageshow'));
  await f.start();
  assert.deepEqual(f.trace, Array(4).fill(['auth', 'config', 'open']).flat());
  assert.deepEqual(f.sent, Array(4).fill({type: 'subscribe', modules: ['arm', 'gripper', 'task']}));
  f.panel.unmount();
  f.hide(false);
  await flush();
  assert.equal(f.timers.size, 0);
  assert.equal(f.sockets.length, 4);
});

test('login, origin, version, permission and revocation failures latch closed', async () => {
  assert.throws(() => mountDisplay({}, {page: {}}), /Login/);
  for (const options of [{login: () => false}, {login: () => Promise.reject({status: 403})},
    ...[401, 403].map(status => ({config: response(null, status)})),
    ...[{version: '2'}, {state_ws: '//other.invalid/ws/v1/state'}, {modules: ['arm']}]
      .map(change => ({config: response({...packets.config, ...change})}))]) {
    const f = fixture(options);
    await flush();
    f.hide(true);
    f.hide(false);
    f.tick(60000);
    await flush();
    assert.equal(f.sockets.length, 0);
    assert.equal(f.trace.filter(x => x === 'auth').length, 1);
    f.panel.unmount();
  }
  for (const cause of [4401, 4403, 1008, 401, 403, 'revoke', 'version', 'httpVersion']) {
    const f = fixture(), ws = await f.start();
    if (cause === 'version') ws.packet({...packets.a, version: '2'});
    else if (cause === 'httpVersion') f.queries[0].answer({...packets.first, version: '2'});
    else if (cause === 'revoke') f.panel.revoke();
    else if (cause < 500) f.queries[0].answer(null, cause);
    else ws.onclose({code: cause});
    await flush();
    assert.ok(ws.closed);
    f.hide(true);
    f.hide(false);
    f.tick(60000);
    await flush();
    assert.equal(f.sockets.length, 1);
    assert.equal(f.timers.size, 0);
    f.panel.unmount();
  }
});

test('stalled handshake and query are bounded, late replies cannot revive data', async () => {
  const f = fixture({login: () => new Promise(() => {})});
  let time = 0;
  for (const backoff of [250, 500, 1000, 2000, 4000, 0]) {
    f.tick(time += 5000 + backoff);
  }
  assert.equal(f.trace.length, 6);
  assert.equal(f.timers.size, 0);
  f.panel.unmount();
  const g = fixture();
  await g.start();
  g.tick(3100);
  assert.ok(g.queries[0].signal.aborted);
  g.queries[0].answer(packets.first);
  await flush();
  g.tick(3200);
  assert.match(g.text(), /任务 A 未知/);
  g.panel.unmount();
});

test('20 Hz same-origin simulation, DOM write count and source-to-frame age', async () => {
  const f = fixture({ids: []}), ws = await f.start();
  f.tick(40);
  const before = f.paints.length, ages = [];
  for (const [i, packet] of packets.frames.entries()) {
    const source = (i + 1) * 50;
    f.tick(source + 12 + (i * 7 % 25));
    ws.packet(packet);
    ws.packet(packet);
    f.tick(source + 51);
    assert.ok(f.text().endsWith((20 + i / 10).toFixed(1)));
    ages.push(f.paints.at(-1).at - source);
  }
  const writes = f.paints.length - before;
  const p95 = ages.sort((a, b) => a - b)[Math.ceil(.95 * ages.length) - 1];
  console.log('SIM 20Hz, 60Hz RAF, jitter 12..36ms, frames=%d DOM=%d P95=%sms max=%sms',
    ages.length, writes, p95.toFixed(2), ages.at(-1).toFixed(2));
  assert.equal(writes, 100);
  assert.ok(p95 > 0 && p95 <= 150);
  f.panel.unmount();
});

test('a new Task instance retires every previous ID, lookup and socket observation', async () => {
  const f = fixture(), ws = await f.start();
  ws.packet(packets.a);
  ws.packet(packets.gap);
  const reboot = structuredClone(packets.b);
  Object.assign(reboot.items[0].header, {instance: 'new-boot', seq: '1'});
  ws.packet(reboot);
  assert.ok(f.queries[1].signal.aborted && f.queries[2].signal.aborted);
  f.queries[1].answer(packets.finalA);
  f.queries[2].answer(packets.finalB);
  ws.packet(packets.lost);
  await flush();
  f.tick(30);
  assert.match(f.text(), /任务 A 未知 · 任务 B 进行中/);
  f.panel.unmount();
});

test('a hidden login cannot race a new login or open a socket', async () => {
  const pending = [];
  const f = fixture({login: ({signal}) => new Promise(resolve => pending.push({signal, resolve}))});
  f.hide(true);
  assert.ok(pending[0].signal.aborted);
  f.hide(false);
  pending[0].resolve(true);
  await flush();
  assert.deepEqual(f.trace, ['auth', 'auth']);
  pending[1].resolve(true);
  await f.start();
  assert.equal(f.sockets.length, 1);
  f.panel.unmount();
});
