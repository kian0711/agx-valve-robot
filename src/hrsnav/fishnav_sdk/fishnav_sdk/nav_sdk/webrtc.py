from __future__ import annotations

import asyncio
import os
from typing import Any, AsyncIterator
from urllib.parse import urlsplit

from .client import NavClient


WEBRTC_ENDPOINTS: dict[str, str] = {
    "usb_offer": "POST http://<host>:9003/offer",
    "usb_snapshot": "GET http://<host>:9003/snapshot",
    "usb_status": "GET http://<host>:9003/status",
    "gimbal_raw_offer": "POST http://<host>:9011/offer",
    "gimbal_ir_offer": "POST http://<host>:9012/offer",
    "gimbal_api": "http://<host>:9014",
}


class DriverHttpClient:
    def __init__(self, base_url: str, *, timeout: float | None = None, verify_tls: bool = True):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client = NavClient(base_url=self.base_url, timeout=timeout, verify_tls=verify_tls)

    def json(self, method: str, path: str, *, data: Any = None, query: dict[str, Any] | None = None) -> Any:
        return self._client.json(method, path, data=data, query=query, timeout=self.timeout)

    def bytes(self, method: str, path: str, *, data: Any = None, query: dict[str, Any] | None = None) -> bytes:
        return self._client.bytes(method, path, data=data, query=query, timeout=self.timeout)

    def download(self, path: str, target: str | os.PathLike[str]) -> str:
        return self._client.download(path, target)


class WebRTCSignalingClient:
    def __init__(
        self,
        base_url: str,
        *,
        offer_path: str = "/offer",
        timeout: float | None = None,
        verify_tls: bool = True,
    ):
        self.http = DriverHttpClient(base_url, timeout=timeout, verify_tls=verify_tls)
        self.offer_path = "/" + offer_path.lstrip("/")

    @property
    def offer_url(self) -> str:
        return self.http.base_url + self.offer_path

    def post_offer(self, offer: dict[str, Any]) -> dict[str, Any]:
        answer = self.http.json("POST", self.offer_path, data=offer)
        if not isinstance(answer, dict) or "sdp" not in answer or "type" not in answer:
            raise ValueError(f"invalid WebRTC answer: {answer!r}")
        return answer

    def offer(self, sdp: str, offer_type: str = "offer", **extra: Any) -> dict[str, Any]:
        return self.post_offer({"sdp": sdp, "type": offer_type, **extra})


class WebRTCVideoReceiver:
    """Receive decoded video frames from a driver WebRTC endpoint.

    This class requires the optional ``media`` dependencies. The base SDK does
    not import aiortc until connect time, so HTTP-only users keep a tiny install.
    """

    def __init__(
        self,
        signaling: WebRTCSignalingClient,
        *,
        ice_timeout: float = 3.0,
        track_timeout: float = 10.0,
        rtc_configuration: Any = None,
        dtls_workaround: bool = True,
    ):
        self.signaling = signaling
        self.ice_timeout = ice_timeout
        self.track_timeout = track_timeout
        self.rtc_configuration = rtc_configuration
        self.dtls_workaround = dtls_workaround
        self.peer_connection: Any = None
        self.video_track: Any = None
        self._track_ready: asyncio.Event | None = None

    async def connect(self) -> "WebRTCVideoReceiver":
        RTCPeerConnection, RTCSessionDescription = _require_aiortc()
        if self.dtls_workaround:
            install_aiortc_dtls_workaround()

        self._track_ready = asyncio.Event()
        pc = RTCPeerConnection(self.rtc_configuration)
        self.peer_connection = pc

        @pc.on("track")
        def _on_track(track: Any) -> None:
            if track.kind == "video" and self.video_track is None:
                self.video_track = track
                if self._track_ready is not None:
                    self._track_ready.set()

        pc.addTransceiver("video", direction="recvonly")
        try:
            offer = await pc.createOffer()
            await pc.setLocalDescription(offer)
            await _wait_for_ice_gathering_complete(pc, timeout=self.ice_timeout)

            local = pc.localDescription
            if local is None:
                raise RuntimeError("local WebRTC description is missing")

            answer = self.signaling.post_offer({"sdp": local.sdp, "type": local.type})
            await pc.setRemoteDescription(RTCSessionDescription(sdp=answer["sdp"], type=answer["type"]))
            await self._wait_for_track(self.track_timeout)
        except Exception:
            await pc.close()
            self.peer_connection = None
            raise
        return self

    async def recv(self, *, timeout: float | None = None) -> Any:
        track = await self._wait_for_track(self.track_timeout)
        if timeout is None:
            return await track.recv()
        return await asyncio.wait_for(track.recv(), timeout=timeout)

    async def frames(self, *, count: int | None = None, timeout: float | None = None) -> AsyncIterator[Any]:
        if count == 0:
            count = None
        seen = 0
        while count is None or seen < count:
            yield await self.recv(timeout=timeout)
            seen += 1

    async def save_frame(self, target: str | os.PathLike[str], *, timeout: float | None = 10.0) -> str:
        frame = await self.recv(timeout=timeout)
        return _save_video_frame(frame, target)

    async def close(self) -> None:
        if self.peer_connection is not None:
            pc = self.peer_connection
            self.peer_connection = None
            await pc.close()

    async def __aenter__(self) -> "WebRTCVideoReceiver":
        return await self.connect()

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        await self.close()

    async def _wait_for_track(self, timeout: float | None) -> Any:
        if self.video_track is not None:
            return self.video_track
        if self._track_ready is None:
            raise RuntimeError("WebRTC receiver is not connected")
        try:
            await asyncio.wait_for(self._track_ready.wait(), timeout=timeout)
        except asyncio.TimeoutError as exc:
            raise TimeoutError(f"timed out waiting for WebRTC video track from {self.signaling.offer_url}") from exc
        if self.video_track is None:
            raise RuntimeError("WebRTC video track was not provided by the driver")
        return self.video_track


class UsbCameraWebRTCClient:
    def __init__(
        self,
        host: str | None = None,
        *,
        port: int = 9003,
        scheme: str = "http",
        base_url: str | None = None,
        offer_path: str = "/offer",
        timeout: float | None = None,
        verify_tls: bool = True,
    ):
        host = host or driver_host()
        url = base_url or f"{scheme}://{host}:{int(port)}"
        self.signaling = WebRTCSignalingClient(url, offer_path=offer_path, timeout=timeout, verify_tls=verify_tls)
        self.http = self.signaling.http

    @property
    def offer_url(self) -> str:
        return self.signaling.offer_url

    def offer(self, sdp: str, offer_type: str = "offer") -> dict[str, Any]:
        return self.signaling.offer(sdp, offer_type)

    def post_offer(self, offer: dict[str, Any]) -> dict[str, Any]:
        return self.signaling.post_offer(offer)

    def video_receiver(self, **kwargs: Any) -> WebRTCVideoReceiver:
        return WebRTCVideoReceiver(self.signaling, **kwargs)

    async def recv_webrtc_frame(self, *, timeout: float | None = 10.0, **receiver_kwargs: Any) -> Any:
        async with self.video_receiver(**receiver_kwargs) as receiver:
            return await receiver.recv(timeout=timeout)

    async def webrtc_frames(
        self,
        *,
        count: int | None = None,
        timeout: float | None = None,
        **receiver_kwargs: Any,
    ) -> AsyncIterator[Any]:
        async with self.video_receiver(**receiver_kwargs) as receiver:
            async for frame in receiver.frames(count=count, timeout=timeout):
                yield frame

    async def save_webrtc_frame_async(
        self,
        target: str | os.PathLike[str],
        *,
        timeout: float | None = 10.0,
        **receiver_kwargs: Any,
    ) -> str:
        async with self.video_receiver(**receiver_kwargs) as receiver:
            return await receiver.save_frame(target, timeout=timeout)

    def save_webrtc_frame(
        self,
        target: str | os.PathLike[str],
        *,
        timeout: float | None = 10.0,
        **receiver_kwargs: Any,
    ) -> str:
        return _run_blocking(lambda: self.save_webrtc_frame_async(target, timeout=timeout, **receiver_kwargs))

    def snapshot(self) -> bytes:
        return self.http.bytes("GET", "/snapshot")

    def save_snapshot(self, target: str | os.PathLike[str]) -> str:
        with open(target, "wb") as file_obj:
            file_obj.write(self.snapshot())
        return os.fspath(target)

    def status(self) -> Any:
        return self.http.json("GET", "/status")

    def recording_start(self, output_path: str) -> Any:
        return self.http.json("POST", "/recordings/start", data={"output_path": output_path})

    def recording_stop(self) -> Any:
        return self.http.json("POST", "/recordings/stop", data={})

    def recording_status(self) -> Any:
        return self.http.json("GET", "/recordings/status")

    def export_recent(self, output_path: str, duration_ms: int) -> Any:
        return self.http.json(
            "POST",
            "/recordings/export_recent",
            data={"output_path": output_path, "duration_ms": int(duration_ms)},
        )


class GimbalWebRTCClient:
    def __init__(
        self,
        host: str | None = None,
        *,
        raw_port: int = 9011,
        ir_port: int = 9012,
        api_port: int = 9014,
        scheme: str = "http",
        timeout: float | None = None,
        verify_tls: bool = True,
    ):
        host = host or driver_host()
        self.raw = WebRTCSignalingClient(
            f"{scheme}://{host}:{int(raw_port)}",
            timeout=timeout,
            verify_tls=verify_tls,
        )
        self.ir = WebRTCSignalingClient(
            f"{scheme}://{host}:{int(ir_port)}",
            timeout=timeout,
            verify_tls=verify_tls,
        )
        self.api = DriverHttpClient(
            f"{scheme}://{host}:{int(api_port)}",
            timeout=timeout,
            verify_tls=verify_tls,
        )

    def offer(self, stream: str, sdp: str, offer_type: str = "offer") -> dict[str, Any]:
        return self._stream(stream).offer(sdp, offer_type)

    def post_offer(self, stream: str, offer: dict[str, Any]) -> dict[str, Any]:
        return self._stream(stream).post_offer(offer)

    def raw_offer(self, sdp: str, offer_type: str = "offer") -> dict[str, Any]:
        return self.raw.offer(sdp, offer_type)

    def ir_offer(self, sdp: str, offer_type: str = "offer") -> dict[str, Any]:
        return self.ir.offer(sdp, offer_type)

    def video_receiver(self, stream: str = "raw", **kwargs: Any) -> WebRTCVideoReceiver:
        return WebRTCVideoReceiver(self._stream(stream), **kwargs)

    async def recv_webrtc_frame(
        self,
        stream: str = "raw",
        *,
        timeout: float | None = 10.0,
        **receiver_kwargs: Any,
    ) -> Any:
        async with self.video_receiver(stream, **receiver_kwargs) as receiver:
            return await receiver.recv(timeout=timeout)

    async def webrtc_frames(
        self,
        stream: str = "raw",
        *,
        count: int | None = None,
        timeout: float | None = None,
        **receiver_kwargs: Any,
    ) -> AsyncIterator[Any]:
        async with self.video_receiver(stream, **receiver_kwargs) as receiver:
            async for frame in receiver.frames(count=count, timeout=timeout):
                yield frame

    async def save_webrtc_frame_async(
        self,
        target: str | os.PathLike[str],
        *,
        stream: str = "raw",
        timeout: float | None = 10.0,
        **receiver_kwargs: Any,
    ) -> str:
        async with self.video_receiver(stream, **receiver_kwargs) as receiver:
            return await receiver.save_frame(target, timeout=timeout)

    def save_webrtc_frame(
        self,
        target: str | os.PathLike[str],
        *,
        stream: str = "raw",
        timeout: float | None = 10.0,
        **receiver_kwargs: Any,
    ) -> str:
        return _run_blocking(
            lambda: self.save_webrtc_frame_async(target, stream=stream, timeout=timeout, **receiver_kwargs)
        )

    def control(self, yaw: int = 0, pitch: int = 0) -> Any:
        return self.api.json("POST", "/gimbal/control", data={"yaw": int(yaw), "pitch": int(pitch)})

    def stop(self) -> Any:
        return self.api.json("POST", "/gimbal/stop", data={})

    def center(self) -> Any:
        return self.api.json("POST", "/gimbal/center", data={})

    def zoom_in(self) -> Any:
        return self.api.json("POST", "/gimbal/zoom_in", data={})

    def zoom_out(self) -> Any:
        return self.api.json("POST", "/gimbal/zoom_out", data={})

    def zoom_to(self, zoom: str) -> Any:
        return self.api.json("POST", "/gimbal/zoom_to", data={"zoom": zoom})

    def reset_initial(self) -> Any:
        return self.api.json("POST", "/gimbal/reset_initial", data={})

    def move_to_angle(self, yaw: float, pitch: float, *, speed: int = 50, zoom: str | None = None) -> Any:
        data: dict[str, Any] = {"yaw": float(yaw), "pitch": float(pitch), "speed": int(speed)}
        if zoom is not None:
            data["zoom"] = zoom
        return self.api.json("POST", "/gimbal/move_to_angle", data=data)

    def pose(self) -> Any:
        return self.api.json("GET", "/gimbal/pose")

    def zoom(self) -> Any:
        return self.api.json("GET", "/gimbal/zoom")

    def cameras_status(self) -> Any:
        return self.api.json("GET", "/gimbal/cameras/status")

    def snapshot(self, stream: str = "raw") -> bytes:
        path = "/snapshot/ir" if stream == "ir" else "/snapshot"
        return self.api.bytes("GET", path)

    def save_snapshot(self, target: str | os.PathLike[str], *, stream: str = "raw") -> str:
        with open(target, "wb") as file_obj:
            file_obj.write(self.snapshot(stream))
        return os.fspath(target)

    def recording_start(self, stream: str, output_path: str) -> Any:
        return self.api.json("POST", "/recordings/start", data={"stream": _gimbal_stream(stream), "output_path": output_path})

    def recording_stop(self, stream: str) -> Any:
        return self.api.json("POST", "/recordings/stop", data={"stream": _gimbal_stream(stream)})

    def recording_status(self) -> Any:
        return self.api.json("GET", "/recordings/status")

    def export_recent(self, stream: str, output_path: str, duration_ms: int) -> Any:
        return self.api.json(
            "POST",
            "/recordings/export_recent",
            data={"stream": _gimbal_stream(stream), "output_path": output_path, "duration_ms": int(duration_ms)},
        )

    def _stream(self, stream: str) -> WebRTCSignalingClient:
        stream = _gimbal_stream(stream)
        return self.ir if stream == "ir" else self.raw


def _gimbal_stream(stream: str) -> str:
    stream = str(stream).strip().lower()
    if stream not in {"raw", "ir"}:
        raise ValueError("stream must be 'raw' or 'ir'")
    return stream


def driver_host(default: str = "127.0.0.1") -> str:
    env_host = os.environ.get("NAVSDK_DRIVER_HOST")
    if env_host:
        return env_host
    nav_url = os.environ.get("NAV_URL")
    if nav_url:
        host = urlsplit(nav_url).hostname
        if host:
            return host
    return default


async def _wait_for_ice_gathering_complete(pc: Any, *, timeout: float | None) -> None:
    if timeout == 0 or pc.iceGatheringState == "complete":
        return

    done = asyncio.Event()

    @pc.on("icegatheringstatechange")
    def _on_ice_gathering_state_change() -> None:
        if pc.iceGatheringState == "complete":
            done.set()

    try:
        await asyncio.wait_for(done.wait(), timeout=timeout)
    except asyncio.TimeoutError:
        pass


def _require_aiortc() -> tuple[Any, Any]:
    try:
        from aiortc import RTCPeerConnection, RTCSessionDescription
    except ImportError as exc:
        raise RuntimeError("WebRTC media receiving requires: python3 -m pip install -e '.[media]'") from exc
    return RTCPeerConnection, RTCSessionDescription


def install_aiortc_dtls_workaround() -> bool:
    """Install a narrow aiortc DTLS fingerprint fallback for libdatachannel peers.

    Some driver builds emit a DTLS certificate version that OpenSSL accepts but
    cryptography rejects while parsing. The fallback still validates the remote
    fingerprint before allowing the connection.
    """

    try:
        from cryptography.x509.base import InvalidVersion
        from OpenSSL.crypto import X509
        from aiortc.rtcdtlstransport import RTCDtlsTransport, State, X509_DIGEST_ALGORITHMS
    except ImportError as exc:
        raise RuntimeError("WebRTC media receiving requires: python3 -m pip install -e '.[media]'") from exc

    attr = "_navsdk_dtls_workaround_installed"
    if getattr(RTCDtlsTransport, attr, False):
        return False

    original = RTCDtlsTransport._validate_peer_identity

    def _openssl_certificate_digest(certificate: X509, algorithm: str) -> str:
        return certificate.digest(algorithm.replace("-", "")).decode("ascii").upper()

    def _validate_peer_identity_with_fallback(self: Any, remote_parameters: Any) -> None:
        try:
            original(self, remote_parameters)
            return
        except InvalidVersion:
            certificate = self._ssl.get_peer_certificate(as_cryptography=False)
            supported = 0
            valid = 0
            for fingerprint in remote_parameters.fingerprints:
                algorithm = fingerprint.algorithm.lower()
                if algorithm in X509_DIGEST_ALGORITHMS:
                    supported += 1
                    if fingerprint.value.upper() == _openssl_certificate_digest(certificate, algorithm):
                        valid += 1
            if not supported or valid != supported:
                self._set_state(State.FAILED)

    RTCDtlsTransport._validate_peer_identity = _validate_peer_identity_with_fallback
    setattr(RTCDtlsTransport, attr, True)
    return True


def _save_video_frame(frame: Any, target: str | os.PathLike[str]) -> str:
    path = os.fspath(target)
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    try:
        image = frame.to_image()
    except Exception as exc:
        raise RuntimeError("saving WebRTC frames requires Pillow; install nav-sdk with the media extra") from exc
    image.save(path)
    return path


def _run_blocking(make_coro: Any) -> Any:
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(make_coro())
    raise RuntimeError("use the async WebRTC method inside an existing asyncio event loop")
