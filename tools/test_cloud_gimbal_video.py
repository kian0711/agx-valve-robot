import asyncio
import unittest
import numpy as np
from aiohttp import web
from aiohttp.test_utils import TestClient, TestServer
from cloud_gimbal_video import Video, app
from cloud_video_tunnel import arguments
from pathlib import Path

class Frame:
    width, height = 320, 240
    def reformat(self, **kwargs):
        return self
    def to_ndarray(self):
        return np.zeros((240,320,3),dtype=np.uint8)

class Receiver:
    video_track = None
    async def connect(self): pass
    async def recv(self, timeout):
        await asyncio.sleep(.02)
        return Frame()
    async def close(self): pass

class VideoTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.video=Video(Receiver)
        self.client=TestClient(TestServer(app(self.video)))
        await self.client.start_server()
    async def asyncTearDown(self):
        await self.client.close()
    async def test_read_only_routes_and_demand_snapshot(self):
        r=await self.client.get('/healthz')
        self.assertEqual((await r.json())['state'],'idle')
        self.assertIsNone(self.video.worker)
        r=await self.client.post('/gimbal/control',json={'yaw':1})
        self.assertEqual(r.status,404)
        self.assertIsNone(self.video.worker)
        r=await self.client.get('/snapshot.jpg')
        self.assertEqual(r.status,200)
        b=await r.read(); self.assertTrue(b.startswith(b'\xff\xd8') and b.endswith(b'\xff\xd9'))
        self.assertEqual(self.video.clients,0)
        await asyncio.sleep(5.2)
        self.assertEqual(self.video.state,'idle')
        self.assertIsNone(self.video.jpeg)
        r=await self.client.get('/snapshot.jpg')
        self.assertEqual(r.status,200)
    async def test_stale_frame_never_replayed(self):
        self.video.jpeg=b'old';self.video.sequence=1;self.video.at=0
        with self.assertRaises(asyncio.TimeoutError):
            await self.video.next_frame(timeout=.03)
    async def test_stream_has_distinct_sequence_and_releases_client(self):
        r=await self.client.get('/stream.mjpg')
        self.assertIn('multipart/x-mixed-replace',r.headers['Content-Type'])
        headers=[]
        for _ in range(2):
            self.assertEqual(await r.content.readline(),b'--frame\r\n')
            part={}
            while True:
                line=await r.content.readline()
                if line==b'\r\n':break
                k,v=line.decode().strip().split(': ',1);part[k]=v
            data=await r.content.readexactly(int(part['Content-Length']))
            self.assertTrue(data.startswith(b'\xff\xd8'))
            await r.content.readexactly(2)
            headers.append(int(part['X-Frame-Sequence']))
        self.assertGreater(headers[1],headers[0])
        r.close()
        await asyncio.sleep(.5)
        self.assertEqual(self.video.clients,0)
    async def test_client_limit(self):
        for _ in range(4):await self.video.acquire()
        with self.assertRaises(web.HTTPServiceUnavailable):await self.video.acquire()
        self.assertEqual(self.video.clients,4)
        for _ in range(4):self.video.release()

    async def test_keyframe_requested_without_reconnecting(self):
        from types import SimpleNamespace
        from cloud_gimbal_video import receive_frame
        sent=[]
        async def send(ssrc): sent.append(ssrc)
        track=SimpleNamespace(track=SimpleNamespace(kind='video'),
            getSynchronizationSources=lambda:[SimpleNamespace(source=123)],
            _send_rtcp_pli=send)
        class KeyframeReceiver:
            peer_connection=SimpleNamespace(getReceivers=lambda:[track])
            attempts=0
            async def recv(self, timeout):
                self.attempts+=1
                if self.attempts==1:raise asyncio.TimeoutError()
                return Frame()
        receiver=KeyframeReceiver()
        self.assertIsInstance(await receive_frame(receiver),Frame)
        self.assertEqual(sent,[123])
        self.assertEqual(receiver.attempts,2)

    async def test_keyframe_timeout_falls_back_and_recovers(self):
        from cloud_gimbal_video import AdaptiveReceiver
        class MissingKeyframe(Receiver):
            calls=0
            async def recv(self, timeout):
                self.calls+=1
                if self.calls==1:raise asyncio.TimeoutError()
                return Frame()
        primary=MissingKeyframe()
        snapshots=[]
        async def snapshot():
            snapshots.append(1)
            return Frame()
        v=AdaptiveReceiver(lambda:primary,snapshot)
        await v.connect()
        self.assertIsInstance(await v.recv(2),Frame)
        self.assertEqual(v.mode,'snapshot-fallback')
        self.assertIsInstance(await v.recv(2),Frame)
        self.assertEqual(v.mode,'webrtc')
        self.assertEqual(len(snapshots),1)
        await v.close()

    async def test_failed_signaling_still_has_live_snapshot(self):
        from cloud_gimbal_video import AdaptiveReceiver
        class Failed(Receiver):
            async def connect(self):raise OSError('source offline')
        async def snapshot():return Frame()
        v=AdaptiveReceiver(Failed,snapshot)
        await v.connect()
        self.assertIsInstance(await v.recv(2),Frame)
        self.assertEqual(v.mode,'snapshot-fallback')
        await v.close()

class TunnelTest(unittest.TestCase):
    def test_pinned_loopback_reverse_forward(self):
        cmd=arguments(dict(server_host='example.test',server_port=65022,server_user='agxvideo'),Path('/private'))
        self.assertIn('127.0.0.1:19011:127.0.0.1:19011',cmd)
        self.assertIn('StrictHostKeyChecking=yes',cmd)
        self.assertIn('BatchMode=yes',cmd)
        self.assertNotIn('0.0.0.0',str(cmd))
    def test_option_injection_rejected(self):
        with self.assertRaises(ValueError):
            arguments(dict(server_host='-oProxyCommand=bad',server_port=22,server_user='agxvideo'),Path('/private'))

if __name__=='__main__':unittest.main()
