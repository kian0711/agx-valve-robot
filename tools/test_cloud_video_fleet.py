import unittest
import json
from render_cloud_video_fleet import render
from cloud_video_tunnel import arguments
from pathlib import Path

class FleetTest(unittest.TestCase):
    def test_routes_and_public_metadata(self):
        config,public=render([dict(id='dog-001',name='<Robot>',remote_port=19101,secret='hidden')])
        self.assertIn('127.0.0.1:19101/stream.mjpg',config)
        self.assertIn('/robot-video/dogs/dog-001/healthz',config)
        self.assertEqual(json.loads(public),[dict(id='dog-001',name='<Robot>',capabilities={'health':False,'chassis_control':False})])
        self.assertNotIn('hidden',public)
        self.assertIn('limit_except GET',config)
        self.assertIn('/robot-api/dogs/dog-001/',config)
        self.assertIn('127.0.0.1:19101/api/dogs/dog-001/',config)
        self.assertIn('proxy_set_header Upgrade $http_upgrade;',config)
        self.assertIn('location ^~ /robot-api/ { return 404; }',config)
    def test_reject_injection_duplicate_ports_and_ids(self):
        for entries in [
            [dict(id='../bad',name='a',remote_port=19101)],
            [dict(id='a',name='a',remote_port=80)],
            [dict(id='a',name='a',remote_port=19101),dict(id='a',name='b',remote_port=19102)],
            [dict(id='a',name='a',remote_port=19101),dict(id='b',name='b',remote_port=19101)],
        ]:
            with self.assertRaises(ValueError):render(entries)
    def test_control_port_is_explicit_and_device_scoped(self):
        config,_=render([dict(id='dog-001',name='one',remote_port=19011,control_port=19013),dict(id='dog-002',name='two',remote_port=19012)])
        self.assertIn('/dog-001/control/',config)
        self.assertNotIn('/dog-002/control/',config)
        for devices in [[dict(id='dog-002',name='two',remote_port=19012,control_port=19013)], [dict(id='dog-001',name='one',remote_port=19011,control_port=19011)], [dict(id='dog-001',name='one',remote_port=19011,control_port=19013),dict(id='dog-002',name='two',remote_port=19013)]]:
            with self.assertRaises(ValueError):render(devices)

    def test_independent_tunnel_ports(self):
        c=dict(server_host='example.test',server_user='robot',server_port=65022,listen_port=19011,remote_port=19101)
        self.assertIn('127.0.0.1:19101:127.0.0.1:19011',arguments(c,Path('/private')))
        c['remote_port']=0
        with self.assertRaises(ValueError):arguments(c,Path('/private'))

if __name__=='__main__': unittest.main()
