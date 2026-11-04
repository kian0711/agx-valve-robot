const assert = require('node:assert/strict');
const fs = require('node:fs');
const vm = require('node:vm');
const path = require('node:path');
const script = fs.readFileSync(path.join(__dirname, '../../agx_studio_common/static/web_auth_ui-1.html'), 'utf8');
const nativeFetch = () => Promise.resolve({status: 200});
const context = {
  URL,
  location: new URL('http://192.168.137.98/studio'),
  window: {fetch: nativeFetch, AGX_CONFIG: {control_port: 8083,
    public_origins: ['http://192.168.137.98'], authentication_required: false}},
  document: new Proxy({}, {get() {throw Error('Passwordless page must not build a login dialog');}}),
  setTimeout() {throw Error('Passwordless page must not schedule session expiry');},
};
vm.runInNewContext(script, context);
assert.equal(context.window.fetch, nativeFetch);
assert.equal(context.window.agxControlUrl(), 'ws://192.168.137.98/control');
context.window.agxRequireLogin();
console.log('passwordless UI: no dialog, no expiry timer, same-origin control URL');
