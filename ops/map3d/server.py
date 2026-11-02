#!/usr/bin/env python3
"""Read-only SDK point-cloud viewer, loopback only; no robot commands."""
import json,math,struct,sys,threading,time
from pathlib import Path
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from urllib.parse import urlsplit,parse_qs
ROOT=Path(__file__).resolve().parent

def parse_pcd(raw):
    if len(raw)>64*1024*1024:raise ValueError('地图超过64MB限制')
    header={};offset=0
    for line in raw.splitlines(keepends=True):
        offset+=len(line)
        if offset>16384:raise ValueError('PCD头部无效')
        words=line.decode('ascii').strip().split()
        if not words or words[0].startswith('#'):continue
        header[words[0]]=words[1:]
        if words[0]=='DATA':break
    fields=header['FIELDS'];sizes=list(map(int,header['SIZE']));types=header['TYPE'];counts=list(map(int,header.get('COUNT',['1']*len(fields))))
    if not len(fields)==len(sizes)==len(types)==len(counts):raise ValueError('PCD字段长度无效')
    n=int(header['POINTS'][0]);step=sum(a*b for a,b in zip(sizes,counts))
    if not 0<n<=4000000 or not 0<step<=4096:raise ValueError('PCD规模无效')
    axes=[];position=0;column=0
    for name,size,kind,count in zip(fields,sizes,types,counts):
        if count<=0:raise ValueError('PCD字段数量无效')
        if name in ('x','y','z'):
            if kind!='F' or size not in (4,8) or count!=1:raise ValueError('不支持的坐标字段')
            axes.append((name,position,column,'f' if size==4 else 'd'))
        position+=size*count;column+=count
    axes.sort(key=lambda a:'xyz'.index(a[0]))
    if [a[0] for a in axes]!=list('xyz'):raise ValueError('地图缺少XYZ')
    stride=max(1,math.ceil(n/60000));points=[];mode=header['DATA'][0]
    if mode=='binary':
        if len(raw)-offset<n*step:raise ValueError('PCD数据被截断')
        for i in range(0,n,stride):
            p=[struct.unpack_from('<'+fmt,raw,offset+i*step+pos)[0] for _,pos,_,fmt in axes]
            if all(math.isfinite(x) for x in p):points.append(p)
    elif mode=='ascii':
        rows=raw[offset:].decode('ascii').splitlines()
        if len(rows)<n:raise ValueError('PCD数据被截断')
        for row in rows[:n:stride]:
            values=row.split();p=[float(values[col]) for _,_,col,_ in axes]
            if all(math.isfinite(x) for x in p):points.append(p)
    else:raise ValueError('暂不支持此PCD编码：'+mode)
    if not points:raise ValueError('地图没有有效三维点')
    bounds=[[min(p[i] for p in points),max(p[i] for p in points)] for i in range(3)]
    return {'points':points,'bounds':bounds,'source_points':n,'display_points':len(points),'coordinates':'原始PCD XYZ；未核实定位坐标系'}

lock=threading.Lock();cache={}
def fetch_map(map_id):
    with lock:
        if map_id in cache and time.monotonic()-cache[map_id][0]<60:return cache[map_id][1]
        sys.path.insert(0,'/home/dog/agx_arm_ws/src/hrsnav/fishnav_sdk/fishnav_sdk')
        from nav_sdk import NavClient
        credentials=json.loads(Path('/home/dog/.config/agx/chassis-login.json').read_text())
        client=NavClient('http://192.168.123.100:8888/api/nav',timeout=30)
        client.login(credentials['username'],credentials['password'])
        result=parse_pcd(client.maps_3d_map(map_id));result['map_id']=map_id
        if len(cache)>=3:cache.pop(next(iter(cache)))
        cache[map_id]=(time.monotonic(),result);return result
class Handler(BaseHTTPRequestHandler):
    def log_message(self,*args):pass
    def do_GET(self):
        parsed=urlsplit(self.path)
        try:
            if parsed.path=='/map3d/data':
                value=parse_qs(parsed.query).get('id',[''])[0]
                if not value.isdigit() or not 0<int(value)<2147483647:raise ValueError('地图ID无效')
                raw=json.dumps({'ok':True,'data':fetch_map(int(value))},ensure_ascii=False,allow_nan=False).encode();kind='application/json'
            elif parsed.path in ('/map3d/view','/map3d/embed.js'):
                raw=(ROOT/('viewer.html' if parsed.path.endswith('view') else 'embed.js')).read_bytes();kind='text/html' if parsed.path.endswith('view') else 'application/javascript'
            else:self.send_error(404);return
            self.send_response(200)
        except Exception:
            raw=json.dumps({'ok':False,'message':'三维地图读取失败，请检查底盘连接、地图文件或PCD编码'},ensure_ascii=False).encode();kind='application/json';self.send_response(502)
        self.send_header('Content-Type',kind+'; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(raw)));self.end_headers();self.wfile.write(raw)
if __name__=='__main__':ThreadingHTTPServer(('127.0.0.1',8099),Handler).serve_forever()
