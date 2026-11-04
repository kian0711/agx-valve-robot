#!/usr/bin/env bash
set -euo pipefail
if [[ " $* " == *" --execute "* ]]; then
 # Observer cleanup is best effort: absent/corrupt diagnostic files cannot block restoration.
 python3 -B - "$(dirname -- "${BASH_SOURCE[0]}")" <<'CHECK' || true
import sys,json,os,signal
from pathlib import Path
base=Path(sys.argv[1])
try:
 session_file=base/'field-session.json'
 if session_file.exists():
  session=json.loads(session_file.read_text());session['phase']='rollback'
  session_file.write_text(json.dumps(session)+'\n')
except Exception as exc:
 print('Rollback observer session cleanup unavailable: '+str(exc),file=sys.stderr)
try:
 pid_file=base/'snapshot-watch-pid.json'
 if pid_file.exists():
  pid=json.loads(pid_file.read_text())['pid'];cmd=Path('/proc')/str(pid)/'cmdline'
  if cmd.exists() and b'field_snapshot_watch.py' in cmd.read_bytes():os.kill(pid,signal.SIGTERM)
except Exception as exc:
 print('Rollback observer PID cleanup unavailable: '+str(exc),file=sys.stderr)
CHECK
fi
exec python3 -B "$(dirname -- "${BASH_SOURCE[0]}")/accept-control.py" rollback "$@"
