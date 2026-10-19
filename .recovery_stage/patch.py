from pathlib import Path
p=Path('.recovery_stage/web_camera_valve.py')
s=p.read_text(encoding='utf-8')
s=s.replace("['systemctl', '--user', action, MANAGED_UNITS[name]]", "['systemctl', '--user', '--no-block', action, MANAGED_UNITS[name]]",1)
p.write_text(s,encoding='utf-8')
p=Path('.recovery_stage/arm_ui.py');s=p.read_text(encoding='utf-8')
s=s.replace("  let s=await request('/api/arm/status');\n", "  let s=await request('/api/arm/status');\n  if(s.execution_ready){note('准备完成 · 当前已就绪');return;}\n",1)
start=s.index('  const teachSerial=s.teach_result_serial;')
end=s.index('  const enableSerial=s.enable_result_serial;',start)
block=s[start:end]
s=s[:start]+"  if(s.teach_active||s.teach_pending||!s.control_mode_fresh||s.control_mode!==1){\n"+block+"  }else{note('2/5 当前已是正常控制模式，保留现有对齐状态');}\n"+s[end:]
s=s.replace("  note('4/5 启动规划服务…');await request('/api/arm',{cmd:'moveit'});", "  s=await request('/api/arm/status');\n  if(!s.telemetry?.moveit){note('4/5 启动规划服务…');await request('/api/arm',{cmd:'moveit'});}",1)
s=s.replace("if(predicate(s))return s;await new Promise", "if(predicate(s))return s;if(label.startsWith('5/5'))note(label+' '+(s.jog_reason||s.event?.message||'等待规划反馈'));await new Promise",1)
p.write_text(s,encoding='utf-8')
print('Patched nonblocking service requests and state-aware prepare flow')
