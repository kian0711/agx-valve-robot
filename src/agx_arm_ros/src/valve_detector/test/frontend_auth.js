// Browser logic test in a VM: fake DOM, fake fetch and fake clock; no network.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const source=fs.readFileSync(path.join(__dirname,'..','valve_detector','web_auth_ui.py'),'utf8');
const script=source.match(/AUTH_SCRIPT = r'''([\s\S]*?)'''/)[1];
function browser(){
 const registry=new Map(),alerts=[],timers=new Map(),calls=[];let counter=0;
 class Element{
  constructor(tag){this.tag=tag;this.children=[];this.style={};this.hidden=false;this.fields={};this.value='';}
  set innerHTML(value){for(const key of ['form','input','[role=status]'])this.fields[key]=new Element(key);}
  append(child){this.children.push(child);if(child.id)registry.set(child.id,child);}
  setAttribute(key,value){this[key]=value;}
  addEventListener(){}
  showModal(){this.modal=true;}
  querySelector(key){return this.fields[key]||this.children.find(c=>key==='.'+c.className);}
 }
 const document={body:new Element('body'),createElement:tag=>new Element(tag),getElementById:id=>registry.get(id),addEventListener(){}};
 const state={response:{status:401,ok:false,headers:{get:()=>null}}};
 const window={AGX_CONFIG:{control_port:8083},fetch:async(...args)=>{calls.push(args);return state.response;},alert:text=>alerts.push(text)};
 const location={href:'http://localhost:8082/dog-ops',origin:'http://localhost:8082',protocol:'http:',reload(){state.reloaded=true;}};
 vm.runInNewContext(script,{window,document,location,URL,
  setTimeout:(fn,delay)=>{const id=++counter;timers.set(id,{fn,delay});return id;},clearTimeout:id=>timers.delete(id)});
 return {window,document,state,alerts,timers,calls};
}
async function main(){
 for(const cmd of ['stop','cancel','stop_nav','jog_stop','disable']){
  const b=browser();await b.window.fetch('/api/arm',{method:'POST',body:JSON.stringify({cmd})});
  assert.deepEqual(b.alerts,['停止未生效，请使用实体急停']);
  assert(b.document.getElementById('agx-web-login').querySelector('[role=status]').textContent.includes('实体急停'));
 }
 for(const uri of ['/api/dog-ops/jobs/fixture/cancel','/api/dog-ops/queue/stop','/api/chassis/stop_nav']){
  const b=browser();await b.window.fetch(uri,{method:'POST'});assert.equal(b.alerts.length,1);
 }
 {const b=browser();await b.window.fetch({url:'http://localhost:8082/api/arm',clone:()=>({text:async()=>'{"cmd":"stop"}'})});assert.equal(b.alerts.length,1);}
 {const b=browser();await b.window.fetch('/api/chassis/direction',{method:'POST',body:'{"action":"stop"}'});assert.equal(b.alerts.length,1);}
 {const b=browser();await b.window.fetch('/api/status');assert.equal(b.alerts.length,0);assert(b.document.getElementById('agx-web-login'));}
 {const b=browser();b.state.response={status:200,ok:true,headers:{get:key=>key==='X-AGX-Session-Expires-In'?'600':key==='X-AGX-Session-Absolute-In'?'1200':null}};
  await b.window.fetch('/api/status');assert.equal([...b.timers.values()][0].delay,300000);
  [...b.timers.values()][0].fn();assert(b.document.getElementById('agx-session-notice').querySelector('.agx-session-text').textContent.includes('即将过期'));
  b.state.response.headers.get=key=>key==='X-AGX-Session-Expires-In'?'28800':key==='X-AGX-Session-Absolute-In'?'86400':null;
  await b.window.fetch('/api/status');assert(b.document.getElementById('agx-session-notice').hidden);
 }
 {const b=browser();await b.window.fetch('/api/status');const box=b.document.getElementById('agx-web-login');box.querySelector('input').value='fixture-private-token';
  b.state.response={status:429,ok:false,headers:{get:()=> '30'}};
  await box.querySelector('form').onsubmit({preventDefault(){}});
  assert.equal(box.querySelector('input').value,'');assert(box.querySelector('[role=status]').textContent.includes('30'));
  assert(!box.querySelector('[role=status]').textContent.includes('fixture-private-token'));
 }
 console.log('frontend auth: stop/cancel 401 alerts, Request bodies, expiry renewal warnings and login throttling passed');
}
main().catch(error=>{console.error(error);process.exitCode=1;});
