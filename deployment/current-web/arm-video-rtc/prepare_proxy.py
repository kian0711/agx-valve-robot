from pathlib import Path
p=Path('/etc/nginx/sites-available/agx-studio');s=p.read_text();Path('/home/dog/arm-video-rtc/nginx-before-rtc.conf').write_text(s)
routes='''    location = /agx-arm-video.js {
        auth_request /_login_check;
        alias /home/dog/arm-video-rtc/arm-video.js;
        default_type application/javascript;
        add_header Cache-Control "no-store" always;
    }
    location ^~ /api/arm-video/ {
        auth_request /_login_check;
        client_max_body_size 64k;
        proxy_pass http://127.0.0.1:8097;
        proxy_http_version 1.1;
        proxy_set_header Host $http_host;
        proxy_set_header Connection "";
        proxy_buffering off;
        proxy_read_timeout 12s;
        add_header Cache-Control "no-store" always;
    }
'''
assert 'location ^~ /api/arm-video/' not in s
s=s.replace('    location / {',routes+'    location / {',1)
a,b=s.split('" "let armPreviewBlob=null;',1)
needle=' if(visionCameraClosed||document.hidden||visionRequest)return;'
assert needle in b
b=b.replace(needle,needle+"\n if(window.agxArmVideo&&window.agxArmVideo.handle()){clearTimeout(visionCameraTimer);visionCameraTimer=setTimeout(startVisionCamera,500);return;}",1)
s=a+'" "let armPreviewBlob=null;'+b
needle="sub_filter '</head>' '"
assert s.count(needle)==1
s=s.replace(needle,needle+'<script defer src="/agx-arm-video.js"></script>',1)
Path('/home/dog/arm-video-rtc/nginx-rtc.conf').write_text(s)
print('RTC proxy config prepared')
