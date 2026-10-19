import tempfile
import unittest
from pathlib import Path
from valve_detector.photo_store import PhotoStore


class PhotoTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup)
        self.store=PhotoStore(Path(self.temp.name)/'photos')
        self.jpeg=b'\xff\xd8fixture\xff\xd9'

    def test_capture_roundtrip_and_restart(self):
        photo=self.store.save(self.jpeg,'valve',{'frame_age_s':.01})
        reopened=PhotoStore(self.store.directory)
        self.assertEqual(reopened.read(photo['name']),self.jpeg)
        self.assertEqual(reopened.list()[0]['sha256'],photo['sha256'])

    def test_unique_names(self):
        a=self.store.save(self.jpeg,'valve');b=self.store.save(self.jpeg,'valve')
        self.assertNotEqual(a['name'],b['name']);self.assertEqual(len(self.store.list()),2)

    def test_invalid_image_rejected(self):
        with self.assertRaises(ValueError):self.store.save(b'not-an-image','valve')
        self.assertEqual(self.store.list(),[])

    def test_stale_frame_is_not_saved(self):
        with self.assertRaises(ValueError):self.store.capture(self.jpeg,'valve',3)
        self.assertEqual(self.store.list(),[])

    def test_paths_cannot_escape_store(self):
        for name in ['../secret.jpg','/etc/passwd','photo_123.jpg']:
            with self.assertRaises(ValueError):self.store.read(name)


if __name__=='__main__':unittest.main()
