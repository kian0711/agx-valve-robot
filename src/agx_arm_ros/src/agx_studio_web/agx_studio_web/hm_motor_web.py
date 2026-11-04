"""Only proxies the dedicated localhost motor service; no CAN or arm dependencies."""
import json
import urllib.request
import urllib.error

OPENER=urllib.request.build_opener(urllib.request.ProxyHandler({}))


def motor_request(route,body=None):
    if route not in ('/','/status','/link','/command'):raise ValueError('电机接口不存在')
    request=urllib.request.Request('http://127.0.0.1:8094'+route,
        data=json.dumps(body).encode() if body is not None else None,
        headers={'Content-Type':'application/json'})
    try:
        with OPENER.open(request,timeout=3) as response:return response.read()
    except urllib.error.HTTPError as exc:return exc.read()
    except (urllib.error.URLError,TimeoutError) as exc:raise ValueError('HM 电机调试服务未启动或不可达') from exc
