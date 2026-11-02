'use strict';
const fs=require('node:fs');const [input,output]=process.argv.slice(2);const d=JSON.parse(fs.readFileSync(input,'utf8')),r=d.resources;
const min=k=>Math.min(...r.map(x=>x[k]).filter(x=>typeof x==='number')),max=k=>Math.max(...r.map(x=>x[k]).filter(x=>typeof x==='number'));
const table=d.phases.map(p=>`| ${p.phase} | ${p.clients} | ${p.requests} | ${p.ok} | ${JSON.stringify(p.outcomes)} | ${p.p95ms??'—'} |`).join('\n');
const recovery=d.phases.find(x=>x.phase==='recovery');
const report=`# 实机网页后端只读耐压报告\n\n持续 ${d.durationSeconds} 秒，最大在途请求 ${d.maxConcurrent}。保护停止原因：${d.stopReasons.length?d.stopReasons.join('；'):'无'}。所有请求均为固定本机后端路径的GET，没有控制请求。\n\n| 阶段 | 客户端数 | 请求数 | 成功 | 结果分布 | 成功P95毫秒 |\n|---|---:|---:|---:|---|---:|\n${table}\n\n网页进程RSS：${r[0].webRSSMB} → ${r.at(-1).webRSSMB} MB，最高 ${max('webRSSMB')} MB；最高有效温度 ${max('maxTemperatureC').toFixed(1)}℃；最低可用内存 ${min('availableMB')} MB；线程数 ${min('threads')}–${max('threads')}。服务PID ${r[0].pid} → ${r.at(-1).pid}，重启计数 ${r[0].restarts} → ${r.at(-1).restarts}。\n\n恢复阶段：${recovery.requests?`${recovery.ok}/${recovery.requests} 请求成功`:`未执行，测试提前结束`}。短超时与主动断开阶段是人为故障注入；暂停阶段不发送压测请求，但保留低频健康检查。延迟统计仅包含成功请求，不等于相机端到端延迟。\n\n本轮在用户确认外部供电后执行；不是最大吞吐量、真实无线网故障或完整浏览器烤机。温度和内存由后台采样，未验证极端高温或物理断线下的停车时序；不属于实物运动验收。\n`;
fs.writeFileSync(output,report);console.log(report);
