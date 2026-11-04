"""Read-only, bounded WebRTC sidecar for the existing arm camera cache."""
import asyncio
import contextlib
import fractions
import logging
import time
import uuid

import aiohttp
from aiohttp import web
import av
import cv2
import numpy as np
from aiortc import RTCPeerConnection, RTCSessionDescription, RTCConfiguration, RTCRtpSender, VideoStreamTrack
from aiortc.mediastreams import MediaStreamError
from aiortc.codecs import vpx

# This process only negotiates VP8; cap its adaptive encoder rather than camera FPS.
vpx.MIN_BITRATE = 100_000
vpx.DEFAULT_BITRATE = 400_000
vpx.MAX_BITRATE = 650_000
cv2.setNumThreads(1)
FPS = 15
MAX_PEERS = 2
SOURCE = 'http://127.0.0.1:8082/frame/color.jpg?live=webrtc'
sessions = {}
log = logging.getLogger('arm-video')


class LatestFrame:
    def __init__(self):
        self.image = None
        self.at = 0.0
        self.seq = 0
        self.condition = asyncio.Condition()
        self.fetches = 0
        self.errors = 0

    async def next(self, seq):
        async with self.condition:
            await asyncio.wait_for(self.condition.wait_for(lambda: self.seq > seq and time.monotonic() - self.at < 1), 3)
            return self.image, self.seq, self.at

    async def run(self):
        timeout = aiohttp.ClientTimeout(total=1.2)
        async with aiohttp.ClientSession(timeout=timeout, connector=aiohttp.TCPConnector(limit=1)) as client:
            while True:
                if not sessions:
                    self.image = None
                    await asyncio.sleep(.2)
                    continue
                started = time.monotonic()
                try:
                    async with client.get(SOURCE) as response:
                        if response.status != 200 or response.content_type != 'image/jpeg':
                            raise ValueError('Camera cache unavailable')
                        raw = bytearray()
                        async for chunk in response.content.iter_chunked(32768):
                            raw.extend(chunk)
                            if len(raw) > 262144:
                                raise ValueError('Frame exceeds preview size limit')
                    def decode():
                        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
                        if image is None:
                            raise ValueError('Invalid JPEG')
                        h, w = image.shape[:2]
                        if w > 480:
                            image = cv2.resize(image, (480, max(2, round(h * 480 / w / 2) * 2)))
                        return image
                    image = await asyncio.to_thread(decode)
                    async with self.condition:
                        self.image, self.at = image, time.monotonic()
                        self.seq += 1
                        self.fetches += 1
                        self.condition.notify_all()
                except asyncio.CancelledError:
                    raise
                except Exception:
                    self.errors += 1
                    await asyncio.sleep(.3)
                await asyncio.sleep(max(0, 1 / FPS - (time.monotonic() - started)))


hub = LatestFrame()


class CameraTrack(VideoStreamTrack):
    def __init__(self):
        super().__init__()
        self.seq = -1
        self.started = time.monotonic()
        self.last_pts = -1

    async def recv(self):
        if self.readyState != 'live':
            raise MediaStreamError
        try:
            image, self.seq, at = await hub.next(self.seq)
        except asyncio.TimeoutError:
            raise MediaStreamError
        frame = av.VideoFrame.from_ndarray(image, format='bgr24')
        # No queued frames: timestamp the latest cache fetch actually delivered.
        frame.pts = max(self.last_pts + 1, round((at - self.started) * 90000))
        self.last_pts = frame.pts
        frame.time_base = fractions.Fraction(1, 90000)
        return frame


async def close_session(sid):
    entry = sessions.pop(sid, None)
    if entry:
        entry['track'].stop()
        await entry['pc'].close()


def check_origin(request):
    origin = request.headers.get('Origin')
    if origin and origin != 'http://' + request.host and origin != 'https://' + request.host:
        raise web.HTTPForbidden(text='Origin mismatch')


async def offer(request):
    check_origin(request)
    if len(sessions) >= MAX_PEERS:
        raise web.HTTPServiceUnavailable(text='Video capacity reached; use snapshot fallback')
    data = await request.json()
    if data.get('type') != 'offer' or not isinstance(data.get('sdp'), str) or len(data['sdp']) > 50000:
        raise web.HTTPBadRequest(text='Invalid offer')
    pc = RTCPeerConnection(RTCConfiguration(iceServers=[]))
    track = CameraTrack()
    sid = uuid.uuid4().hex
    sessions[sid] = {'pc': pc, 'track': track, 'lease': time.monotonic(), 'created': time.monotonic()}

    @pc.on('connectionstatechange')
    async def state_changed():
        if pc.connectionState in ('failed', 'closed'):
            await close_session(sid)

    try:
        await pc.setRemoteDescription(RTCSessionDescription(sdp=data['sdp'], type='offer'))
        videos = [t for t in pc.getTransceivers() if t.kind == 'video']
        if len(videos) != 1:
            raise ValueError('Exactly one receive-only video stream required')
        for transceiver in pc.getTransceivers():
            if transceiver.kind != 'video':
                transceiver.direction = 'inactive'
        codecs = [c for c in RTCRtpSender.getCapabilities('video').codecs if c.mimeType.lower() == 'video/vp8']
        videos[0].setCodecPreferences(codecs)
        pc.addTrack(track)
        # Fail early rather than establishing a connection with no camera source.
        await hub.next(-1)
        await pc.setLocalDescription(await pc.createAnswer())
        return web.json_response({'sdp': pc.localDescription.sdp, 'type': pc.localDescription.type, 'id': sid, 'fps_limit': FPS})
    except Exception:
        await close_session(sid)
        log.exception('Video offer failed')
        raise web.HTTPServiceUnavailable(text='Video unavailable; use snapshot fallback')


async def lease(request):
    check_origin(request)
    sid = request.match_info['sid']
    if request.method == 'DELETE':
        await close_session(sid)
        return web.json_response({'ok': True})
    entry = sessions.get(sid)
    if not entry:
        raise web.HTTPNotFound()
    entry['lease'] = time.monotonic()
    return web.json_response({'ok': True})


async def health(request):
    return web.json_response({'ok': True, 'peers': len(sessions), 'fps_limit': FPS,
                              'frame_age_ms': round((time.monotonic() - hub.at) * 1000) if hub.image is not None else None,
                              'source_fetches': hub.fetches, 'source_errors': hub.errors})


async def reap():
    while True:
        await asyncio.sleep(5)
        now = time.monotonic()
        for sid, entry in list(sessions.items()):
            if now - entry['lease'] > 35 or (entry['pc'].connectionState != 'connected' and now - entry['created'] > 15):
                await close_session(sid)


async def lifecycle(app):
    workers = [asyncio.create_task(hub.run()), asyncio.create_task(reap())]
    yield
    for sid in list(sessions):
        await close_session(sid)
    for worker in workers:
        worker.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await worker


app = web.Application(client_max_size=65536)
app.router.add_post('/api/arm-video/offer', offer)
app.router.add_route('POST', '/api/arm-video/session/{sid}', lease)
app.router.add_route('DELETE', '/api/arm-video/session/{sid}', lease)
app.router.add_get('/api/arm-video/health', health)
app.cleanup_ctx.append(lifecycle)
if __name__ == '__main__':
    logging.basicConfig(level=logging.WARNING)
    web.run_app(app, host='127.0.0.1', port=8097, access_log=None)
