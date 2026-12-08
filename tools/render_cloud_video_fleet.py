#!/usr/bin/env python3
"""Render explicit device routes; invoke through the canonical project write lock."""
import argparse
import json
import re
from pathlib import Path

def render(devices):
    ids, ports, public = set(), set(), []
    config = [
        'location = /robot-video { return 302 /robot-video/; }',
        'location = /robot-video/ { root /usr/share/nginx/html/agx-robot-video; try_files /index.html =404; add_header Cache-Control "no-store" always; add_header X-Robots-Tag "noindex, nofollow" always; }',
        'location = /robot-video/devices.json { alias /usr/share/nginx/html/agx-robot-video/devices.json; default_type application/json; add_header Cache-Control "no-store" always; }',
    ]
    for device in devices:
        name, identifier, port = device['name'], device['id'], device['remote_port']
        if not isinstance(identifier, str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,31}', identifier):
            raise ValueError('Invalid device ID')
        if not isinstance(port, int) or isinstance(port, bool) or not 1024 <= port <= 65535:
            raise ValueError('Invalid remote port')
        if not isinstance(name, str) or not 1 <= len(name) <= 80:
            raise ValueError('Invalid device name')
        if identifier in ids or port in ports:
            raise ValueError('Duplicate device ID or remote port')
        ids.add(identifier); ports.add(port)
        public.append(dict(id=identifier, name=name))
        config.append(f"""location ^~ /robot-api/dogs/{identifier}/ {{
    proxy_pass http://127.0.0.1:{port}/api/dogs/{identifier}/;
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_buffering off;
    proxy_cache off;
    proxy_connect_timeout 3s;
    proxy_read_timeout 120s;
    proxy_send_timeout 15s;
    client_max_body_size 1m;
    add_header X-Robots-Tag "noindex, nofollow" always;
}}""")
        for route in ['stream.mjpg', 'healthz']:
            config.append(f"""location = /robot-video/dogs/{identifier}/{route} {{
    limit_except GET {{ deny all; }}
    proxy_pass http://127.0.0.1:{port}/{route};
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_cache off;
    proxy_connect_timeout 3s;
    proxy_read_timeout 60s;
    send_timeout 15s;
    gzip off;
    add_header Cache-Control "no-store" always;
    add_header X-Robots-Tag "noindex, nofollow" always;
}}""")
    config.append('location = /robot-api/devices { alias /usr/share/nginx/html/agx-robot-video/devices.json; default_type application/json; add_header Access-Control-Allow-Origin \"*\" always; add_header Cache-Control \"no-store\" always; }')
    config.append('location ^~ /robot-api/ { return 404; }')
    config.append('location ^~ /robot-video/ { return 404; }')
    return '\n'.join(config)+'\n', json.dumps(public,ensure_ascii=False,indent=2)+'\n'

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--registry',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    nginx,devices=render(json.loads(a.registry.read_text()))
    a.output.mkdir(parents=True,exist_ok=True)
    (a.output/'nginx.conf').write_text(nginx)
    (a.output/'devices.json').write_text(devices)

if __name__=='__main__': main()
