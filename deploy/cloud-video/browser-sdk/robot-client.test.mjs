import test from "node:test";
import assert from "node:assert/strict";
import {RobotClient} from "./robot-client.mjs";
test("task actions use control token and stable request id without retry", async () => {
  const calls = [];
  const old = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    calls.push({url, options});
    return {ok: true, json: async () => ({device_id:"dog-001"})};
  };
  try {
    const api = new RobotClient({deviceId:"dog-001", readToken:"read", controlToken:"control"});
    await api.pauseRun(12, "request_123");
    assert.match(calls[0].url, /dog-001\/tasks\/runs\/12\/pause$/);
    assert.equal(calls[0].options.headers.Authorization, "Bearer control");
    assert.equal(calls[0].options.headers["Idempotency-Key"], "request_123");
    await assert.rejects(api.runTask(1), /requestId/);
    assert.equal(calls.length, 1);
    globalThis.fetch = async () => { calls.push("failed"); throw new Error("network"); };
    await assert.rejects(api.runTask(1, "request_456"), /network/);
    assert.equal(calls.length, 2);
  } finally { globalThis.fetch = old; }
});
test("device and object ids cannot escape route", () => {
  assert.throws(() => new RobotClient({deviceId:"../dog-001"}), /deviceId/);
  const api = new RobotClient({deviceId:"dog-002",readToken:"read"});
  assert.throws(() => api.task("../1"), /ID/);
  assert.throws(() => api.pointcloud(999999), /maxPoints/);
});
test("websocket authenticates in first frame and cleanup stops socket", () => {
  const old = globalThis.WebSocket;
  let socket;
  class Fake {
    constructor(url) { this.url=url; socket=this; }
    send(data) { this.sent=JSON.parse(data); }
    close() { this.closed=true; }
  }
  globalThis.WebSocket=Fake;
  try {
    const api = new RobotClient({deviceId:"dog-001",readToken:"private"});
    const stop=api.watchTelemetry(()=>{});
    assert.equal(socket.url.protocol,"wss:");
    assert.equal(socket.url.search,"");
    socket.onopen();
    assert.deepEqual(socket.sent,{type:"auth",token:"private"});
    stop();
    assert.equal(socket.closed,true);
  } finally {globalThis.WebSocket=old;}
});

test("health rejects a different robot and preserves proxy errors", async () => {
  const old = globalThis.fetch;
  try {
    const api = new RobotClient({deviceId:"dog-001",readToken:"read"});
    globalThis.fetch = async () => ({ok:true,json:async()=>({device_id:"dog-002"})});
    await assert.rejects(api.health(), /mismatch/);
    globalThis.fetch = async () => ({ok:false,status:502,json:async()=>{throw new Error("html")}});
    await assert.rejects(api.capabilities(), e => e.status === 502);
    assert.throws(()=>new RobotClient({}), /deviceId/);
  } finally {globalThis.fetch=old;}
});

test("map preview checks device and limits streamed bytes", async () => {
  const prev=globalThis.fetch;
  const api=new RobotClient({deviceId:"dog-001", readToken:"read"});
  try {
    globalThis.fetch=async()=>new Response("wrong",{headers:{"X-Device-ID":"dog-002"}});
    await assert.rejects(api.mapPointcloud(3),/mismatch/);
    globalThis.fetch=async()=>new Response("pcd");
    await assert.rejects(api.mapPointcloud(3,{maxBytes:2}),RangeError);
    assert.equal(await (await api.mapPointcloud(3,{maxBytes:3})).text(),"pcd");
    await assert.rejects(api.mapPointcloud("../2"),/ID/);
  } finally {globalThis.fetch=prev;}
});
