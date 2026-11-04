const fs=require('fs'),vm=require('vm'),assert=require('assert');
const path=require('path');
const base=path.join(__dirname,'..','valve_detector')+path.sep;
for(const name of ['chassis_ui.py','dog_ops_ui.py']){
 const raw=fs.readFileSync(base+name,'utf8');
 const start=raw.indexOf('function rememberedLogin()');
 const end=raw.indexOf('\nrememberedLogin();',start);
 const code=raw.slice(start,end)+'\nrememberedLogin();';
 for(const input of [JSON.stringify({username:'fixture-user',password:'fixture-secret-value'}),'invalid']){
  let value=input;
  const localStorage={getItem:()=>value,setItem:(key,data)=>{value=data;},removeItem:()=>{value=null;}};
  vm.runInNewContext(code,{localStorage,loginStorageKey:'fixture-key'});
  if(input==='invalid')assert.equal(value,null);
  else{assert.deepEqual(JSON.parse(value),{username:'fixture-user'});assert(!value.includes('fixture-secret-value'));}
 }
 assert(!raw.split('\n').some(line=>line.includes('localStorage')&&line.includes('password')));
 console.log(name+': legacy credential migration and sensitive-storage check passed');
}
