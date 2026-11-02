import copy,unittest
from wifi_dedupe import signature,choose

def profile(uuid,priority=0,timestamp=0,psk='test-only',ssid=[97]):
    data={'connection':{'uuid':uuid,'id':uuid,'timestamp':timestamp,'autoconnect':True,'autoconnect-priority':priority},'802-11-wireless':{'ssid':ssid,'mode':'infrastructure'}}
    return dict(uuid=uuid,priority=priority,timestamp=timestamp,signature=signature(data,{'psk':psk}))
class DedupeTests(unittest.TestCase):
    def test_active_profile_always_kept(self):
        a,b=profile('a'),profile('b',200,20)
        self.assertEqual([(x['uuid'],y['uuid']) for x,y in choose([a,b],{'a'})],[('b','a')])
    def test_priority_then_recency(self):
        a,b,c=profile('a',100,30),profile('b',200,10),profile('c',200,20)
        self.assertEqual({y['uuid'] for x,y in choose([a,b,c],set())},{'c'})
    def test_different_passwords_preserved(self):
        self.assertEqual(choose([profile('a'),profile('b',psk='different')],set()),[])
    def test_different_networks_preserved(self):
        self.assertEqual(choose([profile('a'),profile('b',ssid=[98])],set()),[])
    def test_both_active_preserved(self):
        self.assertEqual(choose([profile('a'),profile('b')],{'a','b'}),[])
if __name__=='__main__':unittest.main()
