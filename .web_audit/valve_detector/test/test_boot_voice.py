import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock,patch
from valve_detector import boot_voice as m


def ok(data=None): return {'code':0,'data':data}


class VoiceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory();self.addCleanup(self.tmp.cleanup)
        root=Path(self.tmp.name)
        for name in ('PENDING','BOOT'):
            p=patch.object(m,name,root/name);p.start();self.addCleanup(p.stop)
        m.BOOT.write_text('boot')
        self.nav=Mock()
        self.nav.tts_synthesize.return_value=ok({'name':'arm_boot_ready.pcm','size':81920})
        self.nav.bgm_play.return_value=ok({'interval_seconds':60})
        self.nav.bgm_status.side_effect=[ok({'playing':False}),ok({'playing':True,'current':'arm_boot_ready.pcm'})]
        self.nav.bgm_stop.return_value=ok()

    def test_verified_file_playback_and_cleanup(self):
        with patch.object(m.time,'monotonic',return_value=1):
            self.assertTrue(m.play(self.nav)['playback_observed'])
        self.nav.bgm_status.side_effect=None
        self.nav.bgm_status.return_value=ok({'playing':True,'current':'arm_boot_ready.pcm'})
        with patch.object(m.time,'monotonic',return_value=22):m.cleanup(self.nav)
        self.nav.bgm_stop.assert_called_once()
        self.assertFalse(m.PENDING.exists())

    def test_restarted_worker_can_finish_cleanup(self):
        m.PENDING.write_text(json.dumps({'name':'arm_boot_ready.pcm','boot_id':'previous','stop_at':999999}))
        self.nav.bgm_status.side_effect=None
        self.nav.bgm_status.return_value=ok({'playing':True,'current':'arm_boot_ready.pcm'})
        m.cleanup(self.nav)
        self.nav.bgm_stop.assert_called_once()

    def test_other_audio_is_not_stopped(self):
        m.PENDING.write_text(json.dumps({'name':'arm_boot_ready.pcm','boot_id':'previous','stop_at':0}))
        self.nav.bgm_status.side_effect=None
        self.nav.bgm_status.return_value=ok({'playing':True,'current':'other.pcm'})
        m.cleanup(self.nav)
        self.nav.bgm_stop.assert_not_called()

    def test_unsupported_pause_stops_instead_of_looping(self):
        self.nav.bgm_play.return_value=ok({'interval_seconds':2})
        with self.assertRaises(ValueError):m.play(self.nav)
        self.nav.bgm_stop.assert_called_once()

    def test_existing_audio_is_not_overridden(self):
        self.nav.bgm_status.side_effect=None
        self.nav.bgm_status.return_value=ok({'playing':True,'current':'other.pcm'})
        with self.assertRaises(ValueError):m.play(self.nav)
        self.nav.tts_synthesize.assert_not_called()


if __name__=='__main__':unittest.main()
