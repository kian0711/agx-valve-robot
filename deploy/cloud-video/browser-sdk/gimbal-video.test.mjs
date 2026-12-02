import test, { beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { GimbalVideoClient } from './gimbal-video.mjs';

let peers, requests, mode;
class Video extends EventTarget {
  constructor() { super(); this.srcObject = null; this.readyState = 0; this.paused = false; }
  play() { return mode === 'blocked-play' ? Promise.reject(new Error('blocked')) : Promise.resolve(); }
  pause() { this.paused = true; }
}
class Peer extends EventTarget {
  constructor(config) {
    super(); this.config = config; this.connectionState = 'new'; this.iceGatheringState = 'new';
    this.closed = false; peers.push(this);
  }
  addTransceiver(kind, options) { this.transceiver = {kind, options}; }
  async createOffer() { return {type:'offer', sdp:'v=0\r\n'}; }
  async setLocalDescription(offer) {
    this.localDescription = offer;
    if (mode !== 'ice-stall') this.iceGatheringState = 'complete';
  }
  async setRemoteDescription(answer) {
    this.answer = answer;
    this.ontrack?.({track:{kind:'video'}});
    this.connectionState = 'connected';
    this.dispatchEvent(new Event('connectionstatechange'));
    this.onconnectionstatechange?.();
  }
  close() { this.closed = true; this.connectionState = 'closed'; }
  async getStats() { return new Map([['video', {framesDecoded:3}]]); }
}
function video() {
  const value = new Video();
  let media = null;
  Object.defineProperty(value, 'srcObject', {
    get:() => media,
    set(next) {
      media = next; value.readyState = 0;
      if (next && mode !== 'no-frame') {
        value.readyState = 2;
        value.dispatchEvent(new Event('loadeddata'));
      }
    },
  });
  return value;
}
beforeEach(() => {
  peers=[];requests=[];mode='normal';
  globalThis.RTCPeerConnection=Peer;
  globalThis.MediaStream=class { constructor(tracks) { this.tracks=tracks; } };
  globalThis.fetch=async (url, init) => {
    requests.push({url,init});
    return {ok:true,json:async()=>({type:'answer',sdp:'v=0\r\n'})};
  };
});

test('raw receive-only protocol and playable frame; stop releases media', async()=>{
  const v=video(), states=[];
  const c=new GimbalVideoClient({onState:s=>states.push(s.state)});
  await c.connect(v);
  assert.equal(requests[0].url,'http://192.168.123.100:9011/offer');
  assert.deepEqual(JSON.parse(requests[0].init.body),{type:'offer',sdp:'v=0\r\n'});
  assert.deepEqual(peers[0].transceiver,{kind:'video',options:{direction:'recvonly'}});
  assert.equal(c.state,'playing'); assert.ok(v.srcObject);
  assert.equal((await c.getStats()).get('video').framesDecoded,3);
  c.stop();assert.equal(v.srcObject,null);assert.ok(peers[0].closed);
  assert.equal(await c.getStats(),null);assert.equal(states.at(-1),'stopped');
});
test('IR and explicit signaling URL configuration',()=>{
  assert.equal(new GimbalVideoClient({stream:'ir'}).offerUrl,'http://192.168.123.100:9012/offer');
  assert.equal(new GimbalVideoClient({offerUrl:'https://example.test/offer'}).offerUrl,'https://example.test/offer');
  assert.throws(()=>new GimbalVideoClient({stream:'invalid'}),{code:'CONFIG'});
});
test('invalid answer closes peer',async()=>{
  globalThis.fetch=async()=>({ok:true,json:async()=>({type:'offer',sdp:'bad'})});
  const c=new GimbalVideoClient();
  await assert.rejects(c.connect(video()),{code:'PROTOCOL'});
  assert.ok(peers[0].closed);assert.equal(c.session,null);
});
test('HTTP failure is reported and cleaned up',async()=>{
  globalThis.fetch=async()=>({ok:false,status:503});
  const c=new GimbalVideoClient();
  await assert.rejects(c.connect(video()),{code:'HTTP'});
  assert.ok(peers[0].closed);
});
function pendingFetch() {
  let started;
  const ready=new Promise(resolve=>{started=resolve;});
  globalThis.fetch=(url,init)=>new Promise((resolve,reject)=>{
    started();
    init.signal.addEventListener('abort',()=>reject(init.signal.reason),{once:true});
  });
  return ready;
}
test('stop cancels in-flight request',async()=>{
  const ready=pendingFetch(), c=new GimbalVideoClient();
  const pending=assert.rejects(c.connect(video()),{code:'STOPPED'});
  await ready;c.stop();await pending;
  assert.equal(c.state,'stopped');assert.ok(peers[0].closed);
});
test('replacement connection cannot be cleared by cancelled old connection',async()=>{
  const ready=pendingFetch(), c=new GimbalVideoClient(), v=video();
  const old=assert.rejects(c.connect(v),{code:'STOPPED'});
  await ready;
  globalThis.fetch=async()=>({ok:true,json:async()=>({type:'answer',sdp:'v=0'})});
  await c.connect(v);await old;
  assert.ok(peers[0].closed);assert.equal(peers[1].closed,false);
  assert.equal(c.state,'playing');assert.ok(v.srcObject);c.stop();
});
test('ICE timeout closes peer without sending offer',async()=>{
  mode='ice-stall';
  const c=new GimbalVideoClient({timeoutMs:25});
  await assert.rejects(c.connect(video()),{code:'TIMEOUT'});
  assert.equal(requests.length,0);assert.ok(peers[0].closed);
});
test('connected transport without a frame must not report playing',async()=>{
  mode='no-frame';
  const states=[],c=new GimbalVideoClient({timeoutMs:25,onState:s=>states.push(s.state)});
  await assert.rejects(c.connect(video()),{code:'TIMEOUT'});
  assert.equal(states.includes('playing'),false);assert.ok(peers[0].closed);
});
test('autoplay rejection becomes a playback error',async()=>{
  mode='blocked-play';
  const c=new GimbalVideoClient(),v=video();
  await assert.rejects(c.connect(v),{code:'PLAYBACK'});
  assert.equal(v.srcObject,null);assert.ok(peers[0].closed);
});
test('media connection failure after startup releases video',async()=>{
  const c=new GimbalVideoClient(),v=video();await c.connect(v);
  peers[0].connectionState='failed';peers[0].onconnectionstatechange();
  assert.equal(c.state,'error');assert.equal(v.srcObject,null);assert.ok(peers[0].closed);
});
test('network failure does not leave a receiver or timer',async()=>{
  globalThis.fetch=async()=>{throw new TypeError('network failed');};
  const c=new GimbalVideoClient();
  await assert.rejects(c.connect(video()),{code:'CONNECT'});
  assert.equal(c.session,null);assert.ok(peers[0].closed);
});
