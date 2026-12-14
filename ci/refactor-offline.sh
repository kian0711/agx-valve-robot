#!/usr/bin/env bash
# From the project root under the shared writer lease: bash ci/refactor-offline.sh
# Jetson integration checks. Do not deploy the temporary install or launch nodes.
set -eo pipefail
umask 077
export PYTHONDONTWRITEBYTECODE=1
python3 tools/project_entry.py assert-lease
python3 tools/check_workspace.py

p=src/agx_arm_ros/src
t=$p/agx_task_workflow
w=$p/agx_studio_web
d=$(mktemp -d runtime-private/refactor-check-XXXXXXXX)
echo "Logs: $d"
builddir=$(mktemp -d /tmp/agx-package-XXXXXXXX)
echo "$builddir" | tee "$d/work"
git rev-parse HEAD > "$d/revision"
git status --short > "$d/before"

unset PYTHONOPTIMIZE PYTEST_ADDOPTS PYTEST_PLUGINS
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 AGX_MODE=production ROS_LOCALHOST_ONLY=1
source /opt/ros/humble/setup.bash
export CMAKE_BUILD_PARALLEL_LEVEL=2 MAKEFLAGS="-j2"
packages=(
    agx_arm_bridge agx_arm_ctrl agx_studio_common agx_studio_web
    agx_chassis_bridge agx_task_workflow valve_detector valve_perception
)

# A dirty file can change while both HEAD and git status stay identical.
# Include untracked package inputs and the test harness. Keep hashes private.
record_refactor_inputs() {
    local inputs=("${packages[@]}" agx_arm_description agx_arm_moveit agx_arm_msgs)
    find "${inputs[@]/#/$p/}" test_support deploy/web-login/*.py \
        ci/refactor-offline.sh tools/test_arm_feedback_contract.py \
        docs/interfaces.v1.json docs/interfaces.arm-feedback.v1.1.json \
        -type d \( -name __pycache__ -o -name .pytest_cache \) -prune -o \
        -type f ! -name '*.pyc' ! -name '*.before-*' ! -name '*.before_*' -print0 |
        LC_ALL=C sort -z | xargs -0 -r sha256sum --
}
record_refactor_inputs > "$d/inputs.sha256"
colcon --log-base "$builddir/log" build --base-paths "$p" \
    --packages-up-to "${packages[@]}" --build-base "$builddir/build" \
    --install-base "$builddir/install" --executor sequential \
    --event-handlers console_direct+ --cmake-args -DBUILD_TESTING=OFF \
    2>&1 | tee "$d/all-build.log" | tail -14

source "$builddir/install/setup.bash"
export PYTHONPATH="$PWD/deploy/web-login:$PWD/test_support:$PYTHONPATH"
python3 -B - "$builddir/install" "$p" "${packages[@]}" <<'PY' 2>&1 | tee "$d/package-test.log"
from importlib.util import find_spec
from pathlib import Path
import sys

from ament_index_python.packages import get_package_share_directory

install, src = map(Path, sys.argv[1:3])
for name in sys.argv[3:]:
    root = Path(find_spec(name).origin).resolve().parent
    assert root.is_relative_to(install), root
    assert Path(get_package_share_directory(name)).resolve().is_relative_to(install)
    sources = sorted((src / name / name).rglob('*.py'))
    assert sources, name
    for path in sources:
        copy = root / path.relative_to(src / name / name)
        assert copy.resolve().is_relative_to(install), copy
        assert copy.read_bytes() == path.read_bytes(), path
    print(name, len(sources), 'Python sources identical')

static = Path(get_package_share_directory('agx_studio_web')) / 'static'
expected = {p.name: p.read_bytes() for p in (src / 'agx_studio_web/static').iterdir()
            if p.is_file() and '.before-' not in p.name}
actual = {p.name: p.read_bytes() for p in static.iterdir()}
assert expected == actual, sorted(k for k in expected.keys() | actual.keys()
                                  if expected.get(k) != actual.get(k))
assert {'studio_display_v1.mjs', 'watched_tasks_v1.mjs', 'state_v1.mjs',
        'display_panel_v1.mjs'} <= actual.keys()
print(len(actual), 'static assets identical')

from valve_perception import detector
assert detector._vote_levels is not None and detector._excludes is not None
print('Both native Vision extensions loaded')
PY

# Preload the build before test helpers can add source directories to sys.path.
tests=(
    deploy/web-login/test_login_display.py
    "$w/test/test_task_display_host_v1.py"
    "$w/test/test_task_display_binding.py"
    "$w/test/test_studio_display_v1.py"
    "$w/test/test_camera_http.py"
    "$w/test/test_task_display_v1.py"
    "$w/test/test_display_host_v1.py"
    "$w/test/test_display_transport_v1.py"
    "$w/test/test_state_v1.py"
    "$t/test" "$p/valve_detector/test/test_dog_ops.py" "$p/valve_perception/test"
    "$p/agx_arm_bridge/test/test_arm_decision_limits.py"
    "$p/agx_arm_bridge/test/test_arm_decision_parity.py"
    "$p/agx_arm_bridge/test/test_arm_host_readonly.py"
    "$p/agx_arm_ctrl/test/test_publication_evidence.py"
    tools/test_arm_feedback_contract.py
)
python3 -B - "$builddir/install" "${packages[*]}" "${tests[@]}" \
    --agx-isolation-log="$builddir/isolation.jsonl" <<'PY' 2>&1 | tee "$d/integration.log" | tail -20
from importlib import import_module
from pathlib import Path
import sys
import pytest

for name in sys.argv[2].split():
    path = Path(import_module(name).__file__).resolve()
    assert path.is_relative_to(Path(sys.argv[1])), path
sys.exit(pytest.main(["-q", "-rs", "-p", "agx_test_plugin", "--agx-startup-mode=production",
                      "-p", "no:cacheprovider", *sys.argv[3:]]))
PY
if [[ -s "$builddir/isolation.jsonl" ]]; then
    echo "Offline isolation rejected access. See $builddir/isolation.jsonl" >&2
    exit 1
fi
node --test "$w/test/"*.mjs 2>&1 | tee "$d/frontend.log" | tail -12
git status --short > "$d/after"
diff -u "$d/before" "$d/after"
record_refactor_inputs > "$d/inputs-after.sha256"
diff -u "$d/inputs.sha256" "$d/inputs-after.sha256"
# Record actual isolated installation bytes, including compiled extensions.
(
    cd "$builddir/install"
    find . -type f ! -name '*.pyc' -print0 | LC_ALL=C sort -z | xargs -0 -r sha256sum --
) > "$d/install.sha256"
sha256sum "$d/inputs.sha256" "$d/install.sha256"
echo "Offline checks passed. Logs: $d"
