"""Five stable program positions, each with a configurable physical device identity."""
import csv
import io
import ipaddress
import json
import re

FIELDS = ('code', 'name', 'ip', 'group', 'firmware', 'sdk')
FAULTS = {'模拟电机故障':'SIM-MOTOR', '模拟温度报警':'SIM-HOT', '模拟跌倒':'SIM-FALL', '模拟堵转':'SIM-STALL'}


def profile(row):
    return {k: row.get(k, row['id'] if k == 'code' else '') for k in FIELDS}


def validate(rows):
    codes, addresses = set(), set()
    for row in rows:
        code = row['code']
        if not isinstance(code, str) or not re.fullmatch(r'[A-Za-z0-9_.-]{1,40}', code):
            raise ValueError('设备编号须为 1～40 位字母、数字、点、短横线或下划线')
        if code.lower() in codes:
            raise ValueError('设备编号重复：' + code)
        codes.add(code.lower())
        for k in FIELDS[1:]:
            value = row[k]
            if not isinstance(value, str) or len(value) > (30 if k == 'name' else 40) or any(ord(c)<32 for c in value):
                raise ValueError('请检查设备名称、地址、分组或版本字段')
        if not row['name'].strip():
            raise ValueError('设备名称不能为空')
        if row['ip']:
            try:
                ip = ipaddress.IPv4Address(row['ip'])
            except ValueError:
                raise ValueError('请填写有效的 IPv4 地址') from None
            if ip in addresses or ip.is_multicast or ip.is_unspecified or ip.is_loopback or ip.is_reserved:
                raise ValueError('设备 IP 重复或不可用：' + str(ip))
            addresses.add(ip)


def prepare(fleet, data):
    if 'csv' in data:
        source = data['csv']
        if not isinstance(source, str):
            raise ValueError('请使用 UTF-8 CSV 文件')
        reader = csv.DictReader(io.StringIO(source.lstrip(chr(65279))), strict=True)
        if reader.fieldnames != ['位置','设备编号','名称','IP','分组','固件版本','SDK版本']:
            raise ValueError('表头不匹配，请按下载模板填写')
        rows = []
        for record in reader:
            if None in record or None in record.values():
                raise ValueError('CSV 列数不正确')
            rows.append(dict(zip(('id', *FIELDS), (v.strip() for v in record.values()))))
    else:
        rows = data.get('rows')
    if not isinstance(rows, list) or not 1 <= len(rows) <= 5:
        raise ValueError('一次可登记 1～5 台设备')
    merged = {rid: profile(r) for rid,r in fleet.robots.items()}
    changed = {}
    for row in rows:
        if not isinstance(row, dict) or set(row) != {'id', *FIELDS}:
            raise ValueError('请填写完整设备配置')
        rid = row['id']
        if not isinstance(rid,str) or rid not in merged or rid in changed:
            raise ValueError('位置必须唯一且为 bumi-01 至 bumi-05')
        if not row['ip']:
            raise ValueError('登记设备需要 IP 地址')
        changed[rid] = merged[rid] = profile(row)
    validate(merged.values())
    return changed


def apply(fleet, changes, actor):
    if any(fleet.robots[i]['owner'] for i in changes):
        raise ValueError('设备正在使用，请结束任务后登记')
    with fleet.db:
        for rid, cfg in changes.items():
            fleet.db.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (rid,json.dumps(cfg,ensure_ascii=False)))
    for rid,cfg in changes.items():
        fleet.robots[rid].update(cfg)
        fleet.links.snapshot(fleet.robots[rid])
    fleet.log('config', actor + ' 登记设备位置 ' + ', '.join(changes))
    return {'ok':True, 'count':len(changes)}
