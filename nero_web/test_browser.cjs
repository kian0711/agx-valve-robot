// Browser event tests without a browser or robot. Run: node test_browser.cjs
const fs=require('node:fs'), vm=require('node:vm'), assert=require('node:assert/strict');
const elements=[], ids=new Map(), intervals=[];
class Element {
  constructor(){this.listeners={};this.children=[];this.className='';this.disabled=false;this.value='';
    this.style={setProperty(){}};elements.push(this);
    this.classList={add:n=>{this.className+=' '+n;},remove:n=>{this.className=this.className.split(' ').filter(v=>v!==n).join(' ');}};
  }
  addEventListener(n,f){(this.listeners[n]??=[]).push(f);}
  fire(n,e={}){for(const f of this.listeners[n]||[]) f({button:0,preventDefault(){},pointerId:1,...e});}
  append(...items){this.children.push(...items);}
  replaceChildren(...items){this.children=items;}
  setAttribute(){}
  setPointerCapture(){}
  getBoundingClientRect(){return {left:0,top:0,right:100,bottom:100};}
  showModal(){}
}
const document={body:{dataset:{page:'arm'}},hidden:false,hasFocus:()=>true,createElement:()=>new Element(),
  getElementById(id){if(!ids.has(id))ids.set(id,new Element());return ids.get(id);},
  querySelectorAll(selector){return elements.filter(e=>e.className.split(' ').includes(selector.slice(1)));},
  querySelector(){return document.getElementById('art');},
  listeners:{},addEventListener:Element.prototype.addEventListener,fire:Element.prototype.fire};
document.getElementById('speed').value='5'; document.getElementById('angular').value='3';
const window={location:{hash:'#arm'},listeners:{},addEventListener:Element.prototype.addEventListener,fire:Element.prototype.fire};
const commands=[];
const state={mode:'demo',owner:true,occupied:true,connected:true,fresh:true,arm_ready:true,gripper_ready:true,
  position_mm:[200,0,400],rpy_deg:[0,0,0],joints:{},gripper:{width_mm:20,max_mm:100,fresh:true,enabled:true},
  active:null,logs:[],age_ms:0,error:0,moveit:true};
const context=vm.createContext({document,window,console,AbortController,Date,Promise,
  setTimeout,clearTimeout,setInterval:(f,ms)=>intervals.push({f,ms}),
  fetch:async(path,options={})=>{
    if(path==='/api/command')commands.push(JSON.parse(options.body));
    return {ok:true,json:async()=>path==='/api/session'?{token:'t',client:'c'}:path==='/api/state'?state:{ok:true}};
  }});
vm.runInContext(fs.readFileSync(__dirname+'/static/app.js','utf8'),context);
const flush=()=>new Promise(resolve=>setImmediate(resolve));
(async()=>{
  await flush(); await flush();
  const button=document.querySelectorAll('.jog-btn')[1];
  assert.equal(button.disabled,false);
  button.fire('pointerdown'); await flush();
  assert.equal(commands.at(-1).action,'jog'); const first=commands.at(-1).op;
  await intervals.find(t=>t.ms===150).f();
  assert.equal(commands.at(-1).hold,first);
  button.fire('pointerup'); await flush();
  assert.equal(commands.at(-1).action,'stop'); assert.equal(commands.at(-1).op,first);
  button.fire('pointerdown'); await flush(); window.fire('blur'); await flush();
  assert.equal(commands.at(-1).action,'stop');
  button.fire('pointerdown'); await flush(); document.hidden=true; document.fire('visibilitychange'); await flush();
  assert.equal(commands.at(-1).action,'stop'); document.hidden=false;
  button.fire('keydown',{key:' ',repeat:false}); await flush();
  const count=commands.filter(c=>c.action==='jog').length;
  button.fire('keydown',{key:' ',repeat:true}); await flush();
  assert.equal(commands.filter(c=>c.action==='jog').length,count);
  button.fire('keyup',{key:' '}); await flush(); assert.equal(commands.at(-1).action,'stop');
  button.fire('pointerdown'); await flush(); button.fire('pointermove',{clientX:150,clientY:50}); await flush();
  assert.equal(commands.at(-1).action,'stop');
  button.fire('pointerdown'); await flush();
  window.location.hash='#camera'; window.fire('hashchange'); await flush();
  assert.equal(commands.at(-1).action,'stop');
  assert.equal(document.body.dataset.page,'camera');
  assert.equal(document.getElementById('open-page').href,'/#camera');
  const commandCount=commands.length;
  for(const page of ['moveit','gripper','arm','valve']){
    window.location.hash='#'+page;window.fire('hashchange');
    assert.equal(document.body.dataset.page,page);
    assert.equal(document.title,'NERO · 机械臂控制台');
  }
  assert.equal(commands.length,commandCount);
  window.location.hash='#unknown';window.fire('hashchange');
  assert.equal(document.body.dataset.page,'arm');
  document.getElementById('valve-direction').value='ccw';
  document.getElementById('valve-angle').value='45';
  document.getElementById('valve-approach').value='50';
  document.getElementById('valve-speed').value='2';
  document.getElementById('valve-preview').fire('click');
  assert.match(document.getElementById('valve-sequence').textContent,/逆时针旋转 45°/);
  assert.equal(commands.length,commandCount);
  document.getElementById('valve-angle').value='999';
  document.getElementById('valve-preview').fire('click');
  assert.match(document.getElementById('valve-sequence').textContent,/输入范围/);
  assert.equal(commands.length,commandCount);
  console.log('PASS: hold safety, page routing, stop on navigation, independent page links (no hardware)');
})().catch(e=>{console.error(e);process.exitCode=1;});
