"""Exercise the production shell manager with inert radio/NM executables."""
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

FAKE = r'''
import json,os,sys
from pathlib import Path
p=Path(os.environ['HOTSPOT_TEST_STATE']);d=json.loads(p.read_text())
tool=Path(sys.argv[0]).name;a=sys.argv[1:];d['calls'].append([tool,*a])
def done(text='',code=0):
 p.write_text(json.dumps(d));print(text);sys.exit(code)
if tool=='sleep':done()
if tool=='ip':done(code=0 if d['exists'] else 1)
if tool=='iw':
 if a==['list']:done(d.get('permitted149',' * 5745 MHz [149] (30.0 dBm)'))
 if a==['dev','wlan0','info']:done(' channel '+str(d['station_channel'])+' (MHz)',1 if d.get('station_info_fails') else 0)
 if a==['dev','wlan0','link']:done(' SSID: '+d['ssid'] if d['ssid'] else 'Not connected.')
 if a==['dev','ap0','info']:
  reported=d.get('reported_offline_channel',d['actual'])
  done(' type AP' if reported is None else (' channel '+str(reported)+' (MHz)' if d['active'] else ''))
 if a==['dev','wlan0','interface','add','ap0','type','__ap']:d['exists']=True;done()
if tool=='nmcli':
 if '-w' in a:
  i=a.index('-w');del a[i:i+2]
 if a[:1]==['-g']:
  key=a[1]
  if key=='802-11-wireless.channel':done(str(d['configured']))
  if key=='GENERAL.CONNECTION':done(d.get('foreign') or ('hrs_dog-concurrent' if d['active'] else '--'))
  if key=='IP4.ADDRESS':done(d['address'])
  if key=='GENERAL.STATE':
   if d.get('connecting',0):
    d['connecting']-=1
    if not d['connecting']:d['ssid']='upstream'
    done('50 (connecting)')
   done('100 (connected)' if d['ssid'] else '30 (disconnected)')
 if a[:2]==['con','down']:d['active']=False;d['address']='';done()
 if a[:2]==['con','mod']:
  d['configured']=int(a[a.index('802-11-wireless.channel')+1]);d['band']=a[a.index('802-11-wireless.band')+1];done()
 if a[:2]==['con','up']:
  if d.get('fail_up') or (d.get('fail_5g') and d['configured']==149):done(code=10)
  d['active']=True;d['actual']=d['configured'];d['address']='' if d.get('fail_verify') else '10.42.0.1/24';done()
done('Unexpected inert command',99)
'''


class HotspotTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.state = self.root/'radio.json'
        self.bin = self.root/'bin'; self.bin.mkdir()
        script = self.bin/'fake'
        script.write_text('#!'+sys.executable+'\n'+FAKE); script.chmod(0o755)
        for name in ('iw','nmcli','ip','sleep'):
            (self.bin/name).symlink_to(script)
        self.data = dict(ssid='', station_channel=149, exists=True, configured=149,
                         actual=149, active=True, address='10.42.0.1/24', calls=[], band='a')

    def tearDown(self):
        self.temp.cleanup()

    def run_manager(self):
        self.state.write_text(json.dumps(self.data))
        env = dict(os.environ, PATH=str(self.bin)+os.pathsep+os.environ['PATH'],
                   JETSON_HOTSPOT_RUN_DIR=str(self.root), HOTSPOT_TEST_STATE=str(self.state))
        result = subprocess.run(['bash',str(Path(__file__).with_name('jetson-wifi-concurrent'))],
                                env=env,capture_output=True,text=True,timeout=10)
        self.data = json.loads(self.state.read_text())
        return result

    def writes(self, operation):
        return [c for c in self.data['calls'] if c[0]=='nmcli' and operation in c]

    def test_offline_uses_permitted_standalone_five_ghz(self):
        result=self.run_manager();self.assertEqual(result.returncode,0,result.stderr)
        self.assertEqual((self.data['configured'],self.data['actual'],self.data['band']),(149,149,'a'))
        self.assertEqual((self.root/'jetson-wifi-concurrent.state').read_text(),'offline\n')

    def test_unavailable_or_restricted_five_ghz_uses_two_point_four(self):
        for line in ('', ' * 5745 MHz [149] (disabled)',
                     ' * 5745 MHz [149] (30.0 dBm) (no IR)',
                     ' * 5745 MHz [149] (30.0 dBm) (radar detection)'):
            with self.subTest(line=line):
                self.data.update(permitted149=line,configured=149,actual=149)
                self.assertEqual(self.run_manager().returncode,0)
                self.assertEqual((self.data['actual'],self.data['band']),(6,'bg'))

    def test_rejected_five_ghz_falls_back_once_without_restart_loop(self):
        self.data.update(active=False,address='',fail_5g=True)
        self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual(self.data['actual'],6)
        self.assertTrue((self.root/'jetson-wifi-concurrent.fallback-2g').exists())
        self.data['calls']=[]
        self.assertEqual(self.run_manager().returncode,0)
        self.assertFalse(self.writes('up') or self.writes('down'))

    def test_upstream_association_clears_runtime_band_fallback(self):
        marker=self.root/'jetson-wifi-concurrent.fallback-2g';marker.touch()
        self.data.update(ssid='upstream',configured=6,actual=6)
        self.assertEqual(self.run_manager().returncode,0)
        self.assertFalse(marker.exists())
        self.assertEqual(self.data['actual'],149)

    def test_cold_offline_recreates_interface_without_station(self):
        self.data.update(exists=False,active=False,actual=0,address='')
        self.assertEqual(self.run_manager().returncode,0)
        self.assertTrue(self.data['exists'] and self.data['active'])
        self.assertEqual(self.data['actual'],149)

    def test_missing_station_channel_does_not_abort_offline_fallback(self):
        self.data.update(station_info_fails=True,station_channel=0)
        self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual(self.data['actual'],149)

    def test_existing_online_same_channel_is_not_interrupted(self):
        self.data['ssid']='upstream'
        self.assertEqual(self.run_manager().returncode,0)
        self.assertFalse(self.writes('down') or self.writes('up') or self.writes('mod'))

    def test_initial_association_can_settle_before_starting_ap(self):
        self.data.update(connecting=1)
        self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual(self.data['configured'],149)
        self.assertFalse(self.writes('down'))

    def test_unfinished_association_wait_is_bounded_and_then_offline(self):
        self.data.update(connecting=10)
        self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual(self.data['actual'],149)
        self.assertEqual(len([c for c in self.data['calls'] if c==['sleep','2']]),3)

    def test_stale_driver_channel_is_repaired_even_when_nm_profile_matches(self):
        self.data.update(ssid='upstream',actual=6)
        self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual(self.data['actual'],149)
        self.assertTrue(self.writes('down') and self.writes('up'))

    def test_missing_ap_address_is_repaired(self):
        self.data.update(ssid='upstream',address='')
        self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual(self.data['address'],'10.42.0.1/24')
        self.assertTrue(self.writes('up'))

    def test_offline_transition_restarts_same_channel_ap_once(self):
        self.data.update(configured=149,actual=149,station_channel=149)
        (self.root/'jetson-wifi-concurrent.state').write_text('online\n')
        self.assertEqual(self.run_manager().returncode,0)
        self.assertTrue(self.writes('down'))
        self.data['calls']=[]
        self.assertEqual(self.run_manager().returncode,0)
        self.assertFalse(self.writes('up') or self.writes('down'))

    def test_external_wifi_reconnect_follows_new_channel(self):
        self.data.update(ssid='upstream',configured=6,actual=6)
        (self.root/'jetson-wifi-concurrent.state').write_text('offline\n')
        self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual((self.data['actual'],self.data['band']),(149,'a'))
        self.assertEqual((self.root/'jetson-wifi-concurrent.state').read_text(),'online\n')

    def test_missing_driver_channel_does_not_restart_working_offline_ap(self):
        self.data['reported_offline_channel']=None
        self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual(self.data['actual'],149)
        self.data['calls']=[]
        self.assertEqual(self.run_manager().returncode,0)
        self.assertFalse(self.writes('up') or self.writes('down'))

    def test_failed_activation_or_verification_does_not_record_success(self):
        for failure in ('fail_up','fail_verify'):
            with self.subTest(failure=failure):
                self.data.update(active=False,address='',configured=149,actual=149,**{failure:True})
                self.assertNotEqual(self.run_manager().returncode,0)
                self.assertFalse((self.root/'jetson-wifi-concurrent.state').exists())
                self.data[failure]=False

    def test_different_ap_profile_is_left_untouched(self):
        self.data['foreign']='operator-profile'
        self.assertEqual(self.run_manager().returncode,0)
        self.assertFalse(self.writes('down') or self.writes('up') or self.writes('mod'))

    def test_wifi_provisioning_lock_defers_all_radio_operations(self):
        with (self.root/'jetson-wifi-concurrent.lock').open('w') as lock:
            fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            self.assertEqual(self.run_manager().returncode,0)
        self.assertEqual(self.data['calls'],[])


if __name__=='__main__':unittest.main()
