const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const root=process.argv[2],s=fs.readFileSync(root+'/src/agx_arm_ros/src/agx_studio_common/static/web_auth_ui-1.html','utf8');
const head=s.split('\n')[0];
const cases=[['http://172.16.1.238/studio',['http://172.16.1.238'],'ws://172.16.1.238/control'],['http://172.16.1.238:18080/dog-ops',['http://172.16.1.238:18080'],'ws://172.16.1.238:18080/control'],['https://robot.example/studio',['https://robot.example'],'wss://robot.example/control'],['http://127.0.0.1:8082/studio',['http://172.16.1.238'],'ws://127.0.0.1:8083/control'],['http://localhost:8082/hm-motor',['http://172.16.1.238'],'ws://localhost:8083/control'],['http://192.168.10.45/studio',['http://192.168.10.45','http://172.16.1.238'],'ws://192.168.10.45/control']];
for(const [url,origins,want] of cases){const c=vm.createContext({window:{AGX_CONFIG:{control_port:8083,public_origins:origins}},location:new URL(url),URL});vm.runInContext(head,c);assert.equal(c.window.agxControlUrl(),want);}
console.log(JSON.stringify({passed:cases.length,failed:0,commands_sent:0}));
