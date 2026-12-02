from pathlib import Path
from unittest.mock import Mock
import os,tempfile
from agx_studio_common.mode import Mode
from agx_studio_common.web_security import WebSecurity
origins=Path("deploy/examples/web-primary-entry.conf").read_text().split("AGX_PUBLIC_WEB_ORIGINS=",1)[1].split(chr(34),1)[0]
os.environ["AGX_PUBLIC_WEB_ORIGINS"]=origins
with tempfile.TemporaryDirectory() as tmp:
 security=WebSecurity(Mode(),8082,8083,Path(tmp)/"unused",Mock(),Mock())
 for origin in origins.split(","):
  assert security.authenticate({"Origin":origin},method="POST")=="local-console"
  assert security.authenticate({"Origin":origin},websocket=True)=="local-console"
 assert security.authenticate({"Origin":"http://untrusted.example"},method="POST") is None
 assert security.authenticate({"Host":"192.168.31.51"},websocket=True) is None
print("4 explicit origins accepted for POST/WS; unknown origin and missing WS origin rejected")
