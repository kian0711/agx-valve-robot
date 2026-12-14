#!/usr/bin/python3
import hashlib,hmac,json,secrets,time,threading,os
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from http.cookies import SimpleCookie
from pathlib import Path
from urllib.parse import parse_qs
CONFIG=Path('/home/dog/.config/agx/web-login.json')
PAGE=Path(__file__).with_name('login.html').read_bytes()
sessions={}; failures={}; lock=threading.Lock(); TTL=43200
class Handler(BaseHTTPRequestHandler):
 def log_message(self,*args):pass
 def reply(self,code,body=b'',extra=()):
  self.send_response(code)
  self.send_header('Content-Type','text/html; charset=utf-8')
  self.send_header('Cache-Control','no-store')
  self.send_header('Content-Length',str(len(body)))
  for k,v in extra:self.send_header(k,v)
  self.end_headers();self.wfile.write(body)
 def do_GET(self):
  if self.path=='/login':return self.reply(200,PAGE)
  if self.path!='/check':return self.reply(404)
  try:
   c=SimpleCookie();c.load(self.headers.get('Cookie',''));token=c['HRSRobotSession'].value
  except Exception:token=''
  with lock:
   now=time.monotonic()
   deadline=sessions.get(token,0)
   valid=deadline>now
   if not valid:sessions.pop(token,None)
  # Local consumers share the host monotonic clock. Never extend this session.
  if not valid:return self.reply(401)
  self.reply(204,extra=[('X-HRS-Expires-Monotonic',repr(deadline))])
 def do_POST(self):
  if self.path!='/login':return self.reply(404)
  if self.headers.get('Origin')!='http://'+self.headers.get('Host',''):return self.reply(403)
  try:
   n=int(self.headers.get('Content-Length','0'))
   if not 0<n<=2048:raise ValueError()
   data=parse_qs(self.rfile.read(n).decode(),max_num_fields=4)
   username=data.get('username',[''])[0];password=data.get('password',[''])[0]
  except Exception:return self.reply(400)
  peer=self.headers.get('X-Real-IP',self.client_address[0]);now=time.monotonic()
  with lock:
   for key in list(failures):
    if failures[key][1]<=now:failures.pop(key)
   count,until=failures.get(peer,(0,now+60))
   if count>=5:return self.reply(429,'尝试次数过多，请一分钟后重试。'.encode())
   digest=hashlib.pbkdf2_hmac('sha256',password.encode(),bytes.fromhex(credentials['salt']),200000).hex()
   valid=hmac.compare_digest(username.encode(),credentials['username'].encode()) and hmac.compare_digest(digest,credentials['hash'])
   if not valid:
    failures[peer]=(count+1,until)
    return self.reply(401,'账号或密码错误。<a href="/login">返回登录</a>'.encode())
   failures.pop(peer,None)
   for key in list(sessions):
    if sessions[key]<=now:sessions.pop(key)
   if len(sessions)>=128:sessions.pop(next(iter(sessions)))
   token=secrets.token_urlsafe(32);sessions[token]=now+TTL
  self.reply(303,extra=[('Location','/studio'),('Set-Cookie','HRSRobotSession='+token+'; Path=/; HttpOnly; SameSite=Strict; Max-Age=43200')])
if __name__=='__main__':
 credentials=json.loads(CONFIG.read_text())
 ThreadingHTTPServer(('127.0.0.1',8098),Handler).serve_forever()
