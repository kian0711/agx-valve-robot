#!/bin/bash
set -euo pipefail
stage=/tmp/release_stop_20261018
live=/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector
src=/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector
backup=$(mktemp -d /home/dog/release-stop-backup-XXXXXXXX)
echo "Backup: $backup"
mkdir "$backup/source" "$backup/installed"
for f in continuous_jog.py web_arm.py arm_ui.py; do
  cp "$src/$f" "$backup/source/$f"
  cp "$live/$f" "$backup/installed/$f"
  diff -U1 --label "$f" --label "$f" "$live/$f" "$stage/$f" > "$stage/$f.patch" || test "$?" = 1
  patch --dry-run --batch "$src/$f" "$stage/$f.patch"
done
# Refuse reload if either actuator is active, or feedback is unavailable.
python3 - <<'PY'
import json, math, time, urllib.request
def get(path):
    return json.load(urllib.request.urlopen('http://localhost:8082'+path,timeout=3))
samples=[]
for _ in range(20):
    a=get('/api/arm/status'); t=a['telemetry']
    assert t['fresh'] and not t['busy'] and not t['holding'] and not t['controller_active']
    assert not a['servo_driver_active'] and len(t['velocity'])>=7
    assert all(math.isfinite(v) and abs(v)<.1 for v in t['velocity'])
    samples.append([t['joints'][f'joint{i}'] for i in range(1,8)])
    time.sleep(.1)
assert all(all(math.isfinite(s[i]) for s in samples) and max(s[i] for s in samples)-min(s[i] for s in samples)<=.0005 for i in range(7))
m=get('/api/hm-motor/status')['data']
assert not m['enable_requested'] and not m['active'] and m['feedback']['state']=='standby' and m['feedback_age_s']<.8
print('Read-only safety precheck passed')
PY
for f in continuous_jog.py web_arm.py arm_ui.py; do
  cmp "$live/$f" "$backup/installed/$f"
  cmp "$src/$f" "$backup/source/$f"
done
for f in continuous_jog.py web_arm.py arm_ui.py; do
  patch --batch "$src/$f" "$stage/$f.patch"
  cp "$stage/$f" "$live/$f"
done
python3 -m py_compile "$live/continuous_jog.py" "$live/web_arm.py" "$live/arm_ui.py" "$src/continuous_jog.py" "$src/web_arm.py" "$src/arm_ui.py"
systemctl --user restart agx-web.service
systemctl --user is-active agx-web.service
