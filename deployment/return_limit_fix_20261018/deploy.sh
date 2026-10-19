#!/bin/bash
set -euo pipefail
stage=/tmp/return_limit_fix_20261018
live=/home/dog/agx_arm_ws/install/valve_detector/lib/python3.10/site-packages/valve_detector
src=/home/dog/agx_arm_ws/src/agx_arm_ros/src/valve_detector/valve_detector
declare -A expected=(
 [saved_pose.py]=659e6f37203ce45f254df6450f3db028749d3d84de449c1351f770d1228b7b96
 [limit_recovery.py]=029896554dcb10c5c2dc79a31582621e84725d06c4b9fc41e0c4efb149118c60
 [dog_ops_bridge.py]=b73592e6e7f804fb3cc74a07a3ca02b4b63bc61c71276e65b0c8072708172c96
 [arm_ui.py]=5e0a3c42b4b256e4396484277e90d3095b1191e071e49219053523e2ce94cd25
)
declare -A source_expected=(
 [saved_pose.py]=659e6f37203ce45f254df6450f3db028749d3d84de449c1351f770d1228b7b96
 [limit_recovery.py]=6cbc90fb89e471ddf21636359e4842dc9cbb6aac3ef2a2ab6de1cf80bae9ff3e
 [dog_ops_bridge.py]=b73592e6e7f804fb3cc74a07a3ca02b4b63bc61c71276e65b0c8072708172c96
 [arm_ui.py]=6768b904a48f318c6f6928104fdaf4dfa2e5bbd924f11d093bb4cd86a28b4776
)
backup=$(mktemp -d /home/dog/return-limit-fix-XXXXXXXX)
mkdir "$backup/source" "$backup/installed"
echo "Backup: $backup"
for f in saved_pose.py limit_recovery.py dog_ops_bridge.py arm_ui.py; do
  echo "${expected[$f]}  $live/$f" | sha256sum --check --status
  echo "${source_expected[$f]}  $src/$f" | sha256sum --check --status
  cp "$live/$f" "$backup/installed/$f"
  cp "$src/$f" "$backup/source/$f"
  diff -U1 "$src/$f" "$stage/$f" > "$stage/$f.patch" || test "$?" = 1
  patch --dry-run --batch "$src/$f" "$stage/$f.patch"
done
python3 - <<'PY'
import json, math, time, urllib.request
def get(path):
    return json.load(urllib.request.urlopen('http://localhost:8082'+path,timeout=3))
q=[]
for _ in range(15):
    s=get('/api/arm/status');t=s['telemetry']
    assert t['fresh'] and not t['busy'] and not t['holding'] and not t['controller_active']
    assert not s['servo_driver_active'] and not s['saved_pose']['active'] and not t['stop_pending']
    assert len(t['velocity'])>=7 and all(math.isfinite(v) and abs(v)<.1 for v in t['velocity'])
    q.append([t['joints'][f'joint{i}'] for i in range(1,8)])
    time.sleep(.1)
assert all(all(math.isfinite(a[i]) for a in q) and max(a[i] for a in q)-min(a[i] for a in q)<=.0005 for i in range(7))
r=get('/api/dog-ops/recovery')['data']
assert not r['active'] and (r['boot_home']['ready'] or r['boot_home']['phase']=='failed'), 'do not restart while recovery or boot motion is pending'
m=get('/api/hm-motor/status')['data']
assert not m['enable_requested'] and not m['active'] and m['feedback_age_s']<.8 and m['feedback']['state']=='standby'
assert not get('/api/valve/workflow').get('active',False)
print('Idle feedback, boot gate and motor standby verified; no motion requested')
PY
for f in saved_pose.py limit_recovery.py dog_ops_bridge.py arm_ui.py; do
  cmp "$live/$f" "$backup/installed/$f"
  cmp "$src/$f" "$backup/source/$f"
done
for f in saved_pose.py limit_recovery.py dog_ops_bridge.py arm_ui.py; do
  patch --batch "$src/$f" "$stage/$f.patch"
  cp "$stage/$f" "$live/$f"
done
python3 -m py_compile "$live/saved_pose.py" "$live/limit_recovery.py" "$live/dog_ops_bridge.py" "$live/arm_ui.py"
systemctl --user restart agx-web.service
systemctl --user is-active agx-web.service
