// Exercise the actual login handler with delayed, rejected and timed-out fetches.
const fs = require('node:fs');
const vm = require('node:vm');
const assert = require('node:assert/strict');
const source = fs.readFileSync(process.argv[2], 'utf8');
const script = source.split('<script>')[1].split('</script>')[0];
const ids = [...source.matchAll(/id="([^"]+)"/g)].map(m => m[1]);
const flush = () => new Promise(resolve => setImmediate(resolve));
function page(loginFetch) {
  const nodes = new Map(ids.map(id => [id, {value:'', textContent:'', style:{}, options:[],
    classList:{toggle(){}}, replaceChildren(){this.options=[];}, append(o){this.options.push(o);},
    getContext(){return {clearRect(){},drawImage(){}}}}]));
  nodes.get('chassisUser').value = 'navsys'; nodes.get('chassisPassword').value = 'fixture';
  const timers = new Map(); let next = 0;
  vm.runInNewContext(script, {
    document:{getElementById:id=>{assert(nodes.has(id), `Missing ${id}`);return nodes.get(id);},
      querySelectorAll:()=>[],createElement:()=>({})},
    fetch:async(url,options)=>{
      assert(!('signal' in options), 'Request must use the same basic fetch options as arm controls');if(url.endsWith('/login'))return loginFetch(options);
      return {ok:true,json:async()=>url.endsWith('/maps')?{ok:true,maps:[]}:{ok:false,message:'请先连接底盘'}};
    },
    AbortController, Date, Number, Math, Error,
    setTimeout:(fn,ms)=>{timers.set(++next,{fn,ms});return next;},clearTimeout:id=>timers.delete(id)
  });
  return {nodes,timers};
}
(async()=>{
  let release;
  const p=page(()=>new Promise(resolve=>release=resolve));await flush();
  const pending=p.nodes.get('chassisPassword').onkeydown({key:'Enter',preventDefault(){}});
  assert.equal(p.nodes.get('chassisConnect').textContent,'正在连接…');
  assert.equal(p.nodes.get('chassisConnect').disabled,true);
  release({ok:true,json:async()=>({ok:true})});await pending;
  assert.equal(p.nodes.get('chassisConnection').textContent,'登录成功');
  assert.equal(p.nodes.get('chassisConnect').disabled,false);
  assert.equal(p.nodes.get('chassisPassword').value,'');
  const bad=page(async()=>({ok:true,json:async()=>({ok:false,message:'密码错误'})}));await flush();
  await bad.nodes.get('chassisConnect').onclick();
  assert.equal(bad.nodes.get('chassisConnection').textContent,'密码错误');
  assert.equal(bad.nodes.get('chassisConnect').disabled,false);
  const timeout=page(()=>new Promise(()=>{}));await flush();
  const waiting=timeout.nodes.get('chassisConnect').onclick();await flush();
  const deadline=[...timeout.timers.values()].find(t=>t.ms===18000);assert(deadline);deadline.fn();await waiting;
  assert.match(timeout.nodes.get('chassisConnection').textContent,/请求超时/);
  assert.equal(timeout.nodes.get('chassisConnect').disabled,false);
  console.log('PASS: immediate login feedback, success, rejected password, timeout recovery');
})().catch(e=>{console.error(e);process.exitCode=1;});
