'use strict';const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const source=fs.readFileSync(__dirname+'/api.js','utf8');const wait=ms=>new Promise(r=>setTimeout(r,ms));
function setup(fetch){const nodes={};const env={fetch,AbortController,setTimeout:(f)=>setTimeout(f,25),clearTimeout,$:id=>nodes[id]||(nodes[id]={textContent:''})};env.document={getElementById:env.$};vm.createContext(env);vm.runInContext(source+'\nthis.call=api;',env);return {env,nodes};}
const response=data=>({ok:true,status:200,redirected:false,headers:{get:()=> 'application/json'},json:async()=>({ok:true,data})});
(async()=>{
 let resolve,calls=0;let {env}=setup(()=>{calls++;return new Promise(r=>resolve=r);});const a=env.call('state'),b=env.call('state');assert.equal(calls,1);resolve(response({connected:true}));await Promise.all([a,b]);assert.equal(calls,1);
 let mode='hang';const s=setup((url,options)=>mode==='hang'?new Promise((r,j)=>options.signal.addEventListener('abort',()=>j(Object.assign(Error(),{name:'AbortError'})))):Promise.resolve(response({connected:true})));
 await assert.rejects(s.env.call('state'),/6秒/);assert.match(s.nodes.chassisState.textContent,/状态暂不可用/);mode='ok';assert.equal((await s.env.call('state')).connected,true);
 calls=0;({env}=setup((url,o)=>{calls++;assert.equal(o.method,'POST');assert.equal(o.signal,undefined);return Promise.resolve(response({ok:true}));}));await Promise.all([env.call('recovery/return',{client:'a',seq:1}),env.call('recovery/return',{client:'a',seq:1})]);assert.equal(calls,2);
 const sent=[];({env}=setup((url,o)=>{sent.push([url,o]);return o.method?Promise.resolve(response({})):new Promise(()=>{});}));env.call('state').catch(()=>{});await env.call('recovery/stop',{});assert.equal(sent[1][0],'/api/dog-ops/recovery/stop');
 let job=0,status=0,release;const poll={setInterval(){},run:async f=>{try{await f();}catch{}},pollJob:()=>{job++;return new Promise(r=>release=r);},refreshRecovery:async()=>{status++;}};vm.createContext(poll);vm.runInContext(fs.readFileSync(__dirname+'/poll.js','utf8'),poll);const first=poll.pollOpsStatus();await poll.pollOpsStatus();assert.equal(job,1);release();await first;assert.equal(status,1);poll.pollJob=async()=>{throw Error('lost')};await poll.pollOpsStatus();assert.equal(status,2);
 console.log('PASS: GET deduplication, timeout cleanup/recovery, stale warning, unchanged POST multiplicity, stop bypass, nonoverlapping polling and independent status refresh');
})().catch(e=>{console.error(e);process.exitCode=1;});
