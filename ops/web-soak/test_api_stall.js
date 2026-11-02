'use strict';
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const fixture=JSON.parse(fs.readFileSync(process.argv[2],'utf8').replace(/^\uFEFF/,''));
const html=Buffer.from(fixture['/dog-ops'].body,'base64').toString('utf8');
const match=html.match(/async function api\(path, data\) \{[\s\S]*?\n\}/);
if(!match)throw Error('API shape changed; manual inspection required');
const pending=[],env={fetch:(url,options)=>new Promise(resolve=>pending.push({url,options,resolve}))};
vm.createContext(env);vm.runInContext(match[0]+'\nthis.api=api;',env);
(async()=>{const requests=Array.from({length:3},()=>env.api('state'));await new Promise(r=>setTimeout(r,30));const hasAbort=pending.every(p=>p.options?.signal);console.log(JSON.stringify({finding:'dog-ops stalled GETs',simultaneous:pending.length,allHaveAbortSignal:Boolean(hasAbort),boundedByApi:pending.length<3}));assert.equal(pending.length,3);assert.equal(Boolean(hasAbort),false);for(const p of pending)p.resolve({ok:true,json:async()=>({ok:true,data:{connected:true}})});await Promise.all(requests);console.log('Reproduction complete; mock requests released. No production requests.');})().catch(e=>{console.error(e);process.exitCode=1;});
