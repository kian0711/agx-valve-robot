const assert = require('node:assert/strict');
const fs = require('node:fs');
const path = require('node:path');
const vm = require('node:vm');
const source = fs.readFileSync(path.join(__dirname, '../hm_motor_control/ui.py'), 'utf8');
const script = source.split('<script>')[1].split('</script>')[0]
  .replace('jobFields();statusLoop();linkLoop();pairLoop();', '');
const flush = async () => { for (let i=0;i<12;i++) await Promise.resolve(); };
const reply = data => ({ok:true,json:async()=>({ok:true,data})});
const idle = () => ({enable_requested:false,control_owner:null,active:false,
  mapping_ready:true,feedback:{enabled:false,error:0},feedback_age_s:0,
  registers:{},events:[],operation:null});
const enabled = () => ({...idle(),enable_requested:true,control_owner:'test-owner'});
function harness(fetch) {
  const elements = new Map(), timers = new Map(), intervals = [], handlers = {};
  let next=0;
  const element = id => {if(!elements.has(id)) elements.set(id,{checked:true,value:'0',
    textContent:'',replaceChildren(){},append(){},removeAttribute(){},reportValidity(){return true;}});
    return elements.get(id);};
  const context = vm.createContext({fetch,AbortController,console,
    crypto:{randomUUID:()=> 'test-owner'},performance:{now:()=>0},
    document:{hidden:false,getElementById:element,createElement:()=>({}),
      addEventListener:(name,fn)=>handlers[name]=fn},
    window:{addEventListener:(name,fn)=>handlers[name]=fn},
    setTimeout:(fn,ms)=>{const id=++next;timers.set(id,{fn,ms});return id;},
    clearTimeout:id=>timers.delete(id),setInterval:(fn,ms)=>intervals.push({fn,ms}),
  });
  vm.runInContext(script,context);
  const run = code => vm.runInContext(code,context);
  return {run,context,e:element,timers,handlers,beat:intervals.find(x=>x.ms===300).fn};
}

(async()=>{
  // An acknowledged enable must start heartbeats even if its status GET hangs.
  let beats=0;
  const a=harness(async(url,options)=>{
    if(url.endsWith('/status')) return new Promise(()=>{});
    const cmd=JSON.parse(options.body).cmd;
    if(cmd==='heartbeat'){beats++;return reply();}
    return reply(enabled());
  });
  assert.equal(await a.run("send('enable')"),true);
  await flush();
  assert.equal(beats,1);
  assert.equal(a.run('heartbeatWanted'),true);

  // A hung heartbeat is cancelled and cannot lock out future heartbeats.
  beats=0;
  const b=harness((url,options)=>{
    beats++;
    if(beats>1)return Promise.resolve(reply());
    return new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(Error('timeout'))));
  });
  b.run('heartbeatWanted=true;state=null');
  b.beat();await flush();
  assert.equal(beats,1);
  [...b.timers.values()].find(t=>t.ms===650).fn();await flush();
  assert.equal(b.run('heartbeatBusy'),false);
  await b.beat();assert.equal(beats,2);

  // A stale GET issued before enable must not overwrite the new ownership.
  let resolveOld;
  const c=harness((url,options)=>{
    if(url.endsWith('/status'))return new Promise(resolve=>{resolveOld=resolve;});
    return Promise.resolve(reply(enabled()));
  });
  const old=c.run('refresh()');const finishOld=resolveOld;
  await c.run("send('enable')");await flush();
  finishOld(reply(idle()));await old;
  assert.equal(c.run('heartbeatWanted'),true);

  // A failed status request cannot suppress an already-owned heartbeat.
  beats=0;
  const d=harness(async(url)=>{if(url.endsWith('/status'))throw Error('slow arm refresh');beats++;return reply();});
  d.run('heartbeatWanted=true');await d.run('refresh()');await d.beat();
  assert.equal(beats,1);

  // Stop immediately disables renewal, even before its HTTP response returns.
  const f=harness(()=>new Promise(()=>{}));
  f.run('heartbeatWanted=true');f.run("send('stop')");
  assert.equal(f.run('heartbeatWanted'),false);
  f.context.snapshot=enabled();f.run('showJob(snapshot)');
  assert.match(f.e('jobProgress').textContent,/电机已使能/);
  f.context.snapshot={...enabled(),last_stop_reason:'页面控制心跳失联',
    operation:{running:false,stop_reason:'页面控制心跳失联'}};
  f.run('showJob(snapshot)');assert.doesNotMatch(f.e('jobProgress').textContent,/失联/);

  // Leaving the page still requests a stop; a status error cannot hide ownership.
  let stop;
  const g=harness(async(url,options)=>{stop=JSON.parse(options.body);return reply();});
  g.run('heartbeatWanted=true;state=null');g.run('leave()');
  assert.equal(stop.cmd,'stop');assert.equal(g.run('heartbeatWanted'),false);
  g.context.snapshot={...enabled(),control_owner:'other-page'};
  g.run('adoptControl(snapshot)');assert.equal(g.run('heartbeatWanted'),false);
  console.log('8 heartbeat regression scenarios passed; interval remains 300 ms');
})().catch(error=>{console.error(error);process.exitCode=1;});
