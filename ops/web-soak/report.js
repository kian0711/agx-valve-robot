'use strict';
const fs=require('node:fs');const [input,output]=process.argv.slice(2);const d=JSON.parse(fs.readFileSync(input,'utf8'));
const rows=d.phases.map(p=>`| ${p.name} | ${p.requests} | ${p.success} | ${p.timeouts} | ${p.connectionErrors} | ${p.p95ms??'—'} |`).join('\n');
const m=d.resources;const max=Math.max(...m.map(x=>x.rss))/1048576;const first=m[0].rss/1048576,last=m.at(-1).rss/1048576;
const recovery=d.phases.find(p=>p.name==='recovery'),baseline=d.phases.find(p=>p.name==='baseline');
const report=`# 网页弱网稳定性测试报告\n\n实际时长：${d.durationSeconds.toFixed(1)} 秒。测试方式：本机回放7个真实页面/接口样本，4个客户端；没有向实机执行耐压负载或运动命令。\n\n| 阶段 | 请求数 | 成功 | 超时 | 连接错误 | 成功请求P95毫秒 |\n|---|---:|---:|---:|---:|---:|\n${rows}\n\n故障条件：500–1500ms延迟；128kbit/s限速；20%主动丢连接；60秒完全断网；随后恢复。故障阶段的超时和断连是注入的预期结果，不计为实机故障。\n\n基线成功率：${(100*baseline.success/baseline.requests).toFixed(1)}%；恢复阶段成功率：${(100*recovery.success/recovery.requests).toFixed(1)}%。最高在途请求：${d.peakRequests}。测试程序RSS：起始${first.toFixed(1)}MB，最高${max.toFixed(1)}MB，结束${last.toFixed(1)}MB。该内存是本机测试进程，并非网页浏览器或Jetson内存。\n\n已验证：统一状态组件在故障/挂起超时后移除过期已连接状态，恢复后更新；隐藏页暂停轮询；最多2个状态请求在途。云台模拟请求发送后丢连接时未自动重发，停止按钮仍可用。\n\n确认问题：实际底盘任务页api函数无AbortSignal且不限制并发；隔离复现中3个挂起请求同时存在。结合2.5秒间隔轮询，有请求积压风险。本轮没有修改控制代码。\n\n未覆盖：Jetson最大并发容量、真实弱Wi-Fi/浏览器渲染与解码长跑、会话到期和WebSocket失联下的物理停止时序。设备初始电量7%、可用内存847MB、负载10.74，因此未做实机满载烤机。需要稳定外部供电、空闲测试环境后再做。\n`;
fs.writeFileSync(output,report);console.log(report);
