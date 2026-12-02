#!/usr/bin/env python3
"""Install the shared console theme and its firefighter-map presentation.

The independent map service continues to own map behavior. Only the marked
presentation blocks in its served HTML are generated from this workspace.
No service restart or device command is performed here.
"""
import pathlib
import re
import subprocess
import time
from project_entry import assert_lease

ROOT = pathlib.Path('/home/dog/agx_arm')
STATIC = ROOT / 'src/agx_arm_ros/src/agx_studio_web/static'
VIEWER = pathlib.Path('/home/dog/map3d_20261103/viewer.html')


def atomic_write(path, content):
    temporary = path.with_name(path.name + '.theme-tmp')
    temporary.write_bytes(content)
    temporary.chmod(path.stat().st_mode if path.exists() else 0o644)
    temporary.replace(path)


def main():
    assert_lease()
    subprocess.run(['python3', str(ROOT / 'tools/check_workspace.py')], cwd=ROOT, check=True)
    raw = VIEWER.read_text()
    original = raw
    raw = re.sub(r'<!-- AGX CONSOLE (HEAD|SCRIPT) BEGIN -->.*?<!-- AGX CONSOLE \1 END -->', '', raw, flags=re.S)
    assert '<style>' in raw and 'const fireDemo=' in raw, 'Unrecognized map viewer; no changes written'
    css = (STATIC / 'mission_dashboard.css').read_text()
    js = (STATIC / 'mission_dashboard.js').read_text()
    bootstrap = (STATIC / 'mission_bootstrap.html').read_text()
    head = '<!-- AGX CONSOLE HEAD BEGIN -->' + bootstrap + '<style>' + css + '</style><!-- AGX CONSOLE HEAD END -->'
    # Place shared CSS after the original styles, so identical selectors retain the new palette.
    pos = raw.index('<div class="app-topbar">')
    raw = raw[:pos] + head + raw[pos:]
    raw += '<!-- AGX CONSOLE SCRIPT BEGIN --><script>' + js + '</script><!-- AGX CONSOLE SCRIPT END -->'
    backup = ROOT / 'runtime-private/ui-theme-backups'
    backup.mkdir(parents=True, exist_ok=True)
    (backup / ('viewer-' + str(time.time_ns()) + '.html')).write_text(original)
    install = ROOT / 'install/agx_studio_web/share/agx_studio_web/static'
    for name in ('mission_dashboard.css', 'mission_dashboard.js', 'mission_bootstrap.html'):
        atomic_write(install / name, (STATIC / name).read_bytes())
    atomic_write(VIEWER, raw.encode())
    # The independent map server still referenced the removed workspace.
    # Keep this compatibility update reproducible from the sole AGX workspace.
    server = VIEWER.with_name('server.py')
    server_source = server.read_text()
    sdk = ROOT / 'src/hrsnav/fishnav_sdk/fishnav_sdk'
    assert (sdk / 'nav_sdk').is_dir(), 'Canonical navigation SDK is missing'
    updated = server_source.replace('/home/dog/agx_arm_ws/src/hrsnav/fishnav_sdk/fishnav_sdk', str(sdk))
    compile(updated, str(server), 'exec')
    if updated != server_source:
        (backup / ('map-server-' + str(time.time_ns()) + '.py')).write_text(server_source)
        atomic_write(server, updated.encode())
    print('Shared theme installed; map controls preserved. Restart agx-web separately when idle.')


if __name__ == '__main__':
    main()
