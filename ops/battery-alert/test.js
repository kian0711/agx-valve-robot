const assert = require('node:assert/strict');
const {transition} = require('./battery-alert.js');
const sample = battery_percent => ({connected:true,battery_percent});
assert.equal(transition('armed',sample(20)).show,false);
assert.equal(transition('armed',sample(19.9)).show,true);
assert.equal(transition('armed',sample(0)).show,true);
for (const value of [null,undefined,'10',NaN,Infinity,-1,101]) assert.equal(transition('armed',sample(value)).known,false);
assert.equal(transition('armed',{connected:false,battery_percent:5}).show,false);
assert.equal(transition('notified',sample(5)).show,false);
assert.equal(transition('notified',sample(21)).state,'notified');
assert.equal(transition('notified',sample(25)).state,'armed');
assert.equal(transition(transition('notified',sample(25)).state,sample(19)).show,true);
assert.equal(transition('notified',null).state,'notified');
console.log('PASS: threshold, zero, invalid/offline data, deduplication, recovery and next low episode');
// Exercise the real browser initializer with an isolated DOM and mocked telemetry.
const vm = require('node:vm'), fs = require('node:fs');
async function browserCase(data, stored) {
  const elements=[];
  function element(tag) { return {tag,style:{},children:[],hidden:false,setAttribute(){},append(...items){this.children.push(...items);}}; }
  const body=element('body');
  const context={window:{},document:{hidden:false,readyState:'complete',body,createElement(tag){const e=element(tag);elements.push(e);return e;},addEventListener(){}},sessionStorage:{getItem:()=>stored,setItem(){}},AbortController,setTimeout,clearTimeout,setInterval(){},fetch:async()=>({ok:true,headers:{get:()=> 'application/json'},json:async()=>({ok:true,data})})};
  vm.runInNewContext(fs.readFileSync(__dirname+'/battery-alert.js','utf8'),context);
  await new Promise(resolve=>setImmediate(resolve));
  return body;
}
(async()=>{
  let body=await browserCase(sample(19));assert.equal(body.children.length,1);
  assert.match(body.children[0].children[1].textContent,/19%/);
  body.children[0].children[2].onclick();assert.equal(body.children[0].hidden,true);
  for(const data of [sample(20),sample(null),{connected:false,battery_percent:0}]) assert.equal((await browserCase(data)).children.length,0);
  assert.equal((await browserCase(sample(10),'notified')).children.length,0);
  console.log('PASS: real browser initializer renders/dismisses warning and respects navigation suppression');
})().catch(error=>{console.error(error);process.exitCode=1;});
