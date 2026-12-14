#!/usr/bin/env python3
"""Preflight or enable task-only Studio display during a staffed maintenance window."""
import argparse
import http.client
import ipaddress
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time

from reload_runtime import ROOT, assert_lease, idle_snapshot, inventory, measured, reload, web_environment

SITE = Path('/etc/nginx/sites-available/agx-studio')
ENABLED = Path('/etc/nginx/sites-enabled/agx-studio')
DROP = Path.home() / '.config/systemd/user/agx-web.service.d/66-task-display.conf'
TEMPLATE = ROOT / 'deploy/nginx/display-v1.locations.conf.in'
PORT = 18477
ANCHOR = '    location = /_login_check {\n'
ROUTES = ('/api/v1/config', '/api/v1/state', '/ws/v1/state', '/studio/display-v1/')
LOGIN = 'hrs-web-login.service'


def require(ok, reason):
    if not ok:
        raise RuntimeError(reason)


def command(*args):
    return subprocess.check_output(args, text=True, timeout=40).strip()


def admin(*args):
    return command('sudo', '-n', *args)


def origins(env, addresses, display_only=None):
    allowed = env.get('AGX_PUBLIC_WEB_ORIGINS', '').split(',')
    if display_only is not None:
        allowed = [display_only]
    return sorted({'http://' + str(ipaddress.IPv4Address(ip)) for ip in addresses
                   if 'http://' + ip in allowed and ipaddress.IPv4Address(ip).is_private
                   and not ipaddress.IPv4Address(ip).is_loopback
                   and not ipaddress.IPv4Address(ip).is_link_local
                   and not ipaddress.IPv4Address(ip).is_reserved
                   and not ipaddress.IPv4Address(ip).is_unspecified})


def render(site, snippet, origin):
    host = str(ipaddress.IPv4Address(origin.removeprefix('http://')))
    require(origin == 'http://' + host, 'Invalid origin')
    require(site.count(ANCHOR) == 1 and site.count('\nserver {') == 1
            and 'map $http_upgrade $agx_connection_upgrade' in site
            and 'if ($host != $server_addr)' in site
            and 'if ($agx_source_ok = 0)' in site
            and 'proxy_pass http://127.0.0.1:8098/check;' in site
            and not any(route in site for route in ROUTES), 'Unexpected or already configured site')
    require(snippet.count('auth_request /_login_check;') == 4
            and snippet.count('proxy_pass http://127.0.0.1:@DISPLAY_PORT@;') == 3
            and all(snippet.count(route + ' {') == 1 for route in ROUTES), 'Unexpected template')
    # Restrict all four paths, including static assets, to the selected address.
    block = snippet.replace('@DISPLAY_PORT@', str(PORT)).replace(
        '    auth_request', '    if ($http_host != "' + host + '") { return 403; }\n    auth_request')
    require(block.count('if ($http_host !=') == 4, 'Missing host check')
    return site.replace(ANCHOR, block + '\n' + ANCHOR)


def syntax(candidate, directory):
    # Parse the entire virtual host without touching its real access log or starting workers.
    conf = directory / 'check.conf'
    body = re.sub(r'(?m)^[ \t]*access_log [^;\n]+;', '    access_log off;', candidate)
    require(body.count('listen 80 default_server;') == 1, 'Unexpected listener')
    body = body.replace('listen 80 default_server;', 'listen 127.0.0.1:18478 default_server;')
    conf.write_text(f'pid {directory}/nginx.pid;\nerror_log stderr;\nevents {{}}\n'
                    'http {\naccess_log off;\n' + body + '\n}\n')
    result = subprocess.run(['/usr/sbin/nginx', '-t', '-c', str(conf), '-p', str(directory)],
                            capture_output=True, timeout=10)
    (directory / 'syntax.log').write_bytes(result.stderr)
    require(result.returncode == 0, 'NGINX syntax failed, see private syntax.log')


def idle():
    # Wait only for transient HTTP connections. Never retry failed device checks.
    wait_for(lambda: not command('ss', '-Hnt', 'state', 'established',
                                 '( sport = :80 or sport = :8082 or sport = :8083 or sport = :8098 )'),
             'Active web connections, defer maintenance')
    cfg = web_environment().get('AGX_STUDIO_CONFIG_DIR', ROOT / 'runtime-private/config')
    measured(idle_snapshot(Path(cfg))['arm'])


def denied(host, port, route, origin):
    conn = http.client.HTTPConnection(host, port, timeout=2)
    try:
        conn.request('GET', route, headers={'Host': origin[7:], 'Origin': origin})
        return conn.getresponse().status == 401
    except (OSError, http.client.HTTPException):
        return False
    finally:
        conn.close()


def wait_for(check, reason):
    for _ in range(25):
        if check():
            return
        time.sleep(.2)
    raise RuntimeError(reason)


def validate_site(expected):
    st = SITE.lstat()
    require(ENABLED.resolve(strict=True) == SITE and SITE.is_file() and not SITE.is_symlink()
            and (st.st_uid, st.st_gid, st.st_mode & 0o7777) == (0, 0, 0o644)
            and SITE.read_bytes() == expected.encode(), 'Site changed, inspect before continuing')


def replace_site(old, new, source):
    validate_site(old)
    tmp = admin('mktemp', str(SITE.parent / '.agx-display.XXXXXXXX'))
    try:
        admin('install', '-o', 'root', '-g', 'root', '-m', '0644', str(source), tmp)
        require(Path(tmp).read_bytes() == new.encode(), 'Staged site mismatch')
        validate_site(old)
        admin('mv', '-T', '--', tmp, str(SITE))
    finally:
        if Path(tmp).exists():
            admin('unlink', '--', tmp)


def verify_listener(origin):
    pid = command('systemctl', '--user', 'show', 'agx-web.service', '-p', 'MainPID', '--value')
    listeners = command('ss', '-Hltnp', 'sport', '=', str(PORT)).splitlines()
    require(len(listeners) == 1 and listeners[0].split()[3] == f'127.0.0.1:{PORT}'
            and f'pid={pid},' in listeners[0], 'Display must be owned by Web on loopback only')
    require(denied('127.0.0.1', PORT, ROUTES[0], origin), 'Display login gate failed')


def check_resume(origin, display_only):
    require(origin and display_only, 'Resume needs an explicit display-only origin')
    env = web_environment()
    expected = {'AGX_TASK_DISPLAY_ORIGIN': origin, 'AGX_TASK_DISPLAY_ONLY_ORIGIN': origin,
                'AGX_TASK_DISPLAY_PORT': str(PORT)}
    require(all(env.get(k) == v for k, v in expected.items()), 'Running display does not match')
    require(denied('127.0.0.1', 8098, '/check', origin), 'Login not ready')
    started = int(command('systemctl', 'show', LOGIN, '-p', 'ExecMainStartTimestampMonotonic',
                          '--value')) / 1e6
    age = time.monotonic() - started
    require(0 < started and 0 <= age < time.time() - (ROOT / 'deploy/web-login/login_server.py').stat().st_mtime,
            'Running login must have loaded the current expiry checks')
    verify_listener(origin)


def apply(origin, original, candidate, directory, *, display_only=False, resume=False):
    settings = f'[Service]\nEnvironment=AGX_TASK_DISPLAY_ORIGIN={origin}\nEnvironment=AGX_TASK_DISPLAY_PORT={PORT}\n'
    if display_only:
        settings += f'Environment=AGX_TASK_DISPLAY_ONLY_ORIGIN={origin}\n'
    prior, staged = directory / 'original', directory / 'candidate'
    prior.write_text(original)
    staged.write_text(candidate)
    validate_site(original)
    idle()
    admin('/usr/sbin/nginx', '-t')
    idle()
    if resume:
        check_resume(origin, display_only)
    else:
        admin('systemctl', 'restart', LOGIN)
        wait_for(lambda: denied('127.0.0.1', 8098, '/check', origin), 'Login not ready')
        idle()
    wrote = replacing = False
    try:
        with DROP.open('x') as stream:
            wrote = True
            stream.write(settings)
        command('systemctl', '--user', 'daemon-reload')
        if not resume:
            print(reload(['web']))
        verify_listener(origin)
        idle()
        replacing = True
        replace_site(original, candidate, staged)
        admin('/usr/sbin/nginx', '-t')
        admin('systemctl', 'reload', 'nginx')
        wait_for(lambda: all(denied(origin[7:], 80, path, origin) for path in ROUTES),
                 'Proxy did not reject anonymous requests')
        verify_listener(origin)
    except BaseException:
        # Never retry a device-aware Web restart automatically after a failure.
        try:
            if replacing and SITE.read_bytes() != original.encode():
                replace_site(candidate, original, prior)
                admin('/usr/sbin/nginx', '-t')
                admin('systemctl', 'reload', 'nginx')
        finally:
            if wrote:
                require(DROP.read_text() == settings, 'Drop-in changed, manual review required')
                DROP.unlink()
                command('systemctl', '--user', 'daemon-reload')
                print('Check Web and maintenance hold before guarded recovery.', file=sys.stderr)
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin')
    parser.add_argument('--display-only', action='store_true',
                        help='Pin --origin on a local LAN interface for task viewing only')
    parser.add_argument('--resume-proxy', action='store_true',
                        help='Restore missing drop-in and proxy for an already running display')
    parser.add_argument('--apply', action='store_true', help='Staffed maintenance only. Ends browser sessions.')
    args = parser.parse_args()
    assert_lease()
    command('python3', str(ROOT / 'tools/check_workspace.py'))
    require(not inventory()[1], 'Runtime drift')
    env = web_environment()
    if args.display_only and not args.origin:
        parser.error('--display-only requires --origin')
    addresses = re.findall(r' inet ([0-9.]+)/', command('ip', '-o', '-4', 'addr', 'show', 'scope', 'global'))
    choices = origins(env, addresses, args.origin if args.display_only else None)
    require(choices, 'No configured local origin')
    if args.apply and not args.origin and sys.stdin.isatty():
        print('Choose one configured origin:', *choices)
        args.origin = input('Full origin: ').strip()
    require(args.origin in choices or (not args.apply and args.origin is None), 'Select a configured local origin')
    require(not os.path.lexists(DROP) and DROP.parent.is_dir(), 'Existing or invalid drop-in path')
    if args.resume_proxy:
        check_resume(args.origin, args.display_only)
    else:
        require(not command('ss', '-Hltn', 'sport', '=', str(PORT))
                and not any(k.startswith('AGX_TASK_DISPLAY_') for k in env), 'Display already configured or port busy')
    require(str(ROOT / 'deploy/web-login/login_server.py') in
            command('systemctl', 'show', LOGIN, '-p', 'ExecStart', '--value'), 'Unexpected login service')
    for unit in ('nginx', LOGIN):
        require(command('systemctl', 'is-active', unit) == 'active', 'Inactive service: ' + unit)
    require('X-HRS-Expires-Monotonic' in (ROOT / 'deploy/web-login/login_server.py').read_text(),
            'The login service source needs non-renewing expiry support')
    original = SITE.read_text()
    validate_site(original)
    directory = Path(tempfile.mkdtemp(dir=ROOT / 'runtime-private', prefix='display-preflight-'))
    print('Private checks', directory, flush=True)
    for origin in [args.origin] if args.origin else choices:
        candidate = render(original, TEMPLATE.read_text(), origin)
        syntax(candidate, directory)
        require(denied('127.0.0.1', 8098, '/check', origin), 'Unexpected login response')
        print('Site syntax and anonymous login check passed', origin, flush=True)
    if args.apply:
        print('Proxy only. Keep controls idle.' if args.resume_proxy else
              'Maintenance will end browser sessions and reload Web. Keep controls idle.', flush=True)
        if sys.stdin.isatty():
            subprocess.run(['sudo', '-v'], check=True)
        else:
            command('sudo', '-n', '-v')
        apply(args.origin, original, candidate, directory, display_only=args.display_only,
              resume=args.resume_proxy)
        print('Anonymous checks passed. Verify signed-in and expired sessions in Studio.')
    else:
        print('Preflight only. No service changes.')


if __name__ == '__main__':
    main()
