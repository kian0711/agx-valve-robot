#!/usr/bin/env python3
"""Wait for the configured local G11 address without launching a failing daemon."""
import argparse
import ipaddress
import socket
import time


def address_ready(address):
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.bind((address, 0))
        return True
    except OSError:
        return False


def wait_address(address, timeout, *, probe=address_ready, clock=time.monotonic, sleep=time.sleep):
    ip = ipaddress.IPv4Address(address)
    if ip.is_unspecified or ip.is_multicast or not 0 < timeout <= 60:
        raise ValueError('invalid local address or timeout')
    deadline = clock() + timeout
    while True:
        if probe(address):
            return True
        remaining = deadline - clock()
        if remaining <= 0:
            return False
        sleep(min(.1, remaining))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--address', required=True)
    parser.add_argument('--timeout', type=float, default=30.)
    args = parser.parse_args()
    if not wait_address(args.address, args.timeout):
        raise SystemExit('G11 local address unavailable; control service not started')


if __name__ == '__main__':
    main()
