#!/usr/bin/env python3
"""Disable only exact duplicate Wi-Fi autoconnect profiles; never reconnect.
Secrets are compared in memory, never printed or saved. Default is preview.
"""
import argparse,copy,json,os,time
from pathlib import Path

def signature(settings,secrets):
    value=copy.deepcopy(settings)
    for key in ('id','uuid','timestamp','autoconnect','autoconnect-priority'):
        value.get('connection',{}).pop(key,None)
    return json.dumps([value,secrets],sort_keys=True,default=str)

def choose(profiles,active):
    groups={}
    for p in profiles:groups.setdefault(p['signature'],[]).append(p)
    changes=[]
    for group in groups.values():
        if len(group)<2:continue
        keep=max(group,key=lambda p:(p['uuid'] in active,p['priority'],p['timestamp']))
        for p in group:
            if p is not keep and p['uuid'] not in active:
                changes.append((p,keep))
    return changes

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--apply',action='store_true')
    args=parser.parse_args()
    import dbus
    bus=dbus.SystemBus();service='org.freedesktop.NetworkManager'
    settings=dbus.Interface(bus.get_object(service,'/org/freedesktop/NetworkManager/Settings'),service+'.Settings')
    manager=dbus.Interface(bus.get_object(service,'/org/freedesktop/NetworkManager'),'org.freedesktop.DBus.Properties')
    active=set()
    for path in manager.Get(service,'ActiveConnections'):
        props=dbus.Interface(bus.get_object(service,path),'org.freedesktop.DBus.Properties')
        active.add(str(props.Get(service+'.Connection.Active','Uuid')))
    profiles=[];skipped=0
    for path in settings.ListConnections():
        iface=dbus.Interface(bus.get_object(service,path),service+'.Settings.Connection')
        data=iface.GetSettings();connection=data.get('connection',{});wifi=data.get('802-11-wireless',{})
        if connection.get('type')!='802-11-wireless' or wifi.get('mode','infrastructure')!='infrastructure' or not connection.get('autoconnect',True):continue
        secrets={}
        if '802-11-wireless-security' in data:
            try:
                secrets=iface.GetSecrets('802-11-wireless-security')
                if not secrets.get('802-11-wireless-security',{}).get('psk'):
                    skipped+=1;continue
            except dbus.DBusException:
                skipped+=1;continue
        profiles.append(dict(uuid=str(connection['uuid']),name=str(connection['id']),priority=int(connection.get('autoconnect-priority',0)),timestamp=int(connection.get('timestamp',0)),signature=signature(data,secrets),data=data,secrets=secrets,iface=iface))
    changes=choose(profiles,active)
    print('Exact duplicate autoconnect profiles:',len(changes),'Unverifiable profiles skipped:',skipped)
    for p,keep in changes:print('Disable:',p['name'],p['uuid'],'Keep:',keep['uuid'])
    if not args.apply:return
    if os.geteuid()!=0:raise SystemExit('Apply requires sudo; no changes made.')
    record=Path('/var/backups')/('agx-wifi-autoconnect-'+str(time.time_ns())+'.json')
    entries=[{'uuid':p['uuid'],'autoconnect':True} for p,_ in changes]
    if not entries:return
    fd=os.open(record,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    with os.fdopen(fd,'w') as stream:json.dump(entries,stream)
    applied=[]
    try:
        for p,_ in changes:
            data=p['data']
            for section,values in p['secrets'].items():data[section].update(values)
            data['connection']['autoconnect']=dbus.Boolean(False)
            p['iface'].Update(data);applied.append(p)
    except BaseException:
        for p in reversed(applied):
            p['data']['connection']['autoconnect']=dbus.Boolean(True);p['iface'].Update(p['data'])
        raise
    print('Applied without disconnecting. Undo record:',record)
    print('To undo each item: sudo nmcli connection modify uuid UUID connection.autoconnect yes')
if __name__=='__main__':main()
