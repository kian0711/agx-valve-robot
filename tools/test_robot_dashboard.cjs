// DOM-level regressions for coordinate labels, stale data and disconnect cleanup.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const html=fs.readFileSync(require('node:path').join(__dirname,'../deploy/cloud-video/fleet.html'),'utf8');
const elements=new Map(),intervals=[];
function el(id){
 if(!elements.has(id))elements.set(id,{textContent:'',value:id==='projection'?'xy':'',disabled:false,options:[],files:[],
  append(o){this.options.push(o);},removeAttribute(k){delete this[k];},getBoundingClientRect(){return {width:600,height:330};},
  getContext(){return {scale(){},fillRect(){},beginPath(){},moveTo(){},lineTo(){},stroke(){},fillText(){}};}});
 return elements.get(id);
}
const sandbox={console,URL,Blob,AbortController,AbortSignal,Date,Math,JSON,Promise,Set,
 document:{getElementById:el,createElement:()=>({})},window:{addEventListener(){},devicePixelRatio:1},
 location:{origin:'https://example.test'},setTimeout:()=>1,clearTimeout(){},setInterval:fn=>intervals.push(fn),
 fetch:async()=>({ok:true,json:async()=>[{id:'dog-001',name:'Dog'}]})};
vm.createContext(sandbox);vm.runInContext(html.split('<script>')[1].split('</script>')[0],sandbox);
const run=code=>vm.runInContext(code,sandbox);
(async()=>{
 await new Promise(resolve=>setImmediate(resolve));
 run("telemetry({channels:{battery:{available:true,data:{data:27}},pose:{available:true,data:{x:1,y:2,z:3,roll:0,pitch:0,yaw:Math.PI/2,source:'tf',frame_id:'odom',map_localized:false}},localization:{available:true,data:{map_id:20,phase:'localizing',ready:false}}}},0)");
 assert.equal(el('battery').textContent,'27 %');assert.equal(el('frame').textContent,'odom');
 assert.equal(el('yaw').textContent,'90.00');assert.match(el('coordinateNotice').textContent,/不能当作地图绝对位置/);
 assert.equal(el('localization').textContent,'正在定位');
 run('lastTelemetry=Date.now()-5000');intervals[0]();
 assert.equal(el('battery').textContent,'—');assert.equal(el('x').textContent,'—');
 assert.match(el('status').textContent,/过期/);
 run("client={request:async path=>({data:{code:200,data:path==='/tasks'?{tasks:[{id:7,name:'Inspection'}]}:null}})}");
 await run('pollTasks(0)');assert.match(el('taskState').textContent,/1 个任务/);assert.equal(el('run').textContent,'当前无运行任务');
 run("cloudData={points:[[1,2,3]]};drawCloud();disconnect()");
 assert.equal(el('battery').textContent,'—');assert.equal(el('tasks').textContent,'');
 run("telemetry({channels:{battery:{available:true,data:{data:99}}}},0)");
 assert.equal(el('battery').textContent,'—','late data from previous device must be ignored');
 assert.ok(!html.includes('localStorage')&&!html.includes('sessionStorage'),'no persisted browser credentials');
 console.log('PASS: local coordinate label, degree conversion, stale telemetry, task rendering, pointcloud drawing, disconnect and previous-device isolation');
})().catch(e=>{console.error(e);process.exit(1)});
