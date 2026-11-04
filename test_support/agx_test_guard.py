"""Offline test boundaries: no CAN, live endpoints, processes or runtime writes."""
import json
import os
from pathlib import Path
import socket
import sys

_INSTALLED = False
_REAL_HOME = Path.home().resolve()
LIVE_PORTS = {8082, 8083, 8094}
LOOPBACK = {'127.0.0.1', '::1', 'localhost'}


class IsolationError(RuntimeError):
    """An offline test attempted a live operation."""


def enforce(event, args, reject):
    """Validate one Python audit event without performing the attempted action."""
    if event == 'socket.__new__' and len(args) > 1 and args[1] == getattr(socket, 'AF_CAN', 29):
        reject(event, 'CAN sockets are forbidden')
    if event in {'subprocess.Popen', 'os.system', 'os.posix_spawn', 'os.posix_spawnp'}:
        reject(event, 'process creation is forbidden inside tests')
    if event in {'socket.connect', 'socket.sendto', 'socket.bind'}:
        address = args[-1]
        if isinstance(address, tuple):
            if str(address[0]) not in LOOPBACK or (len(address) > 1 and address[1] in LIVE_PORTS):
                reject(event, 'non-loopback or live control endpoint')
    if event == 'open' and isinstance(args[0], (str, bytes)):
        path = os.path.realpath(os.fsdecode(args[0]))
        mode = args[1] if len(args) > 1 else None
        flags = args[2] if len(args) > 2 else 0
        writing = ((isinstance(mode, str) and any(c in mode for c in 'wax+')) or
                   (isinstance(flags, int) and bool(flags & (
                       os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC))))
        private = str(_REAL_HOME / '.config/agx-studio')
        runtime = str(_REAL_HOME / 'agx_arm_ws')
        def inside(root):
            return path == root or path.startswith(root + os.sep)
        if inside(private):
            reject(event, 'live private configuration is forbidden')
        if writing and any(inside(root) for root in [runtime, '/etc', '/sys']):
            reject(event, 'live runtime/system writes are forbidden')


def install(log_path):
    """Install once per pytest process; parent colcon/build processes remain usable."""
    global _INSTALLED
    if _INSTALLED:
        return
    log_path = Path(log_path).resolve()
    if not str(log_path).startswith('/tmp/'):
        raise ValueError('isolation log must be under /tmp')
    log_path.parent.mkdir(parents=True, exist_ok=True)

    def reject(event, detail):
        with log_path.open('a') as stream:
            stream.write(json.dumps({'event': event, 'detail': detail}) + '\n')
        raise IsolationError('AGX offline test blocked: ' + detail)

    sys.addaudithook(lambda event, args: enforce(event, args, reject))
    _INSTALLED = True
