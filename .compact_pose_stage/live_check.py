import urllib.request,re,json
s=urllib.request.urlopen('http://127.0.0.1:8082/studio',timeout=15).read().decode()
for ident in 'savedPosePanel goValveRecognition goValveRotation goHandleHorizontal goHandleVertical goInitial'.split():assert s.count('id="'+ident+'"')==1,ident
assert '查看位置详情与关节数据' in s
assert 'savedPoseSelected=poseId;' in s
assert not re.search(r'<details[^>]*id="(?:valveRecognitionPosition|valveRotationPosition|handleHorizontalPosition|handleVerticalPosition)"[^>]*\bopen\b',s)
a=json.load(urllib.request.urlopen('http://127.0.0.1:8082/api/arm/status',timeout=10))
print('Live /studio PASS: compact panel, five unique buttons, collapsed details and existing handlers present')
print('Arm telemetry fresh:',a.get('telemetry',{}).get('fresh'))
