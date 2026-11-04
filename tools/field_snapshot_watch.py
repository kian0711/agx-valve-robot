#!/usr/bin/env python3
"""Acceptance-only observer; rollback is the sole mutation and requires --armed."""
import argparse
import datetime
import json
import os
from pathlib import Path
import subprocess
import time
import urllib.request
from field_snapshot_review import review
from journal_evidence import boot_id, parse_journal, read_journal, write_rows


def checkpoint_from(value):
    if isinstance(value, dict):
        if 'snapshot_diagnostics' in value:
            return value['snapshot_diagnostics']
        for child in value.values():
            found = checkpoint_from(child)
            if found is not None:
                return found
    return None


def rollback(base, reason, execute):
    result = {'failed': True, 'reason': reason, 'at': datetime.datetime.now().astimezone().isoformat()}
    session_file = base / 'field-session.json'
    session = json.loads(session_file.read_text())
    session.update(phase='rollback', reason=reason)
    session_file.write_text(json.dumps(session, indent=2) + '\n')
    # Persist failure before rollback may terminate this observer process.
    (base/'snapshot-watch-result.json').write_text(json.dumps(result, indent=2) + '\n')
    if execute:
        with (base/'snapshot-watch-rollback.log').open('a') as output:
            process = subprocess.run(['bash',str(base/'rollback.sh'),'--execute','--field-ready'],
                                     stdout=output, stderr=subprocess.STDOUT)
        result['rollback_exit'] = process.returncode
    (base/'snapshot-watch-result.json').write_text(json.dumps(result, indent=2) + '\n')
    return result


def evaluate_sample(rows,checkpoint,plan,final=False):
    # Historical replay and armed observation use the same validator/reviewer.
    checked=parse_journal('\n'.join(json.dumps(x) for x in rows),
        boot=plan['boot_id'],uid=os.getuid(),units=plan['services'])
    for key in ('stream_id','event_total','wall_ns','monotonic_s','recording_failed','stop_fault_reported'):
        if key not in checkpoint:
            raise ValueError('snapshot checkpoint field missing: '+key)
    if not isinstance(checkpoint['wall_ns'],int) or checkpoint['wall_ns']<=0:
        raise ValueError('invalid snapshot checkpoint wall timestamp')
    if not isinstance(checkpoint['monotonic_s'],(int,float)) or checkpoint['monotonic_s']<=0:
        raise ValueError('invalid snapshot checkpoint monotonic timestamp')
    return review(checked,checkpoint,final=final)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--plan', required=True)
    parser.add_argument('--armed', action='store_true')
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--journal')
    parser.add_argument('--checkpoint')
    parser.add_argument('--output')
    args = parser.parse_args()
    base = Path(args.plan).resolve().parent
    plan = json.loads(Path(args.plan).read_text())
    if args.journal:
        if args.armed:parser.error('offline replay cannot be armed')
        try:
            rows=parse_journal(Path(args.journal).read_text(),boot=plan['boot_id'],uid=os.getuid(),units=plan['services'])
            checkpoint=json.loads(Path(args.checkpoint).read_text()) if args.checkpoint else {}
            result=evaluate_sample(rows,checkpoint,plan,final=True)
        except Exception as exc:
            result={'passed':False,'failures':[type(exc).__name__+': '+str(exc)]}
        if args.output:Path(args.output).write_text(json.dumps(result,indent=2)+'\n')
        print(json.dumps(result));return 0 if result['passed'] else 2
    if args.dry_run or not args.armed:

        print('DRY-RUN: read-only GET /api/arm/status and journal; exact whitelist; any failure ->',base/'rollback.sh')
        return 0
    try:
        if boot_id(Path('/proc/sys/kernel/random/boot_id').read_text())!=boot_id(plan['boot_id']):
            raise RuntimeError('host boot differs from prepared boot')
        token_file=Path(plan['private_config'])/'web-token'
        if token_file.is_symlink() or token_file.stat().st_uid!=os.getuid() or token_file.stat().st_mode&0o777!=0o600:
            raise RuntimeError('invalid observer token permissions')
        token=token_file.read_text().strip()
        if not token:raise RuntimeError('observer token empty')
    except Exception as exc:
        rollback(base,str(exc),execute=True)
        return 2
    while True:
        session=json.loads((base/'field-session.json').read_text())
        if session['phase'] in ('finished','rollback','aborted'):
            break
        try:
            for unit in plan['services']:
                fields=dict(x.split('=',1) for x in subprocess.check_output(
                    ['systemctl','--user','show',unit,'--property=ActiveState,NRestarts,ExecStart'],text=True).splitlines() if '=' in x)
                if fields.get('ActiveState')!='active' or fields.get('NRestarts')!='0':
                    raise RuntimeError('service failed: '+unit)
                if plan['accept_root'] not in fields.get('ExecStart',''):
                    raise RuntimeError('unexpected running version: '+unit)
            request=urllib.request.Request('http://127.0.0.1:8082/api/arm/status',headers={'Authorization':'Bearer '+token})
            with urllib.request.urlopen(request,timeout=5) as response:
                state=json.load(response)
            checkpoint=checkpoint_from(state)
            if checkpoint is None:
                raise RuntimeError('snapshot checkpoint missing')
            if abs(time.time()-checkpoint.get('wall_ns',0)/1e9)>10 or abs(time.monotonic()-checkpoint.get('monotonic_s',0))>10:
                raise RuntimeError('snapshot checkpoint stale or from a different clock/boot')
            rows=read_journal(since=session['started_at'],boot=plan['boot_id'],units=plan['services'],capture_dir=base/'journal-captures'/'snapshot')
            result=evaluate_sample(rows,checkpoint,plan,final=False)
            write_rows(base/'snapshot-watch-journal.jsonl',rows)
            (base/'snapshot-watch-checkpoint.json').write_text(json.dumps(checkpoint,indent=2)+'\n')
            with (base/'snapshot-watch-samples.jsonl').open('a') as output:
                output.write(json.dumps(dict(result,at=datetime.datetime.now().astimezone().isoformat()))+'\n')
            if not result['passed']:
                raise RuntimeError('; '.join(result['failures']))
        except Exception as exc:
            rollback(base,str(exc),execute=True)
            return 2
        time.sleep(1)
    return 0


if __name__=='__main__':
    raise SystemExit(main())
