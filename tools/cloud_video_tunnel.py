#!/usr/bin/env python3
"""Exec a pinned-key SSH reverse forward for the loopback-only video bridge."""
import argparse
import json
import os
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

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config',type=Path,required=True)
    args=parser.parse_args()
    command=arguments(json.loads(args.config.read_text()),args.config.parent)
    os.execv(command[0],command)

if __name__=='__main__':
    main()
