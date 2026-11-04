import math
import struct
import unittest
from hm_motor_control.protocol import *

LIMITS={'p_max':12.5,'v_max':30.,'t_max':10.}


class ProtocolTests(unittest.TestCase):
    def test_manual_special_frames(self):
        for code in (0xFB,0xFC,0xFD,0xFE):self.assertEqual(special(code),bytes([255]*7+[code]))
    def test_zero_control_layout(self):
        self.assertEqual(pack_control(0,0,0,0,0,LIMITS).hex(),'7fff7ff0000007ff')
    def test_endpoint_fields(self):
        self.assertEqual(pack_control(12.5,30,500,5,10,LIMITS),b'\xff'*8)
        self.assertEqual(pack_control(-12.5,-30,0,0,-10,LIMITS),bytes(8))
    def test_nonzero_kd_required_for_position(self):
        with self.assertRaises(ValueError):pack_control(0,0,5,0,0,LIMITS)
    def test_bounds_and_finite(self):
        for p in (13,float('nan'),float('inf')):
            with self.assertRaises(ValueError):pack_control(p,0,5,.5,0,LIMITS)
        with self.assertRaises(ValueError):mapping(dict(LIMITS,t_max=-28))
    def test_register_little_endian_and_read_status(self):
        self.assertEqual(read_register(1,0x15).hex(),'0100331500000000')
        self.assertEqual(read_status(1).hex(),'0100cc0000000000')
        self.assertEqual(decode_register(bytes.fromhex('01003315')+struct.pack('<f',12.5),1),('p_max',12.5))
        self.assertIsNone(decode_register(bytes.fromhex('02003315')+struct.pack('<f',12.5),1))
    def test_feedback_byte_layout_and_error(self):
        s=decode_status(bytes.fromhex('3180008008002530'),1,LIMITS)
        self.assertEqual(s['error'],3);self.assertEqual(s['motor_id'],1)
        self.assertEqual(s['mos_temperature_c'],37);self.assertEqual(s['rotor_temperature_c'],48)
        self.assertAlmostEqual(s['position_rad'],12.5/65535)
        self.assertEqual(s['raw_velocity'],2048);self.assertEqual(s['raw_torque'],2048)
    def test_manufacturer_confirmed_standby_and_enabled(self):
        for code in range(16):
            frame=bytes([code*16+1])+bytes.fromhex('727f7ff7ff1e1e')
            s=decode_status(frame,1,LIMITS)
            self.assertEqual(s['raw_status_code'],code)
            self.assertEqual(s['enabled'],code==1)
            self.assertEqual(s['error'],0 if code in (0,1) else code)
    def test_identity_not_guessed_from_arbitrary_data(self):
        self.assertIsNone(decode_status(bytes(8),1,LIMITS))
        with self.assertRaises(ValueError):read_register(16,0x15)
        with self.assertRaises(ValueError):integer(1.2,1,15)


if __name__=='__main__':unittest.main()
