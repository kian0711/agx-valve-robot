#!/usr/bin/env python3
"""Offline journal review. Does not contact services or send motion commands."""
import argparse
import json
import os
from journal_evidence import parse_journal
from pathlib import Path
from agx_studio_common.snapshot_acceptance import SnapshotReview


def review(journal, checkpoint, final=True):
    journal = list(journal)
    records = []
    malformed = []
    for row in journal:
        message = row.get('MESSAGE', '')
        if isinstance(message, list):
            message = bytes(message).decode('utf-8', 'replace')
        for prefix, kind in [('SNAPSHOT_EVENT ', 'snapshot'),
                             ('SNAPSHOT_DIAGNOSTIC ', 'trace'), ('STOP_CHAIN ', 'motion')]:
            if prefix not in message:
                continue
            try:
                value, _ = json.JSONDecoder().raw_decode(message.split(prefix, 1)[1])
                value['record_type'] = kind
                if kind == 'motion':
                    if value.get('event') not in ('driver_execution_started', 'planning_execution_started', 'feedback_standstill'):
                        break
                    value['monotonic_s'] = value['monotonic_ns'] / 1e9
                if kind == 'trace':
                    value['complete_traceback'] = ('Traceback (most recent call last)' in message
                        and value['exception_type'] + ': ' + value['reason'] in message)
                if value.get('monotonic_s', 0) <= checkpoint.get('monotonic_s', float('inf')):
                    records.append(value)
            except (ValueError, KeyError, TypeError):
                malformed.append('invalid snapshot/motion journal record')
            break
    state = SnapshotReview()
    if not journal:
        state.fail("journal evidence empty")
    for value in sorted(records, key=lambda x: x.get('monotonic_s', float('-inf'))):
        state.ingest(value)
    state.ingest(dict(checkpoint, record_type='checkpoint'))
    for failure in malformed:
        state.fail(failure)
    result = state.finish(final=final)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--journal', required=True)
    parser.add_argument('--checkpoint', required=True)
    parser.add_argument('--output', required=True)
    parser.add_argument('--boot-id')
    args = parser.parse_args()
    try:
        journal = parse_journal(Path(args.journal).read_text(),boot=args.boot_id,uid=os.getuid())
        result = review(journal, json.loads(Path(args.checkpoint).read_text()))
    except Exception as exc:
        result = {'passed':False,'failures':[type(exc).__name__+': '+str(exc)]}
    Path(args.output).write_text(json.dumps(result, indent=2, ensure_ascii=False) + '\n')
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result['passed'] else 2


if __name__ == '__main__':
    raise SystemExit(main())
