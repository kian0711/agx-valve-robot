'use strict';
const vm=require('node:vm'),fs=require('node:fs'),assert=require('node:assert/strict'),path=require('node:path');
const wait=ms=>new Promise(r=>setTimeout(r,ms));
function node(){return {style:{},children:[],textContent:'',setAttribute(){},append(...x){this.children.push(...x);},prepend(x){this.children.unshift(x);},after(){},replaceChildren(...x){this.children=x;}};}
async function statusFailure(){
 const body=node(),listeners={},win={};let phase='ok',active=0,peak=0,requests=0;
 const context={window:Object.assign(win,{addEventListener:(k,f)=>listeners[k]=f}),document:{hidden:false,body,firstElementChild:node(),createElement:node,querySelector:()=>body,addEventListener:(k,f)=>listeners[k]=f},AbortController,setTimeout:(f,ms)=>setTimeout(f,ms===5000?100:ms===6000?30:ms),clearTimeout,fetch:async()=>{requests++;active++;peak=Math.max(peak,active);await wait(5);active--;if(phase==='fail')throw Error('network down');return {ok:true,redirected:false,headers:{get:()=> 'application/json'},json:async()=> requests%2?{telemetry:{fresh:true},execution_ready:true,boot_home:{ready:true}}:{ok:true,data:{connected:true,battery_percent:55,running:true,localization:{valid:true}}}};}};
 // Return fixtures by requested endpoint, not request timing.
 context.fetch=async(url,options)=>{requests++;active++;peak=Math.max(peak,active);if(phase==='hang'){try{await new Promise((resolve,reject)=>options.signal.addEventListener('abort',()=>reject(Error('aborted')),{once:true}));}finally{active--;}}await wait(5);active--;if(phase==='fail')throw Error('network down');return {ok:true,redirected:false,headers:{get:()=> 'application/json'},json:async()=>url.includes('/arm/')?{telemetry:{fresh:true},execution_ready:true,boot_home:{ready:true}}:{ok:true,data:{connected:true,battery_percent:55,running:true,localization:{valid:true}}}};};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../console-status/status.js'),'utf8'),context);await wait(35);
 const panel=body.children[0],items=panel.children[2];assert(items.children.some(x=>x.textContent==='底盘连接：已连接'));
 phase='fail';await wait(130);assert(items.children.some(x=>x.textContent.includes('读取失败')));assert(!items.children.some(x=>x.textContent==='底盘连接：已连接'));
 phase='hang';await wait(140);assert(items.children.some(x=>x.textContent.includes('读取失败')));assert(peak<=2);phase='ok';await wait(130);assert(items.children.some(x=>x.textContent==='底盘连接：已连接'));
 context.document.hidden=true;listeners.visibilitychange();const at=requests;await wait(150);assert.equal(requests,at);assert(peak<=2);listeners.pagehide();
 return {test:'status failure/recovery/hidden pause',passed:true,peakConcurrent:peak};
}
async function noMotionRetry(){
 const buttons=['right','stop'].map(action=>({dataset:{gimbal:action},disabled:false}));let posts=0;
 const panel={querySelectorAll:()=>buttons},status=node();
 const context={window:{},document:{getElementById:id=>id==='gimbalControls'?panel:id==='gimbalControlState'?status:node()},AbortController,setTimeout,clearTimeout,fetch:async(url,options)=>{
  if(options?.method==='POST'){posts++;throw Error('connection lost after send');}
  return {ok:true,status:200,redirected:false,json:async()=>({ok:true,data:{valid:true,yaw:0,pitch:0}})};
 }};
 vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../gimbal-video-fix/gimbal-feedback.js'),'utf8'),context);
 await wait(10);await buttons[0].onclick();await wait(30);assert.equal(posts,1);assert.equal(buttons[1].disabled,false);assert.match(status.textContent,/connection lost/);
 return {test:'gimbal response lost after command',passed:true,commandPosts:posts,stopAvailable:true};
}
(async()=>{console.log(JSON.stringify(await statusFailure()));console.log(JSON.stringify(await noMotionRetry()));})().catch(e=>{console.error(e);process.exitCode=1;});
