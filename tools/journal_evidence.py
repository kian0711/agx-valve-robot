"""Read-only journal evidence validation, shared by acceptance tools."""
import json
import os
import subprocess
import uuid
import shlex
import time
from pathlib import Path

class EvidenceError(ValueError):
    pass

def boot_id(value):
    try:
        return uuid.UUID(str(value).strip()).hex
    except (ValueError, AttributeError) as exc:
        raise EvidenceError('invalid boot ID') from exc

def current_boot():
    return boot_id(Path('/proc/sys/kernel/random/boot_id').read_text())

def parse_journal(raw, *, boot=None, uid=None, units=None):
    rows=[]
    observed_boot=None
    for number,line in enumerate(raw.splitlines(),1):
        if not line.strip():
            continue
        try:
            row=json.loads(line)
        except (ValueError,TypeError) as exc:
            raise EvidenceError('invalid journal JSON at line '+str(number)) from exc
        if not isinstance(row,dict):
            raise EvidenceError('journal row is not an object')
        if units and not (row.get('_SYSTEMD_USER_UNIT') in units or
                str(row.get('_SYSTEMD_USER_UNIT','')).startswith(('agx-return-initial-pose@','agx-prepare-planning@'))):
            continue
        for key in ('MESSAGE','_BOOT_ID','_UID','__REALTIME_TIMESTAMP','__MONOTONIC_TIMESTAMP','_SYSTEMD_USER_UNIT'):
            if key not in row:
                raise EvidenceError('journal field missing: '+key)
        row_boot=boot_id(row['_BOOT_ID'])
        if observed_boot is None:observed_boot=row_boot
        elif row_boot!=observed_boot:raise EvidenceError('mixed boots in journal')
        if boot and row_boot!=boot_id(boot):
            raise EvidenceError('journal belongs to another boot')
        if uid is not None and str(row['_UID'])!=str(uid):
            raise EvidenceError('journal belongs to another UID')
        for key in ('__REALTIME_TIMESTAMP','__MONOTONIC_TIMESTAMP'):
            try:
                if int(row[key])<=0:raise ValueError()
            except (ValueError,TypeError) as exc:
                raise EvidenceError('invalid journal timestamp: '+key) from exc
        if not isinstance(row['MESSAGE'],(str,list)):
            raise EvidenceError('invalid journal MESSAGE')
        rows.append(row)
    if not rows:
        raise EvidenceError('journal evidence empty after unit/boot/UID filtering')
    return rows

def capture(command, directory, label):
    directory=Path(directory);directory.mkdir(parents=True,exist_ok=True,mode=0o700)
    stem=directory/(str(time.time_ns())+'-'+label)
    try:
        result=subprocess.run(command,text=True,capture_output=True,check=False)
        stdout=result.stdout;stderr=result.stderr;code=result.returncode
    except OSError as exc:
        stdout='';stderr=str(exc);code=-1
    for suffix,value in [('.stdout',stdout),('.stderr',stderr)]:
        target=Path(str(stem)+suffix)
        with target.open('w') as stream:
            stream.write(value);stream.flush();os.fsync(stream.fileno())
        target.chmod(0o600)
    metadata={'command':command,'shell_command':shlex.join(command),'returncode':code,
              'stdout':str(stem)+'.stdout','stderr':str(stem)+'.stderr'}
    target=Path(str(stem)+'.command.json');target.write_text(json.dumps(metadata,indent=2)+'\n');target.chmod(0o600)
    if code:
        raise EvidenceError('journal command failed: '+shlex.join(command)+'; stderr='+repr(stderr)+'; saved='+str(stem))
    return stdout,stderr,stem


def read_journal(*, since=None, until=None, boot=None, uid=None, units=None, capture_dir=None, include_tasks=True, require_each=True):
    boot=current_boot() if boot is None else boot_id(boot)
    uid=os.getuid() if uid is None else uid
    if not units:raise EvidenceError('explicit journal service units required')
    directory=Path(capture_dir) if capture_dir else Path('/tmp/agx-journal-evidence')
    names=list(dict.fromkeys(units))
    if include_tasks:
        # Discover completed transient units too; list-units alone loses unloaded oneshots.
        command=['journalctl','-b','-F','_SYSTEMD_USER_UNIT','--no-pager']
        raw,stderr,stem=capture(command,directory,'unit-discovery')
        names += [name for name in raw.splitlines() if name.startswith(('agx-return-initial-pose@','agx-prepare-planning@')) and name not in names]
    rows=[];empty=[]
    for unit in names:
        command=['journalctl','_SYSTEMD_USER_UNIT='+unit,'_BOOT_ID='+boot,'-b','--no-pager','-o','json']
        if since:command.extend(['--since',since])
        if until:command.extend(['--until',until])
        raw,stderr,stem=capture(command,directory,unit.replace('/','_'))
        try:
            values=parse_journal(raw,boot=boot,uid=uid,units=[unit])
        except EvidenceError as exc:
            # An unused core unit may have no events in a historical motion interval.
            # Each absent source is still reported; no all-empty result is accepted.
            if not raw.strip():
                if require_each and unit in units:
                    raise EvidenceError('journal evidence empty; command='+shlex.join(command)+'; stderr='+repr(stderr)+'; saved='+str(stem)) from exc
                empty.append({'command':shlex.join(command),'stderr':stderr,'saved':str(stem),'unit':unit})
                continue
            raise EvidenceError(str(exc)+'; command='+shlex.join(command)+'; stderr='+repr(stderr)+'; saved='+str(stem)) from exc
        rows.extend(values)
    (directory/'last-collection.json').write_text(json.dumps({'rows':len(rows),'empty_sources':empty,'units':names,'boot_id':boot},indent=2)+'\n')
    if not rows:
        raise EvidenceError('journal evidence empty; '+json.dumps(empty,ensure_ascii=False))
    return sorted(rows,key=lambda row:int(row['__REALTIME_TIMESTAMP']))


def write_rows(path,rows):
    Path(path).write_text(''.join(json.dumps(row,ensure_ascii=False)+'\n' for row in rows))
