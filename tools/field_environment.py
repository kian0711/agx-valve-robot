"""Read-only acceptance prerequisites. No robot commands, no service changes."""
import argparse
import datetime
import json
import os
import socket
import subprocess
import time
from pathlib import Path
import urllib.request
from journal_evidence import boot_id,current_boot,read_journal

def check(plan,since,capture_dir=None):
    if current_boot()!=boot_id(plan['boot_id']):raise RuntimeError('host rebooted; prepare again')
    sync=subprocess.check_output(['timedatectl','show','-p','NTPSynchronized','--value'],text=True).strip()
    if sync!='yes':raise RuntimeError('system wall clock is not synchronized')
    a=time.time()-time.monotonic();time.sleep(.1);b=time.time()-time.monotonic()
    if abs(a-b)>.1:raise RuntimeError('wall/monotonic clock discontinuity')
    rows=read_journal(since=since,boot=plan['boot_id'],units=plan['services'],capture_dir=capture_dir)
    missing=set(plan['services'])-{x['_SYSTEMD_USER_UNIT'] for x in rows}
    if missing:raise RuntimeError('journal permission/source gap: '+','.join(sorted(missing)))
    ports={}
    for port in (8082,8083):
        with socket.create_connection(('127.0.0.1',port),timeout=3):ports[str(port)]='TCP reachable'
    with urllib.request.urlopen('http://127.0.0.1:8082/dog-ops',timeout=5) as response:
        body=response.read();status=response.status
    if status!=200 or not body:raise RuntimeError('web page empty or not HTTP 200')
    return {'passed':True,'at':datetime.datetime.now().astimezone().isoformat(),
        'boot_id':current_boot(),'uid':os.getuid(),'ntp_synchronized':True,
        'clock_offset_change_seconds':abs(a-b),'journal_rows':len(rows),
        'journal_units':sorted({x['_SYSTEMD_USER_UNIT'] for x in rows}),
        'ports':ports,'web_status':status,'web_bytes':len(body),
        'tunnel_note':'Client must independently verify localhost:8082 AND localhost:8083; remote TCP is not tunnel proof.'}

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--plan',required=True);parser.add_argument('--since',required=True);parser.add_argument('--output',required=True)
    args=parser.parse_args()
    try:result=check(json.loads(Path(args.plan).read_text()),args.since,Path(args.output).parent/'journal-captures'/'environment')
    except Exception as exc:result={'passed':False,'failures':[type(exc).__name__+': '+str(exc)]}
    Path(args.output).write_text(json.dumps(result,indent=2)+'\n');print(json.dumps(result));return 0 if result['passed'] else 2

if __name__=='__main__':raise SystemExit(main())
