'use strict';
// Local replay only. No target-host option, credentials, POST or robot commands.
const http=require('node:http'),fs=require('node:fs'),path=require('node:path'),{performance}=require('node:perf_hooks');
const [fixtureFile,outFile,durationArg]=process.argv.slice(2),duration=Number(durationArg||600);
if(!fixtureFile||!outFile||!Number.isFinite(duration)||duration<6||duration>3600)throw Error('Usage: node soak.js fixtures.json result.json [seconds 6..3600]');
const fixtures=JSON.parse(fs.readFileSync(fixtureFile,'utf8').replace(/^\uFEFF/,''));
const allowed=['/studio','/dog-ops','/hm-motor','/network','/api/arm/status','/api/dog-ops/state','/api/gimbal/frame'];
for(const p of allowed){if(fixtures[p]?.status!==200)throw Error('Missing successful baseline fixture '+p);fixtures[p].bytes=Buffer.from(fixtures[p].body,'base64');}
const scale=duration/600,phases=[['baseline',30],['latency',120],['bandwidth',120],['loss',120],['offline',60],['recovery',150]].map(([name,s])=>({name,seconds:s*scale}));
let started=0,seed=7123,active=0,peak=0,completed=0,seq=0;const samples=[],resources=[];
const random=()=>{seed=(Math.imul(seed,1664525)+1013904223)>>>0;return seed/4294967296;};
function phase(){let elapsed=(performance.now()-started)/1000;for(const p of phases){if(elapsed<p.seconds)return p.name;elapsed-=p.seconds;}return 'recovery';}
const server=http.createServer((req,res)=>{
 if(req.method!=='GET'||!allowed.includes(req.url)){res.writeHead(405).end();return;}
 const p=phase(),fixture=fixtures[req.url];let timeout=null,interval=null;
 const clean=()=>{clearTimeout(timeout);clearInterval(interval);};res.on('close',clean);
 if(p==='offline'){timeout=setTimeout(()=>res.destroy(),6000);return;}
 if(p==='loss'&&random()<.2){timeout=setTimeout(()=>res.destroy(),100);return;}
 const delay=p==='latency'?500+random()*1000:p==='loss'?300+random()*400:0;
 timeout=setTimeout(()=>{
  if(res.destroyed)return;res.writeHead(200,{'Content-Type':fixture.type,'Cache-Control':'no-store'});
  if(p==='bandwidth'){
   let offset=0;interval=setInterval(()=>{if(res.destroyed)return clean();const chunk=fixture.bytes.subarray(offset,offset+2048);offset+=chunk.length;res.write(chunk);if(offset>=fixture.bytes.length){clearInterval(interval);res.end();}},125);
  }else res.end(fixture.bytes);
 },delay);
});
function request(port,p){const t=performance.now(),sample={phase:p,path:allowed[seq++%allowed.length]};active++;peak=Math.max(peak,active);
 return new Promise(resolve=>{let settled=false,timer=null;const finish=(outcome,bytes=0,status=null)=>{if(settled)return;settled=true;clearTimeout(timer);active--;completed++;samples.push({...sample,outcome,bytes,status,ms:Math.round(performance.now()-t)});resolve();};
 const req=http.get({hostname:'127.0.0.1',port,path:sample.path,agent:false},res=>{let bytes=0;res.on('data',b=>bytes+=b.length);res.on('end',()=>finish(res.statusCode===200?'ok':'http-error',bytes,res.statusCode));res.on('error',()=>finish('connection-error',bytes));});
 timer=setTimeout(()=>{finish('timeout');req.destroy();},4000);req.on('error',()=>finish('connection-error'));
 });}
const percentile=(a,p)=>a.length?a.slice().sort((x,y)=>x-y)[Math.min(a.length-1,Math.floor(a.length*p))]:null;
function summary(){return phases.map(p=>{const s=samples.filter(x=>x.phase===p.name),ok=s.filter(x=>x.outcome==='ok');return {...p,requests:s.length,success:ok.length,timeouts:s.filter(x=>x.outcome==='timeout').length,connectionErrors:s.filter(x=>x.outcome==='connection-error').length,p50ms:percentile(ok.map(x=>x.ms),.5),p95ms:percentile(ok.map(x=>x.ms),.95)};});}
function capture(){const m=process.memoryUsage();resources.push({seconds:Math.round((performance.now()-started)/1000),rss:m.rss,heap:m.heapUsed,active,handles:process._getActiveHandles().length});console.log(JSON.stringify({seconds:resources.at(-1).seconds,phase:phase(),completed,active,rssMB:Math.round(m.rss/1048576)}));}
process.on('uncaughtException',error=>{console.error(error);process.exitCode=1;});
server.listen(0,'127.0.0.1',async()=>{
 started=performance.now();const port=server.address().port;console.log('Local replay started; no production traffic. Duration '+duration+' seconds.');capture();const monitor=setInterval(capture,30000);
 const worker=async()=>{while(performance.now()-started<duration*1000){await request(port,phase());await new Promise(r=>setTimeout(r,1000));}};
 await Promise.all(Array.from({length:4},worker));clearInterval(monitor);capture();await new Promise(r=>server.close(r));
 const result={type:'local-fixture-weak-network-soak',durationSeconds:(performance.now()-started)/1000,concurrency:4,peakRequests:peak,realRobotCommands:0,productionLoadRequests:0,phases:summary(),resources,samples};fs.writeFileSync(outFile,JSON.stringify(result,null,2));console.log(JSON.stringify({finished:true,result:outFile,phases:result.phases}));
});
