#!/usr/bin/env python3
"""Exec a pinned-key SSH reverse forward for the loopback-only video bridge."""
import argparse
import json
import logging
import os
import re
import subprocess
import urllib.error
import urllib.request
from pathlib import Path

def arguments(config, directory):
    host, port, user = config['server_host'], int(config['server_port']), config['server_user']
    if not host or host.startswith('-') or any(c.isspace() for c in host):
        raise ValueError('Invalid server host')
    if not user.isalnum() or not 1 <= port <= 65535:
        raise ValueError('Invalid SSH destination')
    local_port = int(config.get('listen_port', 19011))
    remote_port = int(config.get('remote_port', 19011))
    if not (1 <= local_port <= 65535 and 1 <= remote_port <= 65535):
        raise ValueError('Invalid video forwarding port')
    return ['/usr/bin/ssh', '-NT', '-p', str(port), '-l', user,
            '-i', str(directory/'id_ed25519'), '-o', 'IdentitiesOnly=yes',
            '-o', 'BatchMode=yes', '-o', 'StrictHostKeyChecking=yes',
            '-o', 'UserKnownHostsFile='+str(directory/'known_hosts'),
            '-o', 'ExitOnForwardFailure=yes', '-o', 'ConnectTimeout=10',
            '-o', 'ServerAliveInterval=15', '-o', 'ServerAliveCountMax=3',
            '-R', f'127.0.0.1:{remote_port}:127.0.0.1:{local_port}', host]

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def status(url):
    # Anonymous GET only. Protected routes must reject us before any upstream work.
    try:
        client = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
        with client.open(url, timeout=4) as response:
            return response.status
    except urllib.error.HTTPError as exc:
        return exc.code
    except OSError:
        return None


def mismatch_count(count, local, public):
    # DNS/TLS faults or a dead local gateway cannot be repaired by restarting SSH.
    return count + 1 if local == 401 and public in (502, 504) else 0


def supervise(command, config, role):
    device = config["device_id"]
    if not re.fullmatch("[a-z0-9][a-z0-9-]{0,31}", device):
        raise ValueError("Invalid device ID")
    route = {"video": "/capabilities", "navigation": "/tasks", "spatial": "/pointcloud"}[role]
    suffix = "/dogs/" + device + route
    local = "http://127.0.0.1:%d/api" % config["listen_port"] + suffix
    public = "https://market.safeprohrs.com/robot-api" + suffix
    failures = 0
    previous = None
    with subprocess.Popen(command) as ssh:
        try:
            while True:
                try:
                    return ssh.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    pass
                pair = status(local), status(public)
                if pair != previous:
                    logging.warning("%s %s local=%s public=%s", device, role, *pair)
                    previous = pair
                failures = mismatch_count(failures, *pair)
                if failures >= 3:
                    logging.error("%s %s: reopening failed reverse forward", device, role)
                    return 1
        finally:
            if ssh.poll() is None:
                ssh.terminate()
                try:
                    ssh.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    ssh.kill()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    parser.add_argument('--role', choices=('video', 'navigation', 'spatial'))
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    if args.role in ("navigation", "spatial"):
        config["listen_port"] = config["remote_port"] = config[args.role + "_port"]
    command = arguments(config, args.config.parent)
    if args.role:
        return supervise(command, config, args.role)
    os.execv(command[0], command)


if __name__ == '__main__':
    raise SystemExit(main())
