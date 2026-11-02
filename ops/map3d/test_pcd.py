import struct,unittest
from server import parse_pcd
class PCDTests(unittest.TestCase):
 def header(self,mode='binary',n=2):return ('FIELDS x y z intensity\nSIZE 4 4 4 4\nTYPE F F F F\nCOUNT 1 1 1 1\nPOINTS '+str(n)+'\nDATA '+mode+'\n').encode()
 def test_binary(self):
  d=parse_pcd(self.header()+struct.pack('<8f',1,2,3,4,-1,-2,-3,5));self.assertEqual(d['bounds'],[[-1,1],[-2,2],[-3,3]])
 def test_ascii(self):self.assertEqual(parse_pcd(self.header('ascii')+b'1 2 3 4\n5 6 7 8\n')['display_points'],2)
 def test_truncation(self):
  with self.assertRaises(ValueError):parse_pcd(self.header()+b'bad')
 def test_invalid(self):
  with self.assertRaises(ValueError):parse_pcd(self.header('binary',1)+struct.pack('<4f',float('nan'),0,0,0))
if __name__=='__main__':unittest.main()
