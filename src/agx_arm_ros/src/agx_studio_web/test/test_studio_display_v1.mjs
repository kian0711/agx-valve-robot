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
