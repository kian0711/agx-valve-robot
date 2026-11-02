const vm=require('node:vm'),assert=require('node:assert/strict'),fs=require('node:fs'),crypto=require('node:crypto');
const html=fs.readFileSync(__dirname+'/dog_ops_ui-1.html','utf8');
const line=html.split(/\r?\n/).find(x=>x.startsWith('const opsReturnClient='));
assert.throws(()=>vm.runInNewContext("const opsReturnClient='return-'+crypto.randomUUID();",{crypto:{getRandomValues:crypto.webcrypto.getRandomValues.bind(crypto.webcrypto)}}),/randomUUID/);
for(const available of [false,true]){
 const c={getRandomValues:crypto.webcrypto.getRandomValues.bind(crypto.webcrypto)};
 if(available)c.randomUUID=crypto.randomUUID;
 const id=vm.runInNewContext(line+'\nopsReturnClient',{crypto:c,Uint8Array});
 assert.match(id,/^return-[a-f0-9-]{32,36}$/);
}
for(const m of html.matchAll(/<script\b[^>]*>([\s\S]*?)<\/script>/gi))new vm.Script(m[1]);
console.log('PASS: reproduced plain HTTP startup failure; fallback and secure-context paths both initialize');
