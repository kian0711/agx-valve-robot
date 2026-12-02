/* Read-only browser QA. Run from the shared lease on the workstation.
 * AGX_UI_MODE=candidate replaces only theme assets in served HTML in memory.
 * Non-GET requests and WebSockets are blocked before navigation.
 */
const {chromium}=require(process.env.AGX_PLAYWRIGHT || '/tmp/agx-ui-preview/node_modules/playwright-core');
const {execFileSync}=require('node:child_process');
const fs=require('node:fs'),assert=require('node:assert/strict');
const mode=process.env.AGX_UI_MODE||'candidate';
const output=process.env.AGX_UI_OUTPUT||'/tmp/agx-ui-preview/layout-review';
const root='/home/dog/agx_arm';
const remote=p=>execFileSync('ssh',['dog@192.168.31.51','cat',p],{encoding:'utf8',maxBuffer:4*1024*1024});
const assets=mode==='candidate'?['css','js'].map(ext=>({
 old:remote(root+'/install/agx_studio_web/share/agx_studio_web/static/mission_dashboard.'+ext),
 next:remote(root+'/src/agx_arm_ros/src/agx_studio_web/static/mission_dashboard.'+ext)
})):[];
// Reproduce the public gateway's presentation filters and static aliases in
// isolated browser responses. Authentication and device traffic are not bypassed.
const proxy=process.env.AGX_UI_PROXY!=='0';
const nginx=proxy?remote('/etc/nginx/sites-available/agx-studio'):'';
const unquote=s=>s.slice(1,-1).replace(/\\(["'\\])/g,'$1');
const filters=[...nginx.matchAll(/sub_filter\s+("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')\s+("(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*')\s*;/gs)].map(m=>[unquote(m[1]),unquote(m[2])]);
const aliases=new Map([...nginx.matchAll(/location\s*=\s*(\/[^\s]+\.js)\s*\{[^}]*?alias\s+([^;\s]+)\s*;/g)].map(m=>[m[1],m[2]]));
const aliasCache=new Map();
(async()=>{
 fs.mkdirSync(output,{recursive:true});
 const browser=await chromium.launch({executablePath:process.env.AGX_BROWSER||'/opt/microsoft/msedge/msedge',headless:true,args:['--no-sandbox']});
 const results=[];
 try{
 for(const route of ['studio','dog-ops','network','hm-motor','map3d/view?id=20&demo=fire']){
  const page=await browser.newPage({viewport:{width:1366,height:900}});
  const errors=[],blocked=[];
  page.on('pageerror',e=>errors.push(e.message));
  await page.routeWebSocket('**/*',s=>s.close());
  await page.route('**/*',async r=>{
   const req=r.request(),u=new URL(req.url());
   if(req.method()!=='GET'||/\/api\/(start|stop)\//.test(u.pathname)){blocked.push(req.method()+' '+u.pathname);return r.fulfill({status:403,contentType:'application/json',body:'{"ok":false,"message":"Read-only layout verification"}'});}
   if(u.hostname!=='preview')return r.abort();
   if(proxy&&aliases.has(u.pathname)){if(!aliasCache.has(u.pathname))aliasCache.set(u.pathname,remote(aliases.get(u.pathname)));return r.fulfill({contentType:'application/javascript',body:aliasCache.get(u.pathname)});}
   try{
    const response=await r.fetch({url:(u.pathname.startsWith('/map3d/')?'http://127.0.0.1:18099':'http://127.0.0.1:18082')+u.pathname+u.search,timeout:8000});
    if((response.headers()['content-type']||'').includes('text/html')){
     let body=await response.text();
     for(const a of assets)body=body.replace(a.old,a.next);
     if(proxy&&!u.pathname.startsWith('/map3d/'))for(const [from,to] of filters)body=body.split(from).join(to);
     return r.fulfill({response,body});
    }
    return r.fulfill({response});
   }catch{return r.fulfill({status:503,body:''});}
  });
  await page.addInitScript(()=>{
   window.oldPaints=[];
   function frame(){if(document.body&&getComputedStyle(document.body).visibility!=='hidden'&&!document.body.dataset.missionDashboard)oldPaints.push(performance.now());if(performance.now()<1800)requestAnimationFrame(frame);}
   requestAnimationFrame(frame);
  });
  await page.goto('http://preview/'+route,{waitUntil:'domcontentloaded'});
  await page.waitForTimeout(2200);
  assert.equal(await page.locator('.mission-sidebar').count(),1,route+' sidebar');
  assert.equal(await page.locator('.mission-sidebar .app-nav a').count(),5,route+' routes');
  assert.deepEqual(await page.evaluate(()=>oldPaints),[],route+' flashed old layout');
  if(proxy&&!route.startsWith('map3d'))assert.equal(await page.locator('.app-topbar .agx-pinned-status').count(),0,'status must not enlarge sticky header');
  await page.evaluate(()=>window.originalControls=[...document.querySelectorAll('button,input,select,textarea')]);
  const widths=[];
  for(const width of [1920,1366,1024,768,390]){
   await page.setViewportSize({width,height:900});await page.evaluate(()=>scrollTo(0,0));await page.waitForTimeout(180);
   const layout=await page.evaluate(()=>{
    const rect=s=>{const el=document.querySelector(s);if(!el||getComputedStyle(el).display==='none')return null;const r=el.getBoundingClientRect();return {x:r.x,y:r.y,right:r.right,bottom:r.bottom,width:r.width,height:r.height};};
    const selectors=['.system-brand','.mission-title','.product-tools','#agxNetworkSignal'];
    const boxes=selectors.map(s=>[s,rect(s)]).filter(([,r])=>r&&r.width&&r.height);
    const overlaps=[];
    for(let i=0;i<boxes.length;i++)for(let j=i+1;j<boxes.length;j++){const a=boxes[i][1],b=boxes[j][1];if(Math.min(a.right,b.right)-Math.max(a.x,b.x)>2&&Math.min(a.bottom,b.bottom)-Math.max(a.y,b.y)>2)overlaps.push([boxes[i][0],boxes[j][0]]);}
    return {overflow:document.documentElement.scrollWidth>innerWidth,overlaps,bodyFont:getComputedStyle(document.body).fontSize,
     buttonFonts:[...document.querySelectorAll('button')].filter(n=>n.getBoundingClientRect().width).map(n=>parseFloat(getComputedStyle(n).fontSize)),
     headerBottom:rect('.app-topbar').bottom,sidebarTop:rect('.mission-sidebar').y};
   });
   assert(!layout.overflow,route+' overflow '+width);
   assert.deepEqual(layout.overlaps,[],route+' overlapping header '+width);
   assert.equal(layout.bodyFont,'16px',route+' body font');
   assert(layout.buttonFonts.every(n=>n>=14),route+' small controls '+width);
   if(width>900)assert(Math.abs(layout.sidebarTop-layout.headerBottom)<2,route+' sidebar offset '+width);
   widths.push(width);
   if([1366,390].includes(width))await page.screenshot({path:output+'/'+route.split('/').pop().split('?')[0]+'-'+width+'.png'});
  }
  await page.setViewportSize({width:1366,height:900});
  if(route==='studio'){
   await page.locator('.mission-sections a[href="#arm"]').click();await page.waitForTimeout(200);
   assert(await page.locator('#arm > .arm-header').evaluate(n=>n.getBoundingClientRect().top>=document.querySelector('.app-topbar').getBoundingClientRect().bottom),'anchor hidden behind header');
   await page.screenshot({path:output+'/arm-1366.png'});
   const safe=await page.locator('.studio-safety-bar').evaluate(n=>({bottom:getComputedStyle(n).bottom,top:parseFloat(getComputedStyle(n).top)}));
   assert.equal(safe.bottom,'auto','conflicting sticky toolbar bottom');
   await page.locator('#gripper-independent').scrollIntoViewIfNeeded();
   assert(await page.locator('[data-grip=open]').isVisible());
   assert(await page.locator('[data-grip=close]').isVisible());
   const embedded=page.frames().find(f=>f.url().includes('embed=execution'));
   assert(embedded,'embedded task panel');assert(!await embedded.locator('.ops-shell').isVisible());
   assert(await embedded.locator('#taskExecutionPanel').isVisible());
   await page.evaluate(()=>{window.dispatchEvent(new PageTransitionEvent('pagehide',{persisted:true}));window.dispatchEvent(new PageTransitionEvent('pageshow',{persisted:true}));});
   await page.waitForTimeout(800);
  }
  assert(await page.evaluate(()=>originalControls.every(n=>n.isConnected)),route+' control nodes replaced');
  assert.deepEqual(errors,[],route+' JS errors');
  results.push({route,widths,preservedControls:await page.evaluate(()=>originalControls.length),errors,blocked});
  console.log(JSON.stringify(results.at(-1)));await page.close();
 }
 fs.writeFileSync(output+'/results.json',JSON.stringify({mode,proxy,results},null,2));
 }finally{await browser.close();}
})().catch(e=>{console.error(e);process.exitCode=1;});
