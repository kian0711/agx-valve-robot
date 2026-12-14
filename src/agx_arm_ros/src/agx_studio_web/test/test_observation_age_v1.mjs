import assert from 'node:assert/strict';
import {readFileSync} from 'node:fs';
import {test} from 'node:test';
import {StateClient, StateStore} from '../static/state_v1.mjs';
import {WatchedTasks} from '../static/watched_tasks_v1.mjs';

const arm = '/robot/v1/arm/state';
const event = '/robot/v1/arm/events';
const task = '/robot/v1/task/state';
const tick = () => new Promise(resolve => setImmediate(resolve));
const packet = (...items) => ({version: '1.0.0', items});
function row(seq, stamp, age, {path = arm, source = path === task ? 'dog_ops' : 'Arm',
                              series = '', instance = 'one', valid = true, id = 'A',
                              phase = 'running', data = {}} = {}) {
  return {path, series, type: 'event', header: {source, instance, valid,
    seq: String(seq), observed_ns: String(stamp), age_ms: age},
  data: path === task ? {task_id: id, phase, reason: ''} : data};
}

function repair(latest, status = latest) {
  return {...packet(latest), task: {header: {...status.header}, ...status.data}};
}

test('delayed Arm state transitions do not rejuvenate shared evidence', () => {
  const source = process.env.WEB_DELAY_TRACE;
  const trace = source ? JSON.parse(readFileSync(source, 'utf8')) :
    ['idle', 'starting', 'stopping', 'stopping'].map((state, i) => packet(
      row(i + 1, i < 3 ? 1000000000 : 1235000000, [5, 10, 15, 0][i],
        {data: {session_state: state, stop_pending: i > 1}})));
  let now = 0;
  const store = new StateStore({now: () => now, ttl: path => path === arm ? 200 : 800});
  const seen = [];
  for (const [time, index] of [[0, 0], [15, 1], [220, null], [221, 2], [249, 3]]) {
    now = time;
    if (index === null) store.expire();
    else store.apply(trace[index]);
    const {header: h, data} = store.read(arm, 'Arm');
    seen.push([time, h.seq, h.age_ms, h.valid, data.session_state, data.stop_pending]);
    if (source) console.log('ARM', ...seen.at(-1));
  }
  assert.deepEqual(seen, [
    [0, '1', 5, true, 'idle', false], [15, '2', 20, true, 'starting', false],
    [220, '2', 225, false, 'starting', false], [221, '3', 226, false, 'stopping', true],
    [249, '4', 0, true, 'stopping', true]
  ]);
  assert.equal(trace[2].items.find(x => x.path === arm).header.age_ms, 15);
});

test('higher server age wins, invalid and regressed evidence cannot refresh the floor', () => {
  let now = 0;
  const t = 2n ** 60n;
  const store = new StateStore({now: () => now, ttl: () => 200});
  const read = () => store.read(arm, 'Arm').header;
  store.apply(packet(row(1, t, 5)));
  now = 10;
  store.apply(packet(row(2, t, 160)));
  now = 50;
  store.apply(packet(row(3, t, 1)));
  assert.equal(read().age_ms, 200);
  assert.equal(read().valid, false);
  store.apply(packet(row(2, t + 30n, 900), row(4, 0, 0)));
  assert.equal(read().valid, false);
  store.apply(packet(row(5, t, 0)));
  assert.equal(read().age_ms, 200);
  store.apply(packet(row(6, t + 1n, 2)));
  assert.equal(read().age_ms, 2);
  assert.equal(read().valid, true);
  store.apply(packet(row(7, t, 0)));
  assert.equal(read().valid, false);
  store.apply(packet(row(8, t + 1n, 4, {valid: false}), row(9, t + 1n, 0)));
  assert.equal(read().valid, false);
  store.apply(packet(row(10, t + 2n, 0)));
  assert.equal(read().valid, true);
});

test('stream, series, new boot and reconnect have distinct semantics', () => {
  let now = 0;
  const store = new StateStore({now: () => now, ttl: () => 100});
  store.apply(packet(row(1, 200, 1)));
  now = 111;
  store.reset();
  assert.equal(store.read(arm, 'Arm'), null);
  store.apply(packet(row(1, 200, 0), row(1, 200, 2, {source: 'Other'}),
    row(1, 200, 3, {series: 'b'}), row(1, 200, 4, {path: event})));
  assert.equal(store.read(arm, 'Arm').header.age_ms, 112);
  assert.equal(store.read(arm, 'Arm').header.valid, false);
  assert.equal(store.read(arm, 'Other').header.age_ms, 2);
  assert.equal(store.read(arm, 'Arm', 'b').header.age_ms, 3);
  assert.equal(store.read(event, 'Arm').header.age_ms, 4);
  store.reset();
  store.apply(packet(row(1, 200, 0, {instance: 'two'})));
  assert.equal(store.read(arm, 'Arm').header.valid, true);
  store.apply(packet(row(5, 201, 0)));
  assert.equal(store.read(arm, 'Arm').header.instance, 'two');
});

test('same-stamp Arm events stay distinct until expired, even with HTTP confirmation', async () => {
  let now = 0, reply;
  const seen = [], confirmed = [], errors = [];
  const client = new StateClient({ttl: () => 100, now: () => now,
    get: () => new Promise(resolve => { reply = resolve; }),
    onError: e => errors.push(e), onReconciled: r => confirmed.push(r),
    onEvent: r => seen.push([r.header.seq, r.header.age_ms])});
  const send = seq => row(seq, 400, 5, {path: event});
  client.store.apply(packet(send(1)));
  now = 25;
  client.store.apply(packet(send(2), send(2), send(4)));
  assert.deepEqual(seen, [['1', 5], ['2', 30]]);
  now = 96;
  reply(packet(send(4)));
  await tick();
  assert.equal(client.store.read(event, 'Arm').header.age_ms, 101);
  assert.equal(client.store.read(event, 'Arm').header.valid, false);
  assert.equal(confirmed.length, 0);
  assert.equal(errors.length, 1);
  client.store.apply(packet(send(5), row(6, 401, 2, {path: event})));
  assert.deepEqual(seen.at(-1), ['6', 2]);
  assert.equal(seen.length, 3);
});

test('task status and WS observations age per ID across gaps, resets and interleaving', async () => {
  let now = 0;
  const lookups = [], clock = {now: () => now, ttl: () => 100};
  const store = new StateStore(clock);
  const tasks = new WatchedTasks(['A', 'B'], {...clock, change() {}, error() {},
    get: url => new Promise(resolve => lookups.push({url, resolve}))});
  const a = row(1, 500, 10, {path: task});
  const b = row(2, 500, 0, {path: task, id: 'B'});
  function deliver(item, gap = false) {
    store.apply(packet(item));
    tasks.accept(item, gap);
  }
  deliver(a);
  now = 95;
  deliver(b);
  assert.equal(store.read(task, 'dog_ops').header.valid, true);
  assert.equal(tasks.read('B').age, 0);
  assert.equal(tasks.read('A'), null);
  const b4 = row(4, 500, 1, {path: task, id: 'B'});
  deliver(b4, true);
  now = 110;
  lookups.at(-2).resolve(repair(b4, a));
  lookups.at(-1).resolve(repair(b4));
  await tick();
  assert.equal(tasks.read('A'), null);
  assert.equal(tasks.read('B').age, 16);
  const a5 = row(5, 500, 0, {path: task, phase: 'succeeded'});
  deliver(a5);
  assert.equal(store.read(task, 'dog_ops').header.valid, false);
  assert.equal(tasks.read('A'), null);
  tasks.reset();
  tasks.accept(a5);
  assert.equal(tasks.read('A'), null);
  tasks.accept(row(6, 501, 3, {path: task}));
  assert.equal(tasks.read('A').age, 3);
  tasks.accept(row(1, 500, 1, {path: task, instance: 'two'}));
  assert.equal(tasks.read('A').age, 1);
  tasks.reset();
});

test('task-only repair uses oldest matching global and per-ID evidence plus HTTP wait', async () => {
  let now = 0, reply;
  const tasks = new WatchedTasks([], {now: () => now, ttl: () => 100, change() {}, error() {},
    get: () => new Promise(resolve => { reply = resolve; })});
  tasks.followLatest = true;
  tasks.accept(row(1, 500, 5, {path: task}));
  now = 20;
  const last = row(3, 500, 60, {path: task});
  tasks.accept(last, true);
  await tick();
  now = 61;
  reply(repair(last, row(3, 500, 0, {path: task})));
  await tick();
  assert.equal(tasks.read('A'), null);
  tasks.accept(row(4, 500, 0, {path: task}));
  assert.equal(tasks.read('A'), null);
  tasks.accept(row(5, 501, 0, {path: task}));
  assert.equal(tasks.read('A').age, 0);
});

test('unknown timing cannot advance the watermark beyond the next real observation', () => {
  const store = new StateStore({now: () => 0, ttl: () => 100});
  const read = () => store.read(arm, 'Arm').header;
  store.apply(packet(row(1, 100, 50), row(2, 99999, 4294967295, {valid: false})));
  assert.equal(read().valid, false);
  store.apply(packet(row(3, 100, 1)));
  assert.equal(read().age_ms, 50);
  store.apply(packet(row(4, 101, 1)));
  assert.equal(read().valid, true);
  assert.equal(read().age_ms, 1);
});

test('a reconnect keeps age but fences old HTTP replies, sockets and previous producers', async () => {
  let now = 0, reply;
  const client = new StateClient({now: () => now, ttl: () => 100,
    open: () => ({close() {}}), get: () => new Promise(resolve => { reply = resolve; })});
  const send = (socket, type, item) =>
    socket.onmessage({data: JSON.stringify({...packet(item), type})});
  const read = () => client.store.read(event, 'Arm')?.header;
  client.connect(['arm']);
  const old = client.socket;
  send(old, 'snapshot', row(1, 100, 10, {path: event}));
  send(old, 'update', row(3, 100, 1, {path: event}));
  client.disconnect();
  assert.equal(read(), undefined);
  now = 110;
  client.connect(['arm']);
  send(client.socket, 'snapshot', row(3, 100, 0, {path: event}));
  reply(packet(row(4, 101, 1, {path: event})));
  send(old, 'update', row(5, 102, 0, {path: event}));
  await tick();
  assert.equal(read().age_ms, 120);
  assert.equal(read().valid, false);
  send(client.socket, 'update', row(4, 101, 1, {path: event}));
  assert.equal(read().valid, true);
  send(client.socket, 'update', row(1, 100, 3, {path: event, instance: 'two'}));
  send(client.socket, 'update', row(5, 102, 0, {path: event}));
  assert.equal(read().instance, 'two');
  assert.equal(read().age_ms, 3);
  client.disconnect();
});
