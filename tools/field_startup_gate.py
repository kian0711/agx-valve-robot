"""Observe existing services only. Never start/stop nodes or access robot APIs."""
import argparse
import json
import subprocess
import time
import datetime
from pathlib import Path
from journal_evidence import read_journal, write_rows

def service_states(plan,expected_root,zero=True):
    states={}
    for unit in plan['services']:
        text=subprocess.check_output(['systemctl','--user','show',unit,'--property=ActiveState,NRestarts,MainPID,ExecStart,ExecMainStartTimestampMonotonic'],text=True)
        item=dict(x.split('=',1) for x in text.splitlines() if '=' in x)
        if item.get('ActiveState')!='active' or int(item.get('MainPID','0'))<=0:
            raise RuntimeError('service not active: '+unit)
        if zero and item.get('NRestarts')!='0':raise RuntimeError('service restarted: '+unit)
        if expected_root not in item.get('ExecStart',''):raise RuntimeError('wrong runtime: '+unit)
        states[unit]=item
    return states

def observe(plan,expected_root,since,seconds=60,output=None,zero=True):
    if seconds<60:raise ValueError('startup stability observation must be at least 60 seconds')
    start=time.monotonic();samples=[];initial=None
    since_us=int(datetime.datetime.fromisoformat(since).timestamp()*1e6)
    directory=Path(output).parent/'journal-captures'/'startup' if output else Path('/tmp/agx-journal-startup')
    while True:
        states=service_states(plan,expected_root,zero)
        signature={u:(x['MainPID'],x['NRestarts']) for u,x in states.items()}
        if initial is None:initial=signature
        elif signature!=initial:raise RuntimeError('PID or restart counter changed')
        rows=read_journal(boot=plan['boot_id'],units=plan['services'],capture_dir=directory,include_tasks=False,require_each=True)
        if output:write_rows(Path(output).with_suffix('.journal.jsonl'),rows)
        missing=set(plan['services'])-{r['_SYSTEMD_USER_UNIT'] for r in rows}
        if missing:raise RuntimeError('startup journal missing units: '+','.join(sorted(missing))+'; query details='+str(directory/'last-collection.json'))
        for row in rows:
            if row['_SYSTEMD_USER_UNIT']=='agx-arm-planning.service' and int(row['__REALTIME_TIMESTAMP'])>=since_us:
                message=str(row['MESSAGE'])
                if 'NameError' in message or 'Traceback (most recent call last)' in message:
                    raise RuntimeError('planning startup exception')
        samples.append({'monotonic_s':time.monotonic(),'states':states,'journal_rows':len(rows)})
        if time.monotonic()-start>=seconds:
            for unit,item in states.items():
                began=int(item.get('ExecMainStartTimestampMonotonic','0'))
                if not any(row['_SYSTEMD_USER_UNIT']==unit and int(row['__MONOTONIC_TIMESTAMP'])>=began for row in rows):
                    raise RuntimeError('current process lifetime has no journal evidence: '+unit+'; see '+str(directory))
            break
        time.sleep(2)
    result={'passed':True,'elapsed_seconds':time.monotonic()-start,'samples':samples,'journal_rows':len(rows),'units':sorted(plan['services'])}
    if output:
        path=Path(output);path.parent.mkdir(parents=True,exist_ok=True)
        write_rows(path.with_suffix('.journal.jsonl'),rows)
        path.write_text(json.dumps(result,indent=2)+'\n')
    return result

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--plan',required=True);parser.add_argument('--root',required=True)
    parser.add_argument('--since',required=True);parser.add_argument('--seconds',type=float,default=60);parser.add_argument('--output',required=True)
    args=parser.parse_args()
    try:
        result=observe(json.loads(Path(args.plan).read_text()),args.root,args.since,args.seconds,args.output)
        print(json.dumps({k:v for k,v in result.items() if k!='samples'}));return 0
    except Exception as exc:
        result={'passed':False,'failures':[type(exc).__name__+': '+str(exc)]}
        Path(args.output).write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result));return 2

if __name__=='__main__':raise SystemExit(main())
