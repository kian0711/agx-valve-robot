from pathlib import Path
import shutil
src=Path('/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector')
out=Path('/tmp/agx_web_audit')
shutil.copytree(src,out,dirs_exist_ok=True)
def edit(name,old,new):
 p=out/'valve_detector'/name;s=p.read_text();assert old in s,(name,old[:60]);p.write_text(s.replace(old,new,1))
edit('web_camera_valve.py',"    return subprocess.run(['systemctl', '--user', '--no-block', action, MANAGED_UNITS[name]],\n                          capture_output=True, text=True, timeout=15)","""    command = ['systemctl', '--user', '--no-block', action, MANAGED_UNITS[name]]
    try:
        return subprocess.run(command, capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return subprocess.CompletedProcess(command, 1, '', '服务请求失败：'+str(exc))""")
edit('web_arm.py',"            if not self.continuous_ready():", "            aligned, alignment_reason = self._arm_jog_alignment()\n            if not aligned:\n                raise ValueError(alignment_reason)\n            if not self.continuous_ready():")
edit('arm_ui.py','let armPollBusy=false;', 'let armPollBusy=false,armStatusAt=0;')
edit('arm_ui.py',"if(savedPosePending||armPreparation||holding!==null||!armData?.execution_ready)return;", "if(savedPosePending||armPreparation||holding!==null||!armData?.execution_ready||Date.now()-armStatusAt>1200)return;")
edit('arm_ui.py',"if(document.hidden)return;fetch('/api/arm'", "if(document.hidden||Date.now()-armStatusAt>1200)return;fetch('/api/arm'")
edit('arm_ui.py',"armData=await r.json();let t=armData.telemetry||{};", "armData=await r.json();armStatusAt=Date.now();let t=armData.telemetry||{};")
edit('arm_ui.py',"}catch(e){document.querySelectorAll('.armJog,.jointJog,.jointPreview').forEach(b=>b.disabled=true);releaseArm();reportArmUiError(e);}","""}catch(e){armStatusAt=0;const pose=armData?.saved_pose;armData=null;document.querySelectorAll('.armJog,.jointJog,.jointPreview,#previewButton,#teachOn,#teachOff,#restoreMode,#prepareArm,#goValveRecognition,#goValveRotation,#goHandleHorizontal,#goHandleVertical,#goInitial').forEach(b=>b.disabled=true);releaseArm();if(pose?.active&&pose.client===armClient)fetch('/api/arm',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({cmd:'stop',client:armClient}),signal:AbortSignal.timeout(2000)}).catch(()=>{});document.getElementById('armState').textContent='连接中断 · 当前状态未知，等待重新连接';document.getElementById('prepareArmStatus').textContent='状态读取失败，原准备结果已失效';reportArmUiError(e);}""")
edit('xyz_ui.py','pending=false,currentPosition=null,filled=false,dirty=false;', 'pending=false,currentPosition=null,filled=false,dirty=false,lastStatusAt=0;')
edit('xyz_ui.py',"body:JSON.stringify({...data,client})", "body:JSON.stringify({...data,client}),signal:AbortSignal.timeout(3000)")
edit('xyz_ui.py',"if(pending&&!document.hidden)post", "if(pending&&!document.hidden&&Date.now()-lastStatusAt<1200)post")
edit('xyz_ui.py',"const r=await fetch('/api/arm/status',{cache:'no-store'}),d=await r.json(),op=d.xyz_operation;", "const r=await fetch('/api/arm/status',{cache:'no-store',signal:AbortSignal.timeout(2000)});if(!r.ok)throw Error('状态接口 HTTP '+r.status);const d=await r.json(),op=d.xyz_operation;lastStatusAt=Date.now();")
edit('xyz_ui.py',"}catch(err){e('Execute').disabled=e('Preview').disabled=true;", "}catch(err){lastStatusAt=0;currentPosition=null;e('Current').disabled=true;if(pending)post({cmd:'stop'}).catch(()=>{});e('Execute').disabled=e('Preview').disabled=true;")
# Current speed contract uses positive finite inputs and model joint limits, not an old 10 mm/s UI cap.
p=out/'test/test_xyz_move.py';s=p.read_text().replace("for speed in (0,11,float('nan')):","for speed in (0,-1,True,float('inf'),float('nan')):");s=s.replace('        _,duration,_=xyz_target',"        _,fast_duration,_=xyz_target([0,0,0],[0,0,0,1],[11,0,0],11)\n        self.assertEqual(fast_duration,1)\n        _,duration,_=xyz_target",1);p.write_text(s)
p=out/'test/test_point_valve.py';s=p.read_text().replace("('speed_mm_s',11)","('speed_mm_s',0)").replace('lambda:base','lambda **kwargs:base');p.write_text(s)
for p in (out/'valve_detector').glob('*.py'):compile(p.read_text(),str(p),'exec')
print('Audit candidate compiled')
