import {mountDisplay} from './display_panel_v1.mjs';

const mounts = new WeakMap();

// The successful config GET is both proof of login and the config consumed by
// mountDisplay. Hand it over once per connection. Never change window.fetch.
function transport(page) {
  const origin = new URL(page.location.href).origin;
  const config = origin + '/api/v1/config';
  let pending;

  async function read(url, signal) {
    if (new URL(url).origin !== origin) throw new TypeError('Same origin required');
    const response = await page.fetch(url, {
      method: 'GET', mode: 'same-origin', credentials: 'same-origin',
      cache: 'no-store', redirect: 'manual', signal
    });
    const mime = response.headers.get('content-type')?.split(';')[0].trim().toLowerCase();
    if (response.redirected || response.type === 'opaqueredirect'
        || (response.url && response.url !== url) || (response.status >= 300 && response.status < 400)
        || response.status === 401 || response.status === 403
        || (response.ok && (response.status !== 200 || mime !== 'application/json'))) {
      throw Object.assign(new Error('Display login required'), {status: 401});
    }
    if (!response.ok) throw new Error('Display unavailable');
    return response;
  }

  async function authenticate({signal}) {
    pending = undefined;
    const response = await read(config, signal);
    let body;
    try {
      body = await response.json();
    } catch {
      return false;
    }
    if (signal.aborted) return false;
    pending = {signal, body};
    return true;
  }

  const view = {document: page.document, location: page.location, performance: page.performance,
    WebSocket: page.WebSocket,
    async fetch(url, {signal}) {
      if (url !== config) return read(url, signal);
      const current = pending;
      pending = undefined;
      if (!current || current.signal.aborted || signal.aborted) throw new Error('Expired config');
      return {ok: true, status: 200, url, json: async () => current.body};
    }
  };
  for (const method of ['addEventListener', 'removeEventListener', 'requestAnimationFrame',
    'cancelAnimationFrame', 'setTimeout', 'clearTimeout']) view[method] = page[method].bind(page);
  return {authenticate, page: view};
}

export function mountStudioDisplay({page = window, taskIds = []} = {}) {
  const section = page.document.getElementById('studio-display-v1');
  const root = section?.querySelector('#studio-display-values');
  if (!root) return null;
  if (mounts.has(root)) return mounts.get(root);
  const panel = mountDisplay(root, {...transport(page), taskIds});
  const handle = {
    revoke: panel.revoke,
    unmount() {
      if (mounts.get(root) !== handle) return;
      mounts.delete(root);
      panel.unmount();
    }
  };
  mounts.set(root, handle);
  return handle;
}
