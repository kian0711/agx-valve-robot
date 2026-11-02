const assert=require('node:assert/strict');const {summaries}=require('./status.js');
const value=(rows,name)=>rows.find(r=>r[0]===name);
let s=summaries(null,null);assert.equal(value(s,'电量')[1],'未知');assert.equal(value(s,'机械臂执行')[1],'未就绪');
s=summaries({execution_ready:true,telemetry:{fresh:false}},{connected:true,battery_percent:0,running:false});assert.equal(value(s,'机械臂执行')[1],'未就绪');assert.equal(value(s,'电量')[2],'bad');assert.equal(value(s,'地图定位')[1],'未启动');
s=summaries({execution_ready:true,telemetry:{fresh:true},limit_recovery:{phase:'failed',message:'历史或当前需核验'}},{connected:true,battery_percent:50});assert.equal(value(s,'机械臂执行')[1],'后端报告就绪');assert.equal(value(s,'限位恢复记录')[2],'bad');
for(const b of [null,'20',NaN,101,-1])assert.equal(value(summaries(null,{connected:true,battery_percent:b}),'电量')[1],'未知');
console.log('PASS: unknown/offline telemetry, low battery, readiness freshness and retained conflicting diagnostics');
