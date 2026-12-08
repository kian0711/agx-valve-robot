#!/usr/bin/env python3
"""Read-only, demand-driven gimbal WebRTC to MJPEG bridge, loopback only."""
import argparse
import asyncio
from contextlib import suppress
import io
import json
import logging
from pathlib import Path
import sys
import time

from aiohttp import web
from PIL import Image

SDK = Path('/home/dog/agx_arm/src/hrsnav/fishnav_sdk/fishnav_sdk')
LOG = logging.getLogger('gimbal-video')


def encode(frame, width, quality):
    height = max(2, round(frame.height * min(width / frame.width, 1)))
    width = min(width, frame.width)
    rgb = frame.reformat(width=width, height=height, format='rgb24')
    output = io.BytesIO()
    Image.fromarray(rgb.to_ndarray()).save(output, format='JPEG', quality=quality)
    return output.getvalue()


async def receive_frame(receiver):
    # A new H264 receiver may join between keyframes. Request an RTCP picture
    # refresh without reconnecting repeatedly or touching any gimbal control API.
    for attempt in range(16):
        try:
            return await receiver.recv(timeout=2)
        except asyncio.TimeoutError:
            pc = getattr(receiver, 'peer_connection', None)
            if pc:
                for track_receiver in pc.getReceivers():
                    if getattr(track_receiver.track, 'kind', None) == 'video':
                        for source in track_receiver.getSynchronizationSources():
                            await track_receiver._send_rtcp_pli(source.source)
    raise asyncio.TimeoutError('No decodable video after keyframe requests')


class AdaptiveReceiver:
    """Keep receiving while H264 waits for headers; never replay an old image."""
    def __init__(self, primary_factory, snapshot_fetch):
        self.primary_factory = primary_factory
        self.snapshot_fetch = snapshot_fetch
        self.primary = None
        self.retry_at = 0
        self.mode = 'connecting'
        self.video_track = None

    async def connect(self):
        await self.try_primary()

    async def try_primary(self):
        self.retry_at = time.monotonic() + 15
        candidate = self.primary_factory()
        try:
            await asyncio.wait_for(candidate.connect(), timeout=6)
            self.primary = candidate
        except Exception:
            await candidate.close()
            self.primary = None

    async def recv(self, timeout):
        if self.primary is None and time.monotonic() >= self.retry_at:
            await self.try_primary()
        if self.primary is not None:
            try:
                frame = await self.primary.recv(timeout=.6)
                queue = getattr(self.primary.video_track, '_queue', None)
                if queue:
                    while queue.qsize():
                        fresh = queue.get_nowait()
                        if fresh is None:
                            raise EOFError('Video track ended')
                        frame = fresh
                self.mode = 'webrtc'
                return frame
            except asyncio.TimeoutError:
                pc = getattr(self.primary, 'peer_connection', None)
                if pc:
                    for receiver in pc.getReceivers():
                        if getattr(receiver.track, 'kind', None) == 'video':
                            for source in receiver.getSynchronizationSources():
                                await receiver._send_rtcp_pli(source.source)
            except Exception:
                await self.primary.close()
                self.primary = None
        self.mode = 'snapshot-fallback'
        return await self.snapshot_fetch()

    async def close(self):
        if self.primary:
            await self.primary.close()
            self.primary = None


async def fetch_snapshot(host):
    from aiohttp import ClientSession, ClientTimeout
    from av import VideoFrame
    async with ClientSession(timeout=ClientTimeout(total=4)) as session:
        async with session.get('http://' + host + ':9014/snapshot') as response:
            response.raise_for_status()
            data = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                data.extend(chunk)
                if len(data) > 3 * 1024 * 1024:
                    raise ValueError('Snapshot too large')
    if not data.startswith(b'\xff\xd8') or not data.endswith(b'\xff\xd9'):
        raise ValueError('Invalid live snapshot')
    with Image.open(io.BytesIO(data)) as image:
        return VideoFrame.from_image(image.convert('RGB'))


class Video:
    def __init__(self, receiver_factory, fps=10, width=640, quality=70, idle_timeout=5):
        self.factory = receiver_factory
        self.idle_timeout = idle_timeout
        self.fps, self.width, self.quality = fps, width, quality
        self.clients = 0
        self.sequence = 0
        self.jpeg = None
        self.at = 0
        self.state = 'idle'
        self.source_mode = 'idle'
        self.condition = asyncio.Condition()
        self.worker = None
        self.idle_stop = None
        self.closed = False
        self.frames = 0

    async def acquire(self):
        if self.closed:
            raise web.HTTPServiceUnavailable(text='Shutting down')
        if self.clients >= 4:
            raise web.HTTPServiceUnavailable(text='Video client limit reached')
        self.clients += 1
        if self.idle_stop:
            self.idle_stop.cancel()
            self.idle_stop = None
        if self.worker is None or self.worker.done():
            self.worker = asyncio.create_task(self.run())

    def release(self):
        self.clients -= 1
        if self.clients == 0 and not self.closed:
            self.idle_stop = asyncio.get_running_loop().call_later(
                self.idle_timeout, lambda: self.worker.cancel() if self.worker else None)

    async def next_frame(self, after=0, timeout=12):
        async def wait():
            async with self.condition:
                await self.condition.wait_for(
                    lambda: self.sequence > after and self.jpeg is not None
                    and time.monotonic() - self.at < 2)
                return self.sequence, self.jpeg
        return await asyncio.wait_for(wait(), timeout)

    async def run(self):
        try:
            while not self.closed:
                receiver = self.factory()
                self.state = 'connecting'
                try:
                    await receiver.connect()
                    last = 0
                    while True:
                        frame = await receive_frame(receiver)
                        # Latest-only queue: a slow WAN reader must never build latency.
                        queue = getattr(receiver.video_track, '_queue', None)
                        if queue:
                            while queue.qsize():
                                fresh = queue.get_nowait()
                                if fresh is None:
                                    raise EOFError('Video track ended')
                                frame = fresh
                        now = time.monotonic()
                        if now - last < 1 / self.fps:
                            continue
                        last = now
                        jpeg = await asyncio.to_thread(encode, frame, self.width, self.quality)
                        async with self.condition:
                            self.jpeg, self.at = jpeg, time.monotonic()
                            self.sequence += 1
                            self.frames += 1
                            self.state = 'streaming'
                            self.source_mode = getattr(receiver, 'mode', 'webrtc')
                            self.condition.notify_all()
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    self.state = 'reconnecting'
                    self.jpeg = None
                    LOG.warning('Video reconnect: %s', type(exc).__name__)
                finally:
                    await receiver.close()
                await asyncio.sleep(2)
        finally:
            self.jpeg = None
            self.state = 'idle'

    async def close(self):
        self.closed = True
        if self.idle_stop:
            self.idle_stop.cancel()
        if self.worker:
            self.worker.cancel()
            with suppress(asyncio.CancelledError):
                await self.worker


VIDEO = web.AppKey('video', Video)


async def health(request):
    v = request.app[VIDEO]
    age = time.monotonic() - v.at if v.at else None
    return web.json_response(dict(state=v.state, source_mode=v.source_mode, clients=v.clients, frames=v.frames,
        fresh=bool(v.jpeg and age is not None and age < 2),
        frame_age_s=round(age, 3) if age is not None else None,
        max_fps=v.fps, max_width=v.width), headers={'Cache-Control': 'no-store'})


async def snapshot(request):
    v = request.app[VIDEO]
    await v.acquire()
    try:
        seq, jpeg = await v.next_frame(timeout=40)
        return web.Response(body=jpeg, content_type='image/jpeg',
                            headers={'Cache-Control': 'no-store', 'X-Frame-Sequence': str(seq)})
    except asyncio.TimeoutError:
        raise web.HTTPServiceUnavailable(text='No fresh gimbal video')
    finally:
        v.release()


async def stream(request):
    v = request.app[VIDEO]
    await v.acquire()
    try:
        try:
            seq, jpeg = await v.next_frame(timeout=40)
        except asyncio.TimeoutError:
            raise web.HTTPServiceUnavailable(text='No fresh gimbal video')
        response = web.StreamResponse(headers={
            'Content-Type': 'multipart/x-mixed-replace; boundary=frame',
            'Cache-Control': 'no-store', 'X-Accel-Buffering': 'no'})
        await response.prepare(request)
        while True:
            header = ('--frame\r\nContent-Type: image/jpeg\r\nContent-Length: %d\r\n'
                      'X-Frame-Sequence: %d\r\n\r\n' % (len(jpeg), seq)).encode()
            await asyncio.wait_for(response.write(header + jpeg + b'\r\n'), timeout=3)
            seq, jpeg = await v.next_frame(after=seq, timeout=8)
    except (ConnectionError, asyncio.TimeoutError):
        # End a stalled stream; never replay old frames or queue a slow client.
        if request.transport:
            request.transport.close()
        return response
    finally:
        v.release()


async def index(request):
    return web.Response(text=('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width"><title>云台实时视频</title>'
        '<body style="margin:24px;font:16px sans-serif">'
        '<h1>云台实时视频</h1><p>只读视频；停止读取后自动释放连接。</p>'
        '<img src="/stream.mjpg" style="max-width:100%" alt="云台实时画面"></body></html>'),
        content_type='text/html')

def app(video, config=None):
    application = web.Application()
    application[VIDEO] = video
    application.router.add_get('/healthz', health)
    application.router.add_get('/snapshot.jpg', snapshot)
    application.router.add_get('/stream.mjpg', stream)
    application.router.add_get('/', index)
    async def cleanup(_):
        await video.close()
    application.on_cleanup.append(cleanup)
    if config and config.get("device_id"):
        from robot_gateway import install
        install(application, config, video)
    return application


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--config', type=Path, required=True)
    args = parser.parse_args()
    config = json.loads(args.config.read_text())
    fps, width, quality = config.get('fps', 10), config.get('width', 640), config.get('quality', 70)
    if not (1 <= fps <= 15 and 160 <= width <= 1280 and 30 <= quality <= 90):
        raise ValueError('Video settings out of range')
    sys.path.insert(0, str(config.get('sdk_path', SDK)))
    from nav_sdk import GimbalWebRTCClient
    from aiortc import RTCConfiguration
    host = config.get('source_host', '192.168.123.100')
    def primary():
        return GimbalWebRTCClient(host, timeout=5).video_receiver('raw',
            rtc_configuration=RTCConfiguration(iceServers=[]), ice_timeout=3, track_timeout=10)
    def receiver():
        return AdaptiveReceiver(primary, lambda: fetch_snapshot(host))
    logging.basicConfig(level=logging.INFO)
    logging.getLogger('aioice').setLevel(logging.WARNING)
    web.run_app(app(Video(receiver, fps, width, quality, idle_timeout=30), config),
                host=config.get('listen_host', '127.0.0.1'), port=int(config.get('listen_port', 19011)), access_log=None, handler_cancellation=True)


if __name__ == '__main__':
    main()
