import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {StateClient, StateStore} from '../static/state_v1.mjs';

const fixture = JSON.parse(execFileSync('python3', ['-B',
  fileURLToPath(new URL('./test_state_v1.py', import.meta.url)), '--fixture']));
const grip = '/robot/v1/gripper/state';
const send = (socket, packet) => socket.onmessage({data: JSON.stringify(packet)});
const tick = () => new Promise(resolve => setImmediate(resolve));

function harness(get = async () => fixture.repair) {
  const sent = [], errors = [], reconciled = [], sockets = [];
  const client = new StateClient({
    now: () => 0, ttl: () => 800, get,
    open(path) {
      assert.equal(path, '/ws/v1/state');
      const socket = {send: msg => sent.push(JSON.parse(msg)), close() {}};
      sockets.push(socket);
      return socket;
    },
    onError: e => errors.push(e), onReconciled: (_, task) => reconciled.push(task)
  });
  const connect = () => {
    client.connect(['gripper', 'task']);
    const socket = sockets.at(-1);
    socket.onopen();
    return socket;
  };
  return {client, sent, errors, reconciled, connect};
}

test('Python wire to browser, task event gap, full row replacement and uint64', async () => {
  const queries = [];
  const h = harness(async url => { queries.push(url); return fixture.repair; });
  const socket = h.connect();
  const initial = structuredClone(fixture.initial);
  initial.items[0].data.obsolete = true;
  send(socket, initial);
  send(socket, fixture.update);
  send(socket, fixture.update);
  await tick();
  const row = h.client.store.read(grip, 'Arm');
  assert.equal(row.header.seq, '18014398509481985');
  assert.equal(row.data.event.seq, '18446744073709551615');
  assert.equal(row.data.obsolete, undefined);
  assert.deepEqual(queries, ['/api/v1/state?modules=task&task_id=t1']);
  assert.equal(h.reconciled[0].phase, 'running');
  assert.equal(h.client.store.read('/robot/v1/task/state', 'Task').header.valid, true);
  assert.deepEqual(h.sent, [{type: 'subscribe', modules: ['gripper', 'task']}]);
  assert.deepEqual(h.errors, []);
});

test('disconnect invalidates display and fences stale sockets and late repair', async () => {
  let resolve;
  const h = harness(() => new Promise(done => { resolve = done; }));
  const old = h.connect();
  send(old, fixture.initial);
  send(old, fixture.update);
  const next = h.connect();
  assert.equal(h.client.store.read(grip, 'Arm'), null);
  send(next, fixture.initial);
  send(old, fixture.update);
  old.onclose();
  resolve(fixture.repair);
  await tick();
  assert.equal(h.client.store.read(grip, 'Arm').data.width_mm, 12.5);
  assert.equal(h.reconciled.length, 0);
  next.onclose();
  assert.equal(h.client.store.read(grip, 'Arm'), null);
  assert.equal(h.errors.length, 1);
});

test('out of order, expiry without traffic, restart and invalid data', () => {
  let time = 0, changes = 0;
  const store = new StateStore({now: () => time, ttl: () => 100, onChange: () => changes++});
  const put = (seq, instance = 'a', valid = true) => {
    const row = structuredClone(fixture.initial.items[0]);
    Object.assign(row.header, {seq, instance, valid});
    store.apply({version: '1.0.0', items: [row]});
  };
  put('4');
  time = 95;
  put('3');
  put('4');
  assert.equal(store.read(grip, 'Arm').header.age_ms, 99);
  time++;
  store.expire();
  store.expire();
  assert.equal(changes, 2);
  assert.equal(store.read(grip, 'Arm').header.valid, false);
  put('1', 'b');
  put('5');
  assert.equal(store.read(grip, 'Arm').header.instance, 'b');
  put('2', 'b', false);
  assert.equal(store.read(grip, 'Arm').header.valid, false);
  assert.throws(() => put(3));
  assert.throws(() => put('18446744073709551616'));
});

test('unknown version, no initial snapshot, failed repair: no command fallback', async () => {
  const h = harness(async () => { throw new Error('unavailable'); });
  send(h.connect(), {...fixture.initial, version: '2.0.0'});
  send(h.connect(), fixture.update);
  const socket = h.connect();
  send(socket, fixture.initial);
  send(socket, fixture.update);
  await tick();
  assert.equal(h.errors.length, 3);
  assert.equal(h.client.store.read('/robot/v1/task/state', 'Task').header.valid, false);
  assert.equal(h.reconciled.length, 0);
  assert.ok(h.sent.every(m => m.type === 'subscribe'));
});

test('20 Hz synthetic source, 60 Hz display, 3 x 60 seconds; no network or hardware', () => {
  for (let run = 0; run < 3; run++) {
    let time = 0, next = 0, seq = 0;
    const store = new StateStore({now: () => time, ttl: () => 800});
    const ages = [];
    // Fixed 10 ms at dispatch plus deterministic 10..35 ms delivery jitter.
    // Simulation knows one-way time; production clocks cannot be subtracted.
    for (let frame = 0; frame < 3660; frame++) {
      const paint = frame * 1000 / 60;
      while (true) {
        const latency = 20 + (seq * 17 + run * 7) % 26;
        if (next + latency > paint) break;
        time = next + latency;
        const row = structuredClone(fixture.initial.items[0]);
        Object.assign(row.header, {seq: String(++seq), age_ms: 10,
          observed_ns: String(1000000000 + next * 1000000)});
        store.apply({version: '1.0.0', items: [row]});
        next += 50;
      }
      time = paint;
      if (frame >= 60) {
        const row = store.read(grip, 'Arm');
        assert.ok(row.header.valid);
        ages.push(paint - (Number(row.header.observed_ns) - 1000000000) / 1000000);
      }
    }
    ages.sort((a, b) => a - b);
    const pct = p => +ages[Math.ceil(ages.length * p / 100) - 1].toFixed(2);
    console.log({run, n: ages.length, p50: pct(50), p95: pct(95), p99: pct(99)});
    assert.ok(pct(95) <= 150);
  }
});

test('multiple ordered events do not collapse, snapshots never replay events', () => {
  const seen = [];
  const store = new StateStore({now: () => 0, ttl: () => 800,
    onEvent: row => seen.push(row.header.seq)});
  store.apply(fixture.initial);
  const event = seq => {
    const row = structuredClone(fixture.update.items[1]);
    row.header.seq = seq;
    return row;
  };
  store.apply({version: '1.0.0', items: [event('2'), event('3'), event('3')]});
  assert.deepEqual(seen, ['2', '3']);
});
