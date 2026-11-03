(()=>{
 const anchor=document.getElementById('prepareArmStatus');if(!anchor||document.getElementById('armRecoveryHelp'))return;
 const panel=document.createElement('section');panel.id='armRecoveryHelp';panel.setAttribute('aria-labelledby','armRecoveryHelpTitle');
 panel.innerHTML=`<style>#armRecoveryHelp{margin:12px 0;padding:14px!important;border:1px solid #dfe3e7;border-left:3px solid #b8262d;border-radius:4px;background:#fafbfc;font-size:13px;line-height:1.7}#armRecoveryHelp h3{margin:0 0 8px;font-size:15px;color:#272d35}#armRecoveryHelp ol{padding-left:22px;margin:8px 0}#armRecoveryHelp li{margin:7px 0}#armRecoveryHelp .recovery-warning{padding:10px 12px;background:#fff5e8;color:#784e12;border-radius:3px;margin-top:10px}#armRecoveryHelp .recovery-status{margin:8px 0;color:#525b66}#armRecoveryHelp button{min-height:40px;margin-top:6px}</style>
 <h3 id="armRecoveryHelpTitle">失能／拖动后超限：如何恢复并回初始位置</h3>
 <p class="recovery-status" id="armRecoveryHelpState" role="status">等待读取机械臂状态…</p>
 <ol><li><strong>先做好现场准备。</strong>停止拖动，用可靠支撑承托机械臂，手离开关节夹点；确认运动范围无人、底盘停稳、急停可用。</li>
 <li><strong>先恢复控制，再回位。</strong>驱动正常、停止已确认时，点击一次「一键恢复控制」，等待受控向内对齐完成。确认页面显示：驱动正常、模式 1、规划就绪、恢复完成。期间不要同时点使能、失能或继续拖动。</li>
 <li><strong>回到开机初始位置。</strong>控制恢复后，点击常用位置中的「一键回到初始位置」，等待「已核验到达初始位置」。旧任务不会自动继续。</li></ol>
 <div class="recovery-warning"><strong>如果显示「急停」「停止尚未确认」或恢复失败：</strong>不要反复点使能或位置按钮。若实体急停被按下，先确认现场安全再解除；若未按实体急停，或解除后仍未恢复，需要协助核验驱动、停止回执并进行受控恢复。<strong>失能／拖动后同时超限与急停的完整一键恢复，目前尚未验证可靠。</strong>不能以清除提示或服务启动代替实际到位确认。</div>
 <button type="button" id="locateRecoveryControl">定位「一键恢复控制」按钮</button>`;
 anchor.insertAdjacentElement('afterend',panel);
 document.getElementById('locateRecoveryControl').onclick=()=>{const b=document.getElementById('recoverControl');if(b){b.scrollIntoView({behavior:'smooth',block:'center'});b.focus({preventScroll:true});}};
 let last='';function refresh(){const s=typeof armData!=='undefined'?armData:null,t=s?.telemetry;let text;
 if(!t?.fresh)text='当前：反馈未就绪或已过期，请先确认连接；不能据此判断恢复成功。';
 else if(t.arm_status===1||t.stop_pending)text='当前：急停或停止尚未确认，请按下方橙色说明处理，不要重复提交运动。';
 else if(t.error||t.arm_status!==0)text='当前：驱动状态需要检查，暂不要提交回位。';
 else if(s.execution_ready&&s.boot_home?.ready&& !s.jog_reason)text='当前：控制已就绪；需要回开机初始位置时，继续第 3 步。';
 else text='当前：控制尚未完全就绪，请查看上方具体原因，先完成第 2 步。';
 if(text!==last){document.getElementById('armRecoveryHelpState').textContent=text;last=text;}}
 refresh();const timer=setInterval(()=>{if(!document.hidden)refresh();},1000);window.addEventListener('pagehide',()=>clearInterval(timer),{once:true});
})();
