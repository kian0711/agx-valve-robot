"""Read-only collection; only --armed plus --plan may dispatch rollback."""
import argparse
import json
from pathlib import Path
from journal_evidence import read_journal, parse_journal, write_rows

UNITS=['agx-web.service','agx-arm-driver.service','agx-arm-servo.service','agx-arm-planning.service']

def collect(rows):
    events=[]
    for row in rows:
        message=row['MESSAGE']
        if isinstance(message,list):message=bytes(message).decode('utf-8','replace')
        if 'STOP_CHAIN ' not in message:continue
        try:
            trace,_=json.JSONDecoder().raw_decode(message.split('STOP_CHAIN ',1)[1])
            if not isinstance(trace,dict) or not trace.get('event') or not isinstance(trace.get('monotonic_ns'),int):
                raise ValueError('missing stop-chain event/timestamp')
        except (ValueError,TypeError) as exc:
            raise ValueError('malformed STOP_CHAIN evidence') from exc
        events.append(dict(trace,journal_realtime_us=row['__REALTIME_TIMESTAMP'],unit=row['_SYSTEMD_USER_UNIT']))
    if not events:raise ValueError('STOP_CHAIN evidence empty')
    return events

def main():
    parser=argparse.ArgumentParser()
    for name in ('since','until','output'):parser.add_argument('--'+name,required=True)
    for name in ('plan','checkpoint','journal','boot-id'):parser.add_argument('--'+name)
    parser.add_argument('--armed',action='store_true')
    args=parser.parse_args()
    if args.journal and args.armed:parser.error('offline replay cannot be armed')
    out=Path(args.output);out.mkdir(parents=True,exist_ok=True,mode=0o700)
    result={'passed':False,'failures':[]};count=0
    try:
        checkpoint=json.loads(Path(args.checkpoint).read_text()) if args.checkpoint else None
        plan=json.loads(Path(args.plan).read_text()) if args.plan else {}
        boot=args.boot_id or plan.get('boot_id')
        cutoff='@'+str(checkpoint['wall_ns']/1e9) if checkpoint else args.until
        if args.journal:
            import os
            rows=parse_journal(Path(args.journal).read_text(),boot=boot,uid=os.getuid(),units=UNITS)
        else:rows=read_journal(since=args.since,until=cutoff,boot=boot,units=UNITS,capture_dir=out/'journal-captures')
        write_rows(out/'journal.jsonl',rows)
        events=collect(rows);count=len(events)
        (out/'stop-chain.json').write_text(json.dumps(events,indent=2,ensure_ascii=False)+'\n')
        if checkpoint is None:raise ValueError('snapshot checkpoint not supplied')
        from field_snapshot_review import review
        result=review(rows,checkpoint,final=True)
    except Exception as exc:
        result={'passed':False,'failures':[type(exc).__name__+': '+str(exc)]}
    (out/'snapshot-review.json').write_text(json.dumps(result,indent=2,ensure_ascii=False)+'\n')
    print(json.dumps(dict(result,events=count,output=str(out),physical_standstill_requires_operator=True),ensure_ascii=False))
    if not result['passed']:
        if args.plan and args.armed:
            from field_snapshot_watch import rollback
            rollback(Path(args.plan).resolve().parent,'; '.join(result['failures']),execute=True)
        return 2
    return 0

if __name__=='__main__':raise SystemExit(main())
