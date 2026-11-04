"""Exercise the real nginx policy against a fake upstream; never contact robots."""
import http.client
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import subprocess
import tempfile
import threading
import time


class Fixture(BaseHTTPRequestHandler):
    calls = []
    def log_message(self, *args): pass
    def do_GET(self):
        self.calls.append((self.command, self.path))
        self.send_response(200); self.send_header('Content-Length', '2')
        self.end_headers(); self.wfile.write(b'OK')
    do_POST = do_GET


def request(port, host, path='/', method='GET', origin=None):
    headers={'Host':host}
    if origin is not None: headers['Origin']=origin
    c=http.client.HTTPConnection('127.0.0.1',port,timeout=3)
    try:
        c.request(method,path,headers=headers);r=c.getresponse()
        answer=(r.status,r.getheader('Location'));r.read();return answer
    finally:c.close()


with tempfile.TemporaryDirectory(prefix='primary-entry-test-') as tmp:
    root=Path(tmp)
    upstream=ThreadingHTTPServer(('127.0.0.1',0),Fixture)
    threading.Thread(target=upstream.serve_forever,daemon=True).start()
    # Reserve a free port and release immediately before starting nginx.
    import socket
    with socket.socket() as sock:
        sock.bind(('127.0.0.1',0));port=sock.getsockname()[1]
    source=Path(__file__).with_name('primary-control-nginx.conf').read_text()
    source=source.replace('listen 80 default_server;',f'listen 127.0.0.1:{port} default_server;')
    source=source.replace('127.0.0.1:8082',f'127.0.0.1:{upstream.server_port}').replace('127.0.0.1:8083',f'127.0.0.1:{upstream.server_port}')
    conf=root/'nginx.conf'
    conf.write_text(f'pid {root}/nginx.pid; error_log {root}/error.log; events {{}} http {{ access_log off; client_body_temp_path {root}/body; proxy_temp_path {root}/proxy; '+source+' }')
    subprocess.run(['/usr/sbin/nginx','-t','-p',tmp+'/', '-c',str(conf)],check=True)
    proc=subprocess.Popen(['/usr/sbin/nginx','-p',tmp+'/', '-c',str(conf),'-g','daemon off;'])
    try:
        for _ in range(30):
            try:
                if request(port,'30.22.129.136')[0]==200:break
            except OSError:time.sleep(.05)
        else:raise RuntimeError('fixture did not start')
        count=0
        for host in ['nvidia.local','192.168.137.98','172.16.1.238','30.22.128.173','30.22.129.136:8082']:
            before=len(Fixture.calls)
            assert request(port,host,'/hm-motor')==(302,'http://30.22.129.136/hm-motor')
            assert request(port,host,'/api/hm-motor/status')[0]==403
            assert request(port,host,'/api/hm-motor/command','POST','http://'+host)[0]==403
            assert request(port,host,'/control',origin='http://'+host)[0]==403
            assert len(Fixture.calls)==before
            count+=4
        for origin in [None,'null','http://nvidia.local','http://172.16.1.238','http://127.0.0.1:8082']:
            before=len(Fixture.calls)
            assert request(port,'30.22.129.136','/api/arm/action','POST',origin)[0]==403
            assert request(port,'30.22.129.136','/control',origin=origin)[0]==403
            assert len(Fixture.calls)==before
            count+=2
        for host in ['30.22.129.136','30.22.129.136:80']:
            assert request(port,host,'/api/hm-motor/status')[0]==200
            assert request(port,host,'/api/hm-motor/command','POST','http://30.22.129.136')[0]==200
            assert request(port,host,'/control',origin='http://30.22.129.136')[0]==200
            count+=3
        print(f'{count} nginx gateway checks passed; rejected requests never reached upstream')
    finally:
        proc.terminate();proc.wait(timeout=5);upstream.shutdown();upstream.server_close()
