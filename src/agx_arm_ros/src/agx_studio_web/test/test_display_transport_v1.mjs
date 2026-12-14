// Real ASGI wire packets through the existing JS state client. No network access.
import assert from 'node:assert/strict';
import {execFileSync} from 'node:child_process';
import {test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {StateClient} from '../static/state_v1.mjs';

const wire = JSON.parse(execFileSync('python3', ['-B',
  fileURLToPath(new URL('./test_display_transport_v1.py', import.meta.url)), '--fixture']));
const tick = () => new Promise(resolve => setImmediate(resolve));
const task = '/robot/v1/task/state';
const chassis = '/robot/v1/chassis/state';

test('ordered backpressure recovery, no repeated commands, stale HTTP and WS rejected', async () => {
  const sent = [], errors = [], queries = [], results = [], emitted = [];
  const ws = {send: raw => sent.push(JSON.parse(raw)), close() {}};
  const client = new StateClient({
    now: () => 0, ttl: () => 800,
    open(path) { assert.equal(path, '/ws/v1/state'); return ws; },
    get(url) { return new Promise(resolve => queries.push({url, resolve})); },
    onEvent: row => emitted.push(row.header.seq),
    onError: err => errors.push(err),
    onReconciled: (row, status) => results.push([row.data.step, status.phase])
  });
  client.connect(['task', 'chassis']);
  ws.onopen();
  const deliver = packet => ws.onmessage({data: JSON.stringify(packet)});
  deliver(wire.initial);
  deliver(wire.update);
  assert.equal(queries.length, 1);
  assert.equal(client.store.read(chassis, 'Chassis').data.nav_state, '25');
  assert.equal(emitted.length, 15);
  deliver(wire.gap);
  assert.equal(client.store.read(task, 'Task').header.valid, false);
  assert.deepEqual(queries.map(q => q.url), [wire.query, wire.query]);
  queries[1].resolve(wire.repair);
  await tick();
  assert.deepEqual(results, [['27', 'running']]);
  assert.equal(client.store.read(task, 'Task').header.valid, true);
  queries[0].resolve({version: '0.0.0'});
  deliver(wire.update);
  await tick();
  assert.equal(client.store.read(task, 'Task').data.step, '27');
  assert.equal(client.store.read(chassis, 'Chassis').data.nav_state, '27');
  assert.equal(queries.length, 2);
  assert.deepEqual(sent, [{type: 'subscribe', modules: ['task', 'chassis']}]);
  assert.equal(results.length, 1);
  assert.equal(emitted.length, 15);
  assert.deepEqual(errors, []);
  client.disconnect();
  deliver(wire.gap);
  assert.equal(client.store.read(task, 'Task'), null);
});
