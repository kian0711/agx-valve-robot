#!/usr/bin/env python3
"""Render explicit device routes; invoke through the canonical project write lock."""
import argparse
import json
import re
from pathlib import Path

def render(devices, health_port=None):
    def reserve(port):
        if type(port) is not int or not 1024 <= port <= 65535 or port in ports:
            raise ValueError("Invalid or duplicate port")
        ports.add(port)

    ids, ports, public = set(), set(), []
    if health_port is not None:
        reserve(health_port)
    digests = set()
    config = [
        'location = /robot-video/robot-client.mjs { alias /usr/share/nginx/html/agx-robot-video/robot-client.mjs; types { application/javascript mjs; } add_header Cache-Control "no-store" always; add_header Access-Control-Allow-Origin "*" always; }',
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
        control_port = device.get('control_port')
        if control_port is not None:
            if identifier != 'dog-001' or type(control_port) is not int or not 1024 <= control_port <= 65535 or control_port == port or control_port in ports:
                raise ValueError('Invalid or duplicate control port')
            ports.add(control_port)
            config.append(f"""location ^~ /robot-api/dogs/{identifier}/control/ {{
    proxy_pass http://127.0.0.1:{control_port}/api/dogs/{identifier}/control/;
    proxy_http_version 1.1;
    proxy_set_header Connection "";
    proxy_buffering off;
    proxy_connect_timeout 2s;
    proxy_read_timeout 12s;
    client_max_body_size 4k;
    add_header Cache-Control "no-store" always;
}}""")
        ids.add(identifier); ports.add(port)
        features = {"chassis_control": control_port is not None, "health": False}
        for field, paths in (("navigation_port", ("maps", "tasks")),
                             ("spatial_port", ("pointcloud", "ws/telemetry"))):
            if field not in device:
                continue
            backend = device[field]
            reserve(backend)
            for path in paths:
                location = f"/robot-api/dogs/{identifier}/{path}"
                for suffix in (("", "/") if path in ("tasks", "maps") else ("",)):
                    match = "^~" if suffix else "="
                    config.append(f"""location {match} {location}{suffix} {{
    proxy_pass http://127.0.0.1:{backend}/api/dogs/{identifier}/{path}{suffix};
    proxy_http_version 1.1;
    proxy_set_header Upgrade $http_upgrade;
    proxy_set_header Connection "upgrade";
    proxy_buffering off;
    proxy_next_upstream off;
    proxy_connect_timeout 3s;
    proxy_read_timeout 120s;
    client_max_body_size 1m;
}}""")
        if "read_sha256" in device:
            digest = device["read_sha256"]
            if health_port is None or not re.fullmatch("[0-9a-f]{64}", digest) or digest in digests:
                raise ValueError("Health requires a unique read-token digest and health port")
            digests.add(digest)
            features["health"] = True
            config.append(f"""location = /robot-api/dogs/{identifier}/health {{
    proxy_pass http://127.0.0.1:{health_port};
    proxy_connect_timeout 2s;
    proxy_read_timeout 12s;
}}""")
        public.append(dict(id=identifier, name=name, capabilities=features))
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
    p.add_argument("--health-port", type=int)
    a=p.parse_args()
    registry = json.loads(a.registry.read_text())
    nginx,devices=render(registry, a.health_port)
    a.output.mkdir(parents=True,exist_ok=True)
    health = []
    for device in registry:
        if "read_sha256" in device:
            base = device["remote_port"]
            health.append(" ".join(map(str, [device["id"], device["read_sha256"], base,
                        device.get("navigation_port", base), device.get("spatial_port", base),
                        device.get("control_port", 0)])) + "\n")
    # Private deployment artifact; never place in the public document root.
    target = a.output / "health.registry"
    target.touch(mode=0o600)
    target.chmod(0o600)
    target.write_text("".join(health))
    (a.output/'nginx.conf').write_text(nginx)
    (a.output/'devices.json').write_text(devices)
    src = Path(__file__).resolve().parents[1] / "deploy/cloud-video"
    (a.output/"index.html").write_bytes((src/"fleet.html").read_bytes())
    (a.output/"robot-client.mjs").write_bytes((src/"browser-sdk/robot-client.mjs").read_bytes())

if __name__=='__main__': main()
