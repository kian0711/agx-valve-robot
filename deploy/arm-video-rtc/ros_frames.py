"""One demand-driven ROS reader for the arm WebRTC service (no camera ownership)."""
import asyncio
import logging
import threading
import time

import av

LOG = logging.getLogger('arm-video')
TOPIC = '/camera/color/image_raw/compressed'


def decoder():
    codec = av.CodecContext.create('mjpeg', 'r')
    codec.thread_count = 1
    return codec


def convert(msg, codec):
    """Return packed I420 shared by the individual VP8 senders."""
    # Original camera JPEG, not an image re-encoded by the Web process.
    if not 0 < len(msg.data) <= 2 * 1024 * 1024 or bytes(msg.data[:2]) != b'\xff\xd8':
        raise ValueError('Invalid camera JPEG')
    frames = codec.decode(av.Packet(msg.data))
    if len(frames) != 1:
        raise ValueError('Unreadable camera JPEG')
    frame = frames[0]
    h, w = frame.height, frame.width
    if not (2 <= w <= 4096 and 2 <= h <= 4096):
        raise ValueError('Invalid camera dimensions')
    width = min(480, w - w % 2)
    height = max(2, round(h * width / w / 2) * 2)
    if height > 720:
        raise ValueError('Invalid preview aspect ratio')
    # swscale FAST_BILINEAR. Explicitly convert JPEG full range to video range.
    return frame.reformat(width=width, height=height, format='yuv420p',
                          interpolation=1, src_color_range=2, dst_color_range=1).to_ndarray()


class LatestFrame:
    def __init__(self, sessions, fps):
        self.sessions = sessions
        self.fps = fps
        self.image = None
        self.at = self.seq = self.fetches = self.errors = 0
        self.duplicates = self.skipped = 0
        self.wake = asyncio.Event()
        self.changed = asyncio.Event()
        self.generation = 0

    def reset(self):
        self.generation += 1
        self.image = None
        self.at = 0

    async def next(self, seq):
        async def wait():
            while self.image is None or self.seq <= seq or time.monotonic() - self.at >= 1:
                self.changed.clear()
                await self.changed.wait()
            return self.image, self.seq, self.at
        return await asyncio.wait_for(wait(), 3)

    def publish(self, epoch, at, image):
        if epoch != self.generation or not self.sessions or time.monotonic() - at >= 1:
            self.skipped += 1
            return
        self.image, self.at = image, at
        self.seq += 1
        self.fetches += 1
        self.changed.set()

    def read(self, loop, stop, epoch):
        from rclpy.executors import SingleThreadedExecutor
        from rclpy.qos import QoSProfile, ReliabilityPolicy
        from sensor_msgs.msg import CompressedImage

        codec = decoder()
        stamp = None
        due = 0.
        pending = threading.Event()

        def deliver(at, image):
            pending.clear()
            self.publish(epoch, at, image)

        def receive(msg):
            nonlocal stamp, due
            at = time.monotonic()
            key = (msg.header.stamp.sec, msg.header.stamp.nanosec)
            if key != (0, 0) and key == stamp:
                self.duplicates += 1
                return
            stamp = key
            if pending.is_set() or at < due - .003:
                self.skipped += 1
                return
            try:
                image = convert(msg, codec)
            except (ValueError, av.error.FFmpegError):
                self.errors += 1
                return
            due = max(at - .015, due) + 1 / self.fps
            pending.set()
            loop.call_soon_threadsafe(deliver, at, image)

        node = self.node
        subscription = None
        executor = SingleThreadedExecutor()
        try:
            qos = QoSProfile(depth=1, reliability=ReliabilityPolicy.BEST_EFFORT)
            subscription = node.create_subscription(CompressedImage, TOPIC, receive, qos)
            executor.add_node(node)
            while not stop.is_set() and self.sessions and self.generation == epoch:
                executor.spin_once(timeout_sec=.12)
        finally:
            executor.remove_node(node)
            executor.shutdown()
            if subscription is not None:
                node.destroy_subscription(subscription)

    async def run(self):
        import rclpy
        self.node = rclpy.create_node('arm_video_preview', enable_rosout=False,
                                       start_parameter_services=False)
        try:
            await self.serve()
        finally:
            self.node.destroy_node()

    async def serve(self):
        loop = asyncio.get_running_loop()
        while True:
            if not self.sessions:
                self.wake.clear()
                await self.wake.wait()
                continue
            stop = threading.Event()
            task = asyncio.create_task(asyncio.to_thread(self.read, loop, stop, self.generation))
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                stop.set()
                await task
                raise
            except Exception:
                self.errors += 1
                LOG.exception('Camera subscription failed')
                await asyncio.sleep(.3)
