#!/usr/bin/python3
"""Restricted NetworkManager Wi-Fi helper. Requests via stdin; no shell commands."""
import sys,json,time,uuid
import dbus
BUS='org.freedesktop.NetworkManager';ROOT='/org/freedesktop/NetworkManager';NM=BUS;DEV=NM+'.Device';WIFI=DEV+'.Wireless';AP=NM+'.AccessPoint';PROPS='org.freedesktop.DBus.Properties'
bus=dbus.SystemBus()
def obj(path):return bus.get_object(BUS,path)
def props(path,iface):return dict(dbus.Interface(obj(path),PROPS).GetAll(iface))
def manager():return dbus.Interface(obj(ROOT),NM)
def devices():return [(p,props(p,DEV)) for p in manager().GetDevices()]
def wifi_device(interface):
 for p,d in devices():
  if int(d['DeviceType'])==2 and str(d['Interface'])==interface:return p,d
 raise ValueError('无线网卡不存在')
def addresses(path):
 if str(path)=='/':return []
 return [str(a['address']) for a in props(path,NM+'.IP4Config').get('AddressData',[])]
def status():
 out=[]
 for p,d in devices():
  if int(d['DeviceType']) not in (1,2):continue
  active=d.get('ActiveConnection','/');name='';ssid='';signal=None
  if str(active)!='/':name=str(props(active,NM+'.Connection.Active').get('Id',''))
  if int(d['DeviceType'])==2:
   ap=props(p,WIFI).get('ActiveAccessPoint','/')
   if str(ap)!='/':
    a=props(ap,AP);ssid=bytes(a['Ssid']).decode('utf-8',errors='replace');signal=int(a['Strength'])
  out.append({'interface':str(d['Interface']),'type':'wifi' if int(d['DeviceType'])==2 else 'ethernet','state':int(d['State']),'connected':int(d['State'])==100,'connection':name,'ssid':ssid,'signal':signal,'ipv4':addresses(d.get('Ip4Config','/'))})
 return {'interfaces':out,'wifi_enabled':bool(props(ROOT,NM).get('WirelessEnabled'))}
def access_points(path):
 result=[]
 wireless=dbus.Interface(obj(path),WIFI)
 try:paths=wireless.GetAllAccessPoints()
 except dbus.DBusException:paths=wireless.GetAccessPoints()
 for p in paths:
  a=props(p,AP);ssid=bytes(a['Ssid']).decode('utf-8',errors='replace')
  if not ssid:continue
  rsn=int(a['RsnFlags']);wpa=int(a['WpaFlags']);flags=int(a['Flags'])
  security='open' if not(flags&1 or rsn or wpa) else ('enterprise' if (rsn|wpa)&512 else ('sae' if rsn&1024 and not rsn&256 else 'wpa-psk'))
  result.append({'path':str(p),'ssid':ssid,'signal':int(a['Strength']),'security':security,'bssid':str(a['HwAddress'])})
 return result
def scan(interface):
 path,_=wifi_device(interface)
 if not props(ROOT,NM).get('WirelessEnabled'):raise ValueError('Wi-Fi 已关闭，请先在系统启用')
 before=int(props(path,WIFI).get('LastScan',-1))
 fresh=False;warning=''
 try:
  dbus.Interface(obj(path),WIFI).RequestScan(dbus.Dictionary({},signature='sv'))
  deadline=time.monotonic()+18
  while time.monotonic()<deadline:
   if int(props(path,WIFI).get('LastScan',-1))>before:
    fresh=True;break
   time.sleep(.25)
  if not fresh:warning='扫描超时，以下为上次扫描缓存；请稍后重试'
 except dbus.DBusException:
  warning='无线网卡拒绝扫描（可能扫描过于频繁）；以下为上次扫描缓存，请稍后重试'
 aps=access_points(path);unique={}
 for a in aps:
  key=(a['ssid'],a['security'])
  if key not in unique or a['signal']>unique[key]['signal']:unique[key]=a
 if not unique and not fresh:raise ValueError(warning)
 return {'networks':[{k:v for k,v in a.items() if k!='path'} for a in sorted(unique.values(),key=lambda a:-a['signal'])], 'fresh':fresh,'warning':warning}
def connect(data):
 interface=data.get('interface');ssid=data.get('ssid');password=data.get('password','');remember=data.get('remember',True)
 if not isinstance(ssid,str) or not 1<=len(ssid.encode('utf-8'))<=32 or any(ord(c)<32 for c in ssid):raise ValueError('热点名称无效')
 if not isinstance(password,str) or '\n' in password or '\r' in password or len(password)>64:raise ValueError('密码格式无效')
 if not isinstance(remember,bool):raise ValueError('保存设置无效')
 path,device=wifi_device(interface);previous_active=device.get('ActiveConnection','/');previous_connection=props(previous_active,NM+'.Connection.Active').get('Connection','/') if str(previous_active)!='/' else '/'
 aps=[a for a in access_points(path) if a['ssid']==ssid]
 if not aps:raise ValueError('热点当前不可见，请重新扫描')
 a=max(aps,key=lambda a:a['signal']);security=a['security']
 if security=='enterprise':raise ValueError('企业 Wi-Fi 需要单独配置认证参数')
 if security!='open' and not (8<=len(password.encode('utf-8'))<=63 or len(password)==64 and all(c in '0123456789abcdefABCDEF' for c in password)):raise ValueError('Wi-Fi 密码应为 8–63 字节或 64 位十六进制')
 settings={'connection':{'id':'Jetson Wi-Fi '+ssid,'uuid':str(uuid.uuid4()),'type':'802-11-wireless','interface-name':interface,'autoconnect':remember},'802-11-wireless':{'ssid':dbus.ByteArray(ssid.encode()),'mode':'infrastructure'},'ipv4':{'method':'auto'},'ipv6':{'method':'auto'}}
 if security!='open':settings['802-11-wireless-security']={'key-mgmt':security,'psk':password}
 con=dbus.Dictionary({k:dbus.Dictionary(v,signature='sv') for k,v in settings.items()},signature='sa{sv}')
 options=dbus.Dictionary({'persist': 'disk' if remember else 'volatile'},signature='sv')
 created=None
 try:
  created,active,_=manager().AddAndActivateConnection2(con,path,dbus.ObjectPath(a['path']),options,timeout=15)
  deadline=time.monotonic()+35
  while time.monotonic()<deadline:
   state=int(props(active,NM+'.Connection.Active')['State'])
   if state==2:return status()
   if state==4:raise ValueError('连接失败，请核对热点密码和信号')
   time.sleep(.5)
  raise ValueError('连接超时，请核对热点密码和信号')
 except Exception:
  if created is not None:
   try:dbus.Interface(obj(created),NM+'.Settings.Connection').Delete()
   except Exception:pass
  if str(previous_connection)!='/':
   try:manager().ActivateConnection(dbus.ObjectPath(previous_connection),path,dbus.ObjectPath('/'))
   except Exception:pass
  raise ValueError('Wi-Fi 连接失败，已请求恢复原连接；请核对热点密码')

def main():
 try:
  raw=sys.stdin.buffer.read(4097)
  if len(raw)>4096:raise ValueError('请求过大')
  data=json.loads(raw);action=data.get('action')
  if set(data)-{'action','interface','ssid','password','remember'}:raise ValueError('请求字段无效')
  if action=='status':result=status()
  elif action=='scan':result=scan(data.get('interface'))
  elif action=='connect':result=connect(data)
  else:raise ValueError('无效网络操作')
  print(json.dumps({'ok':True,'data':result},ensure_ascii=False))
 except ValueError as e:print(json.dumps({'ok':False,'message':str(e)},ensure_ascii=False))
 except Exception:print(json.dumps({'ok':False,'message':'NetworkManager 操作失败，请检查网络服务'},ensure_ascii=False))
if __name__=='__main__':main()
