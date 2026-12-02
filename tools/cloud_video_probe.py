from __future__ import print_function
import json,time,hashlib
try:
 from urllib.request import urlopen
except ImportError:
 from urllib2 import urlopen
u='http://127.0.0.1:19011'
request_start=time.time()
r=urlopen(u+'/stream.mjpg',timeout=50)
startup_s=time.time()-request_start
start=time.time(); seq=[]; hashes=[];size=0;first=None
while len(seq)<50:
 line=r.readline()
 assert line, 'Video stream ended before requested frame count'
 if line.strip()!=b'--frame':continue
 h={}
 while True:
  line=r.readline()
  assert line, 'Truncated multipart header'
  if line in (b'\r\n',b'\n'):break
  k,v=line.decode().strip().split(': ',1);h[k.lower()]=v
 n=int(h['content-length'])
 assert 0<n<2097152
 data=r.read(n)
 assert len(data)==n and data[:2]==b'\xff\xd8' and data[-2:]==b'\xff\xd9'
 if first is None:first=time.time()
 seq.append(int(h['x-frame-sequence']));hashes.append(hashlib.sha256(data).hexdigest());size+=n
 r.read(2)
duration=time.time()-first;r.close()
assert all(b>a for a,b in zip(seq,seq[1:]))
print(json.dumps(dict(startup_s=round(startup_s,2),frames=len(seq),fps=round((len(seq)-1)/duration,2),mbps=round(size*8/max(duration,.01)/1000000,2),unique_images=len(set(hashes)),sequence_start=seq[0],sequence_end=seq[-1])))
