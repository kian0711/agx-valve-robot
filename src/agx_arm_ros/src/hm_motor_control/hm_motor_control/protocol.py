"""HM V1.06 pp.4-11: standard CAN, MIT big endian, registers little endian."""
import math
import struct

REGISTERS = {
    0x07: ('can_master','I'),0x08: ('can_id','I'),0x09: ('can_timeout','I'),
    0x0B: ('damp','f'),0x0C: ('inertia','f'),0x0D: ('motor_type','i'),
    0x0E: ('config_version','i'),0x14: ('gr','f'),
    0x15: ('p_max','f'),0x16: ('v_max','f'),0x17: ('t_max','f'),
    0x23: ('can_baudrate','i'),0x3B: ('i_max','f'),0x3C: ('v_bus','f'),
    0x3D: ('t_mos','f'),0x3E: ('t_rotor','f'),
    0x50: ('angle_singleturn','f'),0x51: ('output_angle_multiturn','f')}


def number(value):
    result=float(value)
    if not math.isfinite(result):raise ValueError('数值必须有限')
    return result


def integer(value, low, high):
    result=number(value)
    if not result.is_integer() or not low<=result<=high:raise ValueError(f'整数范围为 {low}..{high}')
    return int(result)


def quantize(value, low, high, bits):
    value=number(value)
    if not low<=value<=high:raise ValueError(f'参数超出 {low}..{high}')
    return int((value-low)*((1<<bits)-1)/(high-low))


def expand(value, maximum, bits):
    return value*(2*maximum)/((1<<bits)-1)-maximum


def mapping(values):
    result=tuple(number(values[k]) for k in ('p_max','v_max','t_max'))
    if any(v<=0 for v in result):raise ValueError('映射范围必须大于零，请读取电机参数')
    return result


def pack_control(position,velocity,kp,kd,torque,limits):
    pm,vm,tm=mapping(limits)
    if number(kp)>0 and number(kd)<=0:raise ValueError('位置控制必须设置非零 Kd')
    p=quantize(position,-pm,pm,16);v=quantize(velocity,-vm,vm,12)
    k=quantize(kp,0,500,12);d=quantize(kd,0,5,12);t=quantize(torque,-tm,tm,12)
    return bytes([p>>8,p&255,v>>4,((v&15)<<4)|(k>>8),k&255,d>>4,((d&15)<<4)|(t>>8),t&255])


def special(code):
    if code not in (0xFB,0xFC,0xFD,0xFE):raise ValueError('特殊命令无效')
    return b'\xff'*7+bytes([code])


def read_register(motor_id,rid):
    motor_id=integer(motor_id,1,15)
    if rid not in REGISTERS:raise ValueError('未定义的寄存器')
    return struct.pack('<HBB4x',motor_id,0x33,rid)


def read_status(motor_id):
    return struct.pack('<HBB4x',integer(motor_id,1,15),0xCC,0)


def decode_register(data,motor_id):
    if len(data)!=8 or int.from_bytes(data[:2],'little')!=motor_id or data[2]!=0x33 or data[3] not in REGISTERS:return None
    name,fmt=REGISTERS[data[3]];value=struct.unpack('<'+fmt,data[4:])[0]
    if isinstance(value,float) and not math.isfinite(value):raise ValueError('寄存器反馈非有限数值')
    return name,value


def decode_status(data,motor_id,limits=None):
    if len(data)!=8 or data[0]&15!=motor_id:return None
    # Manufacturer semantics confirmed by the user on 2026-10-14: 0 standby, 1 enabled.
    code=data[0]>>4
    result={'motor_id':data[0]&15,'raw_status_code':code,'enabled':code==1,
            'state':'standby' if code==0 else 'enabled' if code==1 else 'fault',
            'error':0 if code in (0,1) else code,
            'mos_temperature_c':data[6],'rotor_temperature_c':data[7],
            'raw_position':(data[1]<<8)|data[2],
            'raw_velocity':(data[3]<<4)|(data[4]>>4),
            'raw_torque':((data[4]&15)<<8)|data[5]}
    if limits:
        pm,vm,tm=mapping(limits)
        result.update(position_rad=expand(result['raw_position'],pm,16),
                      velocity_rad_s=expand(result['raw_velocity'],vm,12),
                      torque_nm=expand(result['raw_torque'],tm,12))
    return result
