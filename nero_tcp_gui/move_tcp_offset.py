"""Supervised base-frame TCP offset through the guarded bridge."""
import argparse
import json
import math
import queue
import time
from app import SSHBridge

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--x-mm',type=float)
    parser.add_argument('--axis',choices=['x','y','z'])
    parser.add_argument('--offset-mm',type=float)
    parser.add_argument('--target-mm',type=float,help='Absolute coordinate for resuming an interrupted offset')
    parser.add_argument('--execute',action='store_true')
    args=parser.parse_args()
    if args.x_mm is not None:
        if args.axis is not None or args.offset_mm is not None:raise ValueError('Use x-mm or axis/offset-mm, not both')
        axis,offset='x',args.x_mm
    else:
        if args.axis is None or (args.offset_mm is None)==(args.target_mm is None):raise ValueError('Specify axis and exactly one of offset-mm or target-mm')
        axis,offset=args.axis,args.offset_mm
    if offset is not None and (not math.isfinite(offset) or not 0<abs(offset)<=500):
        raise ValueError('Offset must be finite and within 500 mm')
    if args.target_mm is not None and (not math.isfinite(args.target_mm) or abs(args.target_mm)>1000):raise ValueError('Invalid absolute coordinate')
    axis_index='xyz'.index(axis)
    events=queue.Queue();bridge=SSHBridge(events);latest=None;moving=False
    bridge.start('192.168.10.45','dog','/home/dog/agx_arm_ws')
    bridge.send({'cmd':'client_watchdog'})
    def next_event(timeout):
        nonlocal latest
        deadline=time.monotonic()+timeout
        while time.monotonic()<deadline:
            bridge.send({'cmd':'client_heartbeat'})
            try:event=events.get(timeout=.15)
            except queue.Empty:continue
            kind=event.get('type')
            if kind=='telemetry':
                latest=event
                if moving and (not event.get('fresh') or event.get('error')!=0):
                    raise RuntimeError('Real feedback stale or faulted during execution')
            elif kind in ('error','stopped','disconnected'):
                raise RuntimeError(str(event))
            yield event
        raise TimeoutError('Bridge operation timed out')
    def wait(kind,seconds,seq=None):
        for event in next_event(seconds):
            if event.get('type')==kind and (seq is None or event.get('seq')==seq):
                if event.get('ok') is False:raise RuntimeError(event.get('message','Bridge rejected operation'))
                return event
    def fresh_ready(seconds=10):
        for event in next_event(seconds):
            if event.get('type')=='telemetry' and event.get('fresh') and event.get('moveit') and event.get('arm_jog_ready') and not event.get('busy') and not event.get('controller_active'):
                return event
    def confirm_stationary_target(target):
        # Check actual pose and ALL joint positions, independent of quantized
        # motor velocity noise. This applies only after controller completion.
        anchor=None;stable_since=None
        for event in next_event(4):
            if event.get('type')!='telemetry':continue
            if not event.get('fresh') or event.get('error')!=0 or event.get('controller_active') or event.get('stop_pending'):
                anchor=None;stable_since=None;continue
            gap=math.dist(event['p'],target['p'])
            dot=abs(sum(a*b for a,b in zip(event['q'],target['q'])))
            angle=2*math.acos(min(1.,dot))
            joints={k:v for k,v in event['joints'].items() if k.startswith('joint')}
            if gap>.0005 or angle>math.radians(.25) or len(joints)!=7:
                anchor=None;stable_since=None;continue
            if anchor is None or any(abs(joints[k]-anchor[k])>.001 for k in joints):
                anchor=joints;stable_since=time.monotonic();continue
            if time.monotonic()-stable_since>=.8:return True
        return False
    try:
        initial=fresh_ready()
        origin=list(initial['p']);orientation=list(initial['q'])
        if args.target_mm is not None:offset=args.target_mm-origin[axis_index]*1000
        if not 0<abs(offset)<=500:raise ValueError('Remaining offset outside supported range')
        count=math.ceil(abs(offset)/30)
        targets=[]
        for i in range(count):
            position=list(origin);position[axis_index]+=offset/1000*(i+1)/count
            targets.append({'p':position,'q':orientation})
        print(json.dumps({'origin_mm':[v*1000 for v in origin],'target_mm':[v*1000 for v in targets[-1]['p']],'frame':'base_link','segments':count}),flush=True)
        if not args.execute and count>1:
            raise ValueError('Multi-segment preview requires a new actual start at each segment; preview individual segments instead')
        for index,target in enumerate(targets,1):
            current=fresh_ready()
            seconds=max(.5,math.dist(current['p'],target['p'])/.005)
            bridge.send({'cmd':'plan','seq':index,'target':target,'duration_s':seconds})
            plan=wait('plan',18,index)
            print(json.dumps({'segment':index,'plan':plan}),flush=True)
            bridge.send({'cmd':'check_execute','seq':index})
            wait('execute_check',5)
            if not args.execute:return 0
            moving=True
            bridge.send({'cmd':'execute','seq':index})
            try:
                result=wait('execute',seconds+25)
            except RuntimeError as exc:
                if '15 秒内未确认真实末端到位' not in str(exc) or not confirm_stationary_target(target):raise
                result={'ok':True,'message':'控制器已完成；真实 TCP 和七关节位置连续停稳确认到位'}
            moving=False
            print(json.dumps({'segment':index,'result':result}),flush=True)
        final=fresh_ready()
        delta=[(final['p'][i]-origin[i])*1000 for i in range(3)]
        error=math.dist(final['p'],targets[-1]['p'])*1000
        dot=abs(sum(a*b for a,b in zip(final['q'],orientation)))
        orientation_error=math.degrees(2*math.acos(min(1.,dot)))
        if error>3 or orientation_error>1:raise RuntimeError('Measured endpoint outside verification tolerance')
        print(json.dumps({'ok':True,'actual_mm':[v*1000 for v in final['p']],'delta_mm':delta,'position_error_mm':error,'orientation_error_deg':orientation_error}),flush=True)
        return 0
    except Exception as exc:
        try:bridge.send({'cmd':'stop'})
        except Exception:pass
        print(json.dumps({'ok':False,'error':str(exc),'last_feedback':latest}),flush=True)
        return 1
    finally:bridge.close()

if __name__=='__main__':raise SystemExit(main())
