import importlib.util,sys,math,types
from unittest.mock import patch
NS=types.SimpleNamespace
s=importlib.util.spec_from_file_location('valve_detector.continuous_speed','/tmp/jog_followup/continuous_speed.py');speed=importlib.util.module_from_spec(s);s.loader.exec_module(speed);sys.modules[s.name]=speed
s=importlib.util.spec_from_file_location('valve_detector.followup_candidate','/tmp/jog_followup/continuous_jog.py');m=importlib.util.module_from_spec(s);s.loader.exec_module(m)
# Reproduce the recorded failure: reported velocity points inward while the
# actual target is outward. The position-derived hint must still slow outward.
a={'joint4':2.1326178130118714};hint=speed.position_velocity_hint(['joint4'],[2.140584698762774],a,.02)
assert hint['joint4']>0
scale=speed.directional_scale(a,hint,{'joint4':(-1.01,2.14)})
assert 0<scale<.4,scale
assert speed.directional_scale(a,{'joint4':-.1},{'joint4':(-1.01,2.14)})==1.
print('PASS: recorded outward position target now causes slowdown despite misleading velocity sign; scale=',round(scale,4))
# Verify handshake schedules a pause window; never opens the driver here.
stops=[];zeros=[]
fake=NS(_still_pressed=lambda g:True,_zero_velocity=lambda:zeros.append(True),_stop=stops.append)
future=NS(result=lambda:NS(success=True))
with patch.object(m.time,'monotonic',return_value=10.):m.ContinuousJog._servo_paused_for_start(fake,future,1)
assert fake._servo_resume_at==10.1 and zeros==[True] and not stops
fake._still_pressed=lambda g:False;zeros.clear();m.ContinuousJog._servo_paused_for_start(fake,future,1);assert not zeros
print('PASS: nonblocking 100 ms filter-reset window; released generation cannot resume')
for n in ['/tmp/jog_followup/continuous_jog.py','/tmp/jog_followup/continuous_speed.py']:compile(open(n).read(),n,'exec')
